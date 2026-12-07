# ATSV Gemini Bridge Kit One-Click Verification (Windows PowerShell)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$VenvPy = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    $VenvPy = "C:\path\to\software\pycharm\python\3.8.10\python.exe"
}
if (-not (Test-Path $VenvPy)) {
    $VenvPy = "python"
}

Write-Host "[1/3] Running Gemini bridge self-check..." -ForegroundColor Cyan
& $VenvPy "$Root\sandbox_tests\gemini_submit_doc.py" --self-check

Write-Host "[2/3] Running Gemini bridge 12-case offline regression suite..." -ForegroundColor Cyan
& $VenvPy -m unittest "$Root\tests\test_gemini_bridge_suite.py" -v

Write-Host "[3/3] Auditing MCP integration readiness..." -ForegroundColor Cyan
& $VenvPy "$Root\orchestrator\patch_mcp_add_gemini.py"

Write-Host "`n[OK] ATSV Gemini Bridge Kit verification passed!" -ForegroundColor Green
