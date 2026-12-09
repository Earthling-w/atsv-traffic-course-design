#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.32 Workspace Isolation Guard (Detects Unintended Test/Chaos Side-Effect Writes)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Set


SKIP_DIRS: Set[str] = {".git", ".venv", "venv", "__pycache__"}


def snapshot_directory_hashes(root: Path, exclude_prefixes: Tuple[str, ...] = ("output/",)) -> Dict[str, str]:
    """Capture SHA-256 fingerprint of all files under root (excluding designated output/ directories)."""
    root = Path(root)
    snap: Dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if any(rel.startswith(pref) for pref in exclude_prefixes):
            continue
        snap[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def diff_workspace_snapshots(before: Dict[str, str], after: Dict[str, str]) -> Dict[str, Any]:
    """Compare pre/post snapshots and surface any mutated, added, or deleted files."""
    added = sorted(set(after.keys()) - set(before.keys()))
    deleted = sorted(set(before.keys()) - set(after.keys()))
    modified = sorted(k for k in (set(before.keys()) & set(after.keys())) if before[k] != after[k])
    return {
        "ok": not (added or deleted or modified),
        "added": added,
        "deleted": deleted,
        "modified": modified,
        "dirty_count": len(added) + len(deleted) + len(modified),
    }
