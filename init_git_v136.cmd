@echo off
setlocal
set PY_EXE=.venv\Scripts\python.exe
if not exist "%PY_EXE%" set PY_EXE=python
echo [ATSV v1.36] Running v1.36 zero-leak unit tests...
"%PY_EXE%" -m unittest discover -s tests -p "test_atsv_v136_*.py" -v
if errorlevel 1 exit /b 1
echo [ATSV v1.36] Running 6-user x 4-software 24-run UAT...
"%PY_EXE%" chaos\six_persona_uat_v136.py
exit /b %errorlevel%
