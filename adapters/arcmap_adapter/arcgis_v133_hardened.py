#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Hardened ArcGIS 10.8 Pipeline: Corrupt-PNG Isolation, Multi-Format, Idempotent Split & UTF-16 PRJ."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image, UnidentifiedImageError


SUPPORTED_IMG_EXTS = {".png", ".tif", ".tiff", ".jpg", ".jpeg"}
UTM49N_MARKERS = ("WGS_1984_UTM_Zone_49N", "WGS 84 / UTM zone 49N", "32649")


def _read_prj_multi_encoding(prj_path: Path) -> str:
    """Fix S3-01: decode UTF-8, UTF-16, GBK, or Latin-1 .prj files cleanly."""
    raw = prj_path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("latin-1", errors="replace")


def audit_shapefiles_v133(shp_dir: Path) -> Dict[str, Any]:
    shp_dir = Path(shp_dir)
    shps = sorted(shp_dir.rglob("*.shp"))
    missing_sidecars = 0
    utm49n_pass = 0
    layers: List[Dict[str, Any]] = []
    for shp in shps:
        missing = [e for e in (".dbf", ".shx", ".prj") if not shp.with_suffix(e).exists()]
        missing_sidecars += len(missing)
        prj_txt = _read_prj_multi_encoding(shp.with_suffix(".prj")) if shp.with_suffix(".prj").exists() else ""
        is_utm = any(m in prj_txt for m in UTM49N_MARKERS)
        if is_utm:
            utm49n_pass += 1
        layers.append({"name": shp.name, "missing_sidecars": missing, "utm49n_ok": is_utm})
    ok = len(shps) > 0 and missing_sidecars == 0 and utm49n_pass == len(shps)
    return {"ok": ok, "shp_count": len(shps), "utm49n_pass_count": utm49n_pass, "missing_sidecar_count": missing_sidecars, "layers": layers}


def split_arcgis_exports_v133(
    src_dir: Path,
    pub_dir: Path,
    evidence_dir: Path,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Fixes S0-02 (corrupt PNG), S1-06 (empty dir), S1-07 (.tif/.jpg), S1-08 (idempotent cleanup), S3-09 (high-px fallback)."""
    src_dir, pub_dir, evidence_dir = Path(src_dir), Path(pub_dir), Path(evidence_dir)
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
        # Fix S3-09: accept >=3000px wide publication image even if pHYs DPI metadata is stripped
        is_pub_res = (w >= 2400 and dpi_x >= 295.0) or (w >= 3000 and dpi_x == 0.0)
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

    if not dry_run and candidates:
        # Fix S1-08: truly idempotent atomic replace (purge stale target files from prior runs)
        with tempfile.TemporaryDirectory(prefix="atsv_b20_v133_") as tmp:
            t_pub = Path(tmp) / "pub"
            t_ev = Path(tmp) / "ev"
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

    # Fix S1-06: empty dir or zero publication figures cannot return ok=True
    ok = len(candidates) > 0 and len(pub_figs) > 0 and len(rej_figs) == 0
    return {
        "ok": ok,
        "dry_run": dry_run,
        "counts": {"publication": len(pub_figs), "evidence": len(ev_figs), "rejected": len(rej_figs)},
        "publication_figures": pub_figs,
        "gui_evidence_screenshots": ev_figs,
        "rejected_figures": rej_figs,
    }
