# -*- coding: utf-8 -*-
"""复现 arcpy 32 位解释器偶发启动失败：单次尝试模式重复运行并记录原始输出。"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adapters.arcmap_adapter.bridge_py3 import ArcMapBridge

SHP = r"C:\path\to\software\traffic\transCAD\file\SiouxFalls_Shapefiles"
bridge = ArcMapBridge()
records = []
for i in range(6):
    item = {"attempt": i + 1}
    try:
        data = bridge.run_job("inspect_workspace", {"shp_dir": SHP}, attempts=1)
        item["ok"] = True
        item["layers"] = data.get("layer_count")
    except Exception as exc:
        item["ok"] = False
        item["error"] = str(exc)[:3000]
        item["trace"] = traceback.format_exc()[:4000]
    records.append(item)
    print(json.dumps(item, ensure_ascii=False, indent=2))

ok = sum(1 for r in records if r["ok"])
print("OK=%d/%d" % (ok, len(records)))
