@echo off
setlocal
if exist "output\_v139_nap_soak_status.json" (
    type "output\_v139_nap_soak_status.json"
) else (
    echo [ATSV v1.39] Status file not found yet.
)
