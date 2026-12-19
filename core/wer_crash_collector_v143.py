# -*- coding: utf-8 -*-
"""
core/wer_crash_collector_v143.py (Python 3.8.10 strict typing)
ATSV v1.43 Windows Application Error / WER Crash Module Collector.

Queries Windows Event Log (`wevtutil qe Application`) for Event ID 1000/1001
records matching a crashed executable (e.g. `Synchro11.exe`, `tcw.exe`) so
G02/G03 crash reports include the exact `faulting_module` and `exception_code`.
Pure ASCII command execution; zero PowerShell dependency.
"""
from __future__ import annotations

import re
import subprocess
import sys
from typing import Any, Dict, List, Optional


def parse_wevtutil_crash_text(raw_text: str, exe_filter: Optional[str] = None) -> List[Dict[str, str]]:
    """Parses `wevtutil qe Application /f:text` output into structured crash entries."""
    blocks = re.split(r"(?=Event\[\d+\]:)", str(raw_text or ""))
    entries: List[Dict[str, str]] = []
    filt_low = str(exe_filter or "").strip().lower()

    for blk in blocks:
        if not blk.strip():
            continue
        app_m = re.search(r"Faulting application name:\s*([^\r\n,]+)", blk, re.I)
        mod_m = re.search(r"Faulting module name:\s*([^\r\n,]+)", blk, re.I)
        exc_m = re.search(r"Exception code:\s*(0x[0-9a-fA-F]+)", blk, re.I)
        date_m = re.search(r"Date:\s*([^\r\n]+)", blk, re.I)
        if not (app_m or mod_m or exc_m):
            continue
        app_name = app_m.group(1).strip() if app_m else ""
        if filt_low and filt_low not in app_name.lower():
            continue
        entries.append(
            {
                "date": date_m.group(1).strip() if date_m else "",
                "faulting_app": app_name,
                "faulting_module": mod_m.group(1).strip() if mod_m else "",
                "exception_code": exc_m.group(1).strip() if exc_m else "",
            }
        )
    return entries


def collect_recent_wer_crashes(
    exe_name: str,
    max_events: int = 5,
    timeout_s: float = 8.0,
) -> Dict[str, Any]:
    if sys.platform != "win32":
        return {
            "ok": True,
            "platform": sys.platform,
            "exe_filter": exe_name,
            "crashes": [],
            "note": "WER collection skipped on non-Windows host",
        }

    xpath = "*[System[(EventID=1000 or EventID=1001)]]"
    cmd = ["wevtutil", "qe", "Application", "/q:" + xpath, "/c:" + str(max_events), "/rd:true", "/f:text"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
    except Exception as exc:
        return {
            "ok": False,
            "exe_filter": exe_name,
            "crashes": [],
            "error": str(exc),
        }

    parsed = parse_wevtutil_crash_text(proc.stdout, exe_filter=exe_name)
    return {
        "ok": proc.returncode == 0,
        "exe_filter": exe_name,
        "count": len(parsed),
        "crashes": parsed,
    }
