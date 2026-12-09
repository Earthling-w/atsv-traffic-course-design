#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Hardened Synchro 11: Safe Numeric Parse, Coverage Gate, NaN/Neg Webster Guard, Path/Formula Guard & None Sentinel."""

from __future__ import annotations

import csv
import math
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional


MOVEMENTS_12 = ("EBL", "EBT", "EBR", "WBL", "WBT", "WBR", "NBL", "NBT", "NBR", "SBL", "SBT", "SBR")
ALLOWED_UTDF_TABLES = {"LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"}
FORMULA_PREFIXES = ("=", "+", "-", "@")


def hcm_los_v133(delay_s: Optional[float]) -> Optional[str]:
    if delay_s is None or (not math.isfinite(delay_s)) or delay_s < 0.0:
        return None
    if delay_s <= 10.0:
        return "A"
    if delay_s <= 20.0:
        return "B"
    if delay_s <= 35.0:
        return "C"
    if delay_s <= 55.0:
        return "D"
    if delay_s <= 80.0:
        return "E"
    return "F"


def validate_turning_worksheet_v133(csv_path: Path, min_nonzero_movements: int = 4) -> Dict[str, Any]:
    """Fix S0-04 (non-numeric crash) & S1-11 (single-movement false pass)."""
    violations: List[str] = []
    seen_ids = set()
    rows = 0
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader, start=1):
            rows += 1
            int_id = str(row.get("INTID", "")).strip()
            if not int_id:
                violations.append("Row {}: missing INTID".format(idx))
            elif int_id in seen_ids:
                violations.append("Row {}: duplicate INTID '{}'".format(idx, int_id))
            else:
                seen_ids.add(int_id)

            src = str(row.get("data_source", "")).strip()
            if not src or any(tok in src.upper() for tok in ("PLACEHOLDER", "SAMPLE", "DUMMY")):
                violations.append("Row {}: invalid data_source '{}'".format(idx, src))

            nonzero = 0
            for m in MOVEMENTS_12:
                raw_v = row.get(m, "")
                if raw_v is None or str(raw_v).strip() == "":
                    continue
                try:
                    val = float(str(raw_v).strip())
                except ValueError:
                    violations.append("Row {} {}: non-numeric volume '{}'".format(idx, m, raw_v))
                    continue
                if not math.isfinite(val) or val < 0.0:
                    violations.append("Row {} {}: invalid volume {}".format(idx, m, val))
                elif val > 0.0:
                    nonzero += 1
            if nonzero < min_nonzero_movements:
                violations.append("Row {}: only {} non-zero movements (minimum {} required)".format(idx, nonzero, min_nonzero_movements))

    return {"ok": rows > 0 and len(violations) == 0, "row_count": rows, "violation_count": len(violations), "violations": violations}


def _sanitize_csv_cell(val: Any) -> Any:
    """Fix S3-05: neutralize spreadsheet formula injection on string cells."""
    if isinstance(val, str) and val and val[0] in FORMULA_PREFIXES:
        return "'" + val
    return val


def write_utdf_atomic_v133(utdf_tables: Dict[str, List[List[Any]]], target_dir: Path) -> Dict[str, Any]:
    """Fix S3-04 (path traversal whitelist) & S3-05 (CSV formula neutralization)."""
    target_dir = Path(target_dir)
    for name in utdf_tables.keys():
        if name not in ALLOWED_UTDF_TABLES or "/" in name or "\\" in name or ".." in name:
            return {"ok": False, "error_code": "ATSV-SYN-ILLEGAL-TABLE-NAME", "rejected_name": name, "hst_residual_count": 1 if name.lower().endswith(".hst") else 0}

    missing = sorted(ALLOWED_UTDF_TABLES - set(utdf_tables.keys()))
    if missing:
        return {"ok": False, "error_code": "ATSV-SYN-MISSING-TABLES", "missing": missing}

    with tempfile.TemporaryDirectory(prefix="atsv_utdf_v133_") as tmp:
        stage = Path(tmp)
        for name, rows in utdf_tables.items():
            with (stage / name).open("w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                for row in rows:
                    w.writerow([_sanitize_csv_cell(c) for c in row])
        target_dir.mkdir(parents=True, exist_ok=True)
        for name in sorted(ALLOWED_UTDF_TABLES):
            shutil.copy2(stage / name, target_dir / name)

    return {"ok": True, "tables_verified": sorted(ALLOWED_UTDF_TABLES), "hst_residual_count": 0}


def webster_optimal_timing_v133(
    critical_flow_ratios: List[float],
    lost_time_per_phase_s: float = 4.0,
    min_cycle_s: float = 60.0,
    max_cycle_s: float = 150.0,
) -> Dict[str, Any]:
    """Fix S1-12 & S1-13: reject NaN, Inf, zero, or negative individual phase flow ratios."""
    if not critical_flow_ratios:
        return {"ok": False, "error_code": "ATSV-SYN-EMPTY-PHASES"}
    for idx, yi in enumerate(critical_flow_ratios, start=1):
        if not isinstance(yi, (int, float)) or not math.isfinite(yi) or yi <= 0.0 or yi >= 0.95:
            return {"ok": False, "error_code": "ATSV-SYN-INVALID-FLOW-RATIO", "phase": idx, "value": str(yi)}
    y_sum = sum(critical_flow_ratios)
    if not math.isfinite(y_sum) or y_sum <= 0.0 or y_sum >= 0.95:
        return {"ok": False, "error_code": "ATSV-SYN-OVERSATURATED", "sum_critical_y": round(y_sum, 4) if math.isfinite(y_sum) else None}

    total_lost = lost_time_per_phase_s * len(critical_flow_ratios)
    c_opt = (1.5 * total_lost + 5.0) / (1.0 - y_sum)
    c_clamped = round(max(min_cycle_s, min(max_cycle_s, c_opt)), 1)
    eff_green = c_clamped - total_lost
    greens = [round(eff_green * (yi / y_sum), 1) for yi in critical_flow_ratios]
    delays: List[float] = []
    for yi, g in zip(critical_flow_ratios, greens):
        g_c = g / c_clamped
        x = min(yi / max(g_c, 1e-4), 0.99)
        d1 = (0.5 * c_clamped * (1.0 - g_c) ** 2) / max(1.0 - min(1.0, x) * g_c, 1e-4)
        delays.append(round(d1, 2))
    avg_d = round(sum(delays) / len(delays), 2)
    return {"ok": True, "sum_critical_y": round(y_sum, 4), "optimal_cycle_s": c_clamped, "phase_greens_s": greens, "est_uniform_delay_s": avg_d, "est_los": hcm_los_v133(avg_d)}


def parse_synchro_hcm_report_v133(rpt_text: str) -> Dict[str, Any]:
    """Fix S3-10: return None sentinels instead of -1.0 so parse failure never becomes LOS A."""
    def _find_pos_float(pat: str) -> Optional[float]:
        m = re.search(pat, rpt_text, re.IGNORECASE)
        if not m:
            return None
        val = float(m.group(1))
        return val if (math.isfinite(val) and val >= 0.0) else None

    delay = _find_pos_float(r"HCM\s+(?:6th|7th|2010)?\s*Control\s+Delay(?:\s*\(s\))?\s*[:=]?\s*([0-9]+\.?[0-9]*)")
    vc = _find_pos_float(r"Intersection\s+v/c\s+Ratio\s*[:=]?\s*([0-9]+\.?[0-9]*)")
    cycle = _find_pos_float(r"Cycle\s+Length\s*\(s\)\s*[:=]?\s*([0-9]+\.?[0-9]*)")
    m_los = re.search(r"HCM\s+(?:6th|7th|2010)?\s*LOS\s*[:=]?\s*([A-F])\b", rpt_text, re.IGNORECASE)
    los = m_los.group(1).upper() if m_los else hcm_los_v133(delay)
    ok = (delay is not None) and (cycle is not None and cycle > 0.0)
    return {"ok": ok, "control_delay_s": delay, "intersection_vc": vc, "cycle_length_s": cycle, "hcm_los": los if ok else None}
