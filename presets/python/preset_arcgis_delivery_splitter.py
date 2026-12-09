# -*- coding: utf-8 -*-
"""
presets/python/preset_arcgis_delivery_splitter.py (Python 3.8+)
ATSV v1.06 Preset: ArcGIS 10.8 B20 Delivery Figure vs GUI Evidence Splitter.

Directly resolves Workbuddy finding B20:
  When `arcmap_exports/` mixes 300 DPI publication maps (e.g., 3300x2550) with
  GUI evidence screenshots (e.g., `ws_02_crs_and_topology.png`, 504x694), delivery
  figure gates fail on the small screenshot. This utility classifies images cleanly
  into `publication_figures` vs `gui_evidence_screenshots` vs `rejected_blank`,
  and optionally copies them into clean separated output folders (never deletes
  source files).

Usage:
  run_atsv.cmd presets/python/preset_arcgis_delivery_splitter.py --src-dir <arcmap_exports> --dry-run
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageStat


def classify_and_split_arcgis_exports(
    src_dir: Path | str,
    pub_out_dir: Optional[Path | str] = None,
    evidence_out_dir: Optional[Path | str] = None,
    min_pub_width: int = 1600,
    min_gray_stddev: float = 2.0,
    dry_run: bool = True,
) -> Dict[str, Any]:
    sdir = Path(src_dir).resolve()
    if not sdir.is_dir():
        raise FileNotFoundError(f"ArcGIS exports directory not found: {sdir}")

    publication: List[Dict[str, Any]] = []
    evidence: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    imgs = sorted(
        p for p in sdir.iterdir()
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff")
    )
    for img_p in imgs:
        with Image.open(img_p) as im:
            w, h = im.size
            std = round(float(ImageStat.Stat(im.convert("L")).stddev[0]), 2)
        rec = {"file": img_p.name, "width": w, "height": h, "stddev": std}
        name_low = img_p.name.lower()
        is_ws_prefix = name_low.startswith(("ws_", "screenshot_", "gui_", "evidence_"))
        if std <= min_gray_stddev:
            rec["reason"] = "blank_or_solid_frame"
            rejected.append(rec)
        elif is_ws_prefix or w < min_pub_width:
            rec["reason"] = "gui_evidence_or_below_300dpi_width"
            evidence.append(rec)
        else:
            rec["reason"] = "publication_300dpi_figure"
            publication.append(rec)

    if not dry_run:
        if pub_out_dir:
            p_out = Path(pub_out_dir).resolve()
            p_out.mkdir(parents=True, exist_ok=True)
            for item in publication:
                shutil.copy2(sdir / item["file"], p_out / item["file"])
        if evidence_out_dir:
            e_out = Path(evidence_out_dir).resolve()
            e_out.mkdir(parents=True, exist_ok=True)
            for item in evidence:
                shutil.copy2(sdir / item["file"], e_out / item["file"])

    return {
        "ok": len(rejected) == 0,
        "software": "ArcGIS",
        "src_dir": str(sdir),
        "dry_run": dry_run,
        "counts": {
            "total": len(imgs),
            "publication_figures": len(publication),
            "gui_evidence_screenshots": len(evidence),
            "rejected_blank": len(rejected),
        },
        "publication_figures": publication,
        "gui_evidence_screenshots": evidence,
        "rejected_blank": rejected,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV ArcGIS B20 Figure vs GUI Evidence Splitter")
    ap.add_argument("--src-dir", required=True, help="Source arcmap_exports directory")
    ap.add_argument("--pub-out", default=None, help="Output folder for 300 DPI publication figures")
    ap.add_argument("--evidence-out", default=None, help="Output folder for GUI evidence screenshots")
    ap.add_argument("--min-pub-width", type=int, default=1600)
    ap.add_argument("--dry-run", action="store_true", help="Classify only without copying files")
    args = ap.parse_args(argv)

    rep = classify_and_split_arcgis_exports(
        args.src_dir,
        pub_out_dir=args.pub_out,
        evidence_out_dir=args.evidence_out,
        min_pub_width=args.min_pub_width,
        dry_run=args.dry_run or (not args.pub_out and not args.evidence_out),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
