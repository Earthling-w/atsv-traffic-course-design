# -*- coding: utf-8 -*-
"""
ATSV v1.39 TransCAD <-> Frank-Wolfe Corridor Matcher (I-02a arbitrary-depth paren fix).
Replaces range(16) regex loop with an O(N) stack-based stripper handling 20/100/1000+ levels.
Python 3.8.10 compatible.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

MAX_REASONABLE_VC = 1e6


def strip_nested_parens_stack_v139(text: str) -> str:
    """
    O(N) stack-based stripper for arbitrarily nested ASCII (...) and full-width （...） pairs.
    - Handles 20, 100, 1000+ levels in one linear pass (zero ReDoS, zero depth cap).
    - Preserves outer text cleanly; stray unmatched closing parens are skipped.
    """
    s = str(text or "")
    out: List[str] = []
    depth = 0
    for ch in s:
        if ch == "(" or ch == "\uff08":
            depth += 1
        elif ch == ")" or ch == "\uff09":
            if depth > 0:
                depth -= 1
        else:
            if depth == 0:
                out.append(ch)
    return "".join(out)


def clean_corridor_key_v139(name: str) -> str:
    s = strip_nested_parens_stack_v139(name).strip().lower()
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", s)
    return re.sub(r"_+", "_", s).strip("_")


def _to_finite_float(val: Any) -> Optional[float]:
    if isinstance(val, bool):
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fv) or abs(fv) > MAX_REASONABLE_VC:
        return None
    return fv


def match_corridors_v139(
    transcad_links: Dict[str, Any],
    fw_links: Dict[str, Any],
    aliases: Optional[Dict[str, str]] = None,
    min_coverage: float = 0.80,
    max_mae: float = 0.15,
    same_dimensionality: bool = True,
) -> Dict[str, Any]:
    if not isinstance(transcad_links, dict) or not isinstance(fw_links, dict):
        return {"ok": False, "error_code": "ATSV-TC-INVALID-INPUT", "coverage_ratio_raw": 0.0, "coverage_ratio_grouped": 0.0, "mae": None}
    if len(transcad_links) == 0:
        return {"ok": False, "error_code": "ATSV-TC-EMPTY-CORRIDORS", "coverage_ratio_raw": 0.0, "coverage_ratio_grouped": 0.0, "mae": None}

    tc_clean: Dict[str, float] = {}
    for k, v in transcad_links.items():
        fv = _to_finite_float(v)
        if fv is None:
            return {"ok": False, "error_code": "ATSV-TC-NONFINITE", "bad_key": str(k), "coverage_ratio_raw": 0.0, "coverage_ratio_grouped": 0.0, "mae": None}
        tc_clean[str(k)] = fv

    fw_clean: Dict[str, float] = {}
    for k, v in fw_links.items():
        fv = _to_finite_float(v)
        if fv is None:
            return {"ok": False, "error_code": "ATSV-TC-NONFINITE", "bad_key": str(k), "coverage_ratio_raw": 0.0, "coverage_ratio_grouped": 0.0, "mae": None}
        fw_clean[str(k)] = fv

    norm_alias: Dict[str, str] = {}
    if isinstance(aliases, dict):
        for k, v in aliases.items():
            ck = clean_corridor_key_v139(str(k))
            cv = clean_corridor_key_v139(str(v))
            if ck and cv:
                norm_alias[ck] = cv
                norm_alias[str(k).strip().lower()] = cv

    def _canon(raw_name: str) -> str:
        low = str(raw_name).strip().lower()
        ck = clean_corridor_key_v139(raw_name)
        if low in norm_alias:
            return norm_alias[low]
        if ck in norm_alias:
            return norm_alias[ck]
        return ck

    fw_buckets: Dict[str, List[float]] = {}
    for k, v in fw_clean.items():
        fw_buckets.setdefault(_canon(k), []).append(v)
    fw_avg: Dict[str, float] = {k: sum(vs) / float(len(vs)) for k, vs in fw_buckets.items()}

    tc_groups: Dict[str, List[Tuple[str, float]]] = {}
    merge_map: Dict[str, List[str]] = {}
    raw_matched = 0
    for raw_k, val in tc_clean.items():
        ck = _canon(raw_k)
        tc_groups.setdefault(ck, []).append((raw_k, val))
        merge_map.setdefault(ck, []).append(raw_k)
        if ck in fw_avg:
            raw_matched += 1

    grouped_matched = 0
    abs_diffs: List[float] = []
    unmatched_grouped: List[str] = []
    for ck, items in tc_groups.items():
        if ck in fw_avg:
            grouped_matched += 1
            tc_val = sum(v for _rk, v in items) / float(len(items))
            abs_diffs.append(abs(tc_val - fw_avg[ck]))
        else:
            unmatched_grouped.append(ck)

    raw_total = len(tc_clean)
    grouped_total = len(tc_groups)
    cov_raw = round(float(raw_matched) / float(raw_total), 4)
    cov_grouped = round(float(grouped_matched) / float(grouped_total), 4)
    mae = round(sum(abs_diffs) / float(len(abs_diffs)), 4) if abs_diffs else 999.0
    if not math.isfinite(mae):
        return {"ok": False, "error_code": "ATSV-TC-NONFINITE", "coverage_ratio_raw": cov_raw, "coverage_ratio_grouped": cov_grouped, "mae": None}

    corridor_coverage_ok = cov_raw >= float(min_coverage)
    disclosure = None if same_dimensionality else (
        "Cross-dimensional comparison (road-level vs directed-link V/C); direct calibration gate disabled (B01)."
    )
    ok = bool(same_dimensionality) and corridor_coverage_ok and (mae <= float(max_mae))
    err_code: Optional[str] = None
    if not same_dimensionality:
        err_code = "ATSV-TC-DIMENSIONALITY-MISMATCH"
    elif not corridor_coverage_ok:
        err_code = "ATSV-TC-LOW-COVERAGE"
    elif mae > float(max_mae):
        err_code = "ATSV-TC-MAE-EXCEEDED"

    return {
        "ok": ok,
        "error_code": err_code,
        "same_dimensionality": bool(same_dimensionality),
        "corridor_coverage_ok": corridor_coverage_ok,
        "raw_corridor_count": raw_total,
        "raw_matched_count": raw_matched,
        "coverage_ratio_raw": cov_raw,
        "grouped_corridor_count": grouped_total,
        "grouped_matched_count": grouped_matched,
        "coverage_ratio_grouped": cov_grouped,
        "mae": mae,
        "unmatched": sorted(set(unmatched_grouped)),
        "merge_map": {k: v for k, v in merge_map.items() if len(v) > 1},
        "disclosure": disclosure,
    }
