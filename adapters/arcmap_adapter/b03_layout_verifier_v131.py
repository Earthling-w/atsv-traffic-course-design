#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.31 ArcGIS 10.8 B03 Layout View best_of_n Non-Black-Frame Verifier & Evidence Logger."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image


def select_best_of_n_frames(frame_paths: List[Path], min_stddev: float = 15.0) -> Dict[str, Any]:
    """Evaluate N captured Layout View frames, reject black/blank frames, and select the sharpest frame (B03)."""
    scored: List[Dict[str, Any]] = []
    for p in frame_paths:
        p = Path(p)
        with Image.open(p) as im:
            w, h = im.size
            gray = np.asarray(im.convert("L"), dtype=np.float64)
            stddev = float(gray.std())
            mean_v = float(gray.mean())
            # Edge energy proxy (horizontal + vertical gradient magnitude)
            gx = np.abs(np.diff(gray, axis=1)).mean() if w > 1 else 0.0
            gy = np.abs(np.diff(gray, axis=0)).mean() if h > 1 else 0.0
            sharpness = float(gx + gy)
            valid = (stddev >= min_stddev) and (5.0 <= mean_v <= 250.0)
            scored.append(
                {
                    "file": p.name,
                    "path": str(p),
                    "width": w,
                    "height": h,
                    "gray_stddev": round(stddev, 2),
                    "sharpness_score": round(sharpness, 2),
                    "valid_non_black": valid,
                }
            )

    valid_frames = [s for s in scored if s["valid_non_black"]]
    valid_frames.sort(key=lambda x: (x["sharpness_score"], x["gray_stddev"]), reverse=True)
    best = valid_frames[0] if valid_frames else None
    return {
        "ok": best is not None,
        "b03_verified": best is not None,
        "total_candidates": len(scored),
        "valid_candidates": len(valid_frames),
        "best_frame": best,
        "all_scores": scored,
    }


def write_b03_evidence_record(result: Dict[str, Any], out_json: Path) -> str:
    out_json = Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    with out_json.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return str(out_json)
