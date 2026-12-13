# -*- coding: utf-8 -*-
"""
ATSV v1.39 Zero-Leak & Retry-Hardened Synchro 11 / UTDF Atomic Writer.
Fixes:
- I-03: WeakValueDictionary lock registry (O(active_threads) memory, 0 linear drift).
- I-02b: Exponential-backoff retry on transient Windows NTFS sharing violations during os.replace.
Python 3.8.10 compatible.
"""
from __future__ import annotations

import csv
import os
import threading
import time
import uuid
import weakref
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

try:
    from core.coursework_isolation_guard_v137 import is_protected_coursework_path_v137
except Exception:
    def is_protected_coursework_path_v137(target_path: Any, protected_dirs: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        low = str(target_path or "").replace("\\", "/").lower()
        for pat in ("0662-DemoStudent-vissim-report", "0662-DemoStudent-synchro-week4-report", "verified_data", "05_archive_runs", "knowledge"):
            if pat in low:
                return {"protected": True, "reason": "matched_pattern:%s" % pat}
        return {"protected": False, "reason": None}

REQUIRED_UTDF_TABLES = ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
ALLOWED_ENCODINGS = ("utf-8-sig", "utf-8", "gbk")


class _WeakRLock(object):
    """Weak-referenceable wrapper around threading.RLock (I-03 zero-leak)."""
    __slots__ = ("_lock", "__weakref__")

    def __init__(self) -> None:
        self._lock = threading.RLock()

    def __enter__(self) -> "_WeakRLock":
        self._lock.acquire()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self._lock.release()


_LOCK_REGISTRY_GUARD = threading.Lock()
_TARGET_LOCKS: "weakref.WeakValueDictionary[str, _WeakRLock]" = weakref.WeakValueDictionary()


def _get_target_lock(norm_target: str) -> _WeakRLock:
    with _LOCK_REGISTRY_GUARD:
        lk = _TARGET_LOCKS.get(norm_target)
        if lk is None:
            lk = _WeakRLock()
            _TARGET_LOCKS[norm_target] = lk
        return lk


def get_active_lock_count_v139() -> int:
    """Inspect current live lock count in WeakValueDictionary (should drop to 0 when idle)."""
    with _LOCK_REGISTRY_GUARD:
        return len(_TARGET_LOCKS)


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


def _acquire_file_lock(lock_path: Path, timeout_s: float = 10.0, stale_s: float = 30.0) -> bool:
    deadline = time.time() + timeout_s
    backoff = 0.005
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
            time.sleep(backoff)
            backoff = min(0.05, backoff * 1.4)
        except OSError:
            return False
    return False


def _release_file_lock(lock_path: Path) -> None:
    try:
        if lock_path.exists():
            lock_path.unlink()
    except OSError:
        pass


def _atomic_replace_with_retry(
    src_path: Path,
    dst_path: Path,
    max_retries: int = 8,
) -> None:
    """
    I-02b fix: retry transient Windows NTFS sharing/AV PermissionError during os.replace,
    while failing immediately on IsADirectoryError or genuinely read-only destination files.
    """
    if dst_path.exists() and dst_path.is_dir():
        raise IsADirectoryError(str(dst_path))
    if dst_path.exists() and not os.access(str(dst_path), os.W_OK):
        raise PermissionError("Read-only destination file: %s" % dst_path)

    delay = 0.005
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            os.replace(str(src_path), str(dst_path))
            return
        except IsADirectoryError:
            raise
        except PermissionError as exc:
            last_exc = exc
            if dst_path.exists() and not os.access(str(dst_path), os.W_OK):
                raise
            if attempt + 1 >= max_retries:
                raise
            time.sleep(delay)
            delay = min(0.15, delay * 1.6)
    if last_exc is not None:
        raise last_exc


def write_utdf_atomic_v139(
    tables: Any,
    target_dir: Any,
    encoding: str = "utf-8-sig",
    enforce_coursework_guard: bool = False,
    protected_dirs: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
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
                _atomic_replace_with_retry(tmp_path, dst_path)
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
