@echo off
REM run_atsv.cmd -- always run the ATSV venv interpreter.
REM
REM Why this file exists: run_atsv.ps1 is blocked on this machine by the PowerShell
REM ExecutionPolicy ("running scripts is disabled on this system"), so the .ps1 entry
REM alone does not actually solve the dual-interpreter trap. Batch files are not
REM subject to ExecutionPolicy, so .cmd is the real entry point.
REM
REM ASCII only on purpose: cmd.exe reads this file in the OEM code page, and non-ASCII
REM comment bytes get mangled into stray "command not found" noise.
REM
REM Usage:
REM   run_atsv.cmd atsv.py preflight --software TransCAD
REM   run_atsv.cmd -m unittest discover -s tests -v
setlocal
set "ATSV_PY=%~dp0.venv\Scripts\python.exe"
if not exist "%ATSV_PY%" (
    echo [FAIL] ATSV venv python not found: "%ATSV_PY%"
    echo        Recreate the venv or edit ATSV_PY in this file.
    exit /b 1
)
"%ATSV_PY%" %*
exit /b %ERRORLEVEL%
