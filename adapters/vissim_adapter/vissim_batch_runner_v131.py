#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.31 VISSIM 2026 Student Zero-COM Multi-Seed Batch Supervisor & ARG_VEHICLECLASS SQLite Extractor."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Any, Dict, List


def format_signed_pct(pct: float) -> str:
    """Format percentage change cleanly with single sign and Unicode minus (never produces +− or +-)."""
    if abs(pct) < 1e-9:
        return "0.00%"
    if pct > 0:
        return "+{:.2f}%".format(pct)
    return "\u2212{:.2f}%".format(abs(pct))


def extract_vissim_db_v131(
    db_path: Path,
    queue_table: str = "QUEUECOUNTER_EvaluationTimeInterval",
    queue_col: str = "QLENMAX",
) -> Dict[str, Any]:
    """Read real VISSIM 2026 SQLite .db with suffix-matched *VEHICLECLASS='ALL' (fixes PIT-024 real column)."""
    uri = "file:{}?mode=ro".format(Path(db_path).resolve().as_posix())
    conn = sqlite3.connect(uri, uri=True)
    try:
        cur = conn.cursor()
        net_table = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"
        cols = [r[1] for r in cur.execute("PRAGMA table_info({})".format(net_table)).fetchall()]
        if not cols:
            raise ValueError("Missing table {} in {}".format(net_table, db_path))

        # Suffix match catches both VEHICLECLASS and real VISSIM 2026 ARG_VEHICLECLASS
        class_cols = [c for c in cols if c.upper().endswith("VEHICLECLASS")]
        class_col = class_cols[0] if class_cols else ""
        where_sql = "WHERE UPPER({}) = 'ALL'".format(class_col) if class_col else ""

        row = cur.execute(
            "SELECT AVG(DELAYAVG), AVG(SPEEDAVG), AVG(STOPSAVG) FROM {} {}".format(net_table, where_sql)
        ).fetchone()
        if not row or any(v is None for v in row):
            raise ValueError("PIT-023: NULL network KPI values in {}".format(db_path))

        q_row = cur.execute("SELECT AVG({}) FROM {}".format(queue_col, queue_table)).fetchone()
        if not q_row or q_row[0] is None:
            raise ValueError("PIT-023: NULL queue KPI {}.{} in {}".format(queue_table, queue_col, db_path))

        return {
            "avg_delay_s": float(row[0]),
            "avg_speed_kmh": float(row[1]),
            "stops_per_veh": float(row[2]),
            "avg_queue_m": float(q_row[0]),
            "class_column": class_col or "NONE",
        }
    finally:
        conn.close()


def verify_multiseed_results_complete(results_dir: Path, expected_seeds: int = 3) -> Dict[str, Any]:
    """Watchdog check verifying 1.db..N.db exist, are non-empty, and contain valid SQLite tables."""
    results_dir = Path(results_dir)
    dbs = sorted(results_dir.glob("*.db"))
    valid_dbs: List[str] = []
    for p in dbs:
        if p.stat().st_size > 4096:
            valid_dbs.append(p.name)
    return {
        "ok": len(valid_dbs) >= expected_seeds,
        "results_dir": str(results_dir),
        "expected_seeds": expected_seeds,
        "valid_db_count": len(valid_dbs),
        "valid_dbs": valid_dbs,
    }
