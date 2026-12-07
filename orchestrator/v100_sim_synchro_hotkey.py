# -*- coding: utf-8 -*-
"""v1.00-sim probe: Synchro UTDF import via Ctrl+O / Ctrl+S, zero ribbon mouse."""
from __future__ import annotations
import ctypes
import json
import win32gui
import win32con
import win32clipboard
import sys
import time
from pathlib import Path
VENDOR = Path(__file__).resolve().parent.parent / "vendor_imported" / "synchro_studio"
sys.path.insert(0, str(VENDOR))
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from src.core import win32_core  # noqa: E402

CONFIG = str(VENDOR / "config" / "default_platform_config.json")
ATLAS = str(VENDOR / "config" / "ui_atlas_normalized.json")
ROOT = Path(__file__).resolve().parent.parent
UTDF = ROOT / "projects" / "hxl_course_design_v1_00" / "synchro" / "Xifeng_Rd__Year_5_with_HXL__OPT.utdf.csv"
SYN = UTDF.with_suffix(".syn")


def wait_dialog(timeout: float = 10.0) -> int:
    end = time.time() + timeout
    while time.time() < end:
        wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
        if wins:
            return int(wins[0]["hwnd"])
        time.sleep(0.25)
    return 0


def main() -> None:
    d = SynchroDriver(CONFIG, ATLAS)
    d.ensure_launched()
    win32_core.send_hotkey(win32_core.VK_CONTROL, ord("O"), settle=0.8)
    dlg = wait_dialog()
    print("OPEN_DLG", dlg)
    if not dlg:
        return
    win32_core.set_file_dialog_path(dlg, str(UTDF), confirm=True)
    time.sleep(2.0)
    print("AFTER_OPEN", json.dumps(win32_core.find_windows(class_substr="#32770", visible_only=True), ensure_ascii=False))
    win32_core.send_hotkey(win32_core.VK_CONTROL, ord("S"), settle=0.8)
    dlg2 = wait_dialog()
    print("SAVE_DLG", dlg2)
    if dlg2:
        edits = [c for c in win32_core.find_child_controls(dlg2, visible_only=True)
                 if str(c.get("class", "")).lower() == "edit"]
        edits.sort(key=lambda c: c["rect"][1])
        print("EDITS", json.dumps(edits, ensure_ascii=False))
        if edits:
            win32clipboard.OpenClipboard()
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(str(SYN), win32clipboard.CF_UNICODETEXT)
            win32clipboard.CloseClipboard()
            ex, ey = edits[0]["center"]
            win32_core.click(int(ex), int(ey), settle=0.2)
            win32_core.send_hotkey(win32_core.VK_CONTROL, ord("V"), settle=0.4)
            print("EDIT_TEXT", win32_core.get_window_text(int(edits[0]["hwnd"])))
        btns = win32_core.find_child_controls(dlg2, class_hints=["Button"], text_hints=["保存", "Save"], visible_only=True)
        print("SAVE_BTNS", json.dumps(btns, ensure_ascii=False))
        if btns:
            cx, cy = btns[0]["center"]
            win32_core.click(int(cx), int(cy), settle=0.5)
        time.sleep(2.0)
    print("AFTER_SAVE_DIALOGS", json.dumps(win32_core.find_windows(class_substr="#32770", visible_only=True), ensure_ascii=False))
    print("SYN_EXISTS", SYN.exists(), SYN.stat().st_size if SYN.exists() else 0)

if __name__ == "__main__":
    main()
