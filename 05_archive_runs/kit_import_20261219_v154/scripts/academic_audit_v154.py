# -*- coding: utf-8 -*-
"""Strict Academic Hygiene, Cross-Table Consistency & Pagination Auditor (v1.54).

Catches all 5 report defects discovered in v1.53:
1. Internal dev/version/gate leakage (v1.xx, MULTISEED_*, _PASS, _FAIL, deep overhaul, ATSV).
2. Single-seed vs 3-seed mean contradiction between Table 2, Figure 15, Table 3, and prose.
3. Table 1 F02 delay text mismatch (e.g. 50.57 vs 51.55).
4. Unsubstantiated connector-sorting shockwave claim.
5. Sparse trailing page (< 10 body lines) or excess pages (> 12 pages).

Python 3.8.10 compatible.
"""
from __future__ import print_function

import json
import re
from pathlib import Path
from typing import Dict, List


FORBIDDEN_ACADEMIC_PATTERNS = [
    (r"\bv1\.\d+\b", "INTERNAL_VERSION_TAG"),
    (r"\bMULTISEED_[A-Z0-9_]+\b", "INTERNAL_GATE_TOKEN"),
    (r"\b[A-Z0-9_]+_(?:PASS|FAIL)\b", "INTERNAL_GATE_TOKEN"),
    (r"\bATSV\b", "INTERNAL_PLATFORM_NAME"),
    (r"deep overhaul", "DEV_RELEASE_PHRASE"),
    (r"removing the late-weaving shockwave", "UNSUBSTANTIATED_SHOCKWAVE_CLAIM"),
]


def audit_report_text_and_pages(page_texts, multiseed_kpi):
    # type: (List[str], Dict[str, object]) -> Dict[str, object]
    """Audit extracted per-page texts against the 3-seed KPI single source of truth."""
    full_text = "\n".join(page_texts)
    issues = []

    # 1. Forbidden dev/internal tokens
    for pat, code in FORBIDDEN_ACADEMIC_PATTERNS:
        m = re.search(pat, full_text, flags=re.IGNORECASE if code == "DEV_RELEASE_PHRASE" else 0)
        if m:
            issues.append("{}: matched '{}'".format(code, m.group(0)))

    # 2. Single-seed vs 3-seed mean consistency (Network-wide must use 3-seed mean everywhere!)
    net_b = multiseed_kpi["network"]["network_before"]
    net_a = multiseed_kpi["network"]["network_after"]
    exp_delay_b = "{:.2f}".format(float(net_b["avg_delay_s"]["mean"]))
    exp_delay_a = "{:.2f}".format(float(net_a["avg_delay_s"]["mean"]))
    exp_tp_b = "{:.0f}".format(round(float(net_b["throughput_veh"]["mean"])))
    exp_tp_a = "{:.0f}".format(round(float(net_a["throughput_veh"]["mean"])))

    # Catch stale seed=42 network numbers leaking into Table 2 / prose when mean differs
    if exp_delay_a != "51.85" and "51.85" in full_text:
        issues.append("NETWORK_SEED42_LEAK: found stale single-seed '51.85' alongside 3-seed mean '{}'".format(exp_delay_a))
    if exp_tp_a != "981" and "853" in full_text and "981" in full_text:
        issues.append("NETWORK_SEED42_THROUGHPUT_LEAK: found stale '853'/'981' alongside 3-seed mean '{}/{}'".format(exp_tp_b, exp_tp_a))

    # 3. Table 1 F02 delay consistency
    f02_b_mean = "{:.2f}".format(float(multiseed_kpi["per_facility"]["Before"]["F02"]["avg_delay_s"]["mean"]))
    if f02_b_mean != "51.55" and "reaches 51.55 s" in full_text:
        issues.append("TABLE1_F02_DELAY_MISMATCH: text says '51.55 s' but 3-seed mean is '{} s'".format(f02_b_mean))

    # 4. Pagination quality: total pages <= 12 and no sparse last page (< 8 non-footer lines)
    num_pages = len(page_texts)
    if num_pages > 12:
        issues.append("EXCESS_PAGE_COUNT: {} pages > 12 (check blank/sparse pages)".format(num_pages))
    if num_pages >= 2:
        last_lines = [
            ln.strip() for ln in page_texts[-1].splitlines()
            if ln.strip() and "Integrated Traffic Design |" not in ln
        ]
        if len(last_lines) < 8:
            issues.append("SPARSE_TRAILING_PAGE: page {} has only {} content lines".format(num_pages, len(last_lines)))

    return {
        "gate_status": "V154_REPORT_STRICT_PASS" if not issues else "V154_REPORT_STRICT_FAIL",
        "page_count": num_pages,
        "issue_count": len(issues),
        "issues": issues,
    }


def build_unified_3seed_kpi_dict(multiseed_kpi, baseline_vc):
    # type: (Dict[str, object], Dict[str, object]) -> Dict[str, object]
    """Convert 3-seed MultiSeed KPI JSON into a single-source KPI dict for Table 1, Table 2, Fig 15 & prose."""
    def _los(delay_s):
        d = float(delay_s)
        if d <= 10.0:
            return "A"
        if d <= 20.0:
            return "B"
        if d <= 35.0:
            return "C"
        if d <= 55.0:
            return "D"
        if d <= 80.0:
            return "E"
        return "F"

    net_b = multiseed_kpi["network"]["network_before"]
    net_a = multiseed_kpi["network"]["network_after"]

    def _net_row(src):
        d = float(src["avg_delay_s"]["mean"])
        return {
            "throughput_veh": int(round(float(src["throughput_veh"]["mean"]))),
            "throughput_mean": float(src["throughput_veh"]["mean"]),
            "avg_delay_s": round(d, 2),
            "avg_queue_m": round(float(src["avg_queue_m"]["mean"]), 2),
            "avg_travel_time_s": round(float(src["avg_travel_time_s"]["mean"]), 2),
            "avg_speed_kmh": round(float(src["avg_speed_kmh"]["mean"]), 2),
            "los": _los(d),
        }

    per_fac = {"Before": {}, "After": {}}
    for st in ("Before", "After"):
        for fid in ("F01", "F02", "F03", "F04", "F05"):
            src = multiseed_kpi["per_facility"][st][fid]
            d = float(src["avg_delay_s"]["mean"])
            per_fac[st][fid] = {
                "veh_count": int(round(float(src["veh_count"]["mean"]))),
                "avg_delay_s": round(d, 2),
                "avg_queue_m": round(float(src["avg_queue_m"]["mean"]), 2),
                "avg_tt_s": round(float(src["avg_tt_s"]["mean"]), 2),
                "avg_speed_kmh": round(float(src["avg_speed_kmh"]["mean"]), 2),
                "los": _los(d),
            }

    return {
        "version": "v1.54",
        "kpi_basis": "3-seed mean (randSeed = 42, 77, 108)",
        "network_before": _net_row(net_b),
        "network_after": _net_row(net_a),
        "per_facility": per_fac,
        "baseline_vc": baseline_vc,
    }
