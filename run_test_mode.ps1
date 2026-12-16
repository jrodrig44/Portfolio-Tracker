param([switch]$Reset, [switch]$Fresh, [switch]$NoBrowser, [switch]$Stop)
# Test-only launcher: reuse validated installed dependencies, never repair or
# modify the production environment. Python enforces marked temporary DB roots.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot
$previousPythonPath = $env:PYTHONPATH
$stateFile = Join-Path ([IO.Path]::GetTempPath()) 'PortfolioTracker-TestMode.json'
$hashAlgorithm = [Security.Cryptography.SHA256]::Create()
try {
    $projectHash = [BitConverter]::ToString($hashAlgorithm.ComputeHash([Text.Encoding]::UTF8.GetBytes($projectRoot.TrimEnd('\').ToUpperInvariant()))).Replace('-','').ToLowerInvariant().Substring(0,16)
} finally { $hashAlgorithm.Dispose() }
$candidates = @(
    (Join-Path $env:LOCALAPPDATA "PortfolioTracker\venvs\portfolio-tracker-$projectHash\Scripts\python.exe"),
    (Join-Path $projectRoot '.venv\Scripts\python.exe'),
    'C:\ptvenv\Scripts\python.exe'
)
# The previously used isolated CPython is an optional existing test fallback.
foreach ($directory in @('.uv-python-ai','.uv-python')) {
    $cache = Join-Path $projectRoot $directory
    if (Test-Path -LiteralPath $cache) {
        $candidates += @(Get-ChildItem -LiteralPath $cache -Directory | ForEach-Object { Join-Path $_.FullName 'python.exe' })
    }
}
$selectedPython = $null
try {
    foreach ($candidate in $candidates) {
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
        $env:PYTHONPATH = $previousPythonPath
        if ($candidate.StartsWith((Join-Path $projectRoot '.uv-python'))) {
            $env:PYTHONPATH = 'C:\ptvenv\Lib\site-packages'
        }
        try {
            & $candidate -c 'import nicegui, yfinance' 2>$null
            if ($LASTEXITCODE -eq 0) { $selectedPython = $candidate; break }
        } catch { continue } # A broken candidate is not the selected runtime.
    }
    if (-not $selectedPython) { throw 'No working existing Python environment with NiceGUI was found. Install normal application dependencies first.' }
    $testArguments = @('tests/manual_closed_positions.py','--state-file',$stateFile)
    if (-not $Fresh -and (Test-Path -LiteralPath $stateFile)) {
        $state = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
        if ($state.test_mode -ne $true) { throw 'Invalid synthetic session state; use -Fresh to create a new session.' }
        $testArguments += @('--root',[string]$state.root)
    }
    if ($Stop) { $testArguments += '--stop' }
    if ($Reset) { $testArguments += '--reset' }
    if (-not $NoBrowser) { $testArguments += '--open-browser' }
    Write-Host 'TEST MODE - synthetic JEPI/SCHD only. Ctrl+C stops this server.'
    Write-Host 'Restart preserves the last test session. Use -Reset for original holdings or -Fresh for a new temporary session.'
    & $selectedPython @testArguments
    if ($LASTEXITCODE -ne 0) { throw "Test mode exited with code $LASTEXITCODE" }
} finally {
    $env:PYTHONPATH = $previousPythonPath
}
