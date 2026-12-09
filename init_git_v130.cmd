@echo off
setlocal enabledelayedexpansion
echo [ATSV v1.30] Running Py3.8 zero-warning AST guard and full regression...
python -m unittest discover -s tests -p "test_atsv_v130_*.py" -v
if errorlevel 1 (
    echo [ATSV v1.30] ERROR: Unit tests failed. Aborting commit.
    exit /b 1
)
echo [ATSV v1.30] All v1.30 regression checks PASSED.
exit /b 0
