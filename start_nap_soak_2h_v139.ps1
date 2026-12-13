$ErrorActionPreference = "Stop"
$pyExe = ".venv\Scripts\python.exe"
if (-not (Test-Path $pyExe)) { $pyExe = "python" }
Write-Host "[ATSV v1.39] Launching detached 2-hour (120-minute) zero-drift nap soak daemon..."
& $pyExe chaos\endurance_daemon_v139.py --detach --max-minutes 120 --cycles 0 --sleep-s 3 --sandbox-dir output\_v139_nap_soak_sandbox --checkpoint-jsonl output\_v139_nap_soak.jsonl --status-json output\_v139_nap_soak_status.json --pid-file output\_v139_soak.pid --stop-file output\_v139_soak.stop --log-file output\_v139_nap_soak.log
