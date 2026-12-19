@echo off
setlocal enabledelayedexpansion
cd /d <repo-root>
echo [ATSV v1.48] Running Signal Timing, Improvement Gate & Academic Cleanliness Verification...
.venv\Scripts\python.exe -m unittest tests/test_atsv_v148_signal_improvement_and_academic.py -v
if errorlevel 1 (
    echo [ATSV v1.48] Verification failed. Aborting.
    exit /b 1
)
echo [ATSV v1.48] Verification passed.
endlocal
