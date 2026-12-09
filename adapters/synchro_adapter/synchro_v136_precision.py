# -*- coding: utf-8 -*-
"""
ATSV v1.36 Synchro 11 / UTDF Atomic Writer (Python 3.8.10 compatible).
Fixes P-05 (same-name subdir swallowing via copy2) and P-07 (empty target_dir writing to CWD).
"""
from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Any, Dict, List, Sequence

REQUIRED_UTDF_TABLES = ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_cell(val: Any) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in FORMULA_PREFIXES:
        return "'" + s
    return s


def _validate_rows_2d(rows: Any) -> bool:
    if not isinstance(rows, (list, tuple)) or len(rows) == 0:
        return False
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) == 0:
            return False
        for cell in row:
            if isinstance(cell, (list, tuple, dict, set)):
                return False
    return True


def write_utdf_atomic_v136(
    tables: Any,
    target_dir: Any,
) -> Dict[str, Any]:
    """
    Atomically write all 5 required UTDF CSV tables using temp staging + os.replace.
    - P-07: Rejects empty/whitespace target_dir (never writes to CWD).
    - P-05: Rejects pre-existing same-name subdirectories (ATSV-SYN-TARGET-NOT-FILE).
    - N-07: Validates strict 2D scalar rows (ATSV-SYN-BAD-ROW-SHAPE).
    - Formula injection neutralization on every cell.
    """
    if not isinstance(target_dir, (str, Path)) or str(target_dir).strip() == "":
        return {
            "ok": False,
            "error_code": "ATSV-SYN-EMPTY-TARGET",
            "tables_verified": [],
        }

    if not isinstance(tables, dict):
        return {
            "ok": False,
            "error_code": "ATSV-SYN-BAD-ROW-SHAPE",
            "tables_verified": [],
        }

    for k in tables.keys():
        if not isinstance(k, str) or k not in REQUIRED_UTDF_TABLES:
            return {
                "ok": False,
                "error_code": "ATSV-SYN-ILLEGAL-TABLE-NAME",
                "tables_verified": [],
            }

    missing = [t for t in REQUIRED_UTDF_TABLES if t not in tables]
    if missing:
        return {
            "ok": False,
            "error_code": "ATSV-SYN-MISSING-TABLES",
            "missing_tables": missing,
            "tables_verified": [],
        }

    for tname in REQUIRED_UTDF_TABLES:
        if not _validate_rows_2d(tables[tname]):
            return {
                "ok": False,
                "error_code": "ATSV-SYN-BAD-ROW-SHAPE",
                "bad_table": tname,
                "tables_verified": [],
            }

    tdir = Path(str(target_dir))
    if tdir.exists() and not tdir.is_dir():
        return {
            "ok": False,
            "error_code": "ATSV-SYN-TARGET-NOT-DIR",
            "tables_verified": [],
        }

    # P-05: Pre-check that no target CSV path is an existing directory
    if tdir.exists():
        for tname in REQUIRED_UTDF_TABLES:
            dst = tdir / tname
            if dst.exists() and dst.is_dir():
                return {
                    "ok": False,
                    "error_code": "ATSV-SYN-TARGET-NOT-FILE",
                    "conflict_path": str(dst),
                    "tables_verified": [],
                }

    tdir.mkdir(parents=True, exist_ok=True)
    staged: List[tuple] = []
    pid = os.getpid()

    try:
        for tname in REQUIRED_UTDF_TABLES:
            tmp_path = tdir / (".atsv_tmp_%d_%s" % (pid, tname))
            dst_path = tdir / tname
            with open(str(tmp_path), "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                for row in tables[tname]:
                    writer.writerow([_sanitize_cell(c) for c in row])
            staged.append((tmp_path, dst_path, tname))

        verified: List[str] = []
        for tmp_path, dst_path, tname in staged:
            if dst_path.exists() and dst_path.is_dir():
                raise IsADirectoryError(str(dst_path))
            os.replace(str(tmp_path), str(dst_path))
            if not dst_path.is_file():
                raise OSError("Target is not a regular file after replace: %s" % dst_path)
            verified.append(tname)

        return {
            "ok": True,
            "error_code": None,
            "tables_verified": verified,
        }
    except IsADirectoryError:
        for tmp_path, _dst, _tn in staged:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        return {
            "ok": False,
            "error_code": "ATSV-SYN-TARGET-NOT-FILE",
            "tables_verified": [],
        }
    except Exception as exc:
        for tmp_path, _dst, _tn in staged:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        return {
            "ok": False,
            "error_code": "ATSV-SYN-WRITE-FAILED",
            "detail": str(exc),
            "tables_verified": [],
        }
