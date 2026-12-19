@echo off
setlocal enabledelayedexpansion
cd /d <repo-root>
echo [ATSV v1.47] Running Zero-Overlap VISSIM & Week 2/3 Fix Verification...
python -m unittest tests/test_atsv_v147_zero_overlap_and_fixes.py -v
if errorlevel 1 (
    echo [ATSV v1.47] Verification failed. Aborting.
    exit /b 1
)
echo [ATSV v1.47] All unit and geometric overlap gates passed.
endlocal
