# -*- coding: utf-8 -*-
"""VISSIM 2026 dual MOVEMENT table extractor (main table + vehicle-class table).

The v1.01 single-table path stopped at ``MOVEMENT_EvaluationTimeInterval`` and never
queried ``MOVEMENT_EvaluationTimeIntervalClass``. In the PTV VISSIM 2026 SQLite archive
the two tables split the work:

* ``MOVEMENT_EvaluationTimeInterval`` holds the class-independent queue metrics
  (``QLEN``, ``QLENMAX``, in metres under ``unitLenShort = METERS``);
* ``MOVEMENT_EvaluationTimeIntervalClass`` holds the per-vehicle-class metrics
  (``VEHS``, ``VEHDELAY``, ``STOPDELAY``, ``STOPS``) and must be filtered with
  ``WHERE ARG_VEHICLECLASS='ALL'`` so the three real classes are not double-counted.

This module queries both, reports the full column list and the non-null counts of each
delay column, and never raises when the archive genuinely carries no values: a table can
exist with all rows present while ``VEHDELAY`` stays NULL, which is an archive fact and
not an extraction error.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

MAIN_TABLE = "MOVEMENT_EvaluationTimeInterval"
CLASS_TABLE = "MOVEMENT_EvaluationTimeIntervalClass"


def _columns(conn: sqlite3.Connection, table: str) -> List[str]:
    return [r[1] for r in conn.execute('PRAGMA table_info("%s")' % table).fetchall()]


def inspect_single_vissim_db_movement_tables(db_path: Path) -> Dict[str, Any]:
    """Query both the main and the vehicle-class MOVEMENT tables of one .db archive."""
    db_path = Path(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        res: Dict[str, Any] = {
            "db": str(db_path),
            "db_name": db_path.name,
            "main_table": None,
            "class_table": None,
        }

        # 1) Main table: class-independent queue length in metres.
        if MAIN_TABLE in tables:
            cols = _columns(conn, MAIN_TABLE)
            rows = int(conn.execute('SELECT COUNT(*) FROM "%s"' % MAIN_TABLE).fetchone()[0])
            avg_qlen = peak_qlenmax = None
            if rows and "QLEN" in cols:
                v = conn.execute(
                    'SELECT AVG(QLEN) FROM "%s" WHERE QLEN IS NOT NULL' % MAIN_TABLE).fetchone()[0]
                avg_qlen = round(float(v), 4) if v is not None else None
            if rows and "QLENMAX" in cols:
                v = conn.execute(
                    'SELECT MAX(QLENMAX) FROM "%s" WHERE QLENMAX IS NOT NULL' % MAIN_TABLE).fetchone()[0]
                peak_qlenmax = round(float(v), 3) if v is not None else None
            nonzero = 0
            if rows and "QLEN" in cols:
                nonzero = int(conn.execute(
                    'SELECT COUNT(*) FROM "%s" WHERE QLEN > 0' % MAIN_TABLE).fetchone()[0])
            res["main_table"] = {
                "name": MAIN_TABLE,
                "columns": cols,
                "row_count": rows,
                "qlen_nonzero_rows": nonzero,
                "avg_qlen_m": avg_qlen,
                "peak_qlenmax_m": peak_qlenmax,
            }

        # 2) Class table: everything that is counted per vehicle class.
        if CLASS_TABLE in tables:
            cols = _columns(conn, CLASS_TABLE)
            where = "WHERE ARG_VEHICLECLASS='ALL'" if "ARG_VEHICLECLASS" in cols else ""
            rows_all = int(conn.execute(
                'SELECT COUNT(*) FROM "%s" %s' % (CLASS_TABLE, where)).fetchone()[0])

            def _non_null(col: str) -> int:
                if not rows_all or col not in cols:
                    return 0
                clause = (where + " AND " if where else "WHERE ") + "%s IS NOT NULL" % col
                return int(conn.execute(
                    'SELECT COUNT(*) FROM "%s" %s' % (CLASS_TABLE, clause)).fetchone()[0])

            def _agg(col: str, fn: str = "AVG") -> Optional[float]:
                if not rows_all or col not in cols or not _non_null(col):
                    return None
                clause = (where + " AND " if where else "WHERE ") + "%s IS NOT NULL" % col
                v = conn.execute(
                    'SELECT %s(%s) FROM "%s" %s' % (fn, col, CLASS_TABLE, clause)).fetchone()[0]
                return round(float(v), 3) if v is not None else None

            per_class: List[Dict[str, Any]] = []
            if "ARG_VEHICLECLASS" in cols:
                for cls, n, nn_delay, sum_vehs in conn.execute(
                        'SELECT ARG_VEHICLECLASS, COUNT(*), COUNT(VEHDELAY), '
                        'COALESCE(SUM(VEHS), 0) FROM "%s" GROUP BY ARG_VEHICLECLASS '
                        'ORDER BY ARG_VEHICLECLASS' % CLASS_TABLE):
                    per_class.append({
                        "vehicle_class": cls,
                        "rows": int(n),
                        "vehdelay_non_null": int(nn_delay),
                        "vehs_sum": round(float(sum_vehs), 3),
                    })

            res["class_table"] = {
                "name": CLASS_TABLE,
                "columns": cols,
                "row_count_all_class": rows_all,
                "vehdelay_non_null": _non_null("VEHDELAY"),
                "stopdelay_non_null": _non_null("STOPDELAY"),
                "vehs_non_null": _non_null("VEHS"),
                "stops_non_null": _non_null("STOPS"),
                "avg_vehdelay_s": _agg("VEHDELAY", "AVG"),
                "avg_stopdelay_s": _agg("STOPDELAY", "AVG"),
                "total_vehs": _agg("VEHS", "SUM"),
                "avg_stops": _agg("STOPS", "AVG"),
                "per_class": per_class,
            }
        return res
    finally:
        conn.close()


def aggregate_dual_movement_runs(base_dbs: List[Path], opt_dbs: List[Path]) -> Dict[str, Any]:
    """Aggregate the dual MOVEMENT metrics across 3 BASE and 3 OPT archives."""
    b_runs = [inspect_single_vissim_db_movement_tables(Path(p)) for p in base_dbs]
    o_runs = [inspect_single_vissim_db_movement_tables(Path(p)) for p in opt_dbs]

    def _mean(runs: List[Dict[str, Any]], section: str, key: str) -> Optional[float]:
        vals = [float(r[section][key]) for r in runs
                if r.get(section) and r[section].get(key) is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    def _sum(runs: List[Dict[str, Any]], section: str, key: str) -> Optional[float]:
        vals = [float(r[section][key]) for r in runs
                if r.get(section) and r[section].get(key) is not None]
        return round(sum(vals), 4) if vals else None

    b_delay = _mean(b_runs, "class_table", "avg_vehdelay_s")
    o_delay = _mean(o_runs, "class_table", "avg_vehdelay_s")
    b_qlen = _mean(b_runs, "main_table", "avg_qlen_m")
    o_qlen = _mean(o_runs, "main_table", "avg_qlen_m")
    b_vehs = _mean(b_runs, "class_table", "total_vehs")
    o_vehs = _mean(o_runs, "class_table", "total_vehs")
    b_qmax = max([r["main_table"]["peak_qlenmax_m"] for r in b_runs
                  if r.get("main_table") and r["main_table"].get("peak_qlenmax_m") is not None] or [0.0])
    o_qmax = max([r["main_table"]["peak_qlenmax_m"] for r in o_runs
                  if r.get("main_table") and r["main_table"].get("peak_qlenmax_m") is not None] or [0.0])

    b_rows = _sum(b_runs, "class_table", "row_count_all_class")
    o_rows = _sum(o_runs, "class_table", "row_count_all_class")

    return {
        "has_class_vehdelay": b_delay is not None and o_delay is not None,
        "class_table_queried": all(bool(r.get("class_table")) for r in b_runs + o_runs),
        "summary": {
            "node_avg_vehdelay_s": {"base": b_delay, "opt": o_delay},
            "node_total_vehs": {"base": b_vehs, "opt": o_vehs},
            "node_avg_qlen_m": {"base": b_qlen, "opt": o_qlen},
            "node_peak_qlenmax_m": {"base": round(b_qmax, 3), "opt": round(o_qmax, 3)},
            "movement_class_rows_total": {"base": b_rows, "opt": o_rows},
        },
        "base_runs": b_runs,
        "opt_runs": o_runs,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract BOTH MOVEMENT main and vehicle-class tables from VISSIM .db files.")
    parser.add_argument("--base-dbs", nargs="+", required=True)
    parser.add_argument("--opt-dbs", nargs="+", required=True)
    parser.add_argument("--out-json", type=str)
    args = parser.parse_args(argv)

    res = aggregate_dual_movement_runs([Path(p) for p in args.base_dbs],
                                      [Path(p) for p in args.opt_dbs])
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(txt, encoding="utf-8")
    print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
