# -*- coding: utf-8 -*-
"""
win32_core.py — Resolution-, DPI-, and Window-Size-Independent Pure-ctypes Win32 Core.

Zero external GUI dependencies (NO pyautogui, NO pywin32 required).
Compatible with offline Windows Python 3.8.10+ and safely importable on Linux for offline tests.
"""
import ctypes
import os
import sys
import time
from typing import Dict, List, Optional, Tuple

IS_WINDOWS = sys.platform.startswith("win")

# Virtual-Key constants
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_DELETE = 0x2E
VK_F5 = 0x74
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77

WM_CLOSE = 0x0010
WM_SETTEXT = 0x000C
BM_CLICK = 0x00F5
SW_RESTORE = 9
SW_MAXIMIZE = 3
SWP_NOZORDER = 0x0004
SWP_SHOWWINDOW = 0x0040
SPI_GETWORKAREA = 0x0030

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


if IS_WINDOWS:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("union", _INPUTUNION)]
else:
    user32 = None
    kernel32 = None


def enable_dpi_awareness() -> str:
    """Enable Per-Monitor DPI Awareness v2 so coordinates and screenshots match physical pixels."""
    if not IS_WINDOWS:
        return "non_windows_noop"
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        res = user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        if res:
            return "per_monitor_v2"
    except Exception:
        pass
    try:
        shcore = ctypes.windll.shcore
        if shcore.SetProcessDpiAwareness(2) == 0:
            return "per_monitor_v1"
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
        return "system_dpi_aware"
    except Exception:
        return "dpi_awareness_failed"


def get_work_area() -> Tuple[int, int, int, int]:
    """Return usable primary monitor work area (left, top, right, bottom) excluding taskbar."""
    if not IS_WINDOWS:
        return (0, 0, 1920, 1040)
    rect = RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return (rect.left, rect.top, rect.right, rect.bottom)
    w = user32.GetSystemMetrics(0)
    h = user32.GetSystemMetrics(1)
    return (0, 0, w, h)


def get_dpi_scale(hwnd: Optional[int] = None) -> float:
    """Return DPI scale factor (e.g., 1.0, 1.25, 1.5, 2.0) for a window or system."""
    if not IS_WINDOWS:
        return 1.0
    try:
        if hwnd and hasattr(user32, "GetDpiForWindow"):
            dpi = user32.GetDpiForWindow(hwnd)
            if dpi and dpi > 0:
                return round(float(dpi) / 96.0, 3)
        if hasattr(user32, "GetDpiForSystem"):
            dpi = user32.GetDpiForSystem()
            if dpi and dpi > 0:
                return round(float(dpi) / 96.0, 3)
    except Exception:
        pass
    return 1.0


def compute_dock_rect(
    work_area: Tuple[int, int, int, int],
    dock_mode: str = "preserve",
    custom_ratio: Optional[List[float]] = None,
    min_width: int = 960,
    min_height: int = 680,
) -> Optional[Tuple[int, int, int, int]]:
    """
    Compute adaptive target window rect (x, y, width, height) for ANY monitor work area.
    Returns None when dock_mode == 'preserve' (adapt in-place without resizing user's window).
    """
    if dock_mode == "preserve":
        return None
    wl, wt, wr, wb = work_area
    ww = max(1, wr - wl)
    wh = max(1, wb - wt)

    if dock_mode == "left_half":
        w = max(min(min_width, ww), ww // 2)
        h = max(min(min_height, wh), wh)
        return (wl, wt, w, h)
    if dock_mode == "right_half":
        w = max(min(min_width, ww), ww // 2)
        h = max(min(min_height, wh), wh)
        return (wr - w, wt, w, h)
    if dock_mode == "maximized":
        return (wl, wt, ww, wh)
    if dock_mode == "custom_ratio" and custom_ratio and len(custom_ratio) == 4:
        rx, ry, rw, rh = [float(v) for v in custom_ratio]
        x = wl + int(round(rx * ww))
        y = wt + int(round(ry * wh))
        w = max(min(min_width, ww), int(round(rw * ww)))
        h = max(min(min_height, wh), int(round(rh * wh)))
        w = min(w, wr - x)
        h = min(h, wb - y)
        return (x, y, max(320, w), max(240, h))
    return None


def get_window_text(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 2)
    user32.GetWindowTextW(hwnd, buf, length + 2)
    return buf.value


def get_window_class(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def get_window_rect(hwnd: int) -> Tuple[int, int, int, int]:
    """Return outer window rect (left, top, right, bottom) in screen pixels."""
    if not IS_WINDOWS or not hwnd:
        return (0, 0, 1280, 720)
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (rect.left, rect.top, rect.right, rect.bottom)


def get_client_screen_rect(hwnd: int) -> Tuple[int, int, int, int]:
    """
    Return client area in screen pixels (left, top, right, bottom).
    Using client area eliminates title-bar and border thickness drift across Windows 10/11 and DPIs.
    """
    if not IS_WINDOWS or not hwnd:
        return (0, 0, 1280, 720)
    crect = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(crect))
    tl = POINT(crect.left, crect.top)
    br = POINT(crect.right, crect.bottom)
    user32.ClientToScreen(hwnd, ctypes.byref(tl))
    user32.ClientToScreen(hwnd, ctypes.byref(br))
    return (tl.x, tl.y, br.x, br.y)




def get_window_process_name(hwnd: int) -> str:
    """Return the lowercase executable basename (e.g. 'synchro11.exe') owning hwnd via pure ctypes."""
    if not IS_WINDOWS or not hwnd:
        return ""
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hproc:
        return ""
    try:
        buf_len = ctypes.c_ulong(512)
        buf = ctypes.create_unicode_buffer(512)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(buf_len)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(hproc)
    return ""


def find_windows(
    class_substr: Optional[str] = None,
    title_substr: Optional[str] = None,
    visible_only: bool = True,
) -> List[Dict[str, object]]:
    """Enumerate top-level windows matching optional class/title substrings."""
    if not IS_WINDOWS:
        return []
    matches = []  # type: List[Dict[str, object]]
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lparam):
        if visible_only and not user32.IsWindowVisible(hwnd):
            return True
        cls = get_window_class(hwnd)
        title = get_window_text(hwnd)
        if class_substr and class_substr.lower() not in cls.lower():
            return True
        if title_substr and title_substr.lower() not in title.lower():
            return True
        matches.append({
            "hwnd": int(hwnd),
            "class": cls,
            "title": title,
            "process_name": get_window_process_name(hwnd),
            "rect": get_window_rect(hwnd),
            "client_rect": get_client_screen_rect(hwnd),
        })
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return matches


def find_child_controls(
    parent_hwnd: int,
    class_hints: Optional[List[str]] = None,
    text_hints: Optional[List[str]] = None,
    visible_only: bool = True,
) -> List[Dict[str, object]]:
    """
    Tier-1 resolution-independent locator: enumerate Win32 child controls inside a dialog/window.
    Works identically at any resolution, DPI, or window size.
    """
    if not IS_WINDOWS or not parent_hwnd:
        return []
    controls = []  # type: List[Dict[str, object]]
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lparam):
        if visible_only and not user32.IsWindowVisible(hwnd):
            return True
        cls = get_window_class(hwnd)
        txt = get_window_text(hwnd)
        if class_hints:
            if not any(h.lower() in cls.lower() for h in class_hints):
                return True
        if text_hints:
            clean_txt = txt.replace("&", "").strip().lower()
            if not any(h.replace("&", "").strip().lower() in clean_txt for h in text_hints):
                return True
        l, t, r, b = get_window_rect(hwnd)
        controls.append({
            "hwnd": int(hwnd),
            "class": cls,
            "text": txt,
            "rect": (l, t, r, b),
            "center": ((l + r) // 2, (t + b) // 2),
        })
        return True

    user32.EnumChildWindows(parent_hwnd, WNDENUMPROC(_cb), 0)
    return controls


def focus_window(hwnd: int, dock_mode: str = "preserve", custom_ratio: Optional[List[float]] = None) -> Tuple[int, int, int, int]:
    """Restore, bring to front, optionally dock adaptively to current monitor work area, and return client rect."""
    if not IS_WINDOWS or not hwnd:
        return (0, 0, 1280, 720)
    if dock_mode == "maximized":
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
    else:
        user32.ShowWindow(hwnd, SW_RESTORE)
        target = compute_dock_rect(get_work_area(), dock_mode=dock_mode, custom_ratio=custom_ratio)
        if target is not None:
            x, y, w, h = target
            user32.SetWindowPos(hwnd, 0, x, y, w, h, SWP_NOZORDER | SWP_SHOWWINDOW)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)
    return get_client_screen_rect(hwnd)


def close_window(hwnd: int) -> None:
    if IS_WINDOWS and hwnd:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def close_stray_save_dialogs() -> int:
    """Watchdog: close any unintended '#32770' Save File As dialogs triggered by Synchro quirks."""
    if not IS_WINDOWS:
        return 0
    closed = 0
    for w in find_windows(class_substr="#32770", visible_only=True):
        title = str(w.get("title", "")).lower()
        if "save" in title or "另存为" in title:
            close_window(int(w["hwnd"]))
            closed += 1
    if closed:
        time.sleep(0.2)
    return closed


def set_cursor_pos(x: int, y: int) -> None:
    if IS_WINDOWS:
        user32.SetCursorPos(int(x), int(y))


def click(x: int, y: int, button: str = "left", double: bool = False, settle: float = 0.15) -> None:
    """Pure-ctypes physical-pixel mouse click."""
    if not IS_WINDOWS:
        return
    set_cursor_pos(x, y)
    time.sleep(0.05)
    down_flag = MOUSEEVENTF_LEFTDOWN if button == "left" else MOUSEEVENTF_RIGHTDOWN
    up_flag = MOUSEEVENTF_LEFTUP if button == "left" else MOUSEEVENTF_RIGHTUP
    clicks = 2 if double else 1
    for _ in range(clicks):
        inp_down = INPUT(type=INPUT_MOUSE, union=_INPUTUNION(mi=MOUSEINPUT(0, 0, 0, down_flag, 0, 0)))
        inp_up = INPUT(type=INPUT_MOUSE, union=_INPUTUNION(mi=MOUSEINPUT(0, 0, 0, up_flag, 0, 0)))
        user32.SendInput(1, ctypes.byref(inp_down), ctypes.sizeof(INPUT))
        time.sleep(0.03)
        user32.SendInput(1, ctypes.byref(inp_up), ctypes.sizeof(INPUT))
        time.sleep(0.06)
    if settle > 0:
        time.sleep(settle)


def send_key(vk: int, hold: float = 0.03, settle: float = 0.08) -> None:
    if not IS_WINDOWS:
        return
    inp_d = INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(vk, 0, 0, 0, 0)))
    inp_u = INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP, 0, 0)))
    user32.SendInput(1, ctypes.byref(inp_d), ctypes.sizeof(INPUT))
    time.sleep(hold)
    user32.SendInput(1, ctypes.byref(inp_u), ctypes.sizeof(INPUT))
    if settle > 0:
        time.sleep(settle)


def send_hotkey(mod_vk: int, key_vk: int, settle: float = 0.12) -> None:
    """Send modifier+key hotkey. SAFETY: explicitly blocks Ctrl+A to prevent Synchro Save As deadlock."""
    if mod_vk == VK_CONTROL and key_vk in (ord("A"), ord("a")):
        raise RuntimeError("SAFETY BLOCK: Ctrl+A is strictly forbidden in Synchro 11 (triggers Save File As deadlock).")
    if not IS_WINDOWS:
        return
    seq = [
        INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(mod_vk, 0, 0, 0, 0))),
        INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(key_vk, 0, 0, 0, 0))),
        INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(key_vk, 0, KEYEVENTF_KEYUP, 0, 0))),
        INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(mod_vk, 0, KEYEVENTF_KEYUP, 0, 0))),
    ]
    for item in seq:
        user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT))
        time.sleep(0.03)
    if settle > 0:
        time.sleep(settle)


def send_unicode_text(text: str, char_delay: float = 0.015) -> None:
    """Type arbitrary ASCII/Unicode string via KEYEVENTF_UNICODE (layout-independent)."""
    if not IS_WINDOWS:
        return
    for ch in text:
        code = ord(ch)
        inp_d = INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0)))
        inp_u = INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)))
        user32.SendInput(1, ctypes.byref(inp_d), ctypes.sizeof(INPUT))
        user32.SendInput(1, ctypes.byref(inp_u), ctypes.sizeof(INPUT))
        if char_delay > 0:
            time.sleep(char_delay)


def safe_type_numeric(value: str, backspaces: int = 8, press_enter: bool = True) -> None:
    """
    Safely overwrite a Synchro numeric cell WITHOUT Ctrl+A.
    Moves to end, sends Backspace x N, types digits, presses Enter, and clears stray Save dialogs.
    """
    send_key(VK_END, settle=0.04)
    for _ in range(backspaces):
        send_key(VK_BACK, hold=0.015, settle=0.02)
    send_unicode_text(str(value), char_delay=0.02)
    if press_enter:
        send_key(VK_RETURN, settle=0.15)
    close_stray_save_dialogs()


def set_file_dialog_path(dialog_hwnd: int, file_path: str, confirm: bool = True) -> bool:
    """
    Resolution-independent file path entry for Windows '#32770' Open/Save dialogs.
    Directly injects file_path into the native Edit control via WM_SETTEXT, then clicks OK/Save or presses Enter.
    """
    if not IS_WINDOWS or not dialog_hwnd:
        return True
    edits = find_child_controls(dialog_hwnd, class_hints=["Edit"], visible_only=True)
    if not edits:
        return False
    # Choose the bottom-most Edit control (file name input box in #32770)
    edits.sort(key=lambda c: c["rect"][1], reverse=True)
    edit_hwnd = int(edits[0]["hwnd"])
    user32.SendMessageW(edit_hwnd, WM_SETTEXT, 0, ctypes.c_wchar_p(os.path.abspath(file_path)))
    time.sleep(0.15)
    if confirm:
        btns = find_child_controls(
            dialog_hwnd,
            class_hints=["Button"],
            text_hints=["Save", "Open", "OK", "保存", "打开"],
            visible_only=True,
        )
        if btns:
            user32.PostMessageW(int(btns[0]["hwnd"]), BM_CLICK, 0, 0)  # Async to avoid modal overwrite deadlock
        else:
            send_key(VK_RETURN, settle=0.2)
    return True


def kill_synchro_suite() -> List[str]:
    """
    Step 16 Fix: Terminate Synchro11.exe, SynchroHelper.exe, and SimTraffic11.exe cleanly
    so lingering SynchroHelper.exe cannot block TfrmReportSetup on subsequent batch runs.
    """
    targets = ["Synchro11.exe", "SynchroHelper.exe", "SimTraffic11.exe"]
    if not IS_WINDOWS:
        return targets
    import subprocess
    for exe in targets:
        try:
            subprocess.run(["taskkill", "/F", "/IM", exe], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8)
        except Exception:
            pass
    time.sleep(0.5)
    return targets
