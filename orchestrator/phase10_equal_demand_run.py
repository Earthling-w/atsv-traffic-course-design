# -*- coding: utf-8 -*-
"""Phase 10: run BASE and equal-demand OPT in PTV VISSIM 2026 Student (3 seeds per model).

Reuses the Phase 8 pure-ctypes runner verbatim: it reveals the filter message panel, closes it,
sends Ctrl+Q + F5, saves a valid `.inpx` once if the Save-As dialog appears, waits for fresh
native outputs, and exits the GUI gracefully. `numRuns=3` with `randSeed=42` and
`randSeedIncr=1` inside each model yields 1.db / 2.db / 3.db (seeds 42 / 43 / 44) per launch.
"""

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase10_eq3600"
ART = ROOT / "reports_v1_00_sim_real" / "artifacts"
sys.path.insert(0, str(ROOT))
os.environ["PHASE8_WORK"] = str(WORK)

import orchestrator.phase8_msg_read_v2 as runner  # noqa: E402

MODELS = ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT_eq3600.inpx")


def main() -> int:
    started = time.time()
    results = []
    for name in MODELS:
        print("[PHASE10] launching %s" % name, flush=True)
        res = runner.run(name, budget=260.0)
        results.append(res)
        dbs = [Path(x["path"]) for x in res["outputs"].get("db", [])]
        print("[PHASE10] %s ok=%s dbs=%d err=%d msgs=%d" % (
            name, res["ok"], len(dbs), len(res["outputs"].get("err", [])),
            len(res["msg_rows"])), flush=True)
        for db in sorted(dbs):
            print("[PHASE10]   %s %d bytes" % (db.name, db.stat().st_size), flush=True)

    payload = {
        "work_dir": str(WORK),
        "runner": "orchestrator/phase8_msg_read_v2.py (pure ctypes)",
        "models": results,
        "ok_count": sum(1 for r in results if r["ok"]),
        "total": len(results),
        "elapsed_s": round(time.time() - started, 1),
    }
    out = ART / "phase10_equal_demand_runs.json"
    ART.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[PHASE10] evidence -> %s" % out, flush=True)
    return 0 if payload["ok_count"] == payload["total"] else 2


if __name__ == "__main__":
    sys.exit(main())
