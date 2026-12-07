# -*- coding: utf-8 -*-
"""Prolonged Real Course-Design Simulation Runner (v1.00)."""
from __future__ import annotations

import argparse
import json
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from course_design.hxl_data import HXL_24_SEGMENTS, ROAD_CAP_PER_LANE
from course_design.hxl_week3_vissim_cad import WORST_5_SOLUTIONS, run_week3_vissim_and_cad


def run_prolonged_course_sim(duration_sec: float = 15.0, project_dir: Path = None, out_dir: Path = None) -> Dict[str, Any]:
    if project_dir and not (Path(project_dir) / "week3_vissim_cad.json").exists():
        run_week3_vissim_and_cad(Path(project_dir))

    tracemalloc.start()
    mem_start_kb, _ = tracemalloc.get_traced_memory()
    t0 = time.time()
    rng = np.random.default_rng(20261202)

    batches = 0
    queues: Dict[str, float] = {s["road"]: 0.0 for s in HXL_24_SEGMENTS}
    peak_queues: Dict[str, float] = {s["road"]: 0.0 for s in HXL_24_SEGMENTS}
    anomalies: List[str] = []

    while time.time() - t0 < duration_sec:
        batches += 1
        for _ in range(100):
            for seg in HXL_24_SEGMENTS:
                road = seg["road"]
                sol = WORST_5_SOLUTIONS.get(road)
                cap_lane = ROAD_CAP_PER_LANE[seg["level"]]
                lanes = seg["lanes"] + (sol["add_lanes"] if sol else 0)
                cap_sec = (cap_lane * lanes * (sol["tsp_gain"] if sol else 1.0)) / 3600.0
                arr_rate = (seg["obs_pcu"] * 1.668 * (sol["divert"] if sol else 0.88)) / 3600.0
                arr = float(rng.poisson(max(arr_rate, 0.05)))
                dep = min(queues[road] + arr, cap_sec * 1.05)
                queues[road] = max(0.0, queues[road] + arr - dep)
                if queues[road] > peak_queues[road]:
                    peak_queues[road] = queues[road]
                if queues[road] > 500.0:
                    anomalies.append("Queue > 500 veh on %s at batch=%d" % (road, batches))
        time.sleep(0.02)

    mem_end_kb, mem_peak_kb = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    result = {
        "mode": "prolonged_sim",
        "elapsed_sec": round(time.time() - t0, 3),
        "batches_executed": batches,
        "simulated_seconds": batches * 100,
        "memory_start_kb": round(mem_start_kb / 1024.0, 2),
        "memory_end_kb": round(mem_end_kb / 1024.0, 2),
        "memory_peak_kb": round(mem_peak_kb / 1024.0, 2),
        "memory_growth_kb": round((mem_end_kb - mem_start_kb) / 1024.0, 2),
        "memory_leak_detected": (mem_end_kb - mem_start_kb) / 1024.0 > 2048.0,
        "anomalies": anomalies[:20],
        "top5_peak_queues_veh": sorted(
            [{"road": k, "peak_queue_veh": round(v, 2)} for k, v in peak_queues.items()],
            key=lambda x: x["peak_queue_veh"],
            reverse=True,
        )[:5],
    }
    if out_dir is not None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "prolonged_course_sim.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def run_desktop_real_check(project_dir: Path, out_dir: Path) -> Dict[str, Any]:
    checks: Dict[str, Any] = {}
    for mod_name, cls_name in (
        ("adapters.arcmap_adapter.bridge_py3", "ArcMapBridge"),
        ("adapters.transcad_adapter.tcad_driver", "TransCAD6Driver"),
    ):
        try:
            __import__(mod_name, fromlist=[cls_name])
            checks[cls_name] = {"available": True}
        except Exception as exc:
            checks[cls_name] = {"available": False, "reason": str(exc)}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    res = {"mode": "desktop_real", "project_dir": str(project_dir), "checks": checks}
    (out / "desktop_real_status.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    return res


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ATSV v1.00 Prolonged Course-Design Simulation Runner")
    parser.add_argument("--mode", choices=["prolonged_sim", "desktop_real"], default="prolonged_sim")
    parser.add_argument("--duration-sec", type=float, default=15.0)
    parser.add_argument("--project-dir", default=str(KIT_ROOT / "projects" / "hxl_course_design_v1_00"))
    parser.add_argument("--out-dir", default=str(KIT_ROOT / "reports_v1_00" / "artifacts"))
    args = parser.parse_args()
    if args.mode == "desktop_real":
        print(json.dumps(run_desktop_real_check(Path(args.project_dir), Path(args.out_dir)), indent=2, ensure_ascii=False))
    else:
        print(json.dumps(run_prolonged_course_sim(args.duration_sec, Path(args.project_dir), Path(args.out_dir)), indent=2, ensure_ascii=False))
