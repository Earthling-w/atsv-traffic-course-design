# -*- coding: utf-8 -*-
"""v1.00-sim UIA probe for Synchro 11 ribbon tabs."""
from __future__ import annotations
import sys
from pathlib import Path

VENDOR = Path(__file__).resolve().parent.parent / "vendor_imported" / "synchro_studio"
sys.path.insert(0, str(VENDOR))
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
import uiautomation as uia  # noqa: E402

CONFIG = str(VENDOR / "config" / "default_platform_config.json")
ATLAS = str(VENDOR / "config" / "ui_atlas_normalized.json")


def main() -> None:
    d = SynchroDriver(CONFIG, ATLAS)
    hwnd = d.ensure_launched()
    win = uia.ControlFromHandle(hwnd)
    print("WINDOW", win.Name, win.ClassName, win.BoundingRectangle)
    frontier = [win]
    for depth in range(1, 5):
        print("=== DEPTH", depth, "===")
        nxt = []
        count = 0
        for parent in frontier:
            for c in parent.GetChildren():
                nxt.append(c)
                name = str(c.Name or "").strip()
                ctype = str(c.ControlType or "").strip()
                if not name and "Tab" not in ctype and "Button" not in ctype:
                    continue
                print(ctype, repr(name[:60]), c.BoundingRectangle)
                count += 1
                if count >= 80:
                    break
            if count >= 80:
                break
        frontier = nxt


if __name__ == "__main__":
    main()
