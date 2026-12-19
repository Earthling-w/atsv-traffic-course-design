@echo off
setlocal enabledelayedexpansion
cd /d <repo-root>
echo [ATSV v1.49] Running Submission-Ready Verification Suite...
.venv\Scripts\python.exe -m unittest tests/test_atsv_v149_submission_ready.py -v
if errorlevel 1 (
    echo [ATSV v1.49] Verification failed. Aborting.
    exit /b 1
)
echo [ATSV v1.49] Verification passed.
endlocal
