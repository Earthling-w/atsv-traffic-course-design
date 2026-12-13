@echo off
cd /d "%~dp0"
if exist output\ATSV_v141_RealGUI_Live_Report.md (
    type output\ATSV_v141_RealGUI_Live_Report.md
) else (
    echo [ATSV v1.41] Live report not created yet.
)
