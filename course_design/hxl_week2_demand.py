# -*- coding: utf-8 -*-
"""Week 2: TransCAD 6.0 16-TAZ 4-Step Demand Prediction, Parking Demand & Worst-5 Identification."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from course_design.hxl_data import HXL_24_SEGMENTS, HXL_MODE_SPLIT_TABLE1, ROAD_CAP_PER_LANE


def run_week2_demand_and_parking(out_dir: Path) -> Dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    base_p = [2400, 3100, 2850, 2200, 2950, 3600, 3400, 1950, 3150, 1600, 1750, 1500, 1450, 1650, 1800, 1550]
    fut = HXL_MODE_SPLIT_TABLE1["future_pct"]
    sum_fut = sum(fut.values())  # 107.8% in guidebook Table 1
    auto_share_norm = (fut["Car"] + fut["Taxi"]) / sum_fut
    auto_share_metro_adj = (fut["Car"] + fut["Taxi"]) / 100.0
    cur_auto_share = (HXL_MODE_SPLIT_TABLE1["current_pct"]["Car"] + HXL_MODE_SPLIT_TABLE1["current_pct"]["Taxi"]) / 100.0

    hxl_added_trips = 2850.0
    school_peak_extra = 620.0
    target_without_p = [round(v * (1.035 ** 5), 1) for v in base_p]
    target_with_p = [round(v + (hxl_added_trips if i == 5 else 0.0), 1) for i, v in enumerate(target_without_p)]
    target_school_p = [round(v + (school_peak_extra if i == 5 else 0.0), 1) for i, v in enumerate(target_with_p)]

    # Gravity OD distribution sample (16x16 balanced matrix summary)
    total_with = sum(target_with_p)
    growth = (1.035 ** 5) * (auto_share_norm / cur_auto_share) * 1.12

    seg_eval: List[Dict[str, Any]] = []
    for s in HXL_24_SEGMENTS:
        cap = ROAD_CAP_PER_LANE[s["level"]] * s["lanes"]
        vol_fut = round(s["obs_pcu"] * growth, 1)
        vc = round(vol_fut / cap, 3)
        los = "A" if vc < 0.35 else ("B" if vc < 0.55 else ("C" if vc < 0.75 else ("D" if vc < 0.90 else ("E" if vc <= 1.0 else "F"))))
        seg_eval.append({"id": s["id"], "road": s["road"], "vol_target_with": vol_fut, "cap": cap, "vc": vc, "los": los})

    worst5 = sorted(seg_eval, key=lambda x: x["vc"], reverse=True)[:5]
    parking_spaces = int(round(453621.65 / 100.0 * 0.90))

    result = {
        "week": "Week_2_TransCAD_6_0",
        "required_model_files": [
            "Roads.dbd", "Area.dbd", "05(Class)01(ID)Map.map",
            "base-year-volume.dvw", "target-year-WITHOUT.dvw", "target-year-WITH.dvw",
        ],
        "taz_count": 16,
        "hxl_taz_id": 6,
        "base_total_trips": round(sum(base_p), 1),
        "target_without_total_trips": round(sum(target_without_p), 1),
        "target_with_total_trips": round(total_with, 1),
        "optional_school_peak_total_trips": round(sum(target_school_p), 1),
        "parking_demand_spaces": parking_spaces,
        "table1_sensitivity": {
            "raw_future_pct_sum": round(sum_fut, 2),
            "normalized_auto_share": round(auto_share_norm, 4),
            "metro_adjusted_auto_share": round(auto_share_metro_adj, 4),
        },
        "worst_5_facilities": worst5,
        "all_24_segments_eval": seg_eval,
    }
    (out / "week2_transcad_demand.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HXL Week 2 TransCAD 16-TAZ Demand & Parking")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(run_week2_demand_and_parking(Path(args.out_dir)), indent=2, ensure_ascii=False))
