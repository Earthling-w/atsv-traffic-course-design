# -*- coding: utf-8 -*-
"""v1.00-sim-real: UIA inspection of Synchro ribbon after a genuine HXL .syn is open."""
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
import uiautomation as uia  # noqa: E402
CFG = str(STUDIO / "config" / "default_platform_config.json")
ATLAS = str(STUDIO / "config" / "ui_atlas_normalized.json")
SYN = KIT_ROOT / "projects/hxl_course_design_v1_00/synchro/Xifeng_Rd__Year_5_with_HXL__BASE.syn"
OUT = KIT_ROOT / "reports_v1_00_sim_real/artifacts/synchro_uia_ribbon.json"


def walk(ctrl, depth=0, limit=6):
    rows = []
    stack = [(ctrl, 0)]
    while stack and len(rows) < 300:
        c, d = stack.pop(0)
        try:
            name = str(c.Name or "").strip()
            ctype = str(c.ControlTypeName or "").strip()
        except Exception:
            continue
        if name or "Button" in ctype:
            rows.append({"depth": d, "type": ctype, "name": name[:100],
                         "class": str(c.ClassName or ""), "rect": str(c.BoundingRectangle)})
        if d < limit:
            try:
                stack.extend((x, d + 1) for x in c.GetChildren())
            except Exception:
                pass
    return rows


def main() -> None:
    v34.kill(); time.sleep(1.0)
    drv = SynchroDriver(CFG, ATLAS)
    hwnd = drv.ensure_launched()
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
    root = uia.ControlFromHandle(hwnd)
    rows = walk(root)
    keys = [r for r in rows if any(k in r["name"].lower() for k in ("report", "hcm", "intersection", "arterial", "queue"))]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"total": len(rows), "key_controls": keys}, indent=2, ensure_ascii=False), encoding="utf-8")
    v34.kill()
    print(json.dumps({"total": len(rows), "key_count": len(keys)}, ensure_ascii=False))

if __name__ == "__main__":
    main()
