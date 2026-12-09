#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 ArcGIS 10.8 Automation: CRS Audit, Atomic B20 Splitter, B03 Non-Black Gate & Py2.7 MXD Gen."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image


UTM49N_MARKERS = ("WGS_1984_UTM_Zone_49N", "WGS 84 / UTM zone 49N", "32649")
SIDECAR_EXTS = (".dbf", ".shx", ".prj")


def audit_shapefile_directory(shp_dir: Path) -> Dict[str, Any]:
    """Offline pure-Python audit of Shapefile sidecars and WGS 1984 UTM Zone 49N projection."""
    shp_dir = Path(shp_dir)
    shps = sorted(shp_dir.rglob("*.shp"))
    records: List[Dict[str, Any]] = []
    missing_sidecars = 0
    utm49n_pass = 0

    for shp in shps:
        missing = [ext for ext in SIDECAR_EXTS if not shp.with_suffix(ext).exists()]
        missing_sidecars += len(missing)
        prj_path = shp.with_suffix(".prj")
        prj_text = prj_path.read_text(encoding="utf-8", errors="replace") if prj_path.exists() else ""
        is_utm49n = any(m in prj_text for m in UTM49N_MARKERS)
        if is_utm49n:
            utm49n_pass += 1
        records.append(
            {
                "name": shp.name,
                "missing_sidecars": missing,
                "utm49n_ok": is_utm49n,
                "has_lock": any(shp.parent.glob(shp.stem + ".*.lock")),
            }
        )

    ok = len(shps) > 0 and missing_sidecars == 0 and utm49n_pass == len(shps)
    return {
        "ok": ok,
        "shp_count": len(shps),
        "utm49n_pass_count": utm49n_pass,
        "missing_sidecar_count": missing_sidecars,
        "layers": records,
    }


def evaluate_image_quality(img_path: Path, min_width: int = 2400, min_stddev: float = 12.0) -> Dict[str, Any]:
    """Classify an exported figure as publication, evidence, or rejected (non-black-frame B03/B20 gate)."""
    with Image.open(img_path) as im:
        w, h = im.size
        dpi_info = im.info.get("dpi", (96.0, 96.0))
        dpi_x = float(dpi_info[0]) if isinstance(dpi_info, (tuple, list)) and dpi_info else 96.0
        gray = np.asarray(im.convert("L"), dtype=np.float64)
        stddev = float(gray.std())
        mean_val = float(gray.mean())

    is_black_or_blank = stddev < min_stddev or mean_val < 5.0 or mean_val > 252.0
    if is_black_or_blank:
        tier = "rejected"
    elif w >= min_width and dpi_x >= 295.0:
        tier = "publication"
    else:
        tier = "evidence"

    return {
        "file": img_path.name,
        "width": w,
        "height": h,
        "dpi": round(dpi_x, 2),
        "gray_stddev": round(stddev, 2),
        "tier": tier,
    }


def split_arcgis_exports_atomic(
    src_dir: Path,
    pub_dir: Path,
    evidence_dir: Path,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Formal Staging-then-Commit splitter closing B20 with schema-compliant contract keys."""
    src_dir = Path(src_dir)
    pub_dir = Path(pub_dir)
    evidence_dir = Path(evidence_dir)

    pub_figs: List[Dict[str, Any]] = []
    ev_figs: List[Dict[str, Any]] = []
    rej_figs: List[Dict[str, Any]] = []

    for img in sorted(src_dir.glob("*.png")):
        q = evaluate_image_quality(img)
        if q["tier"] == "publication":
            pub_figs.append(q)
        elif q["tier"] == "evidence":
            ev_figs.append(q)
        else:
            rej_figs.append(q)

    if not dry_run:
        with tempfile.TemporaryDirectory(prefix="atsv_b20_stage_") as tmp_root:
            tmp_pub = Path(tmp_root) / "publication"
            tmp_ev = Path(tmp_root) / "evidence"
            tmp_pub.mkdir(parents=True, exist_ok=True)
            tmp_ev.mkdir(parents=True, exist_ok=True)
            for item in pub_figs:
                shutil.copy2(src_dir / item["file"], tmp_pub / item["file"])
            for item in ev_figs:
                shutil.copy2(src_dir / item["file"], tmp_ev / item["file"])
            pub_dir.mkdir(parents=True, exist_ok=True)
            evidence_dir.mkdir(parents=True, exist_ok=True)
            for f in tmp_pub.glob("*.png"):
                shutil.copy2(f, pub_dir / f.name)
            for f in tmp_ev.glob("*.png"):
                shutil.copy2(f, evidence_dir / f.name)

    return {
        "ok": len(rej_figs) == 0,
        "dry_run": dry_run,
        "counts": {
            "publication": len(pub_figs),
            "evidence": len(ev_figs),
            "rejected": len(rej_figs),
        },
        "publication_figures": pub_figs,
        "gui_evidence_screenshots": ev_figs,
        "rejected_figures": rej_figs,
    }


def generate_py27_mxd_exporter_script(out_script: Path) -> str:
    """Emit a pure Python 2.7.16 compatible ArcPy MXD 300 DPI batch exporter (zero Py3 syntax)."""
    py27_code = (
        "# -*- coding: utf-8 -*-\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "\n"
        "def export_mxd_300dpi(mxd_path, out_png, dpi=300):\n"
        "    import arcpy\n"
        "    mxd = arcpy.mapping.MapDocument(mxd_path)\n"
        "    try:\n"
        "        mxd.relativePaths = True\n"
        "        arcpy.mapping.ExportToPNG(mxd, out_png, resolution=int(dpi))\n"
        "        return {'ok': os.path.exists(out_png), 'out_png': out_png, 'dpi': int(dpi)}\n"
        "    finally:\n"
        "        del mxd\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    if len(sys.argv) < 3:\n"
        "        sys.stdout.write(json.dumps({'ok': False, 'error': 'Usage: script.py <mxd> <out_png>'}) + '\\n')\n"
        "        sys.exit(2)\n"
        "    res = export_mxd_300dpi(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 300)\n"
        "    sys.stdout.write(json.dumps(res) + '\\n')\n"
    )
    out_script = Path(out_script)
    out_script.parent.mkdir(parents=True, exist_ok=True)
    # Py3.8-safe LF-only write (Path.write_text(newline=...) is 3.10+ only)
    with out_script.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(py27_code)
    return str(out_script)
