#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Precision TransCAD Alias Mapper: Synced Cleaned Alias Keys (S3-12) & Honest Dimensionality Contract (N-10)."""

from __future__ import annotations

import re
from typing import Any, Dict, List


def _clean_key(raw: str) -> str:
    return re.sub(r"\([^)]*\)", "", str(raw).strip().casefold()).replace(".", "").strip()


def map_corridor_v135(
    transcad_links: Dict[str, float],
    fw_links: List[Dict[str, Any]],
    alias_map: Dict[str, str],
    same_dimensionality: bool = True,
) -> Dict[str, Any]:
    """Fixes S3-12 ('Boshi Rd. (North)' hits 'Boshi Rd.' alias) and N-10 (honest dimensionality disclosure)."""
    norm_alias: Dict[str, str] = {}
    for k, v in alias_map.items():
        val = str(v).strip().casefold()
        norm_alias[str(k).strip().casefold()] = val
        norm_alias[_clean_key(k)] = val

    def _resolve(name: str) -> str:
        raw_cf = str(name).strip().casefold()
        if raw_cf in norm_alias:
            return norm_alias[raw_cf]
        ck = _clean_key(name)
        if ck in norm_alias:
            return norm_alias[ck]
        return re.sub(r"[\s/_-]+", "_", ck).strip("_")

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
    cov = len(matched) / max(len(tc_grouped), 1)
    mae = (sum(abs(tc_grouped[c] - fw_peak[c]) for c in matched) / len(matched)) if matched else 1.0
    coverage_ok = cov >= 0.80
    calibratable_ok = coverage_ok and (mae <= 0.15) if same_dimensionality else False
    return {
        "ok": calibratable_ok,
        "corridor_coverage_ok": coverage_ok,
        "same_dimensionality": same_dimensionality,
        "matched_corridors": len(matched),
        "unmatched": unmatched,
        "coverage_ratio": round(cov, 4),
        "mae_peak_vc": round(mae, 4),
        "disclosure": "" if same_dimensionality else "Road-level TransCAD V/C and directed FW segment peak V/C have distinct dimensionalities; MAE is diagnostic only.",
    }
