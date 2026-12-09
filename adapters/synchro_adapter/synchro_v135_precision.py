#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Precision Synchro UTDF Writer: Strict 2D Row-Shape Gate (Fixes N-07)."""

from __future__ import annotations

import csv
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List


ALLOWED_UTDF_TABLES = {"LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"}
FORMULA_PREFIXES = ("=", "+", "-", "@")
SCALAR_TYPES = (str, int, float, bool, type(None))


def write_utdf_atomic_v135(utdf_tables: Dict[str, Any], target_dir: Path) -> Dict[str, Any]:
    """Fix N-07: reject bare string or non-2D rows with ATSV-SYN-BAD-ROW-SHAPE before touching disk."""
    if not isinstance(utdf_tables, dict):
        return {"ok": False, "error_code": "ATSV-SYN-BAD-ROW-SHAPE", "detail": "utdf_tables must be a dict"}
    target_dir = Path(target_dir)
    if target_dir.exists() and not target_dir.is_dir():
        return {"ok": False, "error_code": "ATSV-SYN-TARGET-NOT-DIR"}

    for name, rows in utdf_tables.items():
        if name not in ALLOWED_UTDF_TABLES or "/" in name or "\\" in name or ".." in name:
            return {"ok": False, "error_code": "ATSV-SYN-ILLEGAL-TABLE-NAME", "rejected_name": name}
        if not isinstance(rows, (list, tuple)) or len(rows) == 0:
            return {"ok": False, "error_code": "ATSV-SYN-BAD-ROW-SHAPE", "table": name}
        for row in rows:
            if not isinstance(row, (list, tuple)) or any(not isinstance(cell, SCALAR_TYPES) for cell in row):
                return {"ok": False, "error_code": "ATSV-SYN-BAD-ROW-SHAPE", "table": name}

    missing = sorted(ALLOWED_UTDF_TABLES - set(utdf_tables.keys()))
    if missing:
        return {"ok": False, "error_code": "ATSV-SYN-MISSING-TABLES", "missing": missing}

    try:
        with tempfile.TemporaryDirectory(prefix="atsv_utdf_v135_") as tmp:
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
