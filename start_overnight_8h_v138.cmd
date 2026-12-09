@echo off
setlocal
set PY_EXE=.venv\Scripts\python.exe
if not exist "%PY_EXE%" set PY_EXE=python
echo [ATSV v1.38] Launching detached 8-hour (480-minute) overnight soak daemon...
"%PY_EXE%" chaos\overnight_daemon_v138.py --detach --max-minutes 480 --cycles 0 --sleep-s 5 --sandbox-dir output\_v138_overnight_8h_sandbox --checkpoint-jsonl output\_v138_overnight_8h.jsonl --status-json output\_v138_overnight_8h_status.json --pid-file output\_v138_soak.pid --stop-file output\_v138_soak.stop --log-file output\_v138_overnight_8h.log
exit /b %errorlevel%
