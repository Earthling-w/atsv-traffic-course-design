@echo off
setlocal
cd /d <repo-root>
set PYTHON=.venv\Scripts\python.exe
echo [ATSV v1.54] Step 1: Run v1.54 strict report consistency unit tests
%PYTHON% -m unittest tests\test_atsv_v154_report_polish.py -v
if errorlevel 1 exit /b 1
echo [ATSV v1.54] Unit tests passed. Follow 01_Workbuddy_TRAE_v154 prompt to rebuild clean 11-12 page Week 3 report.
