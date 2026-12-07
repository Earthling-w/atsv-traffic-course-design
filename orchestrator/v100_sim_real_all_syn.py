# -*- coding: utf-8 -*-
"""v1.00-sim-real: generate all 8 genuine HXL .syn with single-scenario isolation."""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List
KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_ROOT / "orchestrator"))
from v100_sim_real_synchro import make_syn_direct, v34  # noqa: E402
SYN_DIR = KIT_ROOT / "projects/hxl_course_design_v1_00/synchro"
OUT = KIT_ROOT / "reports_v1_00_sim_real/artifacts/all_syn.json"


def main() -> int:
    rows: List[Dict[str, Any]] = []
    utdfs = sorted(SYN_DIR.glob("*.utdf.csv"))
    order = sorted(utdfs, key=lambda p: (0 if "Year_5" in p.name else 1,
                                         0 if "Xifeng" in p.name else 1,
                                         0 if p.name.endswith("BASE.utdf.csv") else 1))
    for u in order:
        sid = u.stem.replace(".utdf", "")
        syn = SYN_DIR / (sid + ".syn")
        t0 = time.time()
        res = make_syn_direct(u, syn)
        v34.kill(); time.sleep(1.0)
        rows.append({"scenario_id": sid, "result": res, "elapsed_sec": round(time.time()-t0, 2)})
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps({"runs": rows, "ok_count": sum(1 for r in rows if r["result"].get("ok"))},
                                  indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok_count": sum(1 for r in rows if r["result"].get("ok")), "total": len(rows)}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
