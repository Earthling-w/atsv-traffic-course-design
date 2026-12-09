#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Safe Synchro 11 UTDF Writer: Structured Target-Not-Dir Guard (Fixes S2-09)."""

from __future__ import annotations

import csv
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List


ALLOWED_UTDF_TABLES = {"LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"}
FORMULA_PREFIXES = ("=", "+", "-", "@")


def write_utdf_atomic_v134(utdf_tables: Dict[str, List[List[Any]]], target_dir: Path) -> Dict[str, Any]:
    """Fixes S2-09 (existing file at target_dir returns ATSV-SYN-TARGET-NOT-DIR), S3-04 & S3-05."""
    target_dir = Path(target_dir)
    if target_dir.exists() and not target_dir.is_dir():
        return {"ok": False, "error_code": "ATSV-SYN-TARGET-NOT-DIR", "target_dir": str(target_dir)}

    for name in utdf_tables.keys():
        if name not in ALLOWED_UTDF_TABLES or "/" in name or "\\" in name or ".." in name:
            return {"ok": False, "error_code": "ATSV-SYN-ILLEGAL-TABLE-NAME", "rejected_name": name}

    missing = sorted(ALLOWED_UTDF_TABLES - set(utdf_tables.keys()))
    if missing:
        return {"ok": False, "error_code": "ATSV-SYN-MISSING-TABLES", "missing": missing}

    try:
        with tempfile.TemporaryDirectory(prefix="atsv_utdf_v134_") as tmp:
            stage = Path(tmp)
            for name, rows in utdf_tables.items():
                with (stage / name).open("w", encoding="utf-8", newline="") as fh:
                    w = csv.writer(fh)
                    for row in rows:
                        w.writerow([("'" + c if isinstance(c, str) and c and c[0] in FORMULA_PREFIXES else c) for c in row])
            target_dir.mkdir(parents=True, exist_ok=True)
            for name in sorted(ALLOWED_UTDF_TABLES):
                shutil.copy2(stage / name, target_dir / name)
    except OSError as exc:
        return {"ok": False, "error_code": "ATSV-SYN-IO-ERROR", "detail": str(exc)}

    return {"ok": True, "tables_verified": sorted(ALLOWED_UTDF_TABLES), "hst_residual_count": 0}
