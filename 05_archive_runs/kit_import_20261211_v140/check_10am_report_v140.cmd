@echo off
setlocal
if exist "output\ATSV_v140_10AM_Morning_Report.md" (
    type "output\ATSV_v140_10AM_Morning_Report.md"
) else if exist "output\_v140_10am_soak_status.json" (
    type "output\_v140_10am_soak_status.json"
) else (
    echo [ATSV v1.40] Status file not found yet.
)
