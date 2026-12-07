# -*- coding: utf-8 -*-
"""v1.00-sim-fix: attempt HXL Synchro .syn persistence using the mature vendor driver only."""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
VENDOR = KIT_ROOT / "vendor_imported" / "synchro_studio"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from src.core import win32_core  # noqa: E402

CFG = str(VENDOR / "config" / "default_platform_config.json")
ATLAS = str(VENDOR / "config" / "ui_atlas_normalized.json")
SYN_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro"
OUT = KIT_ROOT / "reports_v1_00_sim_fix" / "artifacts" / "synchro_mature_driver_attempt.json"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    utdfs = sorted(SYN_DIR.glob("*.utdf.csv"))
    for u in utdfs:
        driver = SynchroDriver(CFG, ATLAS)
        time.sleep(1.0)
        sid = u.stem.replace(".utdf", "")
        cycle = 100 if sid.endswith("OPT") else 120
        syn = SYN_DIR / (sid + ".syn")
        t0 = time.time()
        try:
            res = driver.utdf_to_syn(str(u), str(syn), lock_cycle_sec=cycle)
        except Exception as exc:
            res = {"ok": False, "error": str(exc)}
        rows.append({
            "scenario_id": sid,
            "utdf": str(u),
            "syn_target": str(syn),
            "driver_result": res,
            "syn_exists": syn.exists(),
            "syn_bytes": syn.stat().st_size if syn.exists() else 0,
            "elapsed_sec": round(time.time() - t0, 2),
        })
        win32_core.kill_synchro_suite()
        time.sleep(3.0)
    report = {
        "phase": "v1.00-sim-fix",
        "driver": "vendor_imported/synchro_studio/src/drivers/synchro_driver.py",
        "attempts": rows,
        "persisted_syn_count": sum(1 for r in rows if r["syn_exists"]),
        "total": len(rows),
        "conclusion": ("Mature driver did not persist any HXL .syn in this desktop session. "
                       "No HXL Synchro/SimTraffic measured values are claimed."),
    }
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"persisted_syn_count": report["persisted_syn_count"], "total": report["total"]}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
