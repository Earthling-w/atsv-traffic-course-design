# -*- coding: utf-8 -*-
"""探测 OpenTable FFB 的第二参数是否为字典(.DCB)基名。"""
from __future__ import annotations

import gc
import json
from pathlib import Path

import pythoncom
import win32com.client

BASE = r"C:\path\to\software\traffic\transCAD\file"
DBD = BASE + r"\SiouxFalls.dbd"
OUT = Path(__file__).resolve().parent.parent / "sandbox_tests"

pythoncom.CoInitialize()
srv = win32com.client.Dispatch("TransCAD.AutomationServer")
results = []

variants = [
    ("dict_base", [DBD, "SiouxFalls"]),
    ("dict_ext", [DBD, "SiouxFalls.DCB"]),
    ("dict_full", [DBD, BASE + r"\SiouxFalls.DCB"]),
    ("dict_layer", [DBD, "SiouxFalls.DCB", "SiouxFalls_Links"]),
]

for tag, opts in variants:
    item = {"tag": tag}
    csv = OUT / ("probe_dict_%s.csv" % tag)
    if csv.exists():
        csv.unlink()
    try:
        view = srv.Function("OpenTable", "PD_" + tag, "FFB", opts)
        item["view"] = str(view)
        srv.Function("ExportView", "%s|" % view, "CSV", str(csv), None, [["CSV Header", "True"]])
        srv.Function("CloseView", view)
        lines = csv.read_text(encoding="utf-8", errors="replace").splitlines() if csv.exists() else []
        item["lines"] = len(lines)
        item["row1"] = lines[1][:160] if len(lines) > 1 else ""
        item["size"] = csv.stat().st_size if csv.exists() else 0
    except Exception as exc:
        item["error"] = str(exc)[:300]
    results.append(item)

srv = None
gc.collect()
pythoncom.CoUninitialize()
print(json.dumps(results, indent=2, ensure_ascii=False))
