# -*- coding: utf-8 -*-
"""v1.00-sim probe for Synchro ribbon Alt accelerators."""
from __future__ import annotations
import sys
from pathlib import Path
VENDOR = Path(__file__).resolve().parent.parent / "vendor_imported" / "synchro_studio"
sys.path.insert(0, str(VENDOR))
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from src.core import win32_core  # noqa: E402

CONFIG = str(VENDOR / "config" / "default_platform_config.json")
ATLAS = str(VENDOR / "config" / "ui_atlas_normalized.json")


def groups(hwnd: int) -> str:
    return ",".join(str(c.get("text") or "") for c in win32_core.find_child_controls(hwnd, visible_only=True)
                    if c.get("class") == "TdxRibbonGroupBarControl")


def main() -> None:
    d = SynchroDriver(CONFIG, ATLAS)
    hwnd = d.ensure_launched()
    print("BASE", groups(hwnd))
    for ch in "TFROH":
        win32_core.send_key(win32_core.VK_ESCAPE, settle=0.2)
        win32_core.send_hotkey(win32_core.VK_MENU, ord(ch), settle=0.8)
        print("ALT+", ch, groups(hwnd))
    win32_core.send_key(win32_core.VK_ESCAPE, settle=0.2)

if __name__ == "__main__":
    main()
