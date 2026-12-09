#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Safe VISSIM 2026: Per-Interval Demand Profile Matching (S1-19) & Strict Seed Count (S1-21)."""

from __future__ import annotations

import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Tuple


NET_TABLE = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"


def inspect_inpx_profile_v134(inpx_path: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
    """Fix S1-19: extract exact per-interval (timeInt, volume) tuples, not just interval key names."""
    inpx_path = Path(inpx_path)
    if not inpx_path.exists():
        return {"ok": False, "error_code": "ATSV-VIS-MISSING-INPX"}
    try:
        tree = ET.parse(str(inpx_path))
    except ET.ParseError as exc:
        return {"ok": False, "error_code": "ATSV-VIS-XML-PARSE", "detail": str(exc)}

    root = tree.getroot()
    sim = root.find("simulation")
    period = float(sim.attrib.get("simPeriod", "0")) if sim is not None else 0.0
    profile: List[Tuple[str, float]] = []
    for vi in root.findall(".//vehicleInputs/vehicleInput"):
        for v in vi.findall("./timeIntVehVols/timeIntervalVehVolume"):
            ti = str(v.attrib.get("timeInt", "1 0")).strip()
            vol = round(float(v.attrib.get("volume", "0")), 3)
            profile.append((ti, vol))
    profile.sort()
    rate_sum = round(sum(vol for _, vol in profile), 2)
    period_ok = 0.0 < period <= max_period_s
    return {
        "ok": period_ok and rate_sum > 0.0,
        "sim_period_s": period,
        "within_600s_limit": period_ok,
        "demand_rate_sum_veh_h": rate_sum,
        "interval_volume_profile": profile,
    }


def verify_equal_demand_v134(base_inpx: Path, opt_inpx: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
    """Fix S1-19: flipped interval distributions [(1 0, 3600), (300 600, 0)] vs [(1 0, 0), (300 600, 3600)] are BLOCKED."""
    b = inspect_inpx_profile_v134(base_inpx, max_period_s=max_period_s)
    o = inspect_inpx_profile_v134(opt_inpx, max_period_s=max_period_s)
    if not b["ok"] or not o["ok"]:
        return {"ok": False, "error_code": b.get("error_code") or o.get("error_code") or "ATSV-VIS-LIMIT"}
    same_profile = b["interval_volume_profile"] == o["interval_volume_profile"]
    return {
        "ok": same_profile,
        "error_code": None if same_profile else "ATSV-VIS-DEMAND-PROFILE-MISMATCH",
        "guard_vis_001_pass": b["within_600s_limit"] and o["within_600s_limit"],
        "guard_vis_002_pass": same_profile,
        "base_profile": b["interval_volume_profile"],
        "opt_profile": o["interval_volume_profile"],
    }


def verify_sqlite_watchdog_strict_v134(
    results_dir: Path,
    expected_seeds: int = 3,
    queue_table: str = "QUEUECOUNTER_EvaluationTimeInterval",
) -> Dict[str, Any]:
    """Fix S1-21: require strict equality len(valid_dbs) == expected_seeds (blocks stale 4.db!)."""
    results_dir = Path(results_dir)
    valid_dbs: List[str] = []
    invalid_dbs: List[Dict[str, str]] = []
    for p in sorted(results_dir.glob("*.db")):
        try:
            conn = sqlite3.connect("file:{}?mode=ro".format(p.resolve().as_posix()), uri=True)
            try:
                cur = conn.cursor()
                chk = cur.execute("PRAGMA quick_check").fetchone()
                if not chk or str(chk[0]).lower() != "ok":
                    invalid_dbs.append({"file": p.name, "reason": "integrity_failed"})
                    continue
                n1 = cur.execute("SELECT COUNT(*) FROM {}".format(NET_TABLE)).fetchone()[0]
                n2 = cur.execute("SELECT COUNT(*) FROM {}".format(queue_table)).fetchone()[0]
                if n1 > 0 and n2 > 0:
                    valid_dbs.append(p.name)
                else:
                    invalid_dbs.append({"file": p.name, "reason": "empty_tables"})
            finally:
                conn.close()
        except Exception as exc:
            invalid_dbs.append({"file": p.name, "reason": str(exc)})

    exact_match = len(valid_dbs) == expected_seeds and len(invalid_dbs) == 0
    return {
        "ok": exact_match,
        "error_code": None if exact_match else "ATSV-VIS-SEED-COUNT-MISMATCH",
        "expected_seeds": expected_seeds,
        "valid_db_count": len(valid_dbs),
        "valid_dbs": valid_dbs,
        "invalid_dbs": invalid_dbs,
    }
