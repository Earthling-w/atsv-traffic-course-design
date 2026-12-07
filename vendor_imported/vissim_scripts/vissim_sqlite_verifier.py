"""Introspective SQLite Result Verifier & Parser for PTV Vissim 2026 .results/*.db.

v3.0 Fixes (S18 NEW-1):
- Full support for Vissim 2026 pedestrian (Viswalk / Exp7) schema:
  PEDESTRIANNETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass
  (signature: SPEEDAVG + PEDARR + TRAVTMAVG; no DELAYAVG required).
- Extracts travt_avg, dens_avg, stoptm_avg, flow_avg alongside speed_avg,
  arrived, and throughput_vph (= PEDARR * hourly_factor).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

INTERVAL_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*(?:s|sec)?\s*$", re.IGNORECASE)
INT_INDEX_RE = re.compile(r"^\s*\d+\s*$")


class TimeIntervalParseError(ValueError):
    """Raised when evaluation window rows cannot be unambiguously parsed."""


def parse_numeric_interval(raw: Any) -> Optional[Tuple[float, float]]:
    if raw is None:
        return None
    m = INTERVAL_RE.match(str(raw))
    if not m:
        return None
    return float(m.group(1)), float(m.group(2))


def check_db_integrity(db_path: Path) -> Tuple[bool, str]:
    """Verify SQLite integrity and absence of active WAL/journal lock files."""
    if not db_path.exists():
        return False, f"DB does not exist: {db_path}"
    for suffix in ("-wal", "-journal", "-shm"):
        lock_file = Path(str(db_path) + suffix)
        if lock_file.exists() and lock_file.stat().st_size > 0:
            return False, f"Active SQLite lock/journal file present: {lock_file.name}"
    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        try:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            status = str(row[0]).lower() if row else "unknown"
            return (status == "ok"), status
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, f"SQLite error: {exc}"


def _find_col(cols: List[str], candidates: List[str]) -> Optional[str]:
    up = {c.upper(): c for c in cols}
    for cand in candidates:
        if cand.upper() in up:
            return up[cand.upper()]
    return None


def _table_columns(conn: sqlite3.Connection, table_name: str) -> List[str]:
    cur = conn.execute(f'PRAGMA table_info("{table_name}")')
    return [r[1] for r in cur.fetchall()]


def _pick_table_by_signature(conn: sqlite3.Connection, tables: List[str], mode: str = "vehicle") -> Optional[str]:
    """Select the performance table by column signature (supports both Vehicle & Pedestrian 2026 schemas)."""
    scored: List[Tuple[int, str]] = []
    for tbl in tables:
        up = tbl.upper()
        cols = _table_columns(conn, tbl)
        if mode == "pedestrian":
            if "PED" not in up:
                continue
            has_spd = _find_col(cols, ["SPEEDAVG", "AVGSPEED", "SPEED"]) is not None
            has_arr = _find_col(cols, ["PEDARR", "ARRIVED", "PEDENT"]) is not None
            has_tt = _find_col(cols, ["TRAVTMAVG", "DELAYAVG", "DENSAVG"]) is not None
            if not (has_spd and has_arr and has_tt):
                continue
        else:
            if "PED" in up:
                continue
            has_spd = _find_col(cols, ["SPEEDAVG", "AVGSPEED", "SPEED"]) is not None
            has_del = _find_col(cols, ["DELAYAVG", "AVGDELAY", "DELAY"]) is not None
            has_arr = _find_col(cols, ["VEHARR", "ARRIVED", "VEHICLESARRIVED"]) is not None
            if not (has_spd and has_del and has_arr):
                continue

        score = 10
        if "NETWORKPERFORMANCE" in up or "NETPERF" in up:
            score += 20
        if "CLASS" in up:
            score += 5
        if _find_col(cols, ["ARG_TIMEINTERVAL", "TIMEINT", "TIMEINTERVAL", "TIME_INTERVAL", "SIMSEC"]):
            score += 5
        scored.append((score, tbl))

    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1]


def _extract_run_metadata(conn: sqlite3.Connection, tables: List[str]) -> Dict[str, Any]:
    meta: Dict[str, Any] = {}
    for t in tables:
        if t.upper() in ("SIMULATIONRUN", "SIMRUN", "EVALUATIONRUN"):
            cur = conn.execute(f'SELECT * FROM "{t}" LIMIT 1')
            cols = [d[0] for d in cur.description]
            row = cur.fetchone()
            if row:
                rec = dict(zip(cols, row))
                for k in ("RUNID", "NO", "SIMRUN", "SEED", "RANDSEED"):
                    col = _find_col(cols, [k])
                    if col:
                        meta[k.lower()] = rec[col]
            break
    return meta


def parse_single_db(
    db_path: Path,
    eval_from: float = 120.0,
    eval_to: float = 600.0,
    mode: str = "vehicle",
) -> Dict[str, Any]:
    """Strictly parse one VISSIM 2026 .db file (vehicle or pedestrian) for the target evaluation window."""
    ok_int, msg = check_db_integrity(db_path)
    if not ok_int:
        return {"ok": False, "db": str(db_path), "error": f"Integrity check failed: {msg}"}

    eval_window = eval_to - eval_from
    if eval_window <= 0:
        return {"ok": False, "db": str(db_path), "error": f"Invalid eval window [{eval_from}, {eval_to}]"}
    hourly_factor = 3600.0 / eval_window

    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()]
        if not tables:
            return {"ok": False, "db": str(db_path), "error": "SQLite database contains zero tables."}

        tbl = _pick_table_by_signature(conn, tables, mode=mode)
        if not tbl:
            sig = "SPEEDAVG+PEDARR+TRAVTMAVG" if mode == "pedestrian" else "SPEEDAVG+DELAYAVG+VEHARR"
            return {
                "ok": False,
                "db": str(db_path),
                "error": f"No {mode} performance table with {sig} found. Available tables: {tables}",
            }

        cur = conn.execute(f'SELECT * FROM "{tbl}"')
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        if not rows:
            return {"ok": False, "db": str(db_path), "error": f"Table '{tbl}' is empty."}

        ti_col = _find_col(cols, ["ARG_TIMEINTERVAL", "TIMEINT", "TIMEINTERVAL", "TIME_INTERVAL"])
        simsec_col = _find_col(cols, ["SIMSEC", "TIME", "SIMTIME"])
        cls_col = _find_col(
            cols,
            ["ARG_PEDESTRIANCLASS", "PEDCLS", "ARG_VEHICLECLASS", "VEHCLS", "VEHICLECLASS", "VEHCLASS"],
        )

        matched_rows: List[Dict[str, Any]] = []
        raw_samples: List[Any] = []
        interval_mode = "unknown"

        def _is_all_class(rec: Dict[str, Any]) -> bool:
            if not cls_col:
                return True
            cls_val = str(rec.get(cls_col, "")).strip().upper()
            return cls_val in ("", "ALL", "0", "NONE")

        if ti_col:
            idx_ti = cols.index(ti_col)
            all_ti_vals = [r[idx_ti] for r in rows]
            raw_samples = all_ti_vals[:5]

            any_range = any(parse_numeric_interval(v) is not None for v in all_ti_vals)
            if any_range:
                interval_mode = "numeric_range"
                for r in rows:
                    parsed = parse_numeric_interval(r[idx_ti])
                    if parsed is None:
                        continue
                    t0, t1 = parsed
                    if abs(t0 - eval_from) <= 1e-3 and abs(t1 - eval_to) <= 1e-3:
                        rec = dict(zip(cols, r))
                        if _is_all_class(rec):
                            matched_rows.append(rec)
                if not matched_rows:
                    raise TimeIntervalParseError(
                        f"No rows matched exact numeric interval [{eval_from}, {eval_to}] in '{tbl}.{ti_col}'. "
                        f"Sample values: {raw_samples}"
                    )
            elif ti_col.upper() == "ARG_TIMEINTERVAL" and all(
                v is not None and INT_INDEX_RE.match(str(v)) for v in all_ti_vals
            ):
                interval_mode = "vissim2026_arg_index"
                distinct_indices = sorted({str(v).strip() for v in all_ti_vals}, key=lambda x: int(x))
                target_idx = "1" if "1" in distinct_indices else distinct_indices[-1]
                for r in rows:
                    if str(r[idx_ti]).strip() == target_idx:
                        rec = dict(zip(cols, r))
                        if _is_all_class(rec):
                            matched_rows.append(rec)
                if not matched_rows:
                    raise TimeIntervalParseError(
                        f"ARG_TIMEINTERVAL index '{target_idx}' matched 0 ALL-class rows in '{tbl}'."
                    )
            else:
                raise TimeIntervalParseError(
                    f"Unrecognized time-interval encoding in '{tbl}.{ti_col}'. Sample values: {raw_samples}"
                )
        elif simsec_col:
            interval_mode = "simsec_slice"
            idx_s = cols.index(simsec_col)
            for r in rows:
                try:
                    sec = float(r[idx_s])
                except (TypeError, ValueError):
                    continue
                if eval_from < sec <= eval_to:
                    rec = dict(zip(cols, r))
                    if _is_all_class(rec):
                        matched_rows.append(rec)
            if not matched_rows:
                raise TimeIntervalParseError(
                    f"No SIMSEC rows found in ({eval_from}, {eval_to}] in '{tbl}.{simsec_col}'."
                )
        else:
            raise TimeIntervalParseError(
                f"Table '{tbl}' has neither ARG_TIMEINTERVAL, TIMEINT, nor SIMSEC column. Columns: {cols}"
            )

        spd_col = _find_col(cols, ["SPEEDAVG", "AVGSPEED", "SPEED"])
        del_col = _find_col(cols, ["DELAYAVG", "AVGDELAY", "DELAY"])
        stp_col = _find_col(cols, ["STOPSAVG", "AVGSTOPS", "STOPS"])
        arr_col = _find_col(cols, ["PEDARR", "VEHARR", "ARRIVED", "VEHICLESARRIVED"]) if mode == "pedestrian" else _find_col(cols, ["VEHARR", "ARRIVED", "VEHICLESARRIVED"])
        tt_col = _find_col(cols, ["TRAVTMAVG", "TRAVTM", "TRAVELTIMEAVG"])
        dens_col = _find_col(cols, ["DENSAVG", "DENSITYAVG"])
        flow_col = _find_col(cols, ["FLOWAVG", "FLOW"])

        def _mean_col(cname: Optional[str]) -> Optional[float]:
            if not cname:
                return None
            vals = [float(rec[cname]) for rec in matched_rows if rec.get(cname) is not None]
            return statistics.fmean(vals) if vals else None

        speed = _mean_col(spd_col)
        delay = _mean_col(del_col)
        stops = _mean_col(stp_col)
        arrived = _mean_col(arr_col)
        travt = _mean_col(tt_col)
        dens = _mean_col(dens_col)
        flow = _mean_col(flow_col)
        throughput = (arrived * hourly_factor) if arrived is not None else None
        meta = _extract_run_metadata(conn, tables)

        if speed is None and delay is None and arrived is None and travt is None:
            return {
                "ok": False,
                "db": str(db_path),
                "error": f"Matched {len(matched_rows)} rows in '{tbl}', but all core metrics are NULL.",
            }

        res: Dict[str, Any] = {
            "ok": True,
            "mode": mode,
            "db": db_path.name,
            "table": tbl,
            "interval_mode": interval_mode,
            "eval_window": [eval_from, eval_to],
            "hourly_factor": hourly_factor,
            "metadata": meta,
            "speed_avg": speed,
            "delay_avg": delay,
            "stops_avg": stops,
            "arrived": arrived,
            "throughput_vph": throughput,
        }
        if travt is not None:
            res["travt_avg"] = travt
        if dens is not None:
            res["dens_avg"] = dens
        if flow is not None:
            res["flow_avg"] = flow
        if mode == "pedestrian" and delay is None:
            res["delay_note"] = "Not emitted by Vissim 2026 pedestrian network performance table; use travt_avg."
        return res
    except TimeIntervalParseError as exc:
        return {"ok": False, "db": str(db_path), "error": str(exc)}
    finally:
        conn.close()


def aggregate_runset_dbs(
    db_paths: List[Path],
    eval_from: float = 120.0,
    eval_to: float = 600.0,
    mode: str = "vehicle",
    raw_csv_out: Optional[Path] = None,
) -> Dict[str, Any]:
    """Parse an explicit list of .db files (from run_manifest) and compute mean ± SD."""
    if not db_paths:
        return {"ok": False, "error": "No .db files supplied to aggregate_runset_dbs."}

    per_run: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    for p in sorted(db_paths):
        r = parse_single_db(p, eval_from=eval_from, eval_to=eval_to, mode=mode)
        if r["ok"]:
            per_run.append(r)
        else:
            failures.append(r)

    if failures:
        return {
            "ok": False,
            "n_runs": len(per_run),
            "failures": failures,
            "error": f"{len(failures)} of {len(db_paths)} DB files failed verification.",
        }

    def _stats(key: str) -> Tuple[Optional[float], Optional[float]]:
        vals = [float(r[key]) for r in per_run if r.get(key) is not None]
        if not vals:
            return None, None
        m = statistics.fmean(vals)
        sd = statistics.stdev(vals) if len(vals) >= 2 else 0.0
        return round(m, 4), round(sd, 4)

    spd_m, spd_sd = _stats("speed_avg")
    del_m, del_sd = _stats("delay_avg")
    stp_m, stp_sd = _stats("stops_avg")
    arr_m, arr_sd = _stats("arrived")
    thr_m, thr_sd = _stats("throughput_vph")
    tt_m, tt_sd = _stats("travt_avg")
    dn_m, dn_sd = _stats("dens_avg")

    metrics: Dict[str, Any] = {
        "speed_mean": spd_m,
        "speed_sd": spd_sd,
        "delay_mean": del_m,
        "delay_sd": del_sd,
        "stops_mean": stp_m,
        "stops_sd": stp_sd,
        "arrived_mean": arr_m,
        "arrived_sd": arr_sd,
        "throughput_mean": thr_m,
        "throughput_sd": thr_sd,
    }
    if tt_m is not None:
        metrics["travt_mean"] = tt_m
        metrics["travt_sd"] = tt_sd
    if dn_m is not None:
        metrics["dens_mean"] = dn_m
        metrics["dens_sd"] = dn_sd

    if raw_csv_out:
        raw_csv_out.parent.mkdir(parents=True, exist_ok=True)
        fields = ["db", "mode", "table", "interval_mode", "speed_avg", "delay_avg", "travt_avg", "dens_avg", "stops_avg", "arrived", "throughput_vph"]
        with raw_csv_out.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for r in per_run:
                writer.writerow({k: r.get(k) for k in fields})

    return {
        "ok": True,
        "mode": mode,
        "n_runs": len(per_run),
        "eval_window": [eval_from, eval_to],
        "metrics": metrics,
        "per_run": per_run,
    }


def _load_eval_window_from_calibers(calibers_path: Path) -> Tuple[float, float]:
    data = json.loads(calibers_path.read_text(encoding="utf-8"))
    sim = data.get("simulation", {})
    return float(sim.get("eval_from_sec", 120.0)), float(sim.get("eval_to_sec", 600.0))


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify & parse VISSIM 2026 .results SQLite databases")
    parser.add_argument("--results-dir", required=True, help="Path to <stem>.results directory")
    parser.add_argument("--calibers", default=None, help="Path to config/calibers.json (single source of truth)")
    parser.add_argument("--eval-from", type=float, default=None, help="Override eval_from_sec")
    parser.add_argument("--eval-to", type=float, default=None, help="Override eval_to_sec")
    parser.add_argument("--mode", choices=["vehicle", "pedestrian"], default="vehicle")
    parser.add_argument("--raw-csv", default=None, help="Optional output path for per-run raw CSV")
    args = parser.parse_args()

    eval_from, eval_to = 120.0, 600.0
    if args.calibers:
        cp = Path(args.calibers)
        if not cp.exists():
            print(json.dumps({"ok": False, "error": f"calibers.json not found: {cp}"}, ensure_ascii=False))
            return 1
        eval_from, eval_to = _load_eval_window_from_calibers(cp)
    if args.eval_from is not None:
        eval_from = args.eval_from
    if args.eval_to is not None:
        eval_to = args.eval_to

    rdir = Path(args.results_dir)
    dbs = sorted(rdir.glob("*.db"))
    res = aggregate_runset_dbs(
        dbs,
        eval_from=eval_from,
        eval_to=eval_to,
        mode=args.mode,
        raw_csv_out=Path(args.raw_csv) if args.raw_csv else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
