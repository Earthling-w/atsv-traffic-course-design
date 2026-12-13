@echo off
cd /d "%~dp0"
if not exist output mkdir output
echo stop > output\_v141_real_gui.stop
echo [ATSV v1.41] Graceful stop flag written to output\_v141_real_gui.stop
