# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List

REPLACEMENT_CHAR = "\ufffd"
ASCII_FIELD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,9}$")


def has_corrupted_chars(name: str) -> bool:
    return REPLACEMENT_CHAR in name


def scan_directory_for_corrupted_files(root_dir: Path) -> Dict[str, Any]:
    root = Path(root_dir)
    if not root.exists():
        return {"exists": False, "root": str(root), "total": 0, "corrupted": [], "clean": []}
    corrupted: List[str] = []
    clean: List[str] = []
    for dirpath, dirnames, filenames in os.walk(str(root)):
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            if has_corrupted_chars(fn) or has_corrupted_chars(dirpath):
                corrupted.append(full)
            else:
                clean.append(full)
    return {
        "exists": True,
        "root": str(root),
        "total": len(corrupted) + len(clean),
        "corrupted_count": len(corrupted),
        "corrupted": corrupted,
        "clean_count": len(clean),
    }


def validate_dbf_field_names(fields: List[str]) -> Dict[str, Any]:
    invalid: List[Dict[str, str]] = []
    for f in fields:
        if len(f) > 10:
            invalid.append({"field": f, "reason": "exceeds_10_char_dbf_limit"})
        elif not ASCII_FIELD_RE.match(f):
            invalid.append({"field": f, "reason": "non_ascii_or_invalid_identifier"})
    return {"valid": len(invalid) == 0, "invalid_fields": invalid}


def sanitize_dbf_field_name(name: str, existing: Optional[List[str]] = None) -> str:
    used = set(existing or [])
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = "F_" + cleaned
    base = cleaned[:10]
    candidate = base
    idx = 1
    while candidate in used:
        suffix = str(idx)
        candidate = base[: 10 - len(suffix)] + suffix
        idx += 1
    return candidate


from typing import Optional  # noqa: E402
