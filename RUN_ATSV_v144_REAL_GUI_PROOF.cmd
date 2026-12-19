@echo off
setlocal
cd /d "%~dp0"
set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
echo ============================================================
echo  ATSV v1.44 REAL FOREGROUND GUI VISUAL PROOF LAUNCHER
echo  Visibly opens ArcMap / TransCAD / VISSIM / Synchro on screen
echo  and saves timestamped screenshots to output\v144_gui_proof\
echo ============================================================
"%PY_EXE%" chaos\real_gui_visual_proof_v144.py --output-dir "%~dp0output\v144_gui_proof" --hold-seconds 6 %*
echo.
echo Proof report: output\v144_gui_proof\ATSV_v144_RealGUI_Proof_Report.md
pause
