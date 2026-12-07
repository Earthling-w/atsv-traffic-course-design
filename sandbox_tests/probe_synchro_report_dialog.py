# -*- coding: utf-8 -*-
"""v1.00-sim-real: enumerate the real window after Synchro Reports->Intersection."""
from __future__ import annotations

import os
import json
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

KIT_ROOT = Path(__file__).resolve().parent.parent
STUDIO = LEGACY_ROOT / "Synchro" / "synchro11_universal_studio"
SCRIPTS = LEGACY_ROOT / "Synchro" / "scripts"
for p in (str(STUDIO), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)
import v34_syn_and_sim as v34  # noqa: E402
from src.core import win32_core  # noqa: E402
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
CFG = str(STUDIO / "config" / "default_platform_config.json")
ATLAS = str(STUDIO / "config" / "ui_atlas_normalized.json")
SYN = KIT_ROOT / "projects/hxl_course_design_v1_00/synchro/Xifeng_Rd__Year_5_with_HXL__BASE.syn"
OUT = KIT_ROOT / "reports_v1_00_sim_real/artifacts/synchro_report_dialog_probe.json"


def main() -> None:
    v34.kill(); time.sleep(1.0)
    drv = SynchroDriver(CFG, ATLAS)
    drv.ensure_launched()
    hwnd = drv.hwnd
    v34.activate(hwnd)
    win32_core.send_hotkey(win32_core.VK_CONTROL, ord("O"), settle=0.9)
    deadline = time.time() + 10
    dlg = 0
    while time.time() < deadline:
        wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
        if wins:
            dlg = int(wins[0]["hwnd"]); break
        time.sleep(0.3)
    if dlg:
        win32_core.set_file_dialog_path(dlg, str(SYN), confirm=True)
    time.sleep(2.0)
    v34.activate(hwnd)
    win32_core.click(640, 700, settle=0.6)
    before = [w for w in win32_core.find_windows(visible_only=True) if w.get("process_name") == "synchro11.exe"]
    drv._click_ribbon_action("Report_HCM6th")
    time.sleep(1.5)
    after = [w for w in win32_core.find_windows(visible_only=True) if w.get("process_name") == "synchro11.exe"]
    new = [w for w in after if w["hwnd"] not in {x["hwnd"] for x in before}]
    result = {"opened": bool(dlg), "before_classes": [w["class"] for w in before],
              "after_classes": [w["class"] for w in after], "new_windows": new,
              "report_setup_found": bool(win32_core.find_windows(class_substr="TfrmReportSetup", visible_only=True))}
    v34.kill()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"opened": result["opened"], "new": len(new), "report_setup": result["report_setup_found"]}, ensure_ascii=False))

if __name__ == "__main__":
    main()
