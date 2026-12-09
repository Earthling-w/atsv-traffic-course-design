@echo off
setlocal enabledelayedexpansion
echo [ATSV v1.32] Running v1.32 hardening and destructive chaos tests...
python -m unittest discover -s tests -p "test_atsv_v132_*.py" -v
if errorlevel 1 (
    echo [ATSV v1.32] ERROR: v1.32 regression failed.
    exit /b 1
)
echo [ATSV v1.32] All v1.32 checks PASSED.
exit /b 0
