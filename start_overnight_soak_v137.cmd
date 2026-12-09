@echo off
setlocal
set PY_EXE=.venv\Scripts\python.exe
if not exist "%PY_EXE%" set PY_EXE=python
echo [ATSV v1.37] Starting unattended overnight soak (legacy fixtures only, zero current coursework writes)...
"%PY_EXE%" chaos\overnight_soak_6user_v137.py --cycles 30 --max-minutes 120 --sandbox-dir output\_v137_overnight_soak_sandbox --checkpoint-jsonl output\_v137_soak_progress.jsonl --summary-json output\_v137_overnight_soak_summary.json --sleep-s 2
exit /b %errorlevel%
