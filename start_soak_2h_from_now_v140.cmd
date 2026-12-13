@echo off
setlocal
rem ATSV v1.40 soak launcher: run a fixed-length soak starting from now.
rem Usage: start_soak_2h_from_now_v140.cmd [minutes]   (default 120)
set MINUTES=%~1
if "%MINUTES%"=="" set MINUTES=120
set PY_EXE=.venv\Scripts\pythonw.exe
if not exist "%PY_EXE%" set PY_EXE=.venv\Scripts\python.exe
if not exist "%PY_EXE%" set PY_EXE=python
echo [ATSV v1.40] Launching soak for %MINUTES% minutes from now (no console, detached)...
"%PY_EXE%" chaos\deadline_overnight_daemon_v140.py --detach --stop-at "" --max-minutes %MINUTES% --cycles 0 --sleep-s 3 --check-coursework --sandbox-dir output\_v140_10am_soak_sandbox --checkpoint-jsonl output\_v140_10am_soak.jsonl --status-json output\_v140_10am_soak_status.json --report-md output\ATSV_v140_10AM_Morning_Report.md --pid-file output\_v140_soak.pid --stop-file output\_v140_soak.stop --log-file output\_v140_10am_soak.log
echo [ATSV v1.40] Launched. Check output\_v140_10am_soak_status.json for state/total_cycles.
endlocal
