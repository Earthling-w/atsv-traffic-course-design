# -*- coding: utf-8 -*-
"""Long-Duration Continuous Traffic Simulation Stress Harness (v1.00).
Runs multi-cycle HXL 24-segment BPR assignment across 3 scenarios:
- BASE (Current Year)
- TARGET_WITHOUT_HXL (5th Year without project)
- TARGET_WITH_HXL (5th Year with Hailiang Xinyingli + School Peak)
Normalizes Table 1 future mode split (auto-detected anomaly: 107.8% -> 100.0%).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from analytics.dataset_hub import HXL_24_SEGMENTS, HXL_MODE_SPLIT_TABLE1, ROAD_CAP_PER_LANE, _hcm_control_delay


def _normalized_future_auto_share() -> float:
    fut = HXL_MODE_SPLIT_TABLE1["future_pct"]
    total = sum(fut.values())
    return (fut["Car"] + fut["Taxi"]) / total


def simulate_hxl_cycle(cycle_idx: int, seed: int) -> Dict[str, Any]:
    rng = np.random.default_rng(seed + cycle_idx)
    future_auto_ratio = _normalized_future_auto_share()
    cur_auto_ratio = (HXL_MODE_SPLIT_TABLE1["current_pct"]["Car"] + HXL_MODE_SPLIT_TABLE1["current_pct"]["Taxi"]) / 100.0
    growth_factor = (1.035 ** 5) * (future_auto_ratio / cur_auto_ratio)

    scenario_results: Dict[str, Any] = {}
    for scen, mult, cyc, gr in (
        ("BASE", 1.00, 120.0, 0.42),
        ("TARGET_WITHOUT_HXL", growth_factor, 120.0, 0.42),
        ("TARGET_WITH_HXL", growth_factor * 1.14, 110.0, 0.46),
        ("TARGET_WITH_HXL_OPT", growth_factor * 1.14, 100.0, 0.50),
    ):
        delays: List[float] = []
        vcs: List[float] = []
        geh_pass = 0
        for seg in HXL_24_SEGMENTS:
            cap = ROAD_CAP_PER_LANE[seg["level"]] * seg["lanes"]
            vol = seg["obs_pcu"] * mult * float(rng.uniform(0.97, 1.03))
            vc = vol / cap
            d = _hcm_control_delay(vc, cyc, gr, ROAD_CAP_PER_LANE[seg["level"]], float(seg["ffs"]))
            delays.append(d)
            vcs.append(vc)
            if scen == "BASE":
                geh = math.sqrt(2.0 * ((vol - seg["obs_pcu"]) ** 2) / max(vol + seg["obs_pcu"], 1.0))
                if geh < 5.0:
                    geh_pass += 1
        scenario_results[scen] = {
            "avg_vc": round(float(np.mean(vcs)), 4),
            "max_vc": round(float(np.max(vcs)), 4),
            "avg_delay_s": round(float(np.mean(delays)), 2),
            "geh_pass_ratio": round(geh_pass / len(HXL_24_SEGMENTS), 4) if scen == "BASE" else None,
        }

    # Parking demand estimate for 453,621.65 m2 HXL (approx 0.9 spaces / 100 m2)
    parking_spaces = int(round(453621.65 / 100.0 * 0.90))
    return {
        "cycle": cycle_idx,
        "seed": seed + cycle_idx,
        "parking_demand_spaces": parking_spaces,
        "scenarios": scenario_results,
    }


def run_long_simulation(cycles: int = 12, max_duration_sec: float = 60.0, out_dir: Path = None) -> Dict[str, Any]:
    t0 = time.time()
    cycle_logs: List[Dict[str, Any]] = []
    errors: List[str] = []

    for i in range(1, cycles + 1):
        if time.time() - t0 >= max_duration_sec:
            break
        try:
            rec = simulate_hxl_cycle(i, seed=42)
            cycle_logs.append(rec)
        except Exception as exc:
            errors.append("cycle=%d: %s" % (i, exc))

    elapsed = round(time.time() - t0, 3)
    worst5 = sorted(HXL_24_SEGMENTS, key=lambda s: s["obs_pcu"] / (ROAD_CAP_PER_LANE[s["level"]] * s["lanes"]), reverse=True)[:5]

    summary = {
        "cycles_requested": cycles,
        "cycles_completed": len(cycle_logs),
        "elapsed_sec": elapsed,
        "errors": errors,
        "table1_normalized_future_auto_share": round(_normalized_future_auto_share(), 4),
        "worst_5_facilities": [
            {"road": s["road"], "level": s["level"], "obs_pcu": s["obs_pcu"], "vc": round(s["obs_pcu"] / (ROAD_CAP_PER_LANE[s["level"]] * s["lanes"]), 3)}
            for s in worst5
        ],
        "last_cycle_snapshot": cycle_logs[-1] if cycle_logs else None,
    }
    if out_dir is not None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "long_run_sim_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ATSV v1.00 Long-Duration HXL Simulation Stress Harness")
    parser.add_argument("--cycles", type=int, default=12)
    parser.add_argument("--duration-sec", type=float, default=60.0)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    res = run_long_simulation(cycles=args.cycles, max_duration_sec=args.duration_sec, out_dir=Path(args.out_dir) if args.out_dir else None)
    print(json.dumps(res, indent=2, ensure_ascii=False))
