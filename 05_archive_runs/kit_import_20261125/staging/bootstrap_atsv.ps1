# ATSV One-Click Bootstrap Script (Windows PowerShell)
# Usage: .\bootstrap_atsv.ps1
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py38 = "C:\path\to\software\pycharm\python\3.8.10\python.exe"
if (-not (Test-Path $Py38)) {
    Write-Warning "Locked Python 3.8.10 not found at $Py38, falling back to 'python' in PATH."
    $Py38 = "python"
}

Write-Host "[1/4] Creating/verifying .venv with system-site-packages (fast reuse of audited packages)..." -ForegroundColor Cyan
if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) {
    & $Py38 -m venv --system-site-packages "$Root\.venv"
}
$VenvPy = "$Root\.venv\Scripts\python.exe"

Write-Host "[2/4] Freezing requirements.lock..." -ForegroundColor Cyan
& $VenvPy -m pip freeze | Out-File -Encoding utf8 "$Root\config\requirements.lock"

Write-Host "[3/4] Read-only migrating legacy Synchro/VISSIM assets into vendor_imported/..." -ForegroundColor Cyan
& $VenvPy "$Root\orchestrator\migrate_existing_assets.py"

Write-Host "[4/4] Running ATSV offline regression test suite..." -ForegroundColor Cyan
& $VenvPy -m unittest discover -s "$Root\tests" -p "test_*.py" -v

Write-Host "`n[OK] ATSV bootstrap and offline verification completed!" -ForegroundColor Green
