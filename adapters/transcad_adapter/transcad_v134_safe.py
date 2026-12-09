#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Safe TransCAD Alias Mapper: Case-Insensitive & Explicit Unmatched List (Fixes S3-12)."""

from __future__ import annotations

import re
from typing import Any, Dict, List


def map_corridor_casefold_v134(
    transcad_links: Dict[str, float],
    fw_links: List[Dict[str, Any]],
    alias_map: Dict[str, str],
) -> Dict[str, Any]:
    """Fix S3-12: casefold + strip normalization on all alias keys and explicit unmatched reporting."""
    norm_alias = {str(k).strip().casefold(): str(v).strip().casefold() for k, v in alias_map.items()}

    def _resolve(name: str) -> str:
        raw = str(name).strip().casefold()
        if raw in norm_alias:
            return norm_alias[raw]
        cleaned = re.sub(r"\([^)]*\)", "", raw).replace(".", "").strip()
        return norm_alias.get(cleaned, re.sub(r"[\s/_-]+", "_", cleaned).strip("_"))

    tc_grouped: Dict[str, float] = {}
    for k, v in transcad_links.items():
        cid = _resolve(k)
        tc_grouped[cid] = max(tc_grouped.get(cid, 0.0), float(v))

    fw_peak: Dict[str, float] = {}
    for lk in fw_links:
        cid = _resolve(lk.get("name", ""))
        cap = max(float(lk.get("capacity_pcu_h", 1.0)), 1e-6)
        fw_peak[cid] = max(fw_peak.get(cid, 0.0), float(lk.get("flow_pcu_h", 0.0)) / cap)

    matched = sorted(set(tc_grouped.keys()) & set(fw_peak.keys()))
    unmatched = sorted(set(tc_grouped.keys()) - set(fw_peak.keys()))
    if not matched:
        return {"ok": False, "matched_corridors": 0, "unmatched": unmatched, "coverage_ratio": 0.0}
    mae = sum(abs(tc_grouped[c] - fw_peak[c]) for c in matched) / len(matched)
    cov = len(matched) / max(len(tc_grouped), 1)
    return {
        "ok": cov >= 0.8 and mae <= 0.15,
        "matched_corridors": len(matched),
        "unmatched": unmatched,
        "coverage_ratio": round(cov, 4),
        "mae_peak_vc": round(mae, 4),
    }
