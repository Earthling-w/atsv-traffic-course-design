# -*- coding: utf-8 -*-
"""探测 ExportView 的替代导出格式与 ExportTable 的可用性。"""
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
results = []

view = srv.Function("OpenTable", "PROBE_BASE", "FFB", [DBD])
results.append({"opened": str(view)})

cases = [
    ("csv_plain", lambda p: srv.Function("ExportView", "%s|" % view, "CSV", str(p), None, [["CSV Header", "True"]])),
    ("dbf", lambda p: srv.Function("ExportView", "%s|" % view, "DBF", str(p), None, [])),
    ("exporttable_csv", lambda p: srv.Function("ExportTable", view, "CSV", str(p))),
    ("exporttable_dbf", lambda p: srv.Function("ExportTable", view, "DBF", str(p))),
]

for tag, fn in cases:
    ext = ".dbf" if "dbf" in tag else ".csv"
    path = OUT / ("probe_fmt_%s%s" % (tag, ext))
    if path.exists():
        path.unlink()
    item = {"tag": tag, "path": str(path)}
    try:
        ret = fn(path)
        item["ret"] = str(ret)
        item["exists"] = path.exists()
        item["size"] = path.stat().st_size if path.exists() else 0
    except Exception as exc:
        item["error"] = str(exc)[:300]
    results.append(item)

try:
    srv.Function("CloseView", view)
except Exception:
    pass
srv = None
gc.collect()
pythoncom.CoUninitialize()
print(json.dumps(results, indent=2, ensure_ascii=False))
