# -*- coding: utf-8 -*-
"""v1.00-sim temporary UI probe for Synchro ribbon controls."""
from __future__ import annotations
import json
import sys
from pathlib import Path

VENDOR = Path(__file__).resolve().parent.parent / "vendor_imported" / "synchro_studio"
sys.path.insert(0, str(VENDOR))
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from src.core import win32_core  # noqa: E402

CONFIG = str(VENDOR / "config" / "default_platform_config.json")
ATLAS = str(VENDOR / "config" / "ui_atlas_normalized.json")


def dump(hwnd: int, label: str) -> None:
    ctrls = win32_core.find_child_controls(hwnd, visible_only=True)
    print("=== %s hwnd=%s controls=%d ===" % (label, hwnd, len(ctrls)))
    for c in ctrls[:120]:
        print(json.dumps({"class": c.get("class"), "text": c.get("text"), "rect": c.get("rect")}, ensure_ascii=False))


def main() -> None:
    d = SynchroDriver(CONFIG, ATLAS)
    hwnd = d.ensure_launched()
    dump(hwnd, "MAIN")
    # Try direct Win32 clicks at the cached normalized coordinates.
    cl, ct, cr, cb = win32_core.get_client_screen_rect(hwnd)
    cw, ch = cr - cl, cb - ct
    tx = cl + int(round(0.18153 * cw))
    ty = ct + int(round(0.03738 * ch))
    print("CLICK_TAB", tx, ty, "client", (cl, ct, cr, cb))
    win32_core.click(tx, ty, settle=0.8)
    dump(hwnd, "AFTER_TAB_CLICK")
    ax = cl + int(round(0.120 * cw))
    ay = ct + 51
    print("CLICK_ACTION", ax, ay)
    win32_core.click(ax, ay, settle=1.2)
    dump(hwnd, "AFTER_ACTION_CLICK")
    print("DIALOGS", json.dumps(win32_core.find_windows(class_substr="#32770", visible_only=True), ensure_ascii=False))

if __name__ == "__main__":
    main()
