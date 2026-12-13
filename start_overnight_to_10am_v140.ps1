$ErrorActionPreference = "Stop"
$pyExe = ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pyExe)) { $pyExe = ".venv\Scripts\python.exe" }
if (-not (Test-Path $pyExe)) { $pyExe = "python" }
Write-Host "[ATSV v1.40] Launching detached overnight soak until 09:50 local time (10:00 AM report ready)..."
& $pyExe chaos\deadline_overnight_daemon_v140.py --detach --stop-at 09:50 --cycles 0 --sleep-s 3 --check-coursework --sandbox-dir output\_v140_10am_soak_sandbox --checkpoint-jsonl output\_v140_10am_soak.jsonl --status-json output\_v140_10am_soak_status.json --report-md output\ATSV_v140_10AM_Morning_Report.md --pid-file output\_v140_soak.pid --stop-file output\_v140_soak.stop --log-file output\_v140_10am_soak.log
