@echo off
setlocal
cd /d "%~dp0"
set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
echo ============================================================
echo  ATSV v1.42 HARDENED REAL-GUI 6-User x 4-Software Soak
echo  Launches ArcMap / TransCAD / VISSIM / Synchro visibly.
echo  Live report: output\ATSV_v142_RealGUI_Live_Report.md
echo  Stop safely: run stop_real_gui_soak_v142.cmd
echo ============================================================
"%PY_EXE%" chaos\real_gui_6user_4software_runner_v142.py --repo-root "%~dp0." --output-dir "%~dp0output" --gui-driver real --cycles 0 --max-minutes 480 --check-coursework %*
echo.
echo Stopped. Report: output\ATSV_v142_RealGUI_Live_Report.md
pause
