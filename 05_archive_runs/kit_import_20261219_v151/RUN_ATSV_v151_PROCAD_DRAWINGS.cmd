@echo off
setlocal
cd /d <repo-root>
set PYTHON=.venv\Scripts\python.exe
echo [ATSV v1.51] Step 1: Run v1.51 Pro-CAD unit tests
%PYTHON% -m unittest tests\test_atsv_v151_procad.py -v
if errorlevel 1 exit /b 1
echo [ATSV v1.51] Step 2: Generate 10 Pro-CAD DXF + 300-DPI PNG drawings from v1.50 verified KPIs
%PYTHON% -c "from pathlib import Path; import json; from scripts.cad_pro_engine_v151 import generate_all_10_procad_drawings, repack_drawings_zip; kpi=Path('output/week3_vissim_v150/ATSV_v150_Week3_KPI.json'); out=Path('output/week3_vissim_v151/drawings_10'); res=generate_all_10_procad_drawings(out, kpi); print(json.dumps({k:v for k,v in res.items() if k!='items'}, indent=2)); assert res['gate_status']=='PROCAD_10_DRAWINGS_PASS'; n=repack_drawings_zip(out, Path('output/week3_vissim_v151/0662-DemoStudent-Drawings.zip')); print('Repacked Drawings zip entries:', n)"
if errorlevel 1 exit /b 1
echo [ATSV v1.51] Pro-CAD drawings generated and verified. Proceed to rebuild Week 3 report with Table 1 F05 (1 -> 3) fix.
