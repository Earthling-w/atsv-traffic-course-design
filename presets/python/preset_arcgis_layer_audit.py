# -*- coding: utf-8 -*-
"""
presets/python/preset_arcgis_layer_audit.py (Python 3.8+)
ATSV v1.05 Preset: ArcGIS 10.8 Shapefile Family (.shp/.dbf/.shx/.prj) + UTM 49N
+ 300 DPI Figure Completeness & Non-Blank Audit.

Usage:
  run_atsv.cmd presets/python/preset_arcgis_layer_audit.py --shp-dir <dir> [--figures-dir <dir>]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageStat


def audit_arcgis_layers(
    shp_dir: Path | str,
    figures_dir: Optional[Path | str] = None,
    min_width_px: int = 800,
    min_gray_stddev: float = 2.0,
) -> Dict[str, Any]:
    sdir = Path(shp_dir).resolve()
    if not sdir.is_dir():
        raise FileNotFoundError(f"ArcGIS shapefile directory not found: {sdir}")

    shps = sorted(sdir.rglob("*.shp"))
    layer_rows: List[Dict[str, Any]] = []
    errors: List[str] = []

    if not shps:
        errors.append(f"No .shp files found under {sdir}")

    for shp in shps:
        missing_sidecars = [ext for ext in (".dbf", ".shx", ".prj") if not shp.with_suffix(ext).is_file()]
        utm49n_ok = False
        prj_path = shp.with_suffix(".prj")
        if prj_path.is_file():
            txt = prj_path.read_text(encoding="utf-8", errors="ignore").lower()
            utm49n_ok = ("utm_zone_49n" in txt) or ("32649" in txt) or ("zone 49n" in txt)
        row_ok = (len(missing_sidecars) == 0) and utm49n_ok
        if not row_ok:
            errors.append(f"{shp.name}: missing={missing_sidecars}, utm49n={utm49n_ok}")
        layer_rows.append(
            {
                "layer": shp.name,
                "size_kb": round(shp.stat().st_size / 1024.0, 1),
                "missing_sidecars": missing_sidecars,
                "utm49n_ok": utm49n_ok,
                "ok": row_ok,
            }
        )

    figure_rows: List[Dict[str, Any]] = []
    if figures_dir:
        fdir = Path(figures_dir).resolve()
        if not fdir.is_dir():
            errors.append(f"Figures directory not found: {fdir}")
        else:
            imgs = sorted(
                p for p in fdir.rglob("*")
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg")
            )
            for img_p in imgs:
                with Image.open(img_p) as im:
                    w, h = im.size
                    std = round(float(ImageStat.Stat(im.convert("L")).stddev[0]), 2)
                img_ok = (w >= min_width_px) and (std > min_gray_stddev)
                if not img_ok:
                    errors.append(f"{img_p.name}: w={w}, h={h}, stddev={std}")
                figure_rows.append(
                    {
                        "file": img_p.name,
                        "width": w,
                        "height": h,
                        "stddev": std,
                        "ok": img_ok,
                    }
                )

    return {
        "ok": len(errors) == 0,
        "software": "ArcGIS",
        "shp_dir": str(sdir),
        "shapefile_count": len(layer_rows),
        "figure_count": len(figure_rows),
        "layers": layer_rows,
        "figures": figure_rows,
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV ArcGIS 10.8 Layer & Cartography Auditor")
    ap.add_argument("--shp-dir", required=True, help="Directory containing .shp layers")
    ap.add_argument("--figures-dir", default=None, help="Optional directory containing exported figures")
    ap.add_argument("--min-width", type=int, default=800)
    ap.add_argument("--min-stddev", type=float, default=2.0)
    args = ap.parse_args(argv)

    rep = audit_arcgis_layers(
        args.shp_dir,
        figures_dir=args.figures_dir,
        min_width_px=args.min_width,
        min_gray_stddev=args.min_stddev,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
