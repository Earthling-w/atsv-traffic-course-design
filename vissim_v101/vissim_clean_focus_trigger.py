# -*- coding: utf-8 -*-
"""Pure-ctypes AttachThreadInput focus transfer and simulation trigger for VISSIM 2026.

Replaces the Phase 10 dependency on an intentional `<nodeEval>` warning dialog. The calling
thread attaches to the VISSIM UI thread, restores and foregrounds the window, clicks the
network canvas, then sends Ctrl+Q and F5 (with Alt+S -> C as a menu fallback). Handles are
checked before any Win32 call and 64-bit pointer types are declared explicitly.
"""

import ctypes
import sys
import time
from typing import Any, Dict

IS_WINDOWS = sys.platform == "win32"
SW_RESTORE = 9
VK_CONTROL, VK_MENU, VK_Q, VK_S, VK_C, VK_F5 = 0x11, 0x12, 0x51, 0x53, 0x43, 0x74
KEYUP = 0x0002
LEFTDOWN, LEFTUP = 0x0002, 0x0004


def activate_and_trigger_vissim_clean(
    main_hwnd: int,
    send_quick_mode: bool = True,
    send_alt_s_c_fallback: bool = False,
    click_x_fraction: float = 0.18,
    click_y_fraction: float = 0.45,
) -> Dict[str, Any]:
    """Attach to the VISSIM UI thread and trigger a simulation run without warning dialogs."""
    if not IS_WINDOWS:
        return {"triggered": False, "reason": "non_windows_sandbox",
                "method": "AttachThreadInput+CanvasClick+F5"}
    if not main_hwnd:
        return {"triggered": False, "reason": "invalid_window_handle",
                "method": "AttachThreadInput+CanvasClick+F5"}

    kernel32, user32 = ctypes.windll.kernel32, ctypes.windll.user32
    kernel32.GetCurrentThreadId.restype = ctypes.c_ulong
    user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.AttachThreadInput.restype = ctypes.c_int
    user32.AttachThreadInput.argtypes = [ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int]
    user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.SetActiveWindow.argtypes = [ctypes.c_void_p]
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ulong, ctypes.c_void_p]
    user32.mouse_event.argtypes = [ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
                                   ctypes.c_ulong, ctypes.c_void_p]
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    current_tid = int(kernel32.GetCurrentThreadId())
    pid = ctypes.c_ulong(0)
    target_tid = int(user32.GetWindowThreadProcessId(ctypes.c_void_p(main_hwnd), ctypes.byref(pid)))
    attached = bool(target_tid and target_tid != current_tid
                    and user32.AttachThreadInput(current_tid, target_tid, True))
    try:
        user32.ShowWindow(ctypes.c_void_p(main_hwnd), SW_RESTORE)
        user32.BringWindowToTop(ctypes.c_void_p(main_hwnd))
        user32.SetForegroundWindow(ctypes.c_void_p(main_hwnd))
        user32.SetActiveWindow(ctypes.c_void_p(main_hwnd))
        time.sleep(0.5)
        rect = RECT()
        user32.GetWindowRect(ctypes.c_void_p(main_hwnd), ctypes.byref(rect))
        # Click the left part of the network canvas: on a multi-window desktop the right part
        # may be covered by the WorkBuddy preview, which would receive the keystrokes instead.
        cx = int(rect.left + (rect.right - rect.left) * click_x_fraction)
        cy = int(rect.top + (rect.bottom - rect.top) * click_y_fraction)
        user32.SetCursorPos(cx, cy)
        user32.mouse_event(LEFTDOWN, 0, 0, 0, None)
        user32.mouse_event(LEFTUP, 0, 0, 0, None)
        time.sleep(0.5)

        foreground = ctypes.c_void_p(user32.GetForegroundWindow())
        foreground_pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(foreground, ctypes.byref(foreground_pid))
        if foreground_pid.value != pid.value:
            user32.SetWindowPos(ctypes.c_void_p(main_hwnd), ctypes.c_void_p(-1),
                                0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
            user32.SetForegroundWindow(ctypes.c_void_p(main_hwnd))
            user32.SetWindowPos(ctypes.c_void_p(main_hwnd), ctypes.c_void_p(-2),
                                0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
            user32.SetCursorPos(cx, cy)
            user32.mouse_event(LEFTDOWN, 0, 0, 0, None)
            user32.mouse_event(LEFTUP, 0, 0, 0, None)
            time.sleep(0.5)
            foreground = ctypes.c_void_p(user32.GetForegroundWindow())
            foreground_pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(foreground, ctypes.byref(foreground_pid))
        foreground_ok = foreground_pid.value == pid.value

        if not foreground_ok:
            return {"triggered": False, "reason": "foreground_not_vissim",
                    "foreground_pid": int(foreground_pid.value), "target_pid": int(pid.value),
                    "attached_thread_input": attached}

        if send_quick_mode:
            user32.keybd_event(VK_CONTROL, 0, 0, None)
            user32.keybd_event(VK_Q, 0, 0, None)
            time.sleep(0.08)
            user32.keybd_event(VK_Q, 0, KEYUP, None)
            user32.keybd_event(VK_CONTROL, 0, KEYUP, None)
            time.sleep(0.4)
        user32.keybd_event(VK_F5, 0, 0, None)
        user32.keybd_event(VK_F5, 0, KEYUP, None)
        time.sleep(1.2)

        if send_alt_s_c_fallback:
            user32.keybd_event(VK_MENU, 0, 0, None)
            user32.keybd_event(VK_S, 0, 0, None)
            time.sleep(0.08)
            user32.keybd_event(VK_S, 0, KEYUP, None)
            user32.keybd_event(VK_MENU, 0, KEYUP, None)
            time.sleep(0.4)
            user32.keybd_event(VK_C, 0, 0, None)
            user32.keybd_event(VK_C, 0, KEYUP, None)
    finally:
        if attached:
            user32.AttachThreadInput(current_tid, target_tid, False)
    return {
        "triggered": True,
        "attached_thread_input": attached,
        "foreground_ok": True,
        "target_pid": int(pid.value),
        "target_tid": target_tid,
        "click_fraction": [click_x_fraction, click_y_fraction],
        "fallback_sent": bool(send_alt_s_c_fallback),
        "method": "AttachThreadInput+CanvasClick+CtrlQ+F5+AltSC",
    }
