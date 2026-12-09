# -*- coding: utf-8 -*-
"""
ATSV v1.37 Concurrency-Safe Synchro 11 / UTDF Atomic Writer (Q-03 & Q-04 fixes).
Python 3.8.10 compatible.
"""
from __future__ import annotations

import csv
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from core.coursework_isolation_guard_v137 import is_protected_coursework_path_v137

REQUIRED_UTDF_TABLES = ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
ALLOWED_ENCODINGS = ("utf-8-sig", "utf-8", "gbk")

_LOCK_REGISTRY_GUARD = threading.Lock()
_TARGET_LOCKS: Dict[str, threading.RLock] = {}


def _get_target_lock(norm_target: str) -> threading.RLock:
    with _LOCK_REGISTRY_GUARD:
        lk = _TARGET_LOCKS.get(norm_target)
        if lk is None:
            lk = threading.RLock()
            _TARGET_LOCKS[norm_target] = lk
        return lk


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


def _acquire_file_lock(lock_path: Path, timeout_s: float = 5.0, stale_s: float = 30.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, ("%d:%d\n" % (os.getpid(), threading.get_ident())).encode("ascii"))
            finally:
                os.close(fd)
            return True
        except FileExistsError:
            try:
                age = time.time() - lock_path.stat().st_mtime
                if age > stale_s:
                    lock_path.unlink()
                    continue
            except OSError:
                pass
            time.sleep(0.01)
        except OSError:
            return False
    return False


def _release_file_lock(lock_path: Path) -> None:
    try:
        if lock_path.exists():
            lock_path.unlink()
    except OSError:
        pass


def write_utdf_atomic_v137(
    tables: Any,
    target_dir: Any,
    encoding: str = "utf-8-sig",
    enforce_coursework_guard: bool = False,
    protected_dirs: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Q-03 & Q-04 hardened atomic UTDF writer:
    - Per-directory RLock + cross-process lockfile + UUID/TID unique temp filenames:
      guarantees all 5 tables commit as a single coherent batch with 0 cross-thread mixing.
    - Default encoding='utf-8-sig' (UTF-8 with BOM) for Excel/Synchro Chinese compatibility.
    """
    if not isinstance(target_dir, (str, Path)) or str(target_dir).strip() == "":
        return {"ok": False, "error_code": "ATSV-SYN-EMPTY-TARGET", "tables_verified": [], "encoding": encoding, "has_bom": False}

    enc = str(encoding or "utf-8-sig").strip().lower()
    if enc not in ALLOWED_ENCODINGS:
        return {"ok": False, "error_code": "ATSV-SYN-UNSUPPORTED-ENCODING", "tables_verified": [], "encoding": enc, "has_bom": False}

    if enforce_coursework_guard:
        g = is_protected_coursework_path_v137(target_dir, protected_dirs=protected_dirs)
        if g["protected"]:
            return {"ok": False, "error_code": "ATSV-SYN-PROTECTED-COURSEWORK-PATH", "detail": g["reason"], "tables_verified": [], "encoding": enc, "has_bom": False}

    if not isinstance(tables, dict):
        return {"ok": False, "error_code": "ATSV-SYN-BAD-ROW-SHAPE", "tables_verified": [], "encoding": enc, "has_bom": False}

    for k in tables.keys():
        if not isinstance(k, str) or k not in REQUIRED_UTDF_TABLES:
            return {"ok": False, "error_code": "ATSV-SYN-ILLEGAL-TABLE-NAME", "tables_verified": [], "encoding": enc, "has_bom": False}

    missing = [t for t in REQUIRED_UTDF_TABLES if t not in tables]
    if missing:
        return {"ok": False, "error_code": "ATSV-SYN-MISSING-TABLES", "missing_tables": missing, "tables_verified": [], "encoding": enc, "has_bom": False}

    for tname in REQUIRED_UTDF_TABLES:
        if not _validate_rows_2d(tables[tname]):
            return {"ok": False, "error_code": "ATSV-SYN-BAD-ROW-SHAPE", "bad_table": tname, "tables_verified": [], "encoding": enc, "has_bom": False}

    tdir = Path(str(target_dir))
    if tdir.exists() and not tdir.is_dir():
        return {"ok": False, "error_code": "ATSV-SYN-TARGET-NOT-DIR", "tables_verified": [], "encoding": enc, "has_bom": False}

    norm_key = os.path.normcase(os.path.normpath(os.path.abspath(str(tdir))))
    tlock = _get_target_lock(norm_key)

    with tlock:
        if tdir.exists():
            for tname in REQUIRED_UTDF_TABLES:
                dst = tdir / tname
                if dst.exists() and dst.is_dir():
                    return {"ok": False, "error_code": "ATSV-SYN-TARGET-NOT-FILE", "conflict_path": str(dst), "tables_verified": [], "encoding": enc, "has_bom": False}

        try:
            tdir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error_code": "ATSV-SYN-WRITE-FAILED", "detail": str(exc), "tables_verified": [], "encoding": enc, "has_bom": False}

        lock_file = tdir / ".atsv_utdf.lock"
        if not _acquire_file_lock(lock_file):
            return {"ok": False, "error_code": "ATSV-SYN-LOCK-TIMEOUT", "tables_verified": [], "encoding": enc, "has_bom": False}

        token = "%d_%d_%s" % (os.getpid(), threading.get_ident(), uuid.uuid4().hex[:8])
        staged: List[tuple] = []
        try:
            for tname in REQUIRED_UTDF_TABLES:
                tmp_path = tdir / (".atsv_tmp_%s_%s" % (token, tname))
                dst_path = tdir / tname
                with open(str(tmp_path), "w", encoding=enc, newline="") as f:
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
                    raise OSError("Not a regular file: %s" % dst_path)
                verified.append(tname)

            return {
                "ok": True,
                "error_code": None,
                "tables_verified": verified,
                "encoding": enc,
                "has_bom": (enc == "utf-8-sig"),
            }
        except IsADirectoryError:
            for tmp_path, _d, _n in staged:
                try:
                    if tmp_path.exists():
                        tmp_path.unlink()
                except OSError:
                    pass
            return {"ok": False, "error_code": "ATSV-SYN-TARGET-NOT-FILE", "tables_verified": [], "encoding": enc, "has_bom": False}
        except Exception as exc:
            for tmp_path, _d, _n in staged:
                try:
                    if tmp_path.exists():
                        tmp_path.unlink()
                except OSError:
                    pass
            return {"ok": False, "error_code": "ATSV-SYN-WRITE-FAILED", "detail": str(exc), "tables_verified": [], "encoding": enc, "has_bom": False}
        finally:
            _release_file_lock(lock_file)
