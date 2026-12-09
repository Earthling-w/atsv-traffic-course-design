#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Precision VISSIM: Float-Normalized timeInt (N-11), Positive Seed Expectation (N-04) & Contiguous Seed IDs (S1-21)."""

from __future__ import annotations

import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Tuple


NET_TABLE = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"


def _normalize_timeint_key(raw_ti: str) -> Tuple[float, ...]:
    """Fix N-11: normalize '1 0' and '1.0 0.0' to identical float tuple (1.0, 0.0)."""
    parts = str(raw_ti or "1 0").strip().split()
    out: List[float] = []
    for p in parts:
        try:
            out.append(round(float(p), 4))
        except ValueError:
            out.append(-1.0)
    return tuple(out)


def inspect_inpx_v135(inpx_path: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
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
    profile: List[Tuple[Tuple[float, ...], float]] = []
    for vi in root.findall(".//vehicleInputs/vehicleInput"):
        for v in vi.findall("./timeIntVehVols/timeIntervalVehVolume"):
            key = _normalize_timeint_key(v.attrib.get("timeInt", "1 0"))
            vol = round(float(v.attrib.get("volume", "0")), 3)
            # Ignore redundant explicit zero-volume padding intervals when comparing equivalent demand
            if vol > 0.0:
                profile.append((key, vol))
    profile.sort()
    rate_sum = round(sum(vol for _, vol in profile), 2)
    period_ok = 0.0 < period <= max_period_s
    return {"ok": period_ok and rate_sum > 0.0, "sim_period_s": period, "within_600s_limit": period_ok, "demand_rate_sum_veh_h": rate_sum, "profile": profile}


def verify_equal_demand_v135(base_inpx: Path, opt_inpx: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
    b = inspect_inpx_v135(base_inpx, max_period_s=max_period_s)
    o = inspect_inpx_v135(opt_inpx, max_period_s=max_period_s)
    if not b["ok"] or not o["ok"]:
        return {"ok": False, "error_code": b.get("error_code") or o.get("error_code") or "ATSV-VIS-LIMIT"}
    same = b["profile"] == o["profile"]
    return {
        "ok": same,
        "error_code": None if same else "ATSV-VIS-DEMAND-PROFILE-MISMATCH",
        "guard_vis_001_pass": b["within_600s_limit"] and o["within_600s_limit"],
        "guard_vis_002_pass": same,
    }


def verify_sqlite_watchdog_v135(
    results_dir: Path,
    expected_seeds: int = 3,
    queue_table: str = "QUEUECOUNTER_EvaluationTimeInterval",
    require_contiguous_ids: bool = True,
) -> Dict[str, Any]:
    """Fixes N-04 (expected_seeds <= 0 rejected) and S1-21 (1/2/4.db gap caught by contiguous check)."""
    if not isinstance(expected_seeds, int) or expected_seeds <= 0:
        return {"ok": False, "error_code": "ATSV-VIS-SEED-EXPECTATION-INVALID", "expected_seeds": expected_seeds}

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

    if len(invalid_dbs) > 0 or len(valid_dbs) != expected_seeds:
        return {
            "ok": False, "error_code": "ATSV-VIS-SEED-COUNT-MISMATCH",
            "expected_seeds": expected_seeds, "valid_db_count": len(valid_dbs),
            "valid_dbs": valid_dbs, "invalid_dbs": invalid_dbs,
        }

    expected_names = ["{}.db".format(i) for i in range(1, expected_seeds + 1)]
    if require_contiguous_ids and sorted(valid_dbs) != sorted(expected_names):
        return {
            "ok": False, "error_code": "ATSV-VIS-SEED-SEQUENCE-GAP",
            "expected_names": expected_names, "actual_names": sorted(valid_dbs),
        }

    return {"ok": True, "error_code": None, "expected_seeds": expected_seeds, "valid_db_count": len(valid_dbs), "valid_dbs": sorted(valid_dbs)}
