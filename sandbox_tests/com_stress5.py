# -*- coding: utf-8 -*-
"""COM 主通道验收：连续 5 次导出并检查数据完整性。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adapters.transcad_adapter.tcad_driver import TransCAD6Driver

DBD = Path(r"C:\path\to\software\traffic\transCAD\file\SiouxFalls.dbd")
OUT = ROOT / "sandbox_tests" / "com_links_r%d.csv"

drv = TransCAD6Driver()
records = []
for i in range(1, 6):
    res = drv.run_four_step_com(DBD, OUT.with_name("com_links_r%d.csv" % i), 90)
    res["run"] = i
    records.append(res)
    print(json.dumps(res, ensure_ascii=False))
    time.sleep(1.0)

passed = sum(1 for r in records if r["ok"])
print(json.dumps({"passed": passed, "total": len(records),
                  "rows": [r["rows"] for r in records],
                  "elapsed": [r["elapsed_sec"] for r in records]}, ensure_ascii=False))
Path(ROOT / "sandbox_tests" / "com_stress5.json").write_text(
    json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
