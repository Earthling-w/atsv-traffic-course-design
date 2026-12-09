# -*- coding: utf-8 -*-
"""
presets/python/preset_vissim_sqlite_kpi.py (Python 3.8+)
ATSV v1.07 Preset: Schema-Agnostic PTV VISSIM 2026 SQLite `.db` Introspector & KPI Extractor.

Directly addresses Workbuddy finding B21:
  On this machine, VISSIM 2026 writes evaluation results to SQLite databases
  (`1.db`, `2.db`, `3.db`) inside `*.results/` rather than semicolon `.att` files.
  Because exact table/column names depend on which VISSIM evaluation checkboxes
  were enabled, this tool NEVER hardcodes guessed table names:
  1. `--inspect` dumps every table, row count, and column name from the real `.db`
     files so schema truth is verified first.
  2. Default extraction scans all numeric tables across `*.db` in `--results-dir`,
     matches delay/queue/speed/stops columns case-insensitively (or uses explicit
     `--table` / `--delay-col` / `--queue-col` / `--speed-col` / `--stops-col`),
     aggregates per seed (`.db` stem), and emits the exact KPI CSV schema expected
     by `preset_vissim_kpi_comparator.py`.

Usage:
  run_atsv.cmd presets/python/preset_vissim_sqlite_kpi.py --results-dir <HXL_Xifeng_BASE.results> --inspect
  run_atsv.cmd presets/python/preset_vissim_sqlite_kpi.py --results-dir <HXL_Xifeng_BASE.results> --out-csv output/base_kpi.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

METRIC_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "avg_delay_s": ("vehdelay", "delayavg", "delay_avg", "avg_delay", "delay"),
    "avg_queue_m": ("qlenmax", "qlen", "queue_len", "avg_queue", "queue"),
    "avg_speed_kmh": ("speedavg", "speed_avg", "avg_speed", "speed"),
    "stops_per_veh": ("stopsavg", "stops_avg", "stops_per_veh", "stops"),
}


def _list_db_files(results_dir: Path) -> List[Path]:
    if results_dir.is_file() and results_dir.suffix.lower() == ".db":
        return [results_dir]
    if not results_dir.is_dir():
        raise FileNotFoundError(f"VISSIM results directory or .db file not found: {results_dir}")
    dbs = sorted(p for p in results_dir.iterdir() if p.is_file() and p.suffix.lower() == ".db")
    if not dbs:
        dbs = sorted(results_dir.rglob("*.db"))
    return dbs


def inspect_vissim_sqlite_dir(results_dir: Path | str) -> Dict[str, Any]:
    rdir = Path(results_dir).resolve()
    dbs = _list_db_files(rdir)
    if not dbs:
        return {
            "ok": False,
            "software": "VISSIM",
            "results_dir": str(rdir),
            "db_count": 0,
            "errors": [f"No .db SQLite files found under {rdir}"],
        }

    db_schemas: List[Dict[str, Any]] = []
    for db_p in dbs:
        tables: List[Dict[str, Any]] = []
        conn = sqlite3.connect(str(db_p))
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            for (tname,) in cur.fetchall():
                if tname.startswith("sqlite_"):
                    continue
                cur.execute(f'PRAGMA table_info("{tname}")')
                cols = [row[1] for row in cur.fetchall()]
                cur.execute(f'SELECT COUNT(*) FROM "{tname}"')
                row_cnt = int(cur.fetchone()[0])
                tables.append({"table": tname, "rows": row_cnt, "columns": cols})
        finally:
            conn.close()
        db_schemas.append({"db_file": db_p.name, "table_count": len(tables), "tables": tables})

    return {
        "ok": True,
        "software": "VISSIM",
        "results_dir": str(rdir),
        "db_count": len(dbs),
        "databases": db_schemas,
    }


# VISSIM also stores *totals* per record (`DELAYTOT`, `SUMSTOPS`, `*TOT`) next to the
# per-unit averages. All four metrics here are averages / per-vehicle values, so a total
# column must never be silently reported as one of them.
_TOTAL_NAME_MARKERS: Tuple[str, ...] = ("tot",)
_TOTAL_NAME_PREFIXES: Tuple[str, ...] = ("sum", "cum")


def _is_total_column(name: str) -> bool:
    low = name.lower()
    if any(m in low for m in _TOTAL_NAME_MARKERS):
        return True
    return any(low.startswith(p) for p in _TOTAL_NAME_PREFIXES)


def _table_inventory(cur: sqlite3.Cursor) -> List[Dict[str, Any]]:
    """Every non-internal table with its column names and row count (skips empty ones later)."""
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    names = [r[0] for r in cur.fetchall() if not str(r[0]).startswith("sqlite_")]
    inv: List[Dict[str, Any]] = []
    for tname in names:
        cur.execute(f'PRAGMA table_info("{tname}")')
        cols = [r[1] for r in cur.fetchall()]
        cur.execute(f'SELECT COUNT(*) FROM "{tname}"')
        inv.append({"table": tname, "columns": cols, "rows": int(cur.fetchone()[0])})
    return inv


def _iter_metric_candidates(
    inv: List[Dict[str, Any]],
    explicit: Optional[str],
    patterns: Tuple[str, ...],
) -> List[Tuple[Dict[str, Any], str]]:
    """
    All plausible (table, column) pairs for one metric, best first.

    Ordering is *pattern-major*, not table-major: the most specific pattern (`delayavg`)
    is tried against **every** table before the generic one (`delay`). Real 2026
    `.results/1.db` makes this observable — table-major let
    `LINKEVALSEGMENT_*.DELAYTOT` (per link-segment total, 5 328 rows) beat
    `VEHICLENETWORKPERFORMANCEMEASUREMENT_*.DELAYAVG` (per-vehicle average, 4 rows),
    reporting 0.84 s instead of the true 4.57 s.

    Returns a *list* rather than a single pick because a matching column can still be
    entirely NULL (`MOVEMENT_*.VEHDELAY` is 204 rows of NULL in `vissim_models_v1_01`).
    The caller walks the list until one candidate actually yields numbers, and records
    why it fell through — silently returning an empty metric is how a report ends up
    "0 s delay" with no evidence trail.
    """
    out: List[Tuple[Dict[str, Any], str]] = []
    seen: set = set()
    if explicit:
        for t in inv:
            for c in t["columns"]:
                if c.lower() == explicit.lower():
                    out.append((t, c))
        return out
    for pat in patterns:
        for t in inv:
            if t["rows"] <= 0:
                continue
            for c in t["columns"]:
                low = c.lower()
                if pat not in low or _is_total_column(c):
                    continue
                key = (t["table"], c)
                if key in seen:
                    continue
                seen.add(key)
                out.append((t, c))
    return out


def _all_class_filter(cur: sqlite3.Cursor, table: str, columns: List[str]) -> Optional[str]:
    """
    VISSIM writes one row per `ARG_VEHICLECLASS` *plus* a network-wide `ARG_VEHICLECLASS='ALL'`
    row into the same table. Averaging them all double-counts the aggregate row, so when an
    'ALL' literal exists in a text column we restrict to it. Schema-agnostic: the column name
    is discovered, never assumed.
    """
    for c in columns:
        try:
            cur.execute(f'SELECT COUNT(*) FROM "{table}" WHERE "{c}" = ?', ("ALL",))
        except sqlite3.Error:
            continue
        if int(cur.fetchone()[0]) > 0:
            return c
    return None


def _column_mean(cur: sqlite3.Cursor, table: str, column: str, columns: List[str]) -> List[float]:
    where_col = _all_class_filter(cur, table, columns)
    sql = f'SELECT "{column}" FROM "{table}"'
    if where_col:
        sql += f' WHERE "{where_col}" = ?'
        cur.execute(sql, ("ALL",))
    else:
        cur.execute(sql)
    vals: List[float] = []
    for row in cur.fetchall():
        val = row[0]
        if val is None or val == "":
            continue
        try:
            vals.append(float(val))
        except (TypeError, ValueError):
            continue
    return vals


def _extract_metrics_from_db(
    db_path: Path,
    table_override: Optional[str] = None,
    col_overrides: Optional[Dict[str, Optional[str]]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    overrides = col_overrides or {}
    matched_sources: Dict[str, str] = {}
    means: Dict[str, List[float]] = {}
    notes: List[str] = []

    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        inv = _table_inventory(cur)
        if table_override:
            scoped = [t for t in inv if t["table"] == table_override]
            if not scoped:
                notes.append(f"{db_path.name}: table '{table_override}' not found")
            inv = scoped

        for m_key, pats in METRIC_PATTERNS.items():
            cands = _iter_metric_candidates(inv, overrides.get(m_key), pats)
            if not cands:
                if overrides.get(m_key):
                    notes.append(f"{db_path.name}: column '{overrides[m_key]}' not found for {m_key}")
                else:
                    notes.append(f"{db_path.name}: no usable column for {m_key} "
                                 f"(totals/sums are rejected — this metric is per-unit)")
                continue
            for tbl, col in cands:
                vals = _column_mean(cur, tbl["table"], col, tbl["columns"])
                if vals:
                    means[m_key] = vals
                    matched_sources[m_key] = f"{tbl['table']}.{col}"
                    break
                notes.append(f"{db_path.name}: {tbl['table']}.{col} matched but held no numeric "
                             f"value for {m_key}; fell through to the next candidate")
            else:
                notes.append(f"{db_path.name}: every candidate column for {m_key} was empty")
    finally:
        conn.close()

    seed_row: Dict[str, Any] = {"seed": db_path.stem}
    for m_key in METRIC_PATTERNS:
        vals = means.get(m_key) or []
        seed_row[m_key] = round(sum(vals) / len(vals), 3) if vals else ""
    seed_row["_sources"] = matched_sources
    return seed_row, notes


def extract_vissim_sqlite_kpis(
    results_dir: Path | str,
    out_csv: Optional[Path | str] = None,
    table_override: Optional[str] = None,
    delay_col: Optional[str] = None,
    queue_col: Optional[str] = None,
    speed_col: Optional[str] = None,
    stops_col: Optional[str] = None,
) -> Dict[str, Any]:
    rdir = Path(results_dir).resolve()
    dbs = _list_db_files(rdir)
    if not dbs:
        return {
            "ok": False,
            "software": "VISSIM",
            "results_dir": str(rdir),
            "errors": [f"No .db SQLite files found under {rdir}"],
        }

    overrides = {
        "avg_delay_s": delay_col,
        "avg_queue_m": queue_col,
        "avg_speed_kmh": speed_col,
        "stops_per_veh": stops_col,
    }
    seeds: List[Dict[str, Any]] = []
    all_notes: List[str] = []
    any_metric_found = False

    for db_p in dbs:
        row, notes = _extract_metrics_from_db(db_p, table_override=table_override, col_overrides=overrides)
        all_notes.extend(notes)
        if any(row[k] != "" for k in METRIC_PATTERNS):
            any_metric_found = True
        seeds.append(row)

    if out_csv and any_metric_found:
        oc = Path(out_csv).resolve()
        oc.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = ["seed", "avg_delay_s", "avg_queue_m", "avg_speed_kmh", "stops_per_veh"]
        with oc.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for r in seeds:
                writer.writerow({k: r[k] for k in fieldnames})

    return {
        "ok": any_metric_found,
        "software": "VISSIM",
        "results_dir": str(rdir),
        "db_count": len(dbs),
        "out_csv": str(Path(out_csv).resolve()) if (out_csv and any_metric_found) else None,
        "seeds": seeds,
        "notes": all_notes,
        "errors": [] if any_metric_found else [
            "No delay/queue/speed/stops columns matched automatically; run --inspect to see real table/column names."
        ],
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV VISSIM 2026 SQLite .db Introspector & KPI Extractor")
    ap.add_argument("--results-dir", required=True, help="Path to VISSIM *.results folder or single .db file")
    ap.add_argument("--inspect", action="store_true", help="List all SQLite tables, row counts, and columns")
    ap.add_argument("--out-csv", default=None, help="Output multi-seed KPI CSV path")
    ap.add_argument("--table", default=None, help="Optional explicit SQLite table name")
    ap.add_argument("--delay-col", default=None)
    ap.add_argument("--queue-col", default=None)
    ap.add_argument("--speed-col", default=None)
    ap.add_argument("--stops-col", default=None)
    args = ap.parse_args(argv)

    if args.inspect:
        rep = inspect_vissim_sqlite_dir(args.results_dir)
    else:
        rep = extract_vissim_sqlite_kpis(
            args.results_dir,
            out_csv=args.out_csv,
            table_override=args.table,
            delay_col=args.delay_col,
            queue_col=args.queue_col,
            speed_col=args.speed_col,
            stops_col=args.stops_col,
        )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
