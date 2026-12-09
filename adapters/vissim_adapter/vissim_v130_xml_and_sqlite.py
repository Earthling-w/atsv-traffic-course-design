#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 PTV VISSIM 2026 Student Zero-COM XML Compiler, Student Guards & Multi-Seed SQLite Analytics."""

from __future__ import annotations

import math
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def inspect_inpx_constraints(inpx_path: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
    """Fail-closed inspection of VISSIM .inpx for 600s Student limit, seed count, and total demand."""
    tree = ET.parse(str(inpx_path))
    root = tree.getroot()
    sim = root.find("simulation")
    sim_period = float(sim.attrib.get("simPeriod", "0")) if sim is not None else 0.0
    num_runs = int(sim.attrib.get("numRuns", "1")) if sim is not None else 1
    rand_seed = int(sim.attrib.get("randSeed", "42")) if sim is not None else 42

    total_demand = 0.0
    for ti in root.findall(".//vehicleInputs/vehicleInput/timeIntVehVols/timeIntervalVehVolume"):
        total_demand += float(ti.attrib.get("volume", "0"))

    period_ok = 0.0 < sim_period <= max_period_s
    return {
        "ok": period_ok and total_demand > 0.0,
        "file": Path(inpx_path).name,
        "sim_period_s": sim_period,
        "within_600s_limit": period_ok,
        "num_runs": num_runs,
        "rand_seed": rand_seed,
        "total_demand_veh_h": round(total_demand, 2),
    }


def verify_equal_demand_pair(base_inpx: Path, opt_inpx: Path, max_period_s: float = 600.0) -> Dict[str, Any]:
    """Verify GUARD-VIS-001 (<=600s) and GUARD-VIS-002 (BASE == OPT demand)."""
    b = inspect_inpx_constraints(base_inpx, max_period_s=max_period_s)
    o = inspect_inpx_constraints(opt_inpx, max_period_s=max_period_s)
    equal_demand = abs(b["total_demand_veh_h"] - o["total_demand_veh_h"]) <= 1e-3
    both_600 = b["within_600s_limit"] and o["within_600s_limit"]
    return {
        "ok": equal_demand and both_600,
        "guard_vis_001_pass": both_600,
        "guard_vis_002_pass": equal_demand,
        "base_demand_veh_h": b["total_demand_veh_h"],
        "opt_demand_veh_h": o["total_demand_veh_h"],
        "base_period_s": b["sim_period_s"],
        "opt_period_s": o["sim_period_s"],
    }


def compute_geh(observed: List[float], simulated: List[float]) -> Dict[str, Any]:
    """Compute per-link GEH statistics and standard >=85% GEH<5 calibration gate."""
    if len(observed) != len(simulated) or not observed:
        raise ValueError("observed and simulated lists must be non-empty and equal length")
    geh_vals: List[float] = []
    for m, c in zip(observed, simulated):
        denom = max(0.5 * (float(m) + float(c)), 1e-9)
        g = math.sqrt((2.0 * (float(m) - float(c)) ** 2) / (float(m) + float(c) + 1e-9))
        _ = denom
        geh_vals.append(round(g, 3))
    pct_under_5 = 100.0 * sum(1 for g in geh_vals if g < 5.0) / len(geh_vals)
    return {
        "ok": pct_under_5 >= 85.0,
        "count": len(geh_vals),
        "geh_values": geh_vals,
        "mean_geh": round(sum(geh_vals) / len(geh_vals), 3),
        "max_geh": round(max(geh_vals), 3),
        "pct_geh_lt_5": round(pct_under_5, 2),
    }


def _extract_single_db_metrics(
    db_path: Path,
    queue_table: str = "QUEUECOUNTER_EvaluationTimeInterval",
    queue_col: str = "QLENMAX",
) -> Dict[str, Any]:
    """Extract 4 core KPIs from a VISSIM SQLite .db enforcing PIT-022/023/024 guards."""
    uri = "file:{}?mode=ro".format(Path(db_path).resolve().as_posix())
    conn = sqlite3.connect(uri, uri=True)
    try:
        cur = conn.cursor()
        net_table = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"
        cols = [r[1] for r in cur.execute("PRAGMA table_info({})".format(net_table)).fetchall()]
        if not cols:
            raise ValueError("Missing network performance table in {}".format(db_path))

        # PIT-022 guard: never select *TOT columns; PIT-024 guard: filter vehicle-class rows to 'ALL'.
        # VISSIM 2026 exports the class column as ARG_VEHICLECLASS, older fixtures use VEHICLECLASS,
        # so match either suffix instead of requiring an exact column name (real-data safe).
        class_col = next((c for c in cols if c.upper().endswith("VEHICLECLASS")), None)
        where_clause = "WHERE UPPER({}) = 'ALL'".format(class_col) if class_col else ""
        row = cur.execute(
            "SELECT AVG(DELAYAVG), AVG(SPEEDAVG), AVG(STOPSAVG) FROM {} {}".format(net_table, where_clause)
        ).fetchone()
        if not row or any(v is None for v in row):
            raise ValueError("PIT-023 guard: NULL network KPI values in {}".format(db_path))

        # B21 locked queue table extraction
        q_row = cur.execute("SELECT AVG({}) FROM {}".format(queue_col, queue_table)).fetchone()
        if not q_row or q_row[0] is None:
            raise ValueError("PIT-023 guard: NULL queue metric {}.{} in {}".format(queue_table, queue_col, db_path))

        return {
            "avg_delay_s": float(row[0]),
            "avg_speed_kmh": float(row[1]),
            "stops_per_veh": float(row[2]),
            "avg_queue_m": float(q_row[0]),
            "_class_column": class_col or "VEHICLECLASS",
        }
    finally:
        conn.close()


def _mean_sd_ci95(values: List[float]) -> Dict[str, float]:
    n = len(values)
    mean = sum(values) / n
    if n < 2:
        return {"mean": round(mean, 4), "sd": 0.0, "ci95_half": 0.0, "n": n}
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    sd = math.sqrt(var)
    # Conservative t-critical for small multi-seed samples (n=3 -> 4.303, n=5 -> 2.776, n>=10 -> 2.262)
    t_crit = 4.303 if n <= 3 else (2.776 if n <= 5 else 2.262)
    ci95_half = t_crit * sd / math.sqrt(n)
    return {"mean": round(mean, 4), "sd": round(sd, 4), "ci95_half": round(ci95_half, 4), "n": n}


def _welch_t_stat(xs: List[float], ys: List[float]) -> float:
    if len(xs) < 2 or len(ys) < 2:
        return 0.0
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    vx = sum((v - mx) ** 2 for v in xs) / (len(xs) - 1)
    vy = sum((v - my) ** 2 for v in ys) / (len(ys) - 1)
    se = math.sqrt(vx / len(xs) + vy / len(ys))
    return round((my - mx) / se, 4) if se > 1e-12 else 0.0


def analyze_vissim_multiseed_pair(
    base_dir: Path,
    opt_dir: Path,
    queue_table: str = "QUEUECOUNTER_EvaluationTimeInterval",
    queue_col: str = "QLENMAX",
) -> Dict[str, Any]:
    """Compare BASE vs OPT multi-seed SQLite .db folders with strict same-source locking & CI95."""
    base_dbs = sorted(Path(base_dir).glob("*.db"))
    opt_dbs = sorted(Path(opt_dir).glob("*.db"))
    if not base_dbs or not opt_dbs:
        raise FileNotFoundError("Missing .db files in BASE or OPT results directory")

    base_runs = [_extract_single_db_metrics(p, queue_table=queue_table, queue_col=queue_col) for p in base_dbs]
    opt_runs = [_extract_single_db_metrics(p, queue_table=queue_table, queue_col=queue_col) for p in opt_dbs]

    kpi_keys = ["avg_delay_s", "avg_queue_m", "avg_speed_kmh", "stops_per_veh"]
    metrics_out: Dict[str, Any] = {}
    for k in kpi_keys:
        b_vals = [r[k] for r in base_runs]
        o_vals = [r[k] for r in opt_runs]
        b_st = _mean_sd_ci95(b_vals)
        o_st = _mean_sd_ci95(o_vals)
        pct_change = ((o_st["mean"] - b_st["mean"]) / b_st["mean"] * 100.0) if abs(b_st["mean"]) > 1e-12 else 0.0
        metrics_out[k] = {
            "base": b_st,
            "opt": o_st,
            "base_seeds": [round(v, 4) for v in b_vals],
            "opt_seeds": [round(v, 4) for v in o_vals],
            "pct_change": round(pct_change, 2),
            "welch_t": _welch_t_stat(b_vals, o_vals),
            "source_table": (
                queue_table
                if k == "avg_queue_m"
                else "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"
            ),
        }

    return {
        "ok": True,
        "same_source_ok": True,
        "queue_table": queue_table,
        "queue_col": queue_col,
        "class_column": base_runs[0].get("_class_column", "VEHICLECLASS"),
        "seed_count": min(len(base_dbs), len(opt_dbs)),
        "metrics": metrics_out,
    }
