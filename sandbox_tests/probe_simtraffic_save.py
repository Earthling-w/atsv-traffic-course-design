# -*- coding: utf-8 -*-
"""v1.00-sim-real: enumerate the real window that appears after SimTraffic Save Text."""
from __future__ import annotations

import os
import json
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))


KIT_ROOT = Path(__file__).resolve().parent.parent
SYN_STUDIO = LEGACY_ROOT / "Synchro" / "synchro11_universal_studio"
SYN_SCRIPTS = LEGACY_ROOT / "Synchro" / "scripts"
for p in (str(SYN_STUDIO), str(SYN_SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)
import v34_syn_and_sim as v34  # noqa: E402
from src.core import win32_core  # noqa: E402
from src.drivers.simtraffic_driver import SimTrafficDriver  # noqa: E402

CFG = str(SYN_STUDIO / "config" / "default_platform_config.json")
ATLAS = str(SYN_STUDIO / "config" / "ui_atlas_normalized.json")
SYN = KIT_ROOT / "projects/hxl_course_design_v1_00/synchro/Xifeng_Rd__Year_5_with_HXL__BASE.syn"
OUT = KIT_ROOT / "reports_v1_00_sim_real/artifacts/simtraffic_save_probe.json"


def main() -> None:
    v34.kill(); time.sleep(1.0)
    sim = SimTrafficDriver(CFG, ATLAS, dry_run=False)
    sim.launch_directly(str(SYN), clean_stale=True)
    dlg, ctrls = sim.open_reports_dialog_robust(retries=3)
    result = {"report_dialog": bool(dlg), "controls": len(ctrls)}
    if dlg:
        sim.configure_reports(dlg, ctrls, ["Queuing Information"], multiple_runs=True)
        rec = sim._find_ctrl(ctrls, "Record Now")
        if rec:
            win32_core.user32.PostMessageW(int(rec["hwnd"]), win32_core.BM_CLICK, 0, 0)
        sim.handle_record_multiple_runs_dialog(num_runs=3, start_run=1)
        wait = sim.wait_recording_finished(timeout_sec=90.0)
        result["wait"] = {k: v for k, v in wait.items() if k != "save_btn"}
        btn = wait.get("save_btn") or {"hwnd": 0, "center": (859, 500)}
        result["save_btn"] = btn
        if wait.get("ok"):
            try:
                win32_core.user32.SetForegroundWindow(int(wait.get("dlg_hwnd", dlg)))
            except Exception:
                pass
            time.sleep(0.3)
            win32_core.click(int(btn["center"][0]), int(btn["center"][1]), settle=1.2)
            wins = win32_core.find_windows(visible_only=True)
            result["windows_after_click"] = [w for w in wins if str(w.get("process_name", "")).lower() in
                                             ("synchro11.exe", "simtraffic11.exe")]
            for w in result["windows_after_click"][:8]:
                hwnd = int(w["hwnd"])
                ctrls2 = win32_core.find_child_controls(hwnd, visible_only=True)
                w["child_sample"] = [{"class": c.get("class"), "text": str(c.get("text"))[:80],
                                      "rect": c.get("rect")} for c in ctrls2[:20]]
    v34.kill()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"report_dialog": result["report_dialog"],
                      "windows_after_click": len(result.get("windows_after_click", []))}, ensure_ascii=False))

if __name__ == "__main__":
    main()
