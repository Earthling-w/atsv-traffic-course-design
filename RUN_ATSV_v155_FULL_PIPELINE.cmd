@echo off
setlocal
cd /d <repo-root>
echo [ATSV v1.55] 1/3 unit tests (precision 3-stage kit)...
.venv\Scripts\python.exe -m unittest tests\test_atsv_v155_precision_opt.py -v
if errorlevel 1 exit /b 1
echo [ATSV v1.55] 2/3 rebuild ablation, 300-DPI charts, R2000 drawings, clean packages...
.venv\Scripts\python.exe scripts\precision_3stage_pipeline_v155.py
if errorlevel 1 exit /b 2
echo [ATSV v1.55] 3/3 rebuild report, PDF, strict audit and manifest...
.venv\Scripts\python.exe scripts\week3_report_v155.py
if errorlevel 1 exit /b 3
echo [ATSV v1.55] ALL GATES PASSED
endlocal
