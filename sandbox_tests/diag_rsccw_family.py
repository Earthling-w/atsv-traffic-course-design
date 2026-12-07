# -*- coding: utf-8 -*-
"""一次性诊断：rsccw 用法 / 完整 BMP 家族作为目标库时是否能写入资源。"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

RSCCW = r"C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe"
RSC = str(Path(__file__).resolve().parent.parent / "adapters" / "transcad_adapter" / "macros" / "atsv_four_step.rsc")
SEED = Path(r"C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE")
WORK = Path(__file__).resolve().parent.parent / "sandbox_tests" / "gisdk_work"

out = {}

try:
    p = subprocess.run([RSCCW], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, encoding="utf-8", errors="replace", timeout=8)
    out["no_args"] = {"rc": p.returncode, "stdout": p.stdout.strip()[:2000], "stderr": p.stderr.strip()[:2000]}
except subprocess.TimeoutExpired:
    out["no_args"] = {"timeout": True}

if WORK.exists():
    shutil.rmtree(str(WORK))
WORK.mkdir(parents=True)
for f in SEED.iterdir():
    if f.is_file():
        shutil.copy2(str(f), str(WORK / f.name))

target = WORK / "BMP_SVR.DBD"
before = {}
for f in WORK.iterdir():
    before[f.name] = (f.stat().st_size, int(f.stat().st_mtime))

try:
    p = subprocess.run([RSCCW, "-c", "-u", str(target), RSC], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, universal_newlines=True, encoding="utf-8",
                       errors="replace", timeout=20)
    out["compile_full_family"] = {"rc": p.returncode, "stdout": p.stdout.strip(),
                                  "stderr": p.stderr.strip()}
except subprocess.TimeoutExpired:
    out["compile_full_family"] = {"timeout": True}

after = {}
for f in WORK.iterdir():
    after[f.name] = (f.stat().st_size, int(f.stat().st_mtime))
changed = {k: {"before": before.get(k), "after": after.get(k)}
           for k in after if before.get(k) != after.get(k)}
out["changed_files"] = changed
out["work_files"] = sorted(after.keys())

print(json.dumps(out, indent=2, ensure_ascii=False))
