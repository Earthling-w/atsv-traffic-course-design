@echo off
setlocal
cd /d "%~dp0"
set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
echo ============================================================
echo  ATSV v1.45 WEEK-2 REWORK + WEEK-3 REAL-GUI E2E RUNNER
echo  Step 1: Week 2 R4 Zero-Defect Rework (Cal Metro=13.4%%)
echo  Step 2: Week 3 Demand Coupling + Real Foreground VISSIM F5
echo ============================================================
"%PY_EXE%" -m unittest tests.test_atsv_v145_week2_rework_and_week3_e2e -v
pause
