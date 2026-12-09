# -*- coding: utf-8 -*-
"""
presets/python/preset_vissim_same_source_audit.py (Python 3.8+)
ATSV v1.08 Preset: B21 VISSIM 2026 BASE vs OPT Same-Source SQLite Lock & KPI Auditor.

Wraps Workbuddy's verified `preset_vissim_sqlite_kpi.py` without modifying it:
1. Supports explicit `--queue-table` locking (e.g., `QUEUECOUNTER_EvaluationTimeInterval`
   vs `MOVEMENT_EvaluationTimeInterval`) so queue-length metric provenance is fixed.
2. Enforces `strict_same_source`: verifies that BASE and OPT extracted every shared
   KPI (`avg_delay_s`, `avg_queue_m`, `avg_speed_kmh`, `stops_per_veh`) from the
   EXACT SAME SQLite `Table.Column` source, preventing silent cross-table distortion.

Usage:
  run_atsv.cmd presets/python/preset_vissim_same_source_audit.py \
      --base-results <BASE.results> --opt-results <OPT.results> \
      --queue-table QUEUECOUNTER_EvaluationTimeInterval
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


def _ensure_root_on_path() -> None:
    env_root = os.environ.get("ATSV_ROOT")
    candidates: List[Path] = []
    if env_root:
        candidates.append(Path(env_root))
    here = Path(__file__).resolve()
    candidates.extend([here.parent.parent.parent, Path.cwd()])
    for cand in candidates:
        if (cand / "presets").is_dir() and str(cand) not in sys.path:
            sys.path.insert(0, str(cand))


def _override_queue_from_table(results_dir: Path, queue_table: str, queue_col: str = "QLENMAX") -> Dict[str, Optional[float]]:
    dbs = sorted(p for p in results_dir.iterdir() if p.is_file() and p.suffix.lower() == ".db")
    out: Dict[str, Optional[float]] = {}
    for db_p in dbs:
        conn = sqlite3.connect(str(db_p))
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (queue_table,))
            if not cur.fetchone():
                out[db_p.stem] = None
                continue
            cur.execute(f'SELECT "{queue_col}" FROM "{queue_table}"')
            vals = [float(r[0]) for r in cur.fetchall() if r[0] is not None and r[0] != ""]
            out[db_p.stem] = round(sum(vals) / len(vals), 3) if vals else None
        finally:
            conn.close()
    return out


def audit_vissim_pair_same_source(
    base_results_dir: Path | str,
    opt_results_dir: Path | str,
    queue_table: Optional[str] = None,
    queue_col: str = "QLENMAX",
    strict_same_source: bool = True,
) -> Dict[str, Any]:
    _ensure_root_on_path()
    from presets.python.preset_vissim_sqlite_kpi import extract_vissim_sqlite_kpis

    b_dir = Path(base_results_dir).resolve()
    o_dir = Path(opt_results_dir).resolve()

    b_rep = extract_vissim_sqlite_kpis(b_dir)
    o_rep = extract_vissim_sqlite_kpis(o_dir)
    errors: List[str] = []

    if not b_rep.get("ok"):
        errors.append(f"BASE SQLite extraction failed: {b_rep.get('errors')}")
    if not o_rep.get("ok"):
        errors.append(f"OPT SQLite extraction failed: {o_rep.get('errors')}")

    if queue_table:
        for label, rdir, rep in (("BASE", b_dir, b_rep), ("OPT", o_dir, o_rep)):
            q_map = _override_queue_from_table(rdir, queue_table, queue_col=queue_col)
            for seed_row in rep.get("seeds", []):
                val = q_map.get(seed_row["seed"])
                if val is None:
                    errors.append(f"{label} seed {seed_row['seed']}: missing numeric values in {queue_table}.{queue_col}")
                else:
                    seed_row["avg_queue_m"] = val
                    seed_row.setdefault("_sources", {})["avg_queue_m"] = f"{queue_table}.{queue_col}"

    base_sources = (b_rep.get("seeds") or [{}])[0].get("_sources", {})
    opt_sources = (o_rep.get("seeds") or [{}])[0].get("_sources", {})
    source_mismatches: List[Dict[str, str]] = []

    for metric in ("avg_delay_s", "avg_queue_m", "avg_speed_kmh", "stops_per_veh"):
        bs = base_sources.get(metric)
        osrc = opt_sources.get(metric)
        if bs != osrc:
            source_mismatches.append({"metric": metric, "base_source": str(bs), "opt_source": str(osrc)})
            if strict_same_source:
                errors.append(f"Source mismatch on {metric}: BASE={bs} vs OPT={osrc}")

    def _mean(seeds: List[Dict[str, Any]], key: str) -> Optional[float]:
        vals = [float(s[key]) for s in seeds if s.get(key) not in ("", None)]
        return round(sum(vals) / len(vals), 3) if vals else None

    comparison: List[Dict[str, Any]] = []
    for metric in ("avg_delay_s", "avg_queue_m", "avg_speed_kmh", "stops_per_veh"):
        bm = _mean(b_rep.get("seeds", []), metric)
        om = _mean(o_rep.get("seeds", []), metric)
        if bm is not None and om is not None:
            delta = round(om - bm, 3)
            pct = round((delta / bm) * 100.0, 2) if abs(bm) > 1e-9 else None
            comparison.append(
                {
                    "metric": metric,
                    "source": base_sources.get(metric),
                    "base_mean": bm,
                    "opt_mean": om,
                    "delta": delta,
                    "change_pct": pct,
                }
            )

    return {
        "ok": len(errors) == 0,
        "software": "VISSIM",
        "same_source_ok": len(source_mismatches) == 0,
        "queue_table_lock": queue_table,
        "base_sources": base_sources,
        "opt_sources": opt_sources,
        "source_mismatches": source_mismatches,
        "comparison": comparison,
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV v1.08 VISSIM B21 Same-Source SQLite KPI Auditor")
    ap.add_argument("--base-results", required=True, help="BASE *.results folder")
    ap.add_argument("--opt-results", required=True, help="OPT *.results folder")
    ap.add_argument("--queue-table", default=None, help="Explicit SQLite table lock for avg_queue_m")
    ap.add_argument("--queue-col", default="QLENMAX", help="Column name inside --queue-table")
    ap.add_argument("--allow-diff-source", action="store_true")
    args = ap.parse_args(argv)

    rep = audit_vissim_pair_same_source(
        args.base_results,
        args.opt_results,
        queue_table=args.queue_table,
        queue_col=args.queue_col,
        strict_same_source=not args.allow_diff_source,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
