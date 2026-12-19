@echo off
setlocal
cd /d <repo-root>
echo [ATSV v1.55] Running v1.55 precision 3-stage optimization unit tests...
.venv\Scripts\python.exe -m unittest tests\test_atsv_v155_precision_opt.py -v
if errorlevel 1 (
    echo [ERROR] v1.55 unit tests failed!
    exit /b 1
)
echo [ATSV v1.55] Unit tests PASSED. Hand 01_Workbuddy_TRAE_v155_*.md to WorkBuddy/TRAE to execute S2 3-seed VISSIM GUI run and report build.
endlocal
