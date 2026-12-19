# -*- coding: utf-8 -*-
"""ATSV v1.53 real-GUI VISSIM driver: dismisses the 'Error/Warning/Info' modal
that the student edition pops on some models (it blocks F5), then runs QuickMode+F5
and waits for a FULL-HORIZON fresh .fzp (last trajectory time >= 720 s).

Observed 2026-12-19: seed=42 Before/After intermittently show a centred modal
"错误、警告及信息文本" (Error/Warning/Info Text) dialog ~40 s after load; any F5
sent while it is up is swallowed. This driver closes that dialog before F5 and
re-checks focus. Python 3.8.10 compatible. Windows only.
"""
from __future__ import print_function

import ctypes
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from scripts.vissim_foreground_driver_v152 import VISSIM_EXE


def _all_windows(pid, user32, WND):
    rows = []

    def cb(h, _lp):
        pv = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
        if int(pv.value) == int(pid):
            b = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(h, b, 512)
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(h, cls, 128)
            rows.append((int(h), cls.value, b.value.strip(), bool(user32.IsWindowVisible(h))))
        return True

    user32.EnumWindows(WND(cb), 0)
    return rows


def _close_blocking_dialogs(pid, user32, WND, CHILD):
    """Close the Error/Warning/Info modal and any #32770 dialog by clicking OK/Close
    buttons or sending WM_CLOSE. Returns count closed."""
    closed = 0
    win_rows = list(_all_windows(pid, user32, WND))
    for h, cls, title, visible in win_rows:
        if not visible:
            continue
        is_dialog = (cls == "#32770")
        # Error/warning/info modal: title contains these tokens (zh or en)
        is_info_modal = any(k in title for k in ("错误", "警告", "信息", "Error", "Warning", "Info"))
        if not (is_dialog or is_info_modal):
            continue
        # Try clicking OK/Close/确定 buttons first
        clicked = [False]

        def child_cb(ch, _lp2):
            b = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(ch, b, 256)
            t = b.value.strip()
            if any(k in t for k in ("确定", "OK", "&OK", "关闭", "Close", "忽略", "Ignore")):
                user32.SendMessageW(ch, 0x00F5, 0, 0)  # BM_CLICK
                clicked[0] = True
            return True

        user32.EnumChildWindows(h, CHILD(child_cb), 0)
        if not clicked[0]:
            user32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE
        closed += 1
    return closed


def _find_model_hwnd(pid, model_name, user32, WND):
    for h, cls, title, visible in _all_windows(pid, user32, WND):
        if visible and model_name.lower() in title.lower() and "vissim" in title.lower():
            return h, title
    return None, ""


def _max_simtime(paths):
    mx = 0.0
    for fp in paths:
        try:
            with open(str(fp), "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if line.startswith("*") or ";" not in line:
                        continue
                    cols = line.split(";")
                    if len(cols) > 1:
                        try:
                            mx = max(mx, float(cols[1]))
                        except ValueError:
                            pass
        except Exception:
            pass
    return mx


def run_one_clean(inpx_path, screenshot_path, vissim_exe=VISSIM_EXE,
                  title_wait_s=120.0, ready_wait_s=30.0, run_wait_s=260.0):
    """Single-process foreground run: close blocking dialogs, QuickMode, one F5,
    wait for full-horizon fresh fzp. On F5 swallow (no fzp in ready_wait_s) retry F5
    up to 3 times, always re-closing dialogs first."""
    from PIL import ImageGrab

    inpx_path = Path(inpx_path).resolve()
    screenshot_path = Path(screenshot_path)
    t_epoch = time.time()
    model_dir = inpx_path.parent
    res = {
        "mode": "REAL_GUI_F5_FZP_v153_CLEAN", "inpx": str(inpx_path),
        "launch_epoch": t_epoch, "pid": None, "window_title": "",
        "dialogs_closed": 0, "f5_attempts": 0, "quickmode_sent": False,
        "ctrl_s_sent": False, "screenshot_captured": False,
        "fzp_paths": [], "error": None,
    }
    if not Path(vissim_exe).exists():
        res["error"] = "VISSIM_EXE_MISSING"
        return res

    proc = subprocess.Popen([vissim_exe, str(inpx_path)], cwd=str(model_dir))
    res["pid"] = int(proc.pid)
    user32 = ctypes.windll.user32
    WND = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    CHILD = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    hwnd = None
    try:
        deadline = time.monotonic() + title_wait_s
        while time.monotonic() < deadline and proc.poll() is None:
            res["dialogs_closed"] += _close_blocking_dialogs(proc.pid, user32, WND, CHILD)
            hwnd, title = _find_model_hwnd(proc.pid, inpx_path.name, user32, WND)
            if hwnd:
                res["window_title"] = title
                res["title_wait_s"] = round(time.time() - t_epoch, 1)
                break
            time.sleep(1.0)
        if not hwnd:
            res["error"] = "VISSIM_WINDOW_NOT_FOUND"
            return res

        time.sleep(6.0)
        user32.ShowWindow(hwnd, 3)
        user32.SetForegroundWindow(hwnd)
        time.sleep(1.5)
        # CRITICAL: close the error/warning/info modal that appears ~40 s post-load
        res["dialogs_closed"] += _close_blocking_dialogs(proc.pid, user32, WND, CHILD)
        # Wait a bit more and re-close in case a second modal appears
        time.sleep(3.0)
        res["dialogs_closed"] += _close_blocking_dialogs(proc.pid, user32, WND, CHILD)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.6)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        cx = int((rect.left + rect.right) / 2)
        cy = int((rect.top + rect.bottom) / 2)
        user32.SetCursorPos(cx, cy)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.5)

        def _focus():
            res["dialogs_closed"] += _close_blocking_dialogs(proc.pid, user32, WND, CHILD)
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.4)
            user32.SetCursorPos(cx, cy)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.3)

        _focus()
        # Ctrl+Q QuickMode
        user32.keybd_event(0x11, 0, 0, 0)
        user32.keybd_event(0x51, 0, 0, 0)
        user32.keybd_event(0x51, 0, 2, 0)
        user32.keybd_event(0x11, 0, 2, 0)
        time.sleep(1.2)
        res["quickmode_sent"] = True

        def _fresh():
            out = []
            for root in (model_dir, model_dir / (inpx_path.stem + ".results")):
                if root.exists():
                    for p in root.glob("*.fzp"):
                        if p.stat().st_mtime > t_epoch and p.stat().st_size > 100:
                            out.append(p)
            return out

        fzps = []
        for attempt in range(1, 4):
            _focus()
            user32.keybd_event(0x74, 0x3F, 0, 0)
            time.sleep(0.15)
            user32.keybd_event(0x74, 0x3F, 2, 0)
            res["f5_attempts"] = attempt
            res["f5_sent"] = True
            wdl = time.monotonic() + ready_wait_s
            while time.monotonic() < wdl:
                res["dialogs_closed"] += _close_blocking_dialogs(proc.pid, user32, WND, CHILD)
                fzps = _fresh()
                if fzps:
                    break
                time.sleep(1.5)
            if fzps:
                break

        if fzps:
            sdl = time.monotonic() + run_wait_s
            last, stable = -1, 0
            while time.monotonic() < sdl:
                fzps = _fresh()
                if fzps:
                    size = max(p.stat().st_size for p in fzps)
                    done = _max_simtime(fzps) >= 720.0
                    if size == last and size > 1000 and done:
                        stable += 1
                        if stable >= 2:
                            break
                    else:
                        stable = 0
                    last = size
                time.sleep(3.0)

        res["fzp_paths"] = [str(p) for p in fzps]
        res["fzp_sizes"] = {p.name: p.stat().st_size for p in fzps}
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.3)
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
        if not fzps:
            res["error"] = "NO_FRESH_FZP_AFTER_%d_F5" % res["f5_attempts"]
        elif _max_simtime(fzps) < 720.0:
            res["error"] = "INCOMPLETE_SIM last_t=%.1f" % _max_simtime(fzps)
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
