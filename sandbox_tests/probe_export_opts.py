# -*- coding: utf-8 -*-
"""探测 OpenTable 不同选项下的导出数据是否可解析。"""
from __future__ import annotations

import gc
import json
from pathlib import Path

import pythoncom
import win32com.client

DBD = r"C:\path\to\software\traffic\transCAD\file\SiouxFalls.dbd"
OUT = Path(__file__).resolve().parent.parent / "sandbox_tests"

pythoncom.CoInitialize()
srv = win32com.client.Dispatch("TransCAD.AutomationServer")
rows = []

for tag, opts in [("opt_dbd", [DBD]), ("opt_idx0", [DBD, 0]), ("opt_idx1", [DBD, 1]),
                  ("opt_idx2", [DBD, 2]), ("opt_idx3", [DBD, 3])]:
    name = "PROBE_" + tag
    csv = OUT / ("probe_%s.csv" % tag)
    if csv.exists():
        csv.unlink()
    item = {"tag": tag}
    try:
        view = srv.Function("OpenTable", name, "FFB", opts)
        item["view"] = str(view)
        srv.Function("ExportView", "%s|" % view, "CSV", str(csv), None, [["CSV Header", "True"]])
        srv.Function("CloseView", view)
        lines = csv.read_text(encoding="utf-8", errors="replace").splitlines() if csv.exists() else []
        item["lines"] = len(lines)
        item["header"] = lines[0] if lines else ""
        item["row1"] = lines[1][:200] if len(lines) > 1 else ""
        item["size"] = csv.stat().st_size if csv.exists() else 0
    except Exception as exc:
        item["error"] = str(exc)[:300]
    rows.append(item)

srv = None
gc.collect()
pythoncom.CoUninitialize()
print(json.dumps(rows, indent=2, ensure_ascii=False))
