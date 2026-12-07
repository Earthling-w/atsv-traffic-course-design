# -*- coding: utf-8 -*-
"""v1.00-sim scan of Synchro ribbon tab hit area."""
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
    base = groups(hwnd)
    print("BASE", base)
    hits = []
    for y in (12, 20, 28, 36, 44, 52, 60):
        for x in range(20, 520, 40):
            win32_core.click(x, y, settle=0.18)
            g = groups(hwnd)
            if g != base:
                hits.append((x, y, g))
                print("HIT", x, y, g)
                # restore Home tab by clicking the first discovered home hit later; just continue
    print("HITS", hits)

if __name__ == "__main__":
    main()
