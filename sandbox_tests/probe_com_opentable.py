# -*- coding: utf-8 -*-
"""探测 TransCAD COM 下 OpenTable 的正确参数形态。"""
from __future__ import annotations

import json
import time

import pythoncom
import win32com.client

DBD = r"C:\path\to\software\traffic\transCAD\file\SiouxFalls.dbd"
LAYERS = ["Endpoint", "SiouxFalls_Links"]

pythoncom.CoInitialize()
srv = win32com.client.Dispatch("TransCAD.AutomationServer")
results = []

variants = [
    ("dbd_only", ["ATSV_T1", "FFB", [DBD]]),
    ("dbd_layer_name", ["ATSV_T2", "FFB", [DBD, "SiouxFalls_Links"]]),
    ("dbd_layer_short", ["ATSV_T3", "FFB", [DBD, "Links"]]),
    ("dbd_layer_index1", ["ATSV_T4", "FFB", [DBD, 2]]),
    ("dbd_layer_index0", ["ATSV_T5", "FFB", [DBD, 1]]),
]

for name, args in variants:
    try:
        view = srv.Function("OpenTable", *args)
        results.append({"variant": name, "ok": True, "view": str(view)})
        try:
            srv.Function("CloseView", view)
        except Exception:
            pass
    except Exception as exc:
        results.append({"variant": name, "ok": False, "error": str(exc)[:400]})
    time.sleep(0.5)

srv = None
import gc
gc.collect()
pythoncom.CoUninitialize()
print(json.dumps(results, indent=2, ensure_ascii=False))
