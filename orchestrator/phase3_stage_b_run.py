# -*- coding: utf-8 -*-
"""Phase 3 Stage B runner: SimTraffic fresh-hst + TfrmSelectRuns select-all + strict report gate.

Runs the real-machine Synchro/SimTraffic orchestrator with the Stage-B runtime
patch installed, then re-parses every SIMTRAFFIC report with the strict
non-cross-line parser so real queue lengths are recorded (or honestly null).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_ROOT = HERE.parent
for p in (str(HERE), str(KIT_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import phase3_simtraffic_patch as patch  # noqa: E402

INSTALL_RESULT = patch.install(verbose=True)
import v100_sim_real_synchro as orch  # noqa: E402

FIX_KIT = KIT_ROOT / "phase3_fix_kit" / "ATSV_Workbuddy_Phase3_Fix_v1.00"
if str(FIX_KIT) not in sys.path:
    sys.path.insert(0, str(FIX_KIT))
from simtraffic_fix import simtraffic_empty_report_probe as st_probe  # noqa: E402


def reparse_all() -> dict:
    art = orch.ART
    data = json.loads(art.read_text(encoding="utf-8"))
    audits = []
    for run in data.get("runs", []):
        sid = run["scenario_id"]
        sim_path = orch.REP_DIR / (sid + "__SIMTRAFFIC.txt")
        if not sim_path.exists():
            continue
        txt = sim_path.read_text(encoding="utf-8-sig", errors="replace")
        audit = st_probe.parse_simtraffic_queue_report_strict(txt)
        audit["scenario_id"] = sid
        audits.append(audit)
        metrics = run.get("metrics", {})
        metrics["max_queue_m"] = audit.get("max_queue_m")
        metrics["q95_queue_m"] = audit.get("q95_queue_m")
        metrics["avg_queue_m"] = audit.get("avg_queue_m")
        metrics["simtraffic_data_available"] = audit.get("simtraffic_data_available")
        metrics["simtraffic_audit"] = audit
        run["metrics"] = metrics
        run["data_completeness"] = "full" if audit.get("simtraffic_data_available") else "simtraffic_queue_unavailable"
    art.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    orch.METRICS.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok_count": sum(1 for r in data.get("runs", []) if r.get("ok")),
        "total": len(data.get("runs", [])),
        "queue_available_count": sum(1 for a in audits if a.get("simtraffic_data_available")),
        "audits": audits,
    }


def main() -> int:
    only = None
    if "--only" in sys.argv:
        idx = sys.argv.index("--only")
        if idx + 1 < len(sys.argv):
            only = sys.argv[idx + 1]
    rc = orch.main(only=only)
    result = reparse_all()
    result["orchestrator_rc"] = rc
    result["patch_install"] = INSTALL_RESULT
    out = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts" / "stage_b_audit.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "orchestrator_rc": rc,
        "ok_count": result["ok_count"],
        "total": result["total"],
        "queue_available_count": result["queue_available_count"],
    }, ensure_ascii=False))
    return 0 if rc == 0 else rc


if __name__ == "__main__":
    raise SystemExit(main())
