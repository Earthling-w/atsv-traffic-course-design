# ATSV v2.0 Zero-Human Bootstrap Script (Windows PowerShell)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py38 = "C:\path\to\software\pycharm\python\3.8.10\python.exe"
if (-not (Test-Path $Py38)) { $Py38 = "python" }

Write-Host "[1/5] Ensuring .venv (Python 3.8.10, system-site-packages)..." -ForegroundColor Cyan
if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) {
    & $Py38 -m venv --system-site-packages "$Root\.venv"
}
$VenvPy = "$Root\.venv\Scripts\python.exe"

Write-Host "[2/5] Freezing config/requirements.lock..." -ForegroundColor Cyan
& $VenvPy -m pip freeze | Out-File -Encoding utf8 "$Root\config\requirements.lock"

Write-Host "[3/5] Read-only migrating legacy Synchro/VISSIM assets..." -ForegroundColor Cyan
& $VenvPy "$Root\orchestrator\migrate_existing_assets.py"

Write-Host "[4/5] Idempotently registering atsv-5in1-suite in Trae mcp.json (with .bak backup)..." -ForegroundColor Cyan
& $VenvPy "$Root\orchestrator\register_trae_mcp.py"

Write-Host "[5/5] Running v2.0 full offline regression test suite..." -ForegroundColor Cyan
& $VenvPy -m unittest discover -s "$Root\tests" -p "test_*.py" -v

Write-Host "`n[OK] ATSV v2.0 zero-human bootstrap completed!" -ForegroundColor Green
