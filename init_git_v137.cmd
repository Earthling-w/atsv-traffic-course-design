@echo off
setlocal
set PY_EXE=.venv\Scripts\python.exe
if not exist "%PY_EXE%" set PY_EXE=python
echo [ATSV v1.37] Running v1.37 soak and concurrency unit tests...
"%PY_EXE%" -m unittest discover -s tests -p "test_atsv_v137_*.py" -v
if errorlevel 1 exit /b 1
echo [ATSV v1.37] Running 1-cycle 6-user x 4-software verification...
"%PY_EXE%" chaos\overnight_soak_6user_v137.py --cycles 1
exit /b %errorlevel%
