@echo off
setlocal enabledelayedexpansion
set "PY_EXE=.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
"%PY_EXE%" -m unittest discover -s tests -p "test_atsv_v135_*.py" -v
if errorlevel 1 exit /b 1
"%PY_EXE%" chaos\six_persona_uat_v135.py
if errorlevel 1 exit /b 1
echo [ATSV v1.35] All 10 v1.34 edge-case fixes and 6-user 24-run UAT PASSED.
exit /b 0
