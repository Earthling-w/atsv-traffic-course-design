@echo off
setlocal enabledelayedexpansion
cd /d <repo-root>
echo [ATSV v1.50] Running 1-to-1 CAD-VISSIM Alignment & 5/5 Facility Gate Verification...
.venv\Scripts\python.exe -m unittest tests/test_atsv_v150_1to1_alignment.py -v
if errorlevel 1 (
    echo [ATSV v1.50] Verification failed. Aborting.
    exit /b 1
)
echo [ATSV v1.50] Verification passed.
endlocal
