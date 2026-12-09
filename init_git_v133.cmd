@echo off
setlocal enabledelayedexpansion
set "PY_EXE=.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
echo [ATSV v1.33] Using interpreter: %PY_EXE%
"%PY_EXE%" -m unittest discover -s tests -p "test_atsv_v133_*.py" -v
if errorlevel 1 (
    echo [ATSV v1.33] ERROR: v1.33 regression failed.
    exit /b 1
)
"%PY_EXE%" chaos\six_persona_uat_v133.py
if errorlevel 1 (
    echo [ATSV v1.33] ERROR: 6-persona UAT failed.
    exit /b 1
)
echo [ATSV v1.33] All v1.33 checks and 6-user 4-software UAT PASSED.
exit /b 0
