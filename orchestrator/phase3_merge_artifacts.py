# -*- coding: utf-8 -*-
"""Merge per-scenario Synchro artifacts into one complete 8-scenario payload (v1.00, Py3.8)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
FIX_KIT = KIT_ROOT / "phase3_fix_kit" / "ATSV_Workbuddy_Phase3_Fix_v1.00"
if str(FIX_KIT) not in sys.path:
    sys.path.insert(0, str(FIX_KIT))
from synchro_opt.utdf_opt_engineer import verify_synchro_opt_vs_base_gate  # noqa: E402

ART = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts" / "synchro_real_run.json"
METRICS = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro_real_metrics.json"
WORK = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts"


def load(name):
    p = WORK / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main() -> int:
    # Collect runs from every partial artifact file produced by --only runs.
    partials = ["synchro_real_run.json", "year5_part.json", "cur_base.json",
                "cur_opt.json", "xibu_base.json", "xibu_opt.json"]
    merged = {}
    for name in partials:
        d = load(name)
        if not d:
            continue
        for r in d.get("runs", []):
            merged[r["scenario_id"]] = r
    runs = [merged[k] for k in sorted(merged)]
    assert len(runs) == 8, "expected 8 scenarios, got %d: %s" % (len(runs), sorted(merged))

    scenarios = []
    for r in runs:
        sid = r["scenario_id"]
        parts = sid.split("__")
        m = r["metrics"]
        scenarios.append({
            "corridor": parts[0], "year": parts[1],
            "plan": sid.rsplit("__", 1)[-1].upper(),
            "control_delay_s": m.get("control_delay_s"),
            "vc_ratio": m.get("vc_ratio"),
        })
    gate = verify_synchro_opt_vs_base_gate(scenarios)

    payload = {
        "phase": "v1.00-sim-real-phase3",
        "runs": runs,
        "ok_count": sum(1 for r in runs if r["ok"]),
        "total": len(runs),
        "gate": gate,
        "conclusion": "仅使用本轮直接启动 HXL UTDF 产生的原生报告；未使用历史实验数据。",
        "data_note": (
            "核心指标 cycle/control_delay/vc/LOS 来自 Synchro 11 原生 HCM 6th 报告，均为本轮实机产出。"
            "SimTraffic 排队数据以严格解析器核验，空页如实记为 null。"
        ),
    }
    ART.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    METRICS.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    (WORK / "stage_a_gate.json").write_text(json.dumps(gate, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok_count": payload["ok_count"], "total": payload["total"],
                      "gate_passed": gate["passed"], "failed_count": gate["failed_count"]}, ensure_ascii=False))
    return 0 if gate["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
