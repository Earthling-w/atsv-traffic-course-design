# -*- coding: utf-8 -*-
"""Phase 7 orchestration: non-blocking -b modal pump plus optional Tier-2 fallback."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict

KIT_ROOT = Path(__file__).resolve().parent.parent
for _p in (
    str(KIT_ROOT / "kits_imported/phase7_vissim_batch_unlock_kit_v1_00"),
    str(KIT_ROOT / "kits_imported/phase6_vissim_breakthrough_kit_v1_00"),
    str(KIT_ROOT),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from vissim_batch_unlock.vissim2026_batch_modal_runner import (  # noqa: E402
    has_eval_output,
    prepare_byte_identical_work_copy,
    run_vissim_batch_with_modal_pump,
    scan_fresh_vissim_all_outputs,
)
from vissim_breakthrough.vissim2026_cli_and_quickmode_runner import run_vissim_tier2_cli_load_quickmode  # noqa: E402
from orchestrator.phase6_dialog_rescue_run import DialogRescuer  # noqa: E402
from orchestrator.phase6_run_tiers import ModalWatcher, kill_vissim  # noqa: E402

VISSIM_EXE = r"C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe"
SRC_DIR = KIT_ROOT / "projects/hxl_course_design_v1_00/vissim_models"
WORK_DIR = KIT_ROOT / "projects/hxl_course_design_v1_00/vissim_models_phase7"
ART = KIT_ROOT / "reports_v1_00_sim_real/artifacts"


def run_one(name: str) -> Dict[str, Any]:
    kill_vissim()
    time.sleep(3.0)
    copy_path = prepare_byte_identical_work_copy(SRC_DIR / name, WORK_DIR)
    tier1 = run_vissim_batch_with_modal_pump(VISSIM_EXE, copy_path, [WORK_DIR], timeout_sec=180.0)
    row: Dict[str, Any] = {"model": name, "copy": str(copy_path), "tier1": tier1,
                           "ok": has_eval_output(tier1.get("outputs", {}))}
    if not row["ok"]:
        kill_vissim()
        time.sleep(3.0)
        watcher = ModalWatcher().start()
        rescuer = DialogRescuer(name.replace(".inpx", "")).start()
        launch_ts = time.time()
        try:
            tier2 = run_vissim_tier2_cli_load_quickmode(
                VISSIM_EXE, copy_path, [WORK_DIR], settle_sec=8.0, poll_timeout_sec=120.0)
        finally:
            rescue_actions = rescuer.finish()
            modal_records = watcher.finish()
            kill_vissim()
        outputs = scan_fresh_vissim_all_outputs([WORK_DIR], launch_ts)
        row["tier2"] = tier2
        row["tier2_rescue_actions"] = rescue_actions
        row["tier2_modal_records"] = modal_records
        row["tier2_all_outputs"] = outputs
        row["ok"] = has_eval_output(outputs)
    return row


def main() -> int:
    names = [a for a in sys.argv[1:] if a.endswith(".inpx")]
    if not names:
        names = ["HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"]
    rows = []
    for name in names:
        print("[PHASE7] running %s" % name, flush=True)
        row = run_one(name)
        rows.append(row)
        print("[PHASE7] %s ok=%s tier1=%s modal_events=%s" % (
            name, row["ok"], row["tier1"].get("reason", row["tier1"].get("returncode")),
            len(row["tier1"].get("modal_events", []))), flush=True)
        ART.mkdir(parents=True, exist_ok=True)
        (ART / ("phase7_%s_result.json" % name.replace(".inpx", ""))).write_text(
            json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"phase": "phase7-batch-unlock", "models": rows,
               "ok_count": sum(1 for r in rows if r["ok"]), "total": len(rows)}
    out = ART / "phase7_batch_unlock_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok_count": summary["ok_count"], "total": summary["total"],
                      "log": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
