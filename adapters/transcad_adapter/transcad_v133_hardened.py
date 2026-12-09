#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Hardened TransCAD 6.0: Strict B08 UTM49N Regex & Explicit Corridor Alias Mapping."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, List


STRICT_UTM49N_PATTERNS = [
    re.compile(r"wgs[\s_/-]*1984[\s_/-]*utm[\s_/-]*zone[\s_/-]*49n", re.IGNORECASE),
    re.compile(r"utm[\s_/-]*zone[\s_/-]*49n", re.IGNORECASE),
    re.compile(r"epsg[:\s]*32649\b", re.IGNORECASE),
]


def inspect_map_projection_strict_v133(map_path: Path) -> Dict[str, Any]:
    """Fix S1-05: contiguous UTM Zone 49N / EPSG:32649 regex; never fooled by 'UTM Zone 48N ... 1949'."""
    map_path = Path(map_path)
    if not map_path.exists():
        return {"ok": False, "exists": False, "error_code": "ATSV-TC-MAP-MISSING"}
    raw = map_path.read_bytes().decode("latin-1", errors="ignore")
    has_utm49 = any(pat.search(raw) for pat in STRICT_UTM49N_PATTERNS)
    has_bad = ("tcnoproj" in raw.lower()) or ("eqc(" in raw.lower() and not has_utm49)
    return {
        "ok": has_utm49 and not has_bad,
        "exists": True,
        "utm49n_detected": has_utm49,
        "tcnoproj_detected": has_bad,
    }


def map_corridor_with_alias_table_v133(
    transcad_links: Dict[str, float],
    fw_links: List[Dict[str, Any]],
    alias_map: Dict[str, str],
) -> Dict[str, Any]:
    """Fix S1-04: deterministic corridor alias table using peak-direction max V/C (honest comparability)."""
    def _resolve(name: str) -> str:
        key = str(name).strip()
        if key in alias_map:
            return alias_map[key]
        cleaned = re.sub(r"\([^)]*\)", "", key).replace(".", "").strip().lower()
        return alias_map.get(cleaned, re.sub(r"[\s/_-]+", "_", cleaned).strip("_"))

    tc_grouped: Dict[str, float] = {}
    for k, v in transcad_links.items():
        cid = _resolve(k)
        tc_grouped[cid] = max(tc_grouped.get(cid, 0.0), float(v))

    fw_peak: Dict[str, float] = {}
    for lk in fw_links:
        cid = _resolve(lk.get("name", ""))
        cap = max(float(lk.get("capacity_pcu_h", 1.0)), 1e-6)
        vc = float(lk.get("flow_pcu_h", 0.0)) / cap
        fw_peak[cid] = max(fw_peak.get(cid, 0.0), vc)

    matched = sorted(set(tc_grouped.keys()) & set(fw_peak.keys()))
    if not matched:
        return {"ok": False, "matched_corridors": 0, "total_tc_corridors": len(tc_grouped), "coverage_ratio": 0.0}
    diffs = [abs(tc_grouped[c] - fw_peak[c]) for c in matched]
    mae = sum(diffs) / len(diffs)
    cov = len(matched) / max(len(tc_grouped), 1)
    return {
        "ok": cov >= 0.8 and mae <= 0.15,
        "matched_corridors": len(matched),
        "total_tc_corridors": len(tc_grouped),
        "coverage_ratio": round(cov, 4),
        "mae_peak_vc": round(mae, 4),
    }
