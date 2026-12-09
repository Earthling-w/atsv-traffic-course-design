# -*- coding: utf-8 -*-
"""
presets/python/preset_transcad_scenario_diff.py (Python 3.8+)
ATSV v1.06 Preset: TransCAD 6.0 Multi-Scenario V/C & LOS Shift Analyzer.

Consumes real `verified_data/All_Scenarios_Link_VC_LOS.csv` (natively detecting
scenario-prefixed columns such as `Base_VC`, `WO_VC`, `WITH_VC`) and computes:
  - Mean/Max V/C across Base, Target-WITHOUT, and Target-WITH scenarios
  - Link-by-link V/C reduction from WITHOUT -> WITH
  - Overloaded link counts (V/C > 0.90 and V/C > 1.00) and LOS A-F distribution

Usage:
  run_atsv.cmd presets/python/preset_transcad_scenario_diff.py --csv verified_data/All_Scenarios_Link_VC_LOS.csv
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional


def _los_from_vc(vc: float) -> str:
    if vc <= 0.35:
        return "A"
    if vc <= 0.55:
        return "B"
    if vc <= 0.75:
        return "C"
    if vc <= 0.90:
        return "D"
    if vc <= 1.00:
        return "E"
    return "F"


def _find_col(fieldnames: List[str], candidates: List[str]) -> Optional[str]:
    low_map = {c.strip().lower(): c for c in fieldnames}
    for cand in candidates:
        if cand.lower() in low_map:
            return low_map[cand.lower()]
    return None


def analyze_transcad_scenarios(csv_path: Path | str) -> Dict[str, Any]:
    cp = Path(csv_path).resolve()
    if not cp.is_file():
        raise FileNotFoundError(f"Scenario V/C CSV not found: {cp}")

    with cp.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames or [])
        rows = list(reader)

    base_col = _find_col(fields, ["Base_VC", "base_vc", "Base_V_C", "VC_Base"])
    wo_col = _find_col(fields, ["WO_VC", "wo_vc", "Without_VC", "Target_WO_VC"])
    with_col = _find_col(fields, ["WITH_VC", "with_vc", "With_VC", "Target_WITH_VC"])
    name_col = _find_col(fields, ["Road", "Road_Name", "Link", "Corridor", "Name", "ID"]) or (fields[0] if fields else "")

    missing = [lbl for lbl, col in (("Base_VC", base_col), ("WO_VC", wo_col), ("WITH_VC", with_col)) if col is None]
    if missing:
        return {
            "ok": False,
            "software": "TransCAD",
            "csv_path": str(cp),
            "available_columns": fields,
            "errors": [f"Missing scenario V/C column(s): {missing}"],
        }

    scenario_vals: Dict[str, List[float]] = {"Base": [], "Without": [], "With": []}
    los_dist: Dict[str, Counter] = {"Base": Counter(), "Without": Counter(), "With": Counter()}
    improvements: List[Dict[str, Any]] = []

    for row in rows:
        try:
            b_v = float(str(row[base_col]).strip())
            wo_v = float(str(row[wo_col]).strip())
            wi_v = float(str(row[with_col]).strip())
        except (ValueError, KeyError):
            continue
        scenario_vals["Base"].append(b_v)
        scenario_vals["Without"].append(wo_v)
        scenario_vals["With"].append(wi_v)
        los_dist["Base"][_los_from_vc(b_v)] += 1
        los_dist["Without"][_los_from_vc(wo_v)] += 1
        los_dist["With"][_los_from_vc(wi_v)] += 1
        delta = round(wi_v - wo_v, 4)
        improvements.append(
            {
                "link": str(row.get(name_col, "")).strip(),
                "base_vc": round(b_v, 4),
                "without_vc": round(wo_v, 4),
                "with_vc": round(wi_v, 4),
                "with_minus_without": delta,
                "los_shift": f"{_los_from_vc(wo_v)}->{_los_from_vc(wi_v)}",
            }
        )

    summary: Dict[str, Any] = {}
    for key, vals in scenario_vals.items():
        if vals:
            summary[key] = {
                "link_count": len(vals),
                "mean_vc": round(sum(vals) / len(vals), 4),
                "max_vc": round(max(vals), 4),
                "links_vc_gt_0_90": sum(1 for v in vals if v > 0.90),
                "links_vc_gt_1_00": sum(1 for v in vals if v > 1.00),
                "los_distribution": dict(sorted(los_dist[key].items())),
            }

    vc_increased = sum(1 for x in improvements if x["with_minus_without"] > 1e-9)
    vc_decreased = sum(1 for x in improvements if x["with_minus_without"] < -1e-9)
    vc_unchanged = len(improvements) - vc_increased - vc_decreased

    def _los_rank(letter: str) -> int:
        return "ABCDEF".find(letter) if letter in "ABCDEF" else -1

    los_improved = sum(
        1 for x in improvements
        if _los_rank(x["los_shift"].split("->")[1]) < _los_rank(x["los_shift"].split("->")[0])
    )
    los_degraded = sum(
        1 for x in improvements
        if _los_rank(x["los_shift"].split("->")[1]) > _los_rank(x["los_shift"].split("->")[0])
    )

    for item in improvements:
        item["direction"] = (
            "improved" if item["with_minus_without"] < -1e-9
            else "worsened" if item["with_minus_without"] > 1e-9
            else "unchanged"
        )

    # The field name is kept for backward compatibility, but it must not be read as
    # "the links that got better": on the real 24-link corridor every single delta is
    # positive, so this list is the five *smallest increases*. A report that called
    # these "most relieved links" would be stating the opposite of the data.
    top_relieved = sorted(improvements, key=lambda x: x["with_minus_without"])[:5]
    if vc_decreased:
        relief_note = (
            "%d link(s) show a lower V/C under WITH than WITHOUT; this list holds the "
            "%d largest reductions." % (vc_decreased, min(5, vc_decreased))
        )
    else:
        relief_note = (
            "No link has a lower V/C under WITH than WITHOUT; this list holds the "
            "five smallest increases and must not be described as relieved links."
        )

    return {
        "ok": len(scenario_vals["Base"]) > 0,
        "software": "TransCAD",
        "csv_path": str(cp),
        "columns_used": {"base": base_col, "without": wo_col, "with": with_col, "name": name_col},
        "scenario_summary": summary,
        "vc_direction": {
            "links_total": len(improvements),
            "with_gt_without": vc_increased,
            "with_lt_without": vc_decreased,
            "unchanged": vc_unchanged,
            "los_improved": los_improved,
            "los_degraded": los_degraded,
        },
        "top_5_relieved_links": top_relieved,
        "relief_note": relief_note,
        "errors": [] if scenario_vals["Base"] else ["No valid numeric scenario rows parsed"],
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV TransCAD Multi-Scenario V/C & LOS Diff Analyzer")
    ap.add_argument("--csv", required=True, help="Path to All_Scenarios_Link_VC_LOS.csv")
    args = ap.parse_args(argv)

    rep = analyze_transcad_scenarios(args.csv)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
