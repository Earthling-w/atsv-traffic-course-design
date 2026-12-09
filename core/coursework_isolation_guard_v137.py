# -*- coding: utf-8 -*-
"""
ATSV v1.37 Current-Coursework Write-Block & Legacy-Fixture Isolation Guard.
Ensures unattended overnight tests ONLY operate inside isolated soak sandboxes using
legacy/prior-assignment fixtures and NEVER write to current active coursework paths.
Python 3.8.10 compatible.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

DEFAULT_PROTECTED_PATTERNS = (
    "0662-DemoStudent-vissim-report",
    "0662-DemoStudent-synchro-week4-report",
    "verified_data",
    "05_archive_runs",
    "knowledge",
)


def _strip_dev(raw: str) -> str:
    s = str(raw or "").strip()
    if s.startswith("\\\\?\\UNC\\") or s.startswith("//?/UNC/"):
        return "\\\\" + s[8:]
    if s.startswith("\\\\?\\") or s.startswith("//?/"):
        return s[4:]
    return s


def canonical_norm_v137(p: Any) -> str:
    cleaned = _strip_dev(str(p))
    real = os.path.realpath(os.path.abspath(cleaned))
    return os.path.normcase(os.path.normpath(real))


def is_protected_coursework_path_v137(
    target_path: Any,
    protected_dirs: Optional[Sequence[str]] = None,
    protected_patterns: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Check if target_path points inside any protected current-coursework directory
    or matches a protected coursework filename pattern.
    """
    if not isinstance(target_path, (str, Path)) or str(target_path).strip() == "":
        return {"protected": True, "reason": "empty_path"}

    canon = canonical_norm_v137(target_path)
    low_canon = canon.replace("\\", "/").lower()

    pats = protected_patterns if protected_patterns is not None else DEFAULT_PROTECTED_PATTERNS
    for pat in pats:
        p_low = str(pat).strip().lower()
        if not p_low:
            continue
        # Match path segment or filename prefix
        parts = [seg for seg in low_canon.split("/") if seg]
        for seg in parts:
            if seg == p_low or seg.startswith(p_low):
                return {"protected": True, "reason": "matched_pattern:%s" % p_low}

    if protected_dirs:
        for pdir in protected_dirs:
            if not pdir or not str(pdir).strip():
                continue
            cp = canonical_norm_v137(pdir)
            try:
                if os.path.commonpath([canon, cp]) == cp:
                    return {"protected": True, "reason": "inside_protected_dir:%s" % cp}
            except ValueError:
                continue

    return {"protected": False, "reason": None}


def assert_sandbox_writable_v137(
    target_path: Any,
    allowed_sandbox_root: Any,
    protected_dirs: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Verify target_path is strictly inside allowed_sandbox_root AND not protected.
    """
    prot = is_protected_coursework_path_v137(target_path, protected_dirs=protected_dirs)
    if prot["protected"]:
        return {
            "ok": False,
            "error_code": "ATSV-ISO-PROTECTED-COURSEWORK-PATH",
            "detail": prot["reason"],
        }

    c_tgt = canonical_norm_v137(target_path)
    c_root = canonical_norm_v137(allowed_sandbox_root)
    try:
        common = os.path.commonpath([c_tgt, c_root])
    except ValueError:
        return {
            "ok": False,
            "error_code": "ATSV-ISO-OUTSIDE-SANDBOX",
            "detail": "Target on different drive from sandbox root",
        }
    if common != c_root:
        return {
            "ok": False,
            "error_code": "ATSV-ISO-OUTSIDE-SANDBOX",
            "detail": "Target path escapes allowed soak sandbox",
        }
    return {"ok": True, "error_code": None, "detail": None}
