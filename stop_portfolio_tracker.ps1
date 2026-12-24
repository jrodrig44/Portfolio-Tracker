<#
Graceful, cooperative shutdown of a running Portfolio Tracker (hidden or visible).

It uses the application's own shutdown-request mechanism: the launcher gives the NiceGUI process
NICEGUI_SHUTDOWN_REQUEST_FILE; creating that file makes the application reject new protected writes,
drain admitted ones, acknowledge, and exit. This script:
  * finds the listener on the port and proves it is THIS checkout's nicegui_app\main.py (never another process);
  * reads the request/acknowledgement/status paths from that process's own environment (works for v2.3.0 and later launchers);
  * creates the request file, waits for the acknowledgement and for the process to exit, and verifies the port is released.
It never terminates anything. If the shutdown cannot complete it says so and exits non-zero.

Exit codes: 0 stopped (or nothing was running) | 1 cannot safely identify or signal the instance
            2 timed out; the application is still running | 3 stopped, but the outcome could not be confirmed
#>
param(
    [int]$Port = 8501,
    [int]$TimeoutSeconds = 90,
    [string]$ProjectRoot = (Split-Path -Parent $MyInvocation.MyCommand.Path)
)
$ErrorActionPreference = "Stop"

if (-not ("PortfolioTrackerProcessEnvironment" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public static class PortfolioTrackerProcessEnvironment {
    [StructLayout(LayoutKind.Sequential)]
    struct PBI { public IntPtr ExitStatus; public IntPtr PebBaseAddress; public IntPtr AffinityMask; public IntPtr BasePriority; public IntPtr UniqueProcessId; public IntPtr InheritedFrom; }
    [DllImport("ntdll.dll")] static extern int NtQueryInformationProcess(IntPtr h, int cls, ref PBI pbi, int len, out int ret);
    [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool ReadProcessMemory(IntPtr h, IntPtr addr, byte[] buf, IntPtr size, out IntPtr read);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll")] static extern bool IsWow64Process(IntPtr h, out bool wow);
    static IntPtr ReadPtr(IntPtr h, IntPtr addr) { var b = new byte[8]; IntPtr n; if (!ReadProcessMemory(h, addr, b, (IntPtr)8, out n)) throw new InvalidOperationException("read"); return (IntPtr)BitConverter.ToInt64(b, 0); }
    // Reads the environment block of a same-user 64-bit process (read-only; never writes to or signals it).
    public static Dictionary<string, string> Read(int pid) {
        if (IntPtr.Size != 8) throw new InvalidOperationException("A 64-bit PowerShell is required.");
        IntPtr h = OpenProcess(0x0410, false, pid);
        if (h == IntPtr.Zero) throw new InvalidOperationException("Cannot open the process for reading.");
        try {
            bool wow; IsWow64Process(h, out wow); if (wow) throw new InvalidOperationException("32-bit process not supported.");
            var pbi = new PBI(); int len;
            if (NtQueryInformationProcess(h, 0, ref pbi, Marshal.SizeOf(typeof(PBI)), out len) != 0) throw new InvalidOperationException("PEB query failed.");
            IntPtr parameters = ReadPtr(h, IntPtr.Add(pbi.PebBaseAddress, 0x20));
            IntPtr env = ReadPtr(h, IntPtr.Add(parameters, 0x80));
            var sz = new byte[8]; IntPtr n;
            if (!ReadProcessMemory(h, IntPtr.Add(parameters, 0x3F0), sz, (IntPtr)8, out n)) throw new InvalidOperationException("size read failed");
            long size = BitConverter.ToInt64(sz, 0);
            if (size <= 0 || size > 4 * 1024 * 1024) throw new InvalidOperationException("Unexpected environment size.");
            var buf = new byte[size];
            if (!ReadProcessMemory(h, env, buf, (IntPtr)size, out n)) throw new InvalidOperationException("environment read failed");
            var text = System.Text.Encoding.Unicode.GetString(buf);
            var result = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (var item in text.Split('\0')) { if (item.Length < 2) continue; int i = item.IndexOf('=', 1); if (i > 0) result[item.Substring(0, i)] = item.Substring(i + 1); }
            return result;
        } finally { CloseHandle(h); }
    }
}
"@
}

function Write-Result([string]$Message) { Write-Host $Message }
function Get-StartTicks([int]$ProcessId) {
    try { return (Get-Process -Id $ProcessId -ErrorAction Stop).StartTime.ToUniversalTime().Ticks } catch { return $null }
}
function Test-SameProcess([int]$ProcessId, $Ticks) {
    $now = Get-StartTicks $ProcessId
    return ($null -ne $now -and $now -eq $Ticks)
}

$resolvedRoot = [System.IO.Path]::GetFullPath($ProjectRoot).TrimEnd('\')
$expectedMain = Join-Path $resolvedRoot "nicegui_app\main.py"

# 1. Locate the listener.
$listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
if ($listeners.Count -eq 0) {
    Write-Result "Portfolio Tracker is not running: nothing is listening on port $Port."
    exit 0
}
$ownerIds = @($listeners | ForEach-Object { [int]$_.OwningProcess } | Sort-Object -Unique)
if ($ownerIds.Count -ne 1) {
    Write-Result "FAILED: port $Port has several owning processes ($($ownerIds -join ', ')); refusing to guess. Nothing was changed."
    exit 1
}
$appPid = $ownerIds[0]

# 2. Prove it is this checkout's application.
try {
    $cim = Get-CimInstance Win32_Process -Filter "ProcessId = $appPid" -ErrorAction Stop
}
catch {
    Write-Result "FAILED: cannot inspect the process listening on port $Port (PID $appPid). Nothing was changed."
    exit 1
}
$commandLine = [string]$cim.CommandLine
if ($commandLine.IndexOf($expectedMain, [StringComparison]::OrdinalIgnoreCase) -lt 0) {
    Write-Result "FAILED: the listener on port $Port (PID $appPid, $($cim.Name)) is not this checkout's nicegui_app\main.py. It was not touched."
    exit 1
}
$appTicks = Get-StartTicks $appPid
if ($null -eq $appTicks) {
    Write-Result "FAILED: cannot read the start time of PID $appPid. Nothing was changed."
    exit 1
}

# 3. Read the cooperative-shutdown paths from the application's own environment.
try {
    $environment = [PortfolioTrackerProcessEnvironment]::Read($appPid)
}
catch {
    Write-Result "FAILED: cannot read the application's shutdown settings ($($_.Exception.Message)). Stop it with Ctrl+C in its launcher console instead. Nothing was changed."
    exit 1
}
function Get-AppEnvironment([string]$Name) {
    $value = $null
    if ($environment.TryGetValue($Name, [ref]$value)) { return [string]$value }
    return ""
}
$requestPath = Get-AppEnvironment "NICEGUI_SHUTDOWN_REQUEST_FILE"
$waitPath = Get-AppEnvironment "NICEGUI_SHUTDOWN_WAIT_FILE"
$statusPath = Get-AppEnvironment "NICEGUI_SHUTDOWN_STATUS_FILE"
$launcherPid = 0
[void][int]::TryParse((Get-AppEnvironment "NICEGUI_LAUNCHER_PID"), [ref]$launcherPid)
$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath()).TrimEnd('\')
$pattern = '^portfolio-tracker-stop-[0-9a-f]{32}\.request$'
if ([string]::IsNullOrWhiteSpace($requestPath) -or
    -not ([System.IO.Path]::GetFileName($requestPath) -match $pattern) -or
    -not ([System.IO.Path]::GetFullPath([System.IO.Path]::GetDirectoryName($requestPath)).TrimEnd('\') -ieq $tempRoot)) {
    Write-Result "FAILED: this instance was not started by the launcher (no valid shutdown-request file). Stop it with Ctrl+C in its launcher console. Nothing was changed."
    exit 1
}
$launcherTicks = if ($launcherPid -gt 0) { Get-StartTicks $launcherPid } else { $null }

Write-Result "Portfolio Tracker found: PID $appPid on port $Port (launcher PID $(if ($launcherPid -gt 0) { $launcherPid } else { 'unknown' }))."
Write-Result "Requesting a graceful shutdown; active database operations are allowed to finish (waiting up to $TimeoutSeconds s). Nothing will be force-terminated."

# 4. Issue the request (re-check identity immediately before acting).
if (-not (Test-SameProcess $appPid $appTicks)) {
    Write-Result "FAILED: the application process changed while it was being inspected. Nothing was changed."
    exit 1
}
New-Item -ItemType File -Path $requestPath -Force | Out-Null

# 5. Wait for acknowledgement and exit.
$deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
$acknowledged = $false
$exited = $false
while ([DateTime]::UtcNow -lt $deadline) {
    if (-not $acknowledged -and -not [string]::IsNullOrWhiteSpace($waitPath) -and (Test-Path -LiteralPath $waitPath -PathType Leaf)) {
        $acknowledged = $true
        Write-Result "Application acknowledged the shutdown request and is draining protected operations."
    }
    if (-not (Test-SameProcess $appPid $appTicks)) { $exited = $true; break }
    Start-Sleep -Milliseconds 200
}
if (-not $exited) {
    $portStillListening = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue).Count -gt 0
    if (-not $acknowledged) {
        Write-Result "FAILED: the application did NOT acknowledge the shutdown request within $TimeoutSeconds seconds. It was NOT terminated; it may be busy, hung before its request watcher started, or not started by this launcher."
    }
    elseif ($portStillListening) {
        Write-Result "FAILED: the application acknowledged the request but had not exited after $TimeoutSeconds seconds, and port $Port is still listening: it is probably still draining a protected database operation. It was NOT terminated."
    }
    else {
        Write-Result "FAILED: ACKNOWLEDGED BUT STALLED. The application acknowledged the request and released port $Port, but the process had not exited after $TimeoutSeconds seconds. It was NOT terminated."
        Write-Result "Look for web_server_shutdown_stalled, worker_shutdown_* and shutdown_process_exit events in logs\nicegui.<date>.$appPid.jsonl: they show what the web server was waiting on and whether the workers were stopped."
    }
    Write-Result "Wait and run this script again, check data\ai_runtime and the application log, or use Ctrl+C in the launcher console. Do not kill the process while a write may be in progress."
    exit 2
}

# 6. Verify the launcher is gone and the port is released.
$launcherDeadline = [DateTime]::UtcNow.AddSeconds(15)
if ($launcherPid -gt 0 -and $null -ne $launcherTicks) {
    while ((Test-SameProcess $launcherPid $launcherTicks) -and [DateTime]::UtcNow -lt $launcherDeadline) { Start-Sleep -Milliseconds 200 }
}
$portDeadline = [DateTime]::UtcNow.AddSeconds(15)
do {
    $stillListening = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if ($stillListening.Count -eq 0) { break }
    Start-Sleep -Milliseconds 200
} while ([DateTime]::UtcNow -lt $portDeadline)

$outcome = "unknown"
if (-not [string]::IsNullOrWhiteSpace($statusPath) -and (Test-Path -LiteralPath $statusPath -PathType Leaf)) {
    try { $outcome = [string]((Get-Content -Raw -LiteralPath $statusPath | ConvertFrom-Json).outcome) } catch { $outcome = "unreadable" }
}
$launcherAlive = ($launcherPid -gt 0 -and $null -ne $launcherTicks -and (Test-SameProcess $launcherPid $launcherTicks))

if ($stillListening.Count -gt 0) {
    Write-Result "FAILED: the application exited but port $Port is still in use by PID $($stillListening[0].OwningProcess). Nothing was terminated."
    exit 3
}
if ($launcherAlive) {
    Write-Result "Application stopped and port $Port is free, but its launcher (PID $launcherPid) is still exiting; wait a few seconds before restarting."
}
Write-Result "Portfolio Tracker stopped gracefully; port $Port is released (application-reported outcome: $outcome)."
if ($outcome -in @("forced", "unconfirmed", "failed")) {
    Write-Result "WARNING: the application reported '$outcome' for a worker; review the log before proceeding."
    exit 3
}
exit 0
