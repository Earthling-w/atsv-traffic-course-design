#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Precision ArcGIS Splitter: Managed-File Ledger (Preserves User Files N-02/N-08) & Universal Aspect Gate (S1-20)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Set

import numpy as np
from PIL import Image, UnidentifiedImageError


SUPPORTED_IMG_EXTS = {".png", ".tif", ".tiff", ".jpg", ".jpeg"}
LEDGER_NAME = ".atsv_managed_files.json"


def _paths_overlap(p1: Path, p2: Path) -> bool:
    a, b = os.path.abspath(str(p1)), os.path.abspath(str(p2))
    try:
        common = os.path.commonpath([a, b])
    except ValueError:
        return False
    return common == a or common == b


def _sync_managed_dir(dst_dir: Path, src_dir: Path, keep_names: List[str]) -> Dict[str, Any]:
    """Fix N-02 & N-08: NEVER rmtree user files; only remove stale files previously written by ATSV."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = dst_dir / LEDGER_NAME
    prev_managed: Set[str] = set()
    if ledger_path.exists():
        try:
            prev_managed = set(json.loads(ledger_path.read_text(encoding="utf-8")).get("managed_files", []))
        except Exception:
            prev_managed = set()

    keep_set = set(keep_names)
    removed_stale: List[str] = []
    for old_name in sorted(prev_managed - keep_set):
        old_p = dst_dir / old_name
        if old_p.exists() and old_p.is_file():
            old_p.unlink()
            removed_stale.append(old_name)

    for fname in keep_names:
        shutil.copy2(src_dir / fname, dst_dir / fname)

    with ledger_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"schema_version": "1.35", "managed_files": sorted(keep_set)}, ensure_ascii=False, indent=2) + "\n")

    preserved_user = sorted(
        p.name for p in dst_dir.iterdir()
        if p.is_file() and p.name != LEDGER_NAME and p.name not in keep_set
    )
    return {"wrote": len(keep_names), "removed_stale": removed_stale, "preserved_user_files": preserved_user}


def split_arcgis_exports_v135(
    src_dir: Path,
    pub_dir: Path,
    evidence_dir: Path,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Fixes S0-09, N-02, N-08 (preserves handnote.txt & week3_report.docx), and S1-20 (aspect<=1.75 on all branches)."""
    src_dir, pub_dir, evidence_dir = Path(src_dir), Path(pub_dir), Path(evidence_dir)
    if _paths_overlap(src_dir, pub_dir) or _paths_overlap(src_dir, evidence_dir) or _paths_overlap(pub_dir, evidence_dir):
        return {
            "ok": False, "dry_run": dry_run, "wrote_files": 0,
            "error_code": "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE",
            "counts": {"publication": 0, "evidence": 0, "rejected": 0},
            "publication_figures": [], "gui_evidence_screenshots": [], "rejected_figures": [],
        }

    candidates = [p for p in sorted(src_dir.iterdir()) if p.is_file() and p.suffix.lower() in SUPPORTED_IMG_EXTS] if src_dir.exists() else []
    pub_figs: List[Dict[str, Any]] = []
    ev_figs: List[Dict[str, Any]] = []
    rej_figs: List[Dict[str, Any]] = []

    for img in candidates:
        try:
            with Image.open(img) as im:
                w, h = im.size
                dpi_info = im.info.get("dpi", None)
                dpi_x = float(dpi_info[0]) if (isinstance(dpi_info, (tuple, list)) and dpi_info) else 0.0
                gray = np.asarray(im.convert("L"), dtype=np.float64)
                std = float(gray.std())
                mean_v = float(gray.mean())
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            rej_figs.append({"file": img.name, "tier": "rejected", "reason": "corrupt_image: {}".format(exc)})
            continue

        is_blank = std < 12.0 or mean_v < 5.0 or mean_v > 252.0
        aspect = float(max(w, h)) / max(float(min(w, h)), 1.0)
        area = w * h
        # Fix S1-20: enforce aspect <= 1.75 universally (both DPI-present AND DPI-absent banners!)
        is_pub_res = (aspect <= 1.75) and (
            (w >= 2400 and h >= 1800 and dpi_x >= 295.0)
            or (w >= 3000 and h >= 2000 and dpi_x == 0.0 and area >= 6000000)
        )
        rec = {"file": img.name, "width": w, "height": h, "dpi": round(dpi_x, 2), "aspect": round(aspect, 2), "gray_stddev": round(std, 2)}
        if is_blank:
            rec["tier"] = "rejected"
            rej_figs.append(rec)
        elif is_pub_res:
            rec["tier"] = "publication"
            pub_figs.append(rec)
        else:
            rec["tier"] = "evidence"
            ev_figs.append(rec)

    wrote_files = 0
    preserved_pub: List[str] = []
    if not dry_run and candidates:
        r_pub = _sync_managed_dir(pub_dir, src_dir, [r["file"] for r in pub_figs])
        r_ev = _sync_managed_dir(evidence_dir, src_dir, [r["file"] for r in ev_figs])
        wrote_files = r_pub["wrote"] + r_ev["wrote"]
        preserved_pub = r_pub["preserved_user_files"]

    ok = len(candidates) > 0 and len(pub_figs) > 0 and len(rej_figs) == 0
    return {
        "ok": ok, "dry_run": dry_run, "wrote_files": wrote_files,
        "preserved_user_files": preserved_pub,
        "counts": {"publication": len(pub_figs), "evidence": len(ev_figs), "rejected": len(rej_figs)},
        "publication_figures": pub_figs, "gui_evidence_screenshots": ev_figs, "rejected_figures": rej_figs,
    }
