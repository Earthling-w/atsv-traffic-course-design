@echo off
setlocal
cd /d <repo-root>
set PYTHON=.venv\Scripts\python.exe
echo [ATSV v1.53] Step 1: Run v1.53 Deep Overhaul unit tests
%PYTHON% -m unittest tests\test_atsv_v153_deep_overhaul.py -v
if errorlevel 1 exit /b 1
echo [ATSV v1.53] Step 2: Generate 10 R2000 CAD DXF + 300-DPI PNG drawings and run independent 0-issue audit
%PYTHON% -c "from pathlib import Path; import json; from scripts.cad_r2000_engine_v153 import generate_all_10_r2000_drawings, repack_drawings_zip; from scripts.independent_audit_v152 import audit_drawings_zip; kpi=Path('output/week3_vissim_v150/ATSV_v150_Week3_KPI.json'); out=Path('output/week3_vissim_v153/drawings_10'); res=generate_all_10_r2000_drawings(out, kpi); zp=Path('output/week3_vissim_v153/0662-DemoStudent-Drawings.zip'); repack_drawings_zip(out, zp); aud=audit_drawings_zip(zp); print('R2000 Audit:', aud['dxf_pass'], 'issues=', aud['total_dxf_issues'], 'scr_relpath=', aud['scr_uses_relpath']); assert aud['dxf_pass'] and aud['total_dxf_issues']==0"
if errorlevel 1 exit /b 1
echo [ATSV v1.53] R2000 Drawings passed 0-issue third-party audit. Follow prompt for 3-seed VISSIM run and report build.
