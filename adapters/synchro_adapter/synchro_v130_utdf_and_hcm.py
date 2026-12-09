#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Synchro 11 / SimTraffic 11 UTDF Atomic Writer, Anti-Placeholder Gate, Webster Pre-Timer & HCM Parser."""

from __future__ import annotations

import csv
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple


MOVEMENTS_12 = ["EBL", "EBT", "EBR", "WBL", "WBT", "WBR", "NBL", "NBT", "NBR", "SBL", "SBT", "SBR"]


def hcm_signal_los(delay_s: float) -> str:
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


def validate_turning_worksheet_csv(csv_path: Path) -> Dict[str, Any]:
    """Strict anti-placeholder validator for Week 4 real turning-movement counts."""
    rows: List[Dict[str, Any]] = []
    violations: List[str] = []
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader, start=1):
            src = str(row.get("data_source", "")).strip()
            if not src or any(tok in src.upper() for tok in ("PLACEHOLDER", "TBD", "SAMPLE", "DUMMY")):
                violations.append("Row {}: invalid data_source '{}'".format(idx, src))
            total_vol = 0.0
            for m in MOVEMENTS_12:
                val = float(row.get(m, 0.0) or 0.0)
                if val < 0:
                    violations.append("Row {}: negative volume on {}".format(idx, m))
                total_vol += val
            if total_vol <= 0:
                violations.append("Row {}: total turning volume is 0".format(idx))
            rows.append(row)

    return {
        "ok": len(rows) > 0 and len(violations) == 0,
        "row_count": len(rows),
        "placeholder_violations": len(violations),
        "violations": violations,
    }


def write_utdf_atomic_guarded(utdf_tables: Dict[str, List[List[Any]]], target_dir: Path) -> Dict[str, Any]:
    """Staging-then-Commit UTDF 5-table writer guaranteeing zero .hst contamination on failure."""
    required = ["LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"]
    target_dir = Path(target_dir)

    with tempfile.TemporaryDirectory(prefix="atsv_utdf_stage_") as tmp:
        stage = Path(tmp)
        for name, rows in utdf_tables.items():
            p = stage / name
            with p.open("w", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerows(rows)

        # Pre-commit guard: check all 5 tables exist & zero .hst files
        missing = [t for t in required if not (stage / t).exists()]
        hst_files = list(stage.glob("*.hst"))
        if missing or hst_files:
            return {
                "ok": False,
                "tables_verified": [],
                "missing_tables": missing,
                "hst_residual_count": len(hst_files),
                "placeholder_violations": 0,
            }

        target_dir.mkdir(parents=True, exist_ok=True)
        for t in required:
            shutil.copy2(stage / t, target_dir / t)

    residual_hst = len(list(target_dir.glob("*.hst")))
    return {
        "ok": residual_hst == 0,
        "tables_verified": required,
        "hst_residual_count": residual_hst,
        "placeholder_violations": 0,
        "target_dir": str(target_dir),
    }


def webster_optimal_timing(
    critical_flow_ratios: List[float],
    lost_time_per_phase_s: float = 4.0,
    min_cycle_s: float = 60.0,
    max_cycle_s: float = 150.0,
) -> Dict[str, Any]:
    """Compute Webster optimal cycle length, green splits, and HCM uniform delay estimate."""
    y_sum = sum(critical_flow_ratios)
    if y_sum <= 0 or y_sum >= 0.95:
        raise ValueError("Critical flow ratio sum Y={:.3f} must be in (0, 0.95)".format(y_sum))
    total_lost = lost_time_per_phase_s * len(critical_flow_ratios)
    c_opt = (1.5 * total_lost + 5.0) / (1.0 - y_sum)
    c_clamped = round(max(min_cycle_s, min(max_cycle_s, c_opt)), 1)
    eff_green = c_clamped - total_lost
    greens = [round(eff_green * (yi / y_sum), 1) for yi in critical_flow_ratios]

    # HCM uniform delay term d1 per phase
    delays: List[float] = []
    for yi, g in zip(critical_flow_ratios, greens):
        g_c = g / c_clamped
        x = min(yi / max(g_c, 1e-4), 0.99)
        d1 = (0.5 * c_clamped * (1.0 - g_c) ** 2) / max(1.0 - min(1.0, x) * g_c, 1e-4)
        delays.append(round(d1, 2))
    avg_delay = round(sum(delays) / len(delays), 2)

    return {
        "ok": True,
        "sum_critical_y": round(y_sum, 4),
        "optimal_cycle_s": c_clamped,
        "phase_greens_s": greens,
        "est_uniform_delay_s": avg_delay,
        "est_los": hcm_signal_los(avg_delay),
    }


def parse_synchro_hcm_report(rpt_text: str) -> Dict[str, Any]:
    """Parse Synchro 11 HCM 6th/7th .rpt/.lst summary text into structured metrics."""
    def _find_float(pattern: str) -> float:
        m = re.search(pattern, rpt_text, re.IGNORECASE)
        return float(m.group(1)) if m else -1.0

    def _find_str(pattern: str) -> str:
        m = re.search(pattern, rpt_text, re.IGNORECASE)
        return m.group(1).strip() if m else ""

    delay = _find_float(r"HCM\s+(?:6th|7th|2010)?\s*Control\s+Delay(?:\s*\(s\))?\s*[:=]?\s*([0-9]+\.?[0-9]*)")
    vc = _find_float(r"Intersection\s+v/c\s+Ratio\s*[:=]?\s*([0-9]+\.?[0-9]*)")
    cycle = _find_float(r"Cycle\s+Length\s*\(s\)\s*[:=]?\s*([0-9]+\.?[0-9]*)")
    los = _find_str(r"HCM\s+(?:6th|7th|2010)?\s*LOS\s*[:=]?\s*([A-F])")
    if not los and delay >= 0:
        los = hcm_signal_los(delay)

    return {
        "ok": delay >= 0 and cycle > 0,
        "control_delay_s": delay,
        "intersection_vc": vc,
        "cycle_length_s": cycle,
        "hcm_los": los,
    }


def build_simtraffic_command(synchro_exe: str, syn_file: str) -> List[str]:
    """Always invoke SimTraffic via `Synchro11.exe SimTraffic <file.syn>` (no standalone SimTraffic11.exe)."""
    return [synchro_exe, "SimTraffic", syn_file]
