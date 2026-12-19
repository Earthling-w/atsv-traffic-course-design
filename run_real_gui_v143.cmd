@echo off
setlocal
set PYTHONPATH=
set PYTHONNOUSERSITE=1

set "ROOT_DIR=%~dp0"
set "VENV_PY=%ROOT_DIR%.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    set "VENV_PY=python"
)

echo [ATSV v1.43] Launching 4-Software Real-GUI Foreground Driver...
"%VENV_PY%" "%ROOT_DIR%chaos\real_gui_4software_live_driver_v143.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

echo [ATSV v1.43] Generating combined Automation and Coursework report...
"%VENV_PY%" "%ROOT_DIR%scripts\generate_atsv_and_coursework_report_v143.py"

exit /b %EXIT_CODE%
