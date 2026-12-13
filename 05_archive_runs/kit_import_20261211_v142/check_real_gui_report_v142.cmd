@echo off
cd /d "%~dp0"
if exist output\ATSV_v142_RealGUI_Live_Report.md (
    type output\ATSV_v142_RealGUI_Live_Report.md
) else (
    echo [ATSV v1.42] Live report not created yet.
)
