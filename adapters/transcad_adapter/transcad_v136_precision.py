# -*- coding: utf-8 -*-
"""
ATSV v1.36 TransCAD <-> Frank-Wolfe Corridor Equivalence Matcher (Python 3.8.10 compatible).
Fixes P-08 (raw vs grouped coverage denominator) and S3-12 nested-parenthesis residual.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


def _strip_nested_parens(text: str) -> str:
    """Iteratively strip nested ASCII (...) and full-width （...） parentheses."""
    s = str(text or "")
    for _ in range(16):
        s_new = re.sub(r"\([^()]*\)", "", s)
        s_new = re.sub(r"（[^（）]*）", "", s_new)
        if s_new == s:
            break
        s = s_new
    return s


def clean_corridor_key_v136(name: str) -> str:
    s = _strip_nested_parens(name).strip().lower()
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def match_corridors_v136(
    transcad_links: Dict[str, float],
    fw_links: Dict[str, float],
    aliases: Optional[Dict[str, str]] = None,
    min_coverage: float = 0.80,
    max_mae: float = 0.15,
    same_dimensionality: bool = True,
) -> Dict[str, Any]:
    """
    Compare TransCAD corridor V/C against Frank-Wolfe link V/C.
    P-08 fix: reports BOTH coverage_ratio_raw (denominator = original transcad_links count)
    and coverage_ratio_grouped (denominator = post-alias merged group count), plus merge_map.
    Gates corridor_coverage_ok strictly on coverage_ratio_raw so alias merging cannot
    artificially inflate coverage by shrinking the denominator.
    """
    if not isinstance(transcad_links, dict) or not isinstance(fw_links, dict):
        return {
            "ok": False,
            "error_code": "ATSV-TC-INVALID-INPUT",
            "coverage_ratio_raw": 0.0,
            "coverage_ratio_grouped": 0.0,
        }
    if len(transcad_links) == 0:
        return {
            "ok": False,
            "error_code": "ATSV-TC-EMPTY-CORRIDORS",
            "coverage_ratio_raw": 0.0,
            "coverage_ratio_grouped": 0.0,
        }

    # Sync both raw and cleaned keys in alias table
    norm_alias: Dict[str, str] = {}
    if isinstance(aliases, dict):
        for k, v in aliases.items():
            ck = clean_corridor_key_v136(str(k))
            cv = clean_corridor_key_v136(str(v))
            if ck and cv:
                norm_alias[ck] = cv
                norm_alias[str(k).strip().lower()] = cv

    def _canon(raw_name: str) -> str:
        low = str(raw_name).strip().lower()
        ck = clean_corridor_key_v136(raw_name)
        if low in norm_alias:
            return norm_alias[low]
        if ck in norm_alias:
            return norm_alias[ck]
        return ck

    # Build FW canonical lookup (average if multiple FW links map to same canonical key)
    fw_buckets: Dict[str, List[float]] = {}
    for k, v in fw_links.items():
        ck = _canon(str(k))
        fw_buckets.setdefault(ck, []).append(float(v))
    fw_avg: Dict[str, float] = {k: sum(vs) / float(len(vs)) for k, vs in fw_buckets.items()}

    # Map TransCAD raw keys -> canonical groups
    tc_groups: Dict[str, List[Tuple[str, float]]] = {}
    merge_map: Dict[str, List[str]] = {}
    raw_matched_count = 0
    unmatched_raw: List[str] = []

    for raw_k, val in transcad_links.items():
        ck = _canon(str(raw_k))
        tc_groups.setdefault(ck, []).append((str(raw_k), float(val)))
        merge_map.setdefault(ck, []).append(str(raw_k))
        if ck in fw_avg:
            raw_matched_count += 1
        else:
            unmatched_raw.append(ck)

    grouped_matched_count = 0
    abs_diffs: List[float] = []
    unmatched_grouped: List[str] = []

    for ck, items in tc_groups.items():
        if ck in fw_avg:
            grouped_matched_count += 1
            tc_val = sum(v for _rk, v in items) / float(len(items))
            abs_diffs.append(abs(tc_val - fw_avg[ck]))
        else:
            unmatched_grouped.append(ck)

    raw_total = len(transcad_links)
    grouped_total = len(tc_groups)
    cov_raw = round(float(raw_matched_count) / float(raw_total), 4) if raw_total else 0.0
    cov_grouped = round(float(grouped_matched_count) / float(grouped_total), 4) if grouped_total else 0.0
    mae = round(sum(abs_diffs) / float(len(abs_diffs)), 4) if abs_diffs else 999.0

    corridor_coverage_ok = cov_raw >= float(min_coverage)
    disclosure = None
    if not same_dimensionality:
        disclosure = (
            "Cross-dimensional comparison (road-level vs directed-link V/C); "
            "direct calibration gate is disabled for honesty (B01)."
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
        "raw_matched_count": raw_matched_count,
        "coverage_ratio_raw": cov_raw,
        "grouped_corridor_count": grouped_total,
        "grouped_matched_count": grouped_matched_count,
        "coverage_ratio_grouped": cov_grouped,
        "mae": mae,
        "unmatched": sorted(set(unmatched_grouped)),
        "merge_map": {k: v for k, v in merge_map.items() if len(v) > 1},
        "disclosure": disclosure,
    }
