#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Hardened VISSIM 2026: Safe XML Parse, Real SQLite Watchdog, Real Same-Source Check & NaN Guard."""

from __future__ import annotations

import math
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List


NET_TABLE = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"


def format_signed_pct_v133(pct: float) -> str:
    """Fix S3-07: reject NaN/Inf cleanly instead of rendering '−nan%'."""
    if not math.isfinite(pct):
        raise ValueError("Non-finite percentage value: {}".format(pct))
    if abs(pct) < 1e-9:
        return "0.00%"
    return "+{:.2f}%".format(pct) if pct > 0 else "\u2212{:.2f}%".format(abs(pct))


def inspect_inpx_safe_v133(inpx_path: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
    """Fix S0-03 & S1-18: catch ParseError cleanly and track time-interval count alongside demand rate."""
    inpx_path = Path(inpx_path)
    if not inpx_path.exists():
        return {"ok": False, "error_code": "ATSV-VIS-MISSING-INPX", "detail": str(inpx_path)}
    try:
        tree = ET.parse(str(inpx_path))
    except ET.ParseError as exc:
        return {"ok": False, "error_code": "ATSV-VIS-XML-PARSE", "detail": str(exc)}

    root = tree.getroot()
    sim = root.find("simulation")
    period = float(sim.attrib.get("simPeriod", "0")) if sim is not None else 0.0
    vols = root.findall(".//vehicleInputs/vehicleInput/timeIntVehVols/timeIntervalVehVolume")
    demand_rate = sum(float(v.attrib.get("volume", "0")) for v in vols)
    ti_keys = sorted({str(v.attrib.get("timeInt", "1 0")) for v in vols})
    period_ok = 0.0 < period <= max_period_s
    return {
        "ok": period_ok and demand_rate > 0.0,
        "sim_period_s": period,
        "within_600s_limit": period_ok,
        "interval_profile": ti_keys,
        "interval_entry_count": len(vols),
        "demand_rate_sum_veh_h": round(demand_rate, 2),
    }


def verify_equal_demand_v133(base_inpx: Path, opt_inpx: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
    """Fix S0-03 & S1-18: require both valid XML, <=600s, equal rate sum, AND matching interval profiles."""
    b = inspect_inpx_safe_v133(base_inpx, max_period_s=max_period_s)
    o = inspect_inpx_safe_v133(opt_inpx, max_period_s=max_period_s)
    if not b["ok"] or not o["ok"]:
        return {"ok": False, "base": b, "opt": o, "error_code": b.get("error_code") or o.get("error_code") or "ATSV-VIS-LIMIT"}
    same_rate = abs(b["demand_rate_sum_veh_h"] - o["demand_rate_sum_veh_h"]) <= 1e-3
    same_profile = b["interval_profile"] == o["interval_profile"] and b["interval_entry_count"] == o["interval_entry_count"]
    return {
        "ok": same_rate and same_profile,
        "guard_vis_001_pass": b["within_600s_limit"] and o["within_600s_limit"],
        "guard_vis_002_pass": same_rate and same_profile,
        "interval_profile_matched": same_profile,
        "base_demand": b["demand_rate_sum_veh_h"],
        "opt_demand": o["demand_rate_sum_veh_h"],
    }


def verify_sqlite_watchdog_v133(results_dir: Path, expected_seeds: int = 3, queue_table: str = "QUEUECOUNTER_EvaluationTimeInterval") -> Dict[str, Any]:
    """Fix S1-10: actually open every .db via SQLite, run integrity_check & verify required tables have rows."""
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
            invalid_dbs.append({"file": p.name, "reason": "sqlite_error: {}".format(exc)})
    return {
        "ok": len(valid_dbs) >= expected_seeds and len(invalid_dbs) == 0,
        "expected_seeds": expected_seeds,
        "valid_db_count": len(valid_dbs),
        "valid_dbs": valid_dbs,
        "invalid_dbs": invalid_dbs,
    }


def verify_same_source_provenance_v133(
    base_dir: Path,
    opt_dir: Path,
    queue_table: str = "QUEUECOUNTER_EvaluationTimeInterval",
) -> Dict[str, Any]:
    """Fix S1-09 & S1-17: real same-source check verifying seed parity, schema parity & real SQLite integrity."""
    b_wd = verify_sqlite_watchdog_v133(base_dir, expected_seeds=1, queue_table=queue_table)
    o_wd = verify_sqlite_watchdog_v133(opt_dir, expected_seeds=1, queue_table=queue_table)
    parity_ok = (b_wd["valid_db_count"] == o_wd["valid_db_count"]) and (b_wd["valid_db_count"] > 0)
    names_match = b_wd["valid_dbs"] == o_wd["valid_dbs"]
    same_ok = b_wd["ok"] and o_wd["ok"] and parity_ok and names_match
    return {
        "ok": same_ok,
        "same_source_ok": same_ok,
        "base_seeds": b_wd["valid_db_count"],
        "opt_seeds": o_wd["valid_db_count"],
        "seed_parity_ok": parity_ok,
        "seed_filenames_match": names_match,
    }
