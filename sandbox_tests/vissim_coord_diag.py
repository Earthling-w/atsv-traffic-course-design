# -*- coding: utf-8 -*-
"""Diagnostic v2: enumerate ALL VISSIM windows + children with rects, dismiss modal.
Fixes closure bug (nonlocal) and enumerates children of every top-level window
(including the 初始化过滤器 dialog) so we can locate 快速模式 / 连续 / 忽略 buttons.
"""
from __future__ import annotations
import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path

EXE = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"
MODEL = Path(__file__).resolve().parent.parent / "projects" / "hxl_course_design_v1_00" / "vissim_models" / "HXL_Xifeng_BASE.inpx"
OUT = Path(__file__).resolve().parent.parent / "sandbox_tests" / "vissim_diag_output.json"
SHOT_DIR = Path(__file__).resolve().parent.parent / "sandbox_tests" / "vissim_diag_screenshots"

user32 = ctypes.windll.user32

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

def get_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value

def get_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value

def get_rect(hwnd: int) -> dict:
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return {"left": r.left, "top": r.top, "right": r.right, "bottom": r.bottom,
            "width": r.right - r.left, "height": r.bottom - r.top}

def get_pid(hwnd: int) -> int:
    pid = ctypes.c_uint()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value

def is_visible(hwnd: int) -> bool:
    return bool(user32.IsWindowVisible(hwnd))

def norm_text(t: str) -> str:
    return t.replace("&", "").strip()

EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)
EnumChildWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)

def enum_vissim():
    """Enumerate all top-level windows owned by Vissim260.exe, then all their children."""
    results = {"tops": [], "children": []}
    vissim_pids = set()

    # Collect all top-level windows and vissim PIDs
    def cb_top(hwnd, lparam):
        try:
            if not is_visible(hwnd):
                return True
            pid = get_pid(hwnd)
            txt = get_text(hwnd)
            cls = get_class(hwnd)
            if "vissim" in cls.lower() or "vissim" in txt.lower() or pid and _is_vissim_pid(pid):
                results["tops"].append({
                    "hwnd": hwnd, "pid": pid, "text": txt, "class": cls,
                    "rect": get_rect(hwnd), "visible": True,
                })
                if pid:
                    vissim_pids.add(pid)
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumWindowsProc(cb_top), 0)

    # Enumerate children of EVERY top-level window (main window AND dialogs)
    def cb_child(hwnd, lparam):
        try:
            if not is_visible(hwnd):
                return True
            pid = get_pid(hwnd)
            if pid not in vissim_pids:
                return True
            txt = get_text(hwnd)
            cls = get_class(hwnd)
            results["children"].append({
                "hwnd": hwnd, "pid": pid, "text": txt, "class": cls,
                "rect": get_rect(hwnd), "visible": True,
                "parent": lparam,
            })
        except Exception:
            pass
        return True

    for top in results["tops"]:
        user32.EnumChildWindows(top["hwnd"], EnumChildWindowsProc(cb_child), ctypes.c_int(top["hwnd"]))

    results["vissim_pids"] = sorted(vissim_pids)
    return results

_VISSIM_PROC = None
def _is_vissim_pid(pid: int) -> bool:
    global _VISSIM_PROC
    if _VISSIM_PROC is None:
        return False
    return pid == _VISSIM_PROC.pid

def dismiss_init_filter(timeout=60):
    """Wait for and dismiss the '初始化过滤器 Vissim' dialog (top-level #32770)."""
    deadline = time.monotonic() + timeout
    dismissed = False
    while time.monotonic() < deadline:
        all_wins = enum_vissim()
        # Find the dialog top-level window
        dialog = None
        for top in all_wins["tops"]:
            txt = norm_text(top["text"])
            if "初始化过滤器" in txt:
                dialog = top
                break
        if dialog:
            # Find 忽略 / 显示 among this dialog's children
            for child in all_wins["children"]:
                if child["parent"] != dialog["hwnd"]:
                    continue
                ctxt = norm_text(child["text"])
                if ctxt in ("忽略", "显示", "始终替换", "Always replace"):
                    user32.SendMessageW(child["hwnd"], 0x00F5, 0, 0)  # WM_COMMAND
                    print(f"  [dismiss] clicked '{ctxt}' (hwnd={child['hwnd']}) parent={dialog['hwnd']}")
                    dismissed = True
                    time.sleep(1.0)
                    return True
        # Also check for 始终替换 on any window
        for child in all_wins["children"]:
            ctxt = norm_text(child["text"])
            if ctxt in ("始终替换", "Always replace"):
                user32.SendMessageW(child["hwnd"], 0x00F5, 0, 0)
                print(f"  [dismiss] clicked 始终替换 (hwnd={child['hwnd']})")
                time.sleep(1.0)
        time.sleep(2.0)
    print(f"  [dismiss] init filter NOT found within {timeout}s")
    return False

def screenshot(label):
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    from PIL import ImageGrab
    img = ImageGrab.grab()
    path = SHOT_DIR / f"{label}_{int(time.time())}.png"
    img.save(str(path))
    print(f"  [screenshot] {path}")
    return str(path)

def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)

    print("Launching VISSIM...")
    proc = subprocess.Popen([EXE, str(MODEL)], close_fds=True)
    _VISSIM_PROC = proc
    print(f"  PID={proc.pid}")

    print("Waiting for window (up to 60s)...")
    ready = False
    for i in range(30):
        wins = enum_vissim()
        if wins["tops"]:
            ready = True
            break
        time.sleep(2.0)

    if not ready:
        print("NO WINDOW FOUND")
        screenshot("no_window")
        subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 1

    print(f"Window found. Top-level windows: {len(wins['tops'])}")
    for t in wins["tops"]:
        print(f"  TOP: hwnd={t['hwnd']} text='{t['text']}' class='{t['class']}' rect={t['rect']}")

    screenshot("boot_15s")

    print("Dismissing init filter...")
    dismiss_init_filter(60)

    time.sleep(3.0)

    print("\n=== Full window enumeration ===")
    wins = enum_vissim()
    print(f"Top-level: {len(wins['tops'])}, Children: {len(wins['children'])}")
    for t in wins["tops"]:
        print(f"  TOP: hwnd={t['hwnd']} text='{t['text']}' class='{t['class']}' rect={t['rect']}")
    for c in wins["children"]:
        print(f"  CHIL: hwnd={c['hwnd']} text='{c['text']}' class='{c['class']}' rect={c['rect']} parent={c['parent']}")

    screenshot("after_dismiss")

    OUT.write_text(json.dumps(wins, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved to {OUT}")

    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0

if __name__ == "__main__":
    sys.exit(main())
