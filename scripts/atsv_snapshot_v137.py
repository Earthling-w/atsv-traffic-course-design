# -*- coding: utf-8 -*-
"""
ATSV v1.37 coursework fingerprint snapshot (SHA-256).

Hashes every file under the current-coursework deliverable roots so a pre/post
comparison can prove 0-byte mutation. Also hashes the v1.37 protected file set.
Usage: python scripts/atsv_snapshot_v137.py <label>
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "output"

# Roots that hold the user's real current-coursework deliverables.
COURSEWORK_ROOTS = [
    "0662-TransCAD-model",
    "verified_data",
    "05_archive_runs",
    "knowledge",
    "06_reports_output",
    "07_week1_arcmap_delivery",
]
SKIP_DIRS = {".git", ".venv", "__pycache__", ".staging_v137_extract"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def collect():
    entries = {}
    for rel_root in COURSEWORK_ROOTS:
        root = REPO / rel_root
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if SKIP_DIRS & set(p.parts):
                continue
            rel = p.relative_to(REPO).as_posix()
            entries[rel] = {"size": p.stat().st_size, "sha256": sha256(p)}
    # Coursework-named deliverables anywhere in the repo root.
    for p in REPO.glob("0662-DemoStudent-*"):
        if p.is_file():
            entries[p.name] = {"size": p.stat().st_size, "sha256": sha256(p)}
    return entries


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "snapshot"
    entries = collect()
    payload = {"label": label, "file_count": len(entries), "files": entries}
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / ("v137_snapshot_%s.json" % label)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(v["size"] for v in entries.values())
    print("snapshot=%s files=%d bytes=%d -> %s" % (label, len(entries), total, target))


if __name__ == "__main__":
    main()
