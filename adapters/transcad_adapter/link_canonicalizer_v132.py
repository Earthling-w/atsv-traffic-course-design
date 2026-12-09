#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.32 TransCAD <-> Frank-Wolfe Link Name Canonicalizer & Bidirectional Capacity Normalizer."""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Tuple


def canonicalize_link_name(raw_name: str) -> str:
    """Normalize road link labels across TransCAD CSV and directed FW graphs (strip direction suffixes & punctuation)."""
    s = str(raw_name or "").strip().lower()
    s = re.sub(r"[\s_\-]+", "_", s)
    s = re.sub(r"_(ab|ba|nb|sb|eb|wb|fwd|rev|dir1|dir2)$", "", s)
    return s.strip("_")


def aggregate_directed_to_twoway_vc(
    directed_links: List[Dict[str, Any]],
) -> Dict[str, Dict[str, float]]:
    """Aggregate directed FW link flows/capacities back to 2-way corridor links for apples-to-apples TransCAD audit."""
    grouped: Dict[str, Dict[str, float]] = {}
    for lk in directed_links:
        cname = canonicalize_link_name(lk.get("name", lk.get("link_id", "")))
        entry = grouped.setdefault(cname, {"flow": 0.0, "capacity": 0.0, "dir_count": 0.0})
        entry["flow"] += float(lk.get("flow_pcu_h", 0.0))
        entry["capacity"] += float(lk.get("capacity_pcu_h", 0.0))
        entry["dir_count"] += 1.0

    out: Dict[str, Dict[str, float]] = {}
    for cname, g in grouped.items():
        cap = max(g["capacity"], 1e-6)
        out[cname] = {
            "flow_2way": round(g["flow"], 2),
            "capacity_2way": round(cap, 2),
            "vc_2way": round(g["flow"] / cap, 4),
            "dir_count": int(g["dir_count"]),
        }
    return out


def compare_twoway_transcad_vs_fw(
    transcad_2way_vc: Dict[str, float],
    directed_fw_links: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Apples-to-apples comparison after normalizing directed FW capacity back to 2-way corridor capacity."""
    tc_norm = {canonicalize_link_name(k): float(v) for k, v in transcad_2way_vc.items()}
    fw_2way = aggregate_directed_to_twoway_vc(directed_fw_links)
    matched = sorted(set(tc_norm.keys()) & set(fw_2way.keys()))
    if not matched:
        return {"ok": False, "matched_links": 0, "total_tc_links": len(tc_norm), "error": "Zero canonical link matches"}

    diffs = [abs(tc_norm[k] - fw_2way[k]["vc_2way"]) for k in matched]
    mae = sum(diffs) / len(diffs)
    rmse = math.sqrt(sum(d * d for d in diffs) / len(diffs))
    coverage = len(matched) / max(len(tc_norm), 1)
    return {
        "ok": coverage >= 0.8 and mae <= 0.15,
        "matched_links": len(matched),
        "total_tc_links": len(tc_norm),
        "coverage_ratio": round(coverage, 4),
        "mae_vc": round(mae, 4),
        "rmse_vc": round(rmse, 4),
    }
