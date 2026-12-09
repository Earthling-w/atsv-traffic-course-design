@echo off
setlocal
if exist "output\_v138_overnight_8h_status.json" (
    type "output\_v138_overnight_8h_status.json"
) else (
    echo [ATSV v1.38] Status file not found yet.
)
