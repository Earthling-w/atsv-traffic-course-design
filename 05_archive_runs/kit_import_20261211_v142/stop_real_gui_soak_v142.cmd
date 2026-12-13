@echo off
cd /d "%~dp0"
if not exist output mkdir output
echo stop > output\_v142_real_gui.stop
echo [ATSV v1.42] Graceful stop flag written to output\_v142_real_gui.stop
