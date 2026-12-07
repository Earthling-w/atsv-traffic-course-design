# -*- coding: utf-8 -*-
"""Diagnostic: analyze VISSIM 2026 toolbar layout and child windows.

Launches VISSIM, dismisses init filter, then:
1. Enumerates ALL child windows with class/text/rect
2. Captures full-window screenshot
3. Analyzes toolbar strip to find exact button boundaries
4. Saves diagnostics to sandbox_tests/
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

from PIL import ImageGrab, Image

KIT_ROOT = Path(__file__).resolve().parent.parent
EXE = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"
VIS_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models"
DIAG_DIR = KIT_ROOT / "sandbox_tests"
DIAG_DIR.mkdir(parents=True, exist_ok=True)

ACTUAL_MAIN_CLASS = "WindowsForms10.Window.8.app.0.116cb88_r43_ad1"
user32 = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _get_rect(hwnd: int) -> Dict[str, int]:
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return {"left": r.left, "top": r.top, "right": r.right, "bottom": r.bottom}


def _get_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _get_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def enum_pid_windows(pid: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_long)

    def _cb(hwnd, _lparam):
        wpid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value != pid or not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        tbuf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, tbuf, n + 1)
        cbuf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cbuf, 256)
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        rows.append({
            "hwnd": int(hwnd),
            "title": tbuf.value,
            "class": cbuf.value,
            "rect": [rect.left, rect.top, rect.right, rect.bottom],
        })
        return True

    user32.EnumWindows(proto(_cb), 0)
    return rows


def enum_child_windows(parent_hwnd: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_long)

    def _cb(hwnd, _lparam):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            tbuf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, tbuf, n + 1)
            cbuf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cbuf, 256)
            rect = RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            rows.append({
                "hwnd": int(hwnd),
                "title": tbuf.value,
                "class": cbuf.value,
                "rect": [rect.left, rect.top, rect.right, rect.bottom],
            })
        except Exception:
            pass
        return True

    user32.EnumChildWindows(parent_hwnd, proto(_cb), 0)
    return rows


def dismiss_init_filter(pid: int, timeout: float = 45.0) -> bool:
    """Dismiss 初始化过滤器 modal by clicking 忽略 button."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        windows = enum_pid_windows(pid)
        for w in windows:
            if "初始化过滤器" in w["title"] or "始终替换" in w["title"]:
                # Enumerate child windows of the dialog to find 忽略/始终替换 button
                children = enum_child_windows(w["hwnd"])
                for c in children:
                    text = c["title"].strip()
                    if text in ("忽略", "始终替换", "Always replace", "OK", "确定"):
                        # Click via BM_CLICK
                        user32.SendMessageW(c["hwnd"], 0x00F5, 0, 0)
                        print(f"[diag] clicked dialog button: {text} (hwnd={c['hwnd']})")
                        time.sleep(1.0)
                        return True
                # Fallback: click center of dialog
                rect = w["rect"]
                cx = (rect[0] + rect[2]) // 2
                cy = (rect[1] + rect[3]) // 2
                user32.SetCursorPos(cx, cy)
                user32.mouse_event(0x0001, 0, 0, 0, 0)
                time.sleep(0.05)
                user32.mouse_event(0x0002, 0, 0, 0, 0)
                print(f"[diag] clicked dialog center: ({cx}, {cy})")
                time.sleep(1.0)
                return True
        time.sleep(0.5)
    return False


def analyze_toolbar(hwnd: int) -> Dict[str, Any]:
    """Analyze the toolbar strip to find exact button boundaries."""
    rect = _get_rect(hwnd)
    win_w = rect["right"] - rect["left"]
    win_h = rect["bottom"] - rect["top"]
    print(f"[diag] window rect: {rect}, size: {win_w}x{win_h}")

    # Capture full window
    full_shot = ImageGrab.grab(bbox=(rect["left"], rect["top"], rect["right"], rect["bottom"]))
    full_shot.save(str(DIAG_DIR / "vissim_diag_full_window.png"))
    print(f"[diag] saved full window screenshot")

    # Capture toolbar area (top 200px of window)
    toolbar_shot = ImageGrab.grab(bbox=(
        rect["left"], rect["top"],
        rect["right"], rect["top"] + 200,
    ))
    toolbar_shot.save(str(DIAG_DIR / "vissim_diag_toolbar.png"))
    print(f"[diag] saved toolbar screenshot")

    # Analyze toolbar: find the strip by looking for a horizontal band
    # with a distinct background color (usually light gray/blue)
    gray = toolbar_shot.convert("L")
    pixels = gray.load()
    w, h = gray.size

    # Find rows with consistent color (toolbar strip)
    row_stats = []
    for y in range(h):
        row_pixels = [pixels[x, y] for x in range(0, w, max(1, w // 50))]
        avg = sum(row_pixels) / len(row_pixels) if row_pixels else 0
        variance = sum((p - avg) ** 2 for p in row_pixels) / len(row_pixels) if row_pixels else 0
        row_stats.append((y, avg, variance))

    # Print row stats for y=0 to 150
    print("\n[diag] Row statistics (y, avg_brightness, variance):")
    for y, avg, var in row_stats[:150]:
        if var < 20:  # relatively uniform row
            print(f"  y={y:3d}  avg={avg:6.1f}  var={var:6.1f}  {'<-- uniform' if var < 10 else ''}")

    # Find the toolbar strip: a band of rows with low variance and medium brightness
    # Toolbar strip is typically at y=90-115 in window coordinates
    # Look for the most uniform band in y=80-130
    best_strip = None
    best_score = 0
    for y_start in range(80, min(130, h - 20)):
        total_var = 0
        count = 0
        for y in range(y_start, min(y_start + 20, h)):
            total_var += row_stats[y][2]
            count += 1
        avg_var = total_var / count if count else 999
        if avg_var < 15:
            score = 1.0 / (avg_var + 1)
            if score > best_score:
                best_score = score
                best_strip = (y_start, y_start + min(20, h - y_start))

    if best_strip:
        print(f"\n[diag] Detected toolbar strip: y={best_strip[0]} to y={best_strip[1]} (window coords)")
        strip_y_center = (best_strip[0] + best_strip[1]) // 2
    else:
        print("\n[diag] No clear toolbar strip detected, using y=101 as fallback")
        strip_y_center = 101

    # Now scan the toolbar strip for vertical button boundaries
    # Buttons have borders (darker pixels) at their edges
    strip_top = max(0, strip_y_center - 10)
    strip_bottom = min(h, strip_y_center + 10)

    # Collect vertical transition positions across the strip
    transitions: List[int] = []
    for x in range(1, w):
        is_border = False
        for y in range(strip_top, strip_bottom):
            if abs(pixels[x, y] - pixels[x - 1, y]) > 40:
                is_border = True
                break
        if is_border:
            transitions.append(x)

    # Group nearby transitions
    groups: List[List[int]] = []
    for tx in transitions:
        if groups and tx - groups[-1][-1] <= 3:
            groups[-1].append(tx)
        else:
            groups.append([tx])

    # Button boundaries are at the edges of groups
    boundaries = []
    for i in range(len(groups) - 1):
        left = groups[i][-1]
        right = groups[i + 1][0]
        if right - left > 15:  # reasonable button width
            boundaries.append({
                "left": left,
                "right": right,
                "center_x": (left + right) // 2,
                "width": right - left,
            })

    # Convert to screen coordinates
    for b in boundaries:
        b["screen_x"] = rect["left"] + b["center_x"]
        b["screen_y"] = rect["top"] + strip_y_center

    print(f"\n[diag] Found {len(boundaries)} button candidates in toolbar strip:")
    for i, b in enumerate(boundaries):
        print(f"  [{i:2d}] x={b['screen_x']:4d} y={b['screen_y']:4d}  "
              f"(width={b['width']}, client_x={b['center_x']})")

    return {
        "window_rect": rect,
        "toolbar_strip_y": strip_y_center,
        "buttons": boundaries,
        "row_stats_sample": row_stats[:30],
    }


def main() -> int:
    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)

    model = VIS_DIR / "HXL_Xifeng_BASE.inpx"
    proc = subprocess.Popen([EXE, str(model)], close_fds=True)
    pid = proc.pid
    print(f"[diag] VISSIM PID: {pid}")

    # Wait for main window
    deadline = time.monotonic() + 60
    main_hwnd = None
    while time.monotonic() < deadline:
        windows = enum_pid_windows(pid)
        for w in windows:
            if w["class"] == ACTUAL_MAIN_CLASS:
                main_hwnd = w["hwnd"]
                print(f"[diag] Main window found: hwnd={main_hwnd}, title='{w['title']}'")
                break
        if main_hwnd:
            break
        time.sleep(0.5)

    if not main_hwnd:
        print("[diag] FAILED: main window not found")
        subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 1

    # Dismiss init filter
    print("[diag] Dismissing init filter...")
    dismiss_init_filter(pid, 45.0)
    time.sleep(2.0)

    # Re-acquire hwnd
    main_hwnd = None
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        windows = enum_pid_windows(pid)
        for w in windows:
            if w["class"] == ACTUAL_MAIN_CLASS:
                rect = _get_rect(w["hwnd"])
                if rect["right"] - rect["left"] > 0:
                    main_hwnd = w["hwnd"]
                    break
        if main_hwnd:
            break
        time.sleep(0.5)

    if not main_hwnd:
        print("[diag] FAILED: hwnd lost after dismiss")
        subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 1

    print(f"[diag] Re-acquired hwnd: {main_hwnd}")

    # Enumerate all child windows
    children = enum_child_windows(main_hwnd)
    print(f"\n[diag] Found {len(children)} child windows:")
    for c in children:
        print(f"  hwnd={c['hwnd']:>12d}  class='{c['class']}'  text='{c['title']}'  rect={c['rect']}")

    # Save child windows to JSON
    (DIAG_DIR / "vissim_diag_children.json").write_text(
        json.dumps(children, indent=2, ensure_ascii=False), encoding="utf-8")

    # Analyze toolbar
    toolbar_info = analyze_toolbar(main_hwnd)
    (DIAG_DIR / "vissim_diag_toolbar_info.json").write_text(
        json.dumps(toolbar_info, indent=2, ensure_ascii=False), encoding="utf-8")

    # Capture screenshot for visual inspection
    full_shot = ImageGrab.grab(bbox=(
        toolbar_info["window_rect"]["left"], toolbar_info["window_rect"]["top"],
        toolbar_info["window_rect"]["right"], toolbar_info["window_rect"]["bottom"],
    ))
    full_shot.save(str(DIAG_DIR / "vissim_diag_full.png"))

    # Cleanup
    subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print("\n[diag] DONE. Diagnostics saved to sandbox_tests/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
