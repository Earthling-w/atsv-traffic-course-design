#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Safe ArcGIS 10.8 Splitter: Anti-Overlap Source Protection (S0-09) & Aspect/Area Pub Gate (S1-20)."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image, UnidentifiedImageError


SUPPORTED_IMG_EXTS = {".png", ".tif", ".tiff", ".jpg", ".jpeg"}


def _paths_overlap(p1: Path, p2: Path) -> bool:
    """Python 3.8 compatible check whether p1 == p2, p1 is parent of p2, or p2 is parent of p1."""
    a = os.path.abspath(str(p1))
    b = os.path.abspath(str(p2))
    try:
        common = os.path.commonpath([a, b])
    except ValueError:
        return False
    return common == a or common == b


def split_arcgis_exports_v134(
    src_dir: Path,
    pub_dir: Path,
    evidence_dir: Path,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Fixes S0-09 (never delete overlapping source/parent dirs) and S1-20 (reject wide 3500x800 GUI strips)."""
    src_dir, pub_dir, evidence_dir = Path(src_dir), Path(pub_dir), Path(evidence_dir)

    # Fix S0-09: hard overlap refusal BEFORE any filesystem mutation
    if _paths_overlap(src_dir, pub_dir) or _paths_overlap(src_dir, evidence_dir) or _paths_overlap(pub_dir, evidence_dir):
        return {
            "ok": False,
            "dry_run": dry_run,
            "wrote_files": 0,
            "error_code": "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE",
            "counts": {"publication": 0, "evidence": 0, "rejected": 0},
            "publication_figures": [],
            "gui_evidence_screenshots": [],
            "rejected_figures": [],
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
        # Fix S1-20: require both DPI/dimensions AND reasonable map aspect ratio (<= 1.75) + >= 6MP when DPI absent
        is_pub_res = (w >= 2400 and h >= 1800 and dpi_x >= 295.0) or (
            w >= 3000 and h >= 2000 and dpi_x == 0.0 and aspect <= 1.75 and area >= 6000000
        )
        rec = {"file": img.name, "width": w, "height": h, "dpi": round(dpi_x, 2), "gray_stddev": round(std, 2)}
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
    if not dry_run and candidates:
        with tempfile.TemporaryDirectory(prefix="atsv_b20_v134_") as tmp:
            t_pub, t_ev = Path(tmp) / "pub", Path(tmp) / "ev"
            t_pub.mkdir()
            t_ev.mkdir()
            for r in pub_figs:
                shutil.copy2(src_dir / r["file"], t_pub / r["file"])
            for r in ev_figs:
                shutil.copy2(src_dir / r["file"], t_ev / r["file"])
            for dst, staged in ((pub_dir, t_pub), (evidence_dir, t_ev)):
                if dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(staged, dst)
            wrote_files = len(pub_figs) + len(ev_figs)

    ok = len(candidates) > 0 and len(pub_figs) > 0 and len(rej_figs) == 0
    return {
        "ok": ok,
        "dry_run": dry_run,
        "wrote_files": wrote_files,
        "counts": {"publication": len(pub_figs), "evidence": len(ev_figs), "rejected": len(rej_figs)},
        "publication_figures": pub_figs,
        "gui_evidence_screenshots": ev_figs,
        "rejected_figures": rej_figs,
    }
