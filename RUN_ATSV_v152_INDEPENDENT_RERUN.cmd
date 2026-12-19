@echo off
setlocal
cd /d <repo-root>
set PYTHON=.venv\Scripts\python.exe
echo [ATSV v1.52] Step 1: Run v1.52 independent audit & runner unit tests
%PYTHON% -m unittest tests\test_atsv_v152_independent.py -v
if errorlevel 1 exit /b 1
echo [ATSV v1.52] Step 2: Run strict independent audit on v1.51 baseline deliverables
%PYTHON% -c "from pathlib import Path; import json; from scripts.independent_audit_v152 import audit_drawings_zip, audit_vissim_zip; out=Path('output/week3_independent_v152'); out.mkdir(parents=True, exist_ok=True); r={'drawings': audit_drawings_zip(Path('output/week3_vissim_v151/0662-DemoStudent-Drawings.zip')), 'vissim': audit_vissim_zip(Path('output/week3_vissim_v151/0662-DemoStudent-VISSIM.zip'))}; (out/'v151_baseline_audit.json').write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding='utf-8'); print('v1.51 DXF issues:', r['drawings'].get('total_dxf_issues'), 'VISSIM .mer:', r['vissim'].get('mer_count'))"
if errorlevel 1 exit /b 1
echo [ATSV v1.52] Step 3: Done. Read 01_Workbuddy_TRAE_v152 prompt for full isolated seed=77 VISSIM re-run and A/B scorecard.
