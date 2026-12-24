<#
Discovers and validates the launcher-created production Python environment for THIS checkout, read-only.

The launcher keeps one machine-local environment per project root:
  %LOCALAPPDATA%\PortfolioTracker\venvs\portfolio-tracker-<first 16 hex of SHA-256(upper-case full project path)>
This script recomputes that name (same algorithm as run_nicegui.ps1), checks the interpreter runs, is Python 3.12, passes
`pip check` and the project's dependency validation, and prints the interpreter path (the only output on success).
It installs and changes nothing, and is safe while production is running.
Use:  $PY = & .\get_production_python.ps1
Exit codes: 0 valid | 1 not found or invalid (the reason is written to the error stream)
#>
param([string]$ProjectRoot = (Split-Path -Parent $MyInvocation.MyCommand.Path))
$ErrorActionPreference = "Stop"
$localAppData = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
$resolved = [System.IO.Path]::GetFullPath($ProjectRoot).TrimEnd('\')
$hasher = [System.Security.Cryptography.SHA256]::Create()
try { $hash = [BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($resolved.ToUpperInvariant()))).Replace("-", "").ToLowerInvariant().Substring(0, 16) }
finally { $hasher.Dispose() }
$venv = Join-Path $localAppData "PortfolioTracker\venvs\portfolio-tracker-$hash"
$python = Join-Path $venv "Scripts\python.exe"
function Fail([string]$Message) { [Console]::Error.WriteLine("get_production_python: $Message"); exit 1 }
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $others = @(Get-ChildItem (Join-Path $localAppData "PortfolioTracker\venvs") -Directory -ErrorAction SilentlyContinue | ForEach-Object Name)
    Fail "expected environment not found: $venv (existing: $($others -join ', ')). Start the launcher once to create it."
}
$version = (& $python -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>&1)
if ($LASTEXITCODE -ne 0 -or $version -ne "3.12") { Fail "interpreter $python did not report Python 3.12 (got: $version)." }
$check = (& $python -m pip check 2>&1)
if ($LASTEXITCODE -ne 0) { Fail "pip check failed: $check" }
Push-Location $resolved
try {
    $validation = (& $python -m dependency_validation --requirements requirements.txt --lock requirements-lock.txt 2>&1)
    if ($LASTEXITCODE -ne 0) { Fail "dependency validation failed: $validation" }
}
finally { Pop-Location }
Write-Output $python
exit 0
