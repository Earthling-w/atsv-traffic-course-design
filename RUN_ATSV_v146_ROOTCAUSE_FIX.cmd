@echo off
setlocal enabledelayedexpansion
cd /d <repo-root>
echo [ATSV v1.46] Step 1: Running unit verification suite...
python -m unittest tests/test_atsv_v146_rootcause_fixes.py -v
if errorlevel 1 (
    echo [ATSV v1.46] Unit tests failed. Aborting.
    exit /b 1
)
echo [ATSV v1.46] Unit tests passed. Proceed with Workbuddy/TRAE live GUI execution per prompt.
endlocal
