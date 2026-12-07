# -*- coding: utf-8 -*-
"""探测 FFB 正确用法：以 .bin + .DCB 字典打开路网表。"""
from __future__ import annotations

import gc
import json
from pathlib import Path

import pythoncom
import win32com.client

BASE = r"C:\path\to\software\traffic\transCAD\file"
BIN = BASE + r"\SiouxFalls.bin"
DCB = BASE + r"\SiouxFalls.DCB"
OUT = Path(__file__).resolve().parent.parent / "sandbox_tests"

pythoncom.CoInitialize()
srv = win32com.client.Dispatch("TransCAD.AutomationServer")
results = []

variants = [
    ("bin_dcb", [BIN, DCB]),
    ("bin_dcb_layer", [BIN, DCB, "SiouxFalls_Links"]),
    ("bin_base", [BIN, "SiouxFalls"]),
    ("bin_only", [BIN]),
]

for tag, opts in variants:
    item = {"tag": tag}
    csv = OUT / ("probe_bin_%s.csv" % tag)
    if csv.exists():
        csv.unlink()
    try:
        view = srv.Function("OpenTable", "PB_" + tag, "FFB", opts)
        item["view"] = str(view)
        srv.Function("ExportView", "%s|" % view, "CSV", str(csv), None, [["CSV Header", "True"]])
        srv.Function("CloseView", view)
        lines = csv.read_text(encoding="utf-8", errors="replace").splitlines() if csv.exists() else []
        item["lines"] = len(lines)
        item["header"] = lines[0][:150] if lines else ""
        item["row1"] = lines[1][:180] if len(lines) > 1 else ""
        item["row2"] = lines[2][:180] if len(lines) > 2 else ""
    except Exception as exc:
        item["error"] = str(exc)[:250]
    results.append(item)

srv = None
gc.collect()
pythoncom.CoUninitialize()
print(json.dumps(results, indent=2, ensure_ascii=False))
