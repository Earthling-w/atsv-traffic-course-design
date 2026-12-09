# -*- coding: utf-8 -*-
"""
presets/python/preset_vissim_kpi_comparator.py (Python 3.8+)
ATSV v1.05 Preset: PTV VISSIM 2026 Student Equal-Demand Audit + BASE vs OPT KPI Comparator.

1. Parses BASE & OPT .inpx XML (zero COM) to enforce:
   - Student 600 s simulation limit
   - Equal total demand red line (BASE == OPT veh/h)
2. Optionally reads BASE & OPT multi-seed KPI CSVs (avg_delay_s, avg_queue_m,
   avg_speed_kmh, stops_per_veh) and outputs a publication-ready comparison table
   with exact percentage deltas.

Usage:
  run_atsv.cmd presets/python/preset_vissim_kpi_comparator.py --base BASE.inpx --opt OPT.inpx
"""
from __future__ import annotations

import argparse
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional


def _inspect_inpx(path: Path) -> Dict[str, Any]:
    tree = ET.parse(str(path))
    root = tree.getroot()
    sim_period: Optional[float] = None
    num_runs: Optional[int] = None
    total_vol = 0.0
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag == "simulation":
            for k, v in elem.attrib.items():
                if k.lower() == "simperiod":
                    sim_period = float(v)
                elif k.lower() == "numruns":
                    num_runs = int(float(v))
        if tag in ("timeintervalvehvolume", "vehicleinput"):
            for k, v in elem.attrib.items():
                if k.lower() == "volume":
                    total_vol += float(v)
    return {
        "path": str(path),
        "sim_period_sec": sim_period,
        "num_runs": num_runs,
        "total_demand_veh_h": round(total_vol, 3),
    }


def _mean_csv_metrics(csv_path: Path, columns: List[str]) -> Dict[str, float]:
    buckets: Dict[str, List[float]] = {c: [] for c in columns}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            for c in columns:
                val_s = str(row.get(c, "")).strip()
                if val_s:
                    buckets[c].append(float(val_s))
    out: Dict[str, float] = {}
    for c, vals in buckets.items():
        if vals:
            out[c] = round(sum(vals) / len(vals), 3)
    return out


def compare_vissim_scenarios(
    base_inpx: Path | str,
    opt_inpx: Path | str,
    base_kpi_csv: Optional[Path | str] = None,
    opt_kpi_csv: Optional[Path | str] = None,
    max_sim_sec: float = 600.0,
    tol_veh_h: float = 1e-3,
) -> Dict[str, Any]:
    bp = Path(base_inpx).resolve()
    op = Path(opt_inpx).resolve()
    if not bp.is_file():
        raise FileNotFoundError(f"BASE .inpx not found: {bp}")
    if not op.is_file():
        raise FileNotFoundError(f"OPT .inpx not found: {op}")

    base_info = _inspect_inpx(bp)
    opt_info = _inspect_inpx(op)
    errors: List[str] = []

    for label, info in (("BASE", base_info), ("OPT", opt_info)):
        if info["sim_period_sec"] is not None and info["sim_period_sec"] > max_sim_sec:
            errors.append(f"{label} simPeriod {info['sim_period_sec']}s > Student limit {max_sim_sec}s")

    diff = abs(base_info["total_demand_veh_h"] - opt_info["total_demand_veh_h"])
    if diff > tol_veh_h:
        errors.append(
            f"Equal-demand violation: BASE={base_info['total_demand_veh_h']} vs "
            f"OPT={opt_info['total_demand_veh_h']} veh/h"
        )

    kpi_comparison: List[Dict[str, Any]] = []
    if base_kpi_csv and opt_kpi_csv:
        cols = ["avg_delay_s", "avg_queue_m", "avg_speed_kmh", "stops_per_veh"]
        bm = _mean_csv_metrics(Path(base_kpi_csv).resolve(), cols)
        om = _mean_csv_metrics(Path(opt_kpi_csv).resolve(), cols)
        for c in cols:
            if c in bm and c in om:
                b_val, o_val = bm[c], om[c]
                delta = round(o_val - b_val, 3)
                pct = round((delta / b_val) * 100.0, 2) if abs(b_val) > 1e-9 else None
                kpi_comparison.append(
                    {
                        "metric": c,
                        "base_mean": b_val,
                        "opt_mean": o_val,
                        "delta": delta,
                        "change_pct": pct,
                    }
                )

    return {
        "ok": len(errors) == 0,
        "software": "VISSIM",
        "base": base_info,
        "opt": opt_info,
        "equal_demand_veh_h": base_info["total_demand_veh_h"] if diff <= tol_veh_h else None,
        "kpi_comparison": kpi_comparison,
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV VISSIM 2026 BASE vs OPT Equal-Demand & KPI Comparator")
    ap.add_argument("--base", required=True, help="Path to BASE .inpx")
    ap.add_argument("--opt", required=True, help="Path to OPT .inpx")
    ap.add_argument("--base-kpi", default=None, help="Optional BASE multi-seed KPI CSV")
    ap.add_argument("--opt-kpi", default=None, help="Optional OPT multi-seed KPI CSV")
    args = ap.parse_args(argv)

    rep = compare_vissim_scenarios(
        args.base, args.opt, base_kpi_csv=args.base_kpi, opt_kpi_csv=args.opt_kpi
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
