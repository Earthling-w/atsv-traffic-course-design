# -*- coding: utf-8 -*-
"""ATSV v1.45 Week-3 driver: consume Week-2 handoff, couple demand, press F5 for real VISSIM runs."""
from __future__ import print_function

import json
import sqlite3
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.week3_real_vissim_and_report_v145 import (
    couple_week2_demand_into_inpx,
    launch_real_vissim_and_trigger_f5,
    load_and_verify_week2_handoff,
    verify_fresh_vissim_sqlite,
)

WEEK2 = REPO_ROOT / "output" / "week2_rework_v145"
OUT = REPO_ROOT / "output" / "week3_real_vissim_v145"
SRC = REPO_ROOT / "output" / "ATSV_v143_week3" / "vissim_stage"
VISSIM_EXE = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"
RUN_WAIT_S = 240.0


def sqlite_summary(paths):
    # type: (list) -> dict
    out = []
    for p in sorted(paths):
        row = {"file": str(p), "bytes": p.stat().st_size,
               "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime))}
        try:
            conn = sqlite3.connect(str(p))
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            row["table_count"] = len(tables)
            row["has_network_kpi"] = any("NETWORKPERFORMANCE" in t.upper() for t in tables)
            conn.close()
        except Exception as exc:
            row["table_count"] = 0
            row["has_network_kpi"] = False
            row["error"] = str(exc)
        out.append(row)
    return {"count": len(out), "files": out}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    handoff = load_and_verify_week2_handoff(WEEK2 / "week2_handoff_v145.json")
    scale = float(handoff["cal_calibration"]["demand_scale_vs_old_1078_norm"])
    sha = handoff["winner_network_sha256_16"]

    coupling = {}
    for scenario, src_name in (("Before", "0662-DemoStudent-Before.inpx"),
                               ("After", "0662-DemoStudent-After.inpx")):
        coupling[scenario] = couple_week2_demand_into_inpx(
            SRC / src_name, OUT / ("%s.inpx" % scenario), scale, sha)

    runs = {}
    all_fresh = []  # type: list
    earliest_launch = time.time() + 1.0
    for scenario in ("Before", "After"):
        inpx = OUT / ("%s.inpx" % scenario)
        shot = OUT / ("real_f5_%s.png" % scenario)
        res = launch_real_vissim_and_trigger_f5(VISSIM_EXE, inpx, shot, run_wait_s=RUN_WAIT_S)
        earliest_launch = min(earliest_launch, float(res["launch_epoch"]))
        # VISSIM writes seed databases next to the model as <stem>.results/N.db.
        fresh = [p for p in OUT.rglob("*.db") if p.stat().st_mtime > float(res["launch_epoch"])]
        res["fresh_sqlite"] = [str(p) for p in fresh]
        runs[scenario] = res
        all_fresh.extend(fresh)

    gate = verify_fresh_vissim_sqlite(all_fresh, earliest_launch,
                                      coupling["Before"]["new_total_veh_h"])
    manifest = {
        "week2_handoff": str(WEEK2 / "week2_handoff_v145.json"),
        "week2_gate_status": handoff["week2_gate_status"],
        "demand_scale": scale,
        "coupling": coupling,
        "runs": runs,
        "fresh_sim_gate": gate,
        "sqlite": sqlite_summary(all_fresh),
    }
    (OUT / "ATSV_v145_Week3_RealVissim_Manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "gate": gate["gate_status"], "fresh_count": gate["fresh_sqlite_count"],
        "failures": gate["failures"], "coupling": coupling,
        "runs": {k: {"f5": v.get("f5_sent"), "shot": v.get("screenshot_captured"),
                     "fresh": len(v.get("fresh_sqlite", []))} for k, v in runs.items()},
    }, indent=2, ensure_ascii=False))
    if gate["gate_status"] != "FRESH_SIM_VERIFIED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
