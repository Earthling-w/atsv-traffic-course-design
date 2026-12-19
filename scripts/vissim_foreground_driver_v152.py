# -*- coding: utf-8 -*-
"""ATSV v1.52 self-contained real-GUI VISSIM 2026 driver (seed=77 independent re-run).

Verified behaviour (diagnostics 2026-12-19): Vissim260 student edition ignores -q;
the main window title only carries the model name ~39 s after launch (splash ->
student banner -> 'reading file' dialog -> model title). This driver waits for that
title, then QuickMode(Ctrl+Q) + F5, monitors fresh .fzp size stability, Ctrl+S,
screenshot, and closes. No cached data is ever read.

Python 3.8.10 compatible. Windows only.
"""
from __future__ import print_function

import ctypes
import json
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

VISSIM_EXE = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"


def _enum_windows(pid, user32, wnd_proc):
    rows = []

    def cb(h, _lp):
        pv = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
        if int(pv.value) == int(pid) and user32.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(h, b, 512)
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(h, cls, 128)
            rows.append((int(h), cls.value, b.value.strip()))
        return True

    user32.EnumWindows(wnd_proc(cb), 0)
    return rows


def _find_model_hwnd(pid, model_name, user32, wnd_proc):
    for h, cls, title in _enum_windows(pid, user32, wnd_proc):
        low = title.lower()
        if model_name.lower() in low and "vissim" in low:
            return h, title
    return None, ""


def _click_ignore_and_dismiss(pid, user32, wnd_proc, child_proc):
    """Click 'Ignore' on nodeEval dialogs and dismiss #32770 popups."""
    clicked = 0

    def top(h, _lp):
        nonlocal_clicked = [0]
        pv = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
        if int(pv.value) != int(pid) or not user32.IsWindowVisible(h):
            return True
        cls = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(h, cls, 128)

        def child(ch, _lp2):
            b = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(ch, b, 256)
            txt = b.value.strip()
            if txt in ("忽略", "Ignore", "&Ignore") or "忽略" in txt:
                user32.SendMessageW(ch, 0x00F5, 0, 0)
                nonlocal_clicked[0] += 1
            return True

        user32.EnumChildWindows(h, child_proc(child), 0)
        if cls.value == "#32770":
            for ctrl in (2, 1):
                btn = user32.GetDlgItem(h, ctrl)
                if btn:
                    user32.SendMessageW(btn, 0x00F5, 0, 0)
                    nonlocal_clicked[0] += 1
                    break
        clicked_all = nonlocal_clicked[0]
        return True

    user32.EnumWindows(wnd_proc(top), 0)
    return clicked


def run_one(inpx_path, screenshot_path, vissim_exe=VISSIM_EXE,
            title_wait_s=120.0, run_wait_s=240.0):
    """Run one .inpx in the real foreground GUI and return a fresh-fzp result dict."""
    from PIL import ImageGrab

    inpx_path = Path(inpx_path).resolve()
    screenshot_path = Path(screenshot_path)
    t_epoch = time.time()
    model_dir = inpx_path.parent
    res = {
        "mode": "REAL_GUI_F5_FZP_v152", "inpx": str(inpx_path),
        "launch_epoch": t_epoch, "pid": None, "window_title": "",
        "quickmode_sent": False, "f5_sent": False, "ctrl_s_sent": False,
        "screenshot_captured": False, "fzp_paths": [], "error": None,
    }
    if not Path(vissim_exe).exists():
        res["error"] = "VISSIM_EXE_MISSING"
        return res

    proc = subprocess.Popen([vissim_exe, str(inpx_path)], cwd=str(model_dir))
    res["pid"] = int(proc.pid)
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    CHILDPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    hwnd = None
    try:
        deadline = time.monotonic() + title_wait_s
        while time.monotonic() < deadline and proc.poll() is None:
            _click_ignore_and_dismiss(proc.pid, user32, WNDENUMPROC, CHILDPROC)
            hwnd, title = _find_model_hwnd(proc.pid, inpx_path.name, user32, WNDENUMPROC)
            if hwnd:
                res["window_title"] = title
                res["title_wait_s"] = round(time.time() - t_epoch, 1)
                break
            time.sleep(1.0)
        if not hwnd:
            res["error"] = "VISSIM_WINDOW_NOT_FOUND"
            return res

        time.sleep(6.0)  # network canvas finishes drawing
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        user32.SetForegroundWindow(hwnd)
        time.sleep(2.0)
        _click_ignore_and_dismiss(proc.pid, user32, WNDENUMPROC, CHILDPROC)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.8)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        user32.SetCursorPos(int((rect.left + rect.right) / 2), int((rect.top + rect.bottom) / 2))
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.6)
        # Ctrl+Q -> QuickMode
        user32.keybd_event(0x11, 0, 0, 0)
        user32.keybd_event(0x51, 0, 0, 0)
        user32.keybd_event(0x51, 0, 2, 0)
        user32.keybd_event(0x11, 0, 2, 0)
        time.sleep(1.2)
        res["quickmode_sent"] = True
        # F5 -> start simulation
        user32.keybd_event(0x74, 0x3F, 0, 0)
        time.sleep(0.15)
        user32.keybd_event(0x74, 0x3F, 2, 0)
        res["f5_sent"] = True

        wait_deadline = time.monotonic() + run_wait_s
        last_size, stable = -1, 0
        fzps = []
        while time.monotonic() < wait_deadline:
            _click_ignore_and_dismiss(proc.pid, user32, WNDENUMPROC, CHILDPROC)
            fzps = []
            for root in (model_dir, model_dir / (inpx_path.stem + ".results")):
                if root.exists():
                    for p in root.glob("*.fzp"):
                        if p.stat().st_mtime > t_epoch and p.stat().st_size > 100:
                            fzps.append(p)
            if fzps:
                newest = max(fzps, key=lambda x: x.stat().st_mtime)
                size = newest.stat().st_size
                if size == last_size and size > 1000:
                    stable += 1
                    if stable >= 3:
                        break
                else:
                    stable = 0
                last_size = size
            time.sleep(2.0)
        res["fzp_paths"] = [str(p) for p in fzps]
        res["fzp_sizes"] = {p.name: p.stat().st_size for p in fzps}

        # Ctrl+S to persist, wait 5 s, screenshot
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        user32.keybd_event(0x11, 0, 0, 0)
        user32.keybd_event(0x53, 0, 0, 0)
        user32.keybd_event(0x53, 0, 2, 0)
        user32.keybd_event(0x11, 0, 2, 0)
        res["ctrl_s_sent"] = True
        time.sleep(5.0)
        try:
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            ImageGrab.grab().save(str(screenshot_path), format="PNG")
            res["screenshot_captured"] = True
        except Exception as exc:
            res["error"] = "SCREENSHOT_ERR:%s" % exc
    finally:
        if proc.poll() is None:
            if hwnd:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            time.sleep(4.0)
            if proc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10.0)
    res["elapsed_s"] = round(time.time() - t_epoch, 1)
    return res


if __name__ == "__main__":
    import sys
    base = Path("output/week3_independent_v152/vissim_seed77")
    scenario = sys.argv[1] if len(sys.argv) > 1 else "Before"
    inpx = base / ("0662-DemoStudent-%s.inpx" % scenario)
    shot = Path("output/week3_independent_v152/real_f5_%s_seed77.png" % scenario)
    out = run_one(inpx, shot)
    Path("output/week3_independent_v152/vissim_%s_run_seed77.json" % scenario.lower()).write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))
