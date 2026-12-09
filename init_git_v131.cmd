@echo off
setlocal enabledelayedexpansion
echo [ATSV v1.31] Running Py3.8 API guard and v1.31 closed-loop regression...
python -m unittest discover -s tests -p "test_atsv_v131_*.py" -v
if errorlevel 1 (
    echo [ATSV v1.31] ERROR: Regression failed.
    exit /b 1
)
echo [ATSV v1.31] All v1.31 checks PASSED.
exit /b 0
