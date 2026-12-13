@echo off
setlocal
set PY_EXE=.venv\Scripts\python.exe
if not exist "%PY_EXE%" set PY_EXE=python
echo [ATSV v1.39] Launching detached 2-hour (120-minute) zero-drift nap soak daemon...
"%PY_EXE%" chaos\endurance_daemon_v139.py --detach --max-minutes 120 --cycles 0 --sleep-s 3 --sandbox-dir output\_v139_nap_soak_sandbox --checkpoint-jsonl output\_v139_nap_soak.jsonl --status-json output\_v139_nap_soak_status.json --pid-file output\_v139_soak.pid --stop-file output\_v139_soak.stop --log-file output\_v139_nap_soak.log
exit /b %errorlevel%
