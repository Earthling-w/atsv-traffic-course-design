# run_atsv.ps1 (B16 Fix: Eliminates dual-interpreter trap permanently)
# Usage: .\run_atsv.ps1 atsv.py preflight --software TransCAD
#        .\run_atsv.ps1 -m unittest discover -s tests -v
$VenvPy = "<repo-root>\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    Write-Error "ATSV virtual environment Python not found at: $VenvPy"
    exit 1
}
& $VenvPy @args
exit $LASTEXITCODE
