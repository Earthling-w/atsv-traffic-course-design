# -*- coding: utf-8 -*-
"""探测 .dbd 的正确表类型（FFB/DBF/BIN/ASCII）。"""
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

for tag in ["DBF", "BIN", "ASCII", "FFB", "CSV"]:
    item = {"type": tag}
    csv = OUT / ("probe_type_%s.csv" % tag)
    if csv.exists():
        csv.unlink()
    try:
        view = srv.Function("OpenTable", "PT_" + tag, tag, [DBD])
        item["view"] = str(view)
        srv.Function("ExportView", "%s|" % view, "CSV", str(csv), None, [["CSV Header", "True"]])
        srv.Function("CloseView", view)
        lines = csv.read_text(encoding="utf-8", errors="replace").splitlines() if csv.exists() else []
        item["lines"] = len(lines)
        item["header"] = lines[0][:120] if lines else ""
        item["row1"] = lines[1][:160] if len(lines) > 1 else ""
    except Exception as exc:
        item["error"] = str(exc)[:220]
    results.append(item)

srv = None
gc.collect()
pythoncom.CoUninitialize()
print(json.dumps(results, indent=2, ensure_ascii=False))
