# -*- coding: utf-8 -*-
"""
core/real_gui_lifecycle_v143.py (Python 3.8.10 strict typing)
ATSV v1.43 Real-GUI Window Lifecycle, Qt + Win32 Modal Classifier, and
Staged Graceful-Close Controller.

Fixes v1.42 G01 / G03 / G04:
1. Recognizes both classic Win32 `#32770` dialogs AND Qt5/Qt6 self-drawn exit
   dialogs (`Qt5QWindowIcon`, `Qt6QWindowIcon`, `QWidget`) used by PTV VISSIM 2026.
2. Distinguishes crash dialogs (`access violation`, `0xc0000005`, `application error`)
   from benign confirmation dialogs (`Confirm`, `Getting Started`, `Save changes`).
3. Enforces safe non-saving exit policy (never clicks "Save" on coursework files).
4. Tracks explicit `close_mode` (`graceful_wm_close`, `graceful_modal_dismiss`,
   `graceful_alt_f4`, `force_kill`) with 35 s timeouts for VISSIM & Synchro.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

WIN32_AVAILABLE = sys.platform == "win32"

CRASH_KEYWORDS: Tuple[str, ...] = (
    "access violation",
    "0xc0000005",
    "c0000005",
    "application error",
    "has stopped working",
    "fatal error",
    "unhandled exception",
    "module ",
)

QT_WINDOW_CLASSES: Tuple[str, ...] = (
    "qt5qwindowicon",
    "qt6qwindowicon",
    "qwidget",
    "qt5qwindowtoolsavebits",
    "qt6qwindowtoolsavebits",
)

NON_SAVE_DISMISS_BUTTONS: Tuple[str, ...] = (
    "no",
    "&no",
    "don't save",
    "do not save",
    "discard",
    "cancel",
    "close",
    "ok",
    "否",
    "不保存",
    "取消",
)


def is_crash_dialog(title: str, child_texts: Sequence[str] = ()) -> bool:
    blob = " ".join([str(title or "")] + [str(t or "") for t in child_texts]).lower()
    return any(kw in blob for kw in CRASH_KEYWORDS)


def is_modal_or_qt_dialog(
    class_name: str,
    title: str,
    child_texts: Sequence[str] = (),
    is_popup_or_owned: bool = False,
    dismiss_keywords: Sequence[str] = ("confirm", "exit", "save changes", "getting started"),
) -> bool:
    cls_low = str(class_name or "").strip().lower()
    if cls_low == "#32770":
        return True
    if is_crash_dialog(title, child_texts):
        return True
    blob = " ".join([str(title or "")] + [str(t or "") for t in child_texts]).lower()
    if any(qcls in cls_low for qcls in QT_WINDOW_CLASSES):
        if is_popup_or_owned:
            return True
        if any(kw.lower() in blob for kw in dismiss_keywords):
            return True
    return False


def choose_safe_dismiss_action(
    title: str,
    button_labels: Sequence[str],
    is_crash: bool = False,
) -> Dict[str, Any]:
    """
    Chooses a strictly non-saving dismissal button for a modal dialog.
    NEVER selects 'Yes' or 'Save' on a save-changes prompt so coursework files
    remain 100% untouched.
    """
    if is_crash:
        return {"action": "dismiss_crash_ok", "button": "OK", "record_crash": True}

    norm_map = [(lbl, str(lbl).strip().lower()) for lbl in button_labels]
    for preferred in NON_SAVE_DISMISS_BUTTONS:
        for orig, low in norm_map:
            if low == preferred or preferred in low:
                return {"action": "click_button", "button": orig, "record_crash": False}

    title_low = str(title or "").lower()
    if "save" in title_low or "exit" in title_low or "confirm" in title_low:
        return {"action": "send_key_no_or_esc", "button": "ALT+N_OR_ESC", "record_crash": False}
    return {"action": "send_wm_close_or_esc", "button": "ESC", "record_crash": False}


def compute_close_budget(software: str, configured_timeout_s: Optional[float] = None) -> float:
    defaults = {
        "arcgis": 20.0,
        "transcad": 25.0,
        "vissim": 35.0,
        "synchro": 35.0,
    }
    floor = defaults.get(software.strip().lower(), 20.0)
    if configured_timeout_s is None:
        return floor
    return max(float(configured_timeout_s), floor)


def _win32_enum_pid_windows(pid: int) -> List[Dict[str, Any]]:
    if not WIN32_AVAILABLE:
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: List[Dict[str, Any]] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        win_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        if win_pid.value != pid:
            return True
        t_len = user32.GetWindowTextLengthW(hwnd)
        t_buf = ctypes.create_unicode_buffer(t_len + 1)
        user32.GetWindowTextW(hwnd, t_buf, t_len + 1)
        c_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, c_buf, 256)
        owner = user32.GetWindow(hwnd, 4)  # GW_OWNER
        found.append(
            {
                "hwnd": int(hwnd),
                "title": t_buf.value,
                "class_name": c_buf.value,
                "owned": bool(owner),
            }
        )
        return True

    user32.EnumWindows(EnumWindowsProc(_cb), 0)
    return found


def _win32_post_close(hwnd: int) -> None:
    if not WIN32_AVAILABLE:
        return
    import ctypes

    WM_CLOSE = 0x0010
    ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def _win32_send_alt_f4(hwnd: int) -> None:
    if not WIN32_AVAILABLE:
        return
    import ctypes

    user32 = ctypes.windll.user32
    WM_SYSCOMMAND = 0x0112
    SC_CLOSE = 0xF060
    user32.PostMessageW(hwnd, WM_SYSCOMMAND, SC_CLOSE, 0)


def _win32_dismiss_dialog(hwnd: int, is_crash: bool = False) -> None:
    if not WIN32_AVAILABLE:
        return
    import ctypes

    user32 = ctypes.windll.user32
    WM_COMMAND = 0x0111
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    IDOK = 1
    IDCANCEL = 2
    IDNO = 7
    VK_ESCAPE = 0x1B
    VK_N = 0x4E

    if is_crash:
        user32.PostMessageW(hwnd, WM_COMMAND, IDOK, 0)
        return
    # Try IDNO first (safe non-save), then IDCANCEL, then Escape/N for Qt dialogs
    user32.PostMessageW(hwnd, WM_COMMAND, IDNO, 0)
    user32.PostMessageW(hwnd, WM_COMMAND, IDCANCEL, 0)
    user32.PostMessageW(hwnd, WM_KEYDOWN, VK_N, 0)
    user32.PostMessageW(hwnd, WM_KEYUP, VK_N, 0)
    user32.PostMessageW(hwnd, WM_KEYDOWN, VK_ESCAPE, 0)
    user32.PostMessageW(hwnd, WM_KEYUP, VK_ESCAPE, 0)


def _hard_kill_pid(pid: int) -> str:
    """
    Bounded, escalating force-kill that can never raise.

    Order: `taskkill /F` (no tree) -> `taskkill /F /T` -> Win32 TerminateProcess.
    Each step is time-boxed; the function returns which step actually landed so the
    caller can record it instead of losing the whole soak run to a hung taskkill.
    """
    def _try(cmd: List[str], timeout_s: int) -> bool:
        try:
            subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout_s,
            )
            return True
        except subprocess.TimeoutExpired:
            return False
        except Exception:
            return False

    if _try(["taskkill", "/PID", str(pid), "/F"], 8) and not _pid_alive(pid):
        return "taskkill_f_no_tree"
    if _try(["taskkill", "/PID", str(pid), "/F", "/T"], 8) and not _pid_alive(pid):
        return "taskkill_f_tree"
    try:
        import ctypes

        PROCESS_TERMINATE = 0x0001
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = k32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if handle:
            try:
                k32.TerminateProcess(handle, 1)
            finally:
                k32.CloseHandle(handle)
        return "terminate_process" if not _pid_alive(pid) else "still_alive"
    except Exception:
        return "kill_failed"


def _pid_alive(pid: int) -> bool:
    """Cheap liveness probe: tasklist on a single PID, never raises."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "PID eq %d" % int(pid), "/FO", "CSV", "/NH"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=6,
        )
        text = out.stdout.decode("mbcs", "ignore") if isinstance(out.stdout, bytes) else str(out.stdout)
        return str(pid) in text
    except Exception:
        # Unknown is treated as alive so the caller keeps escalating.
        return True


def execute_staged_graceful_close(
    pid: int,
    software: str,
    is_alive_fn: Callable[[], bool],
    close_timeout_s: float = 35.0,
    dismiss_keywords: Sequence[str] = ("confirm", "exit", "save changes", "getting started"),
    prefer_alt_f4_fallback: bool = True,
    enum_windows_fn: Optional[Callable[[int], List[Dict[str, Any]]]] = None,
    post_close_fn: Optional[Callable[[int], None]] = None,
    alt_f4_fn: Optional[Callable[[int], None]] = None,
    dismiss_fn: Optional[Callable[[int, bool], None]] = None,
    force_kill_fn: Optional[Callable[[int], None]] = None,
    poll_interval_s: float = 0.4,
) -> Dict[str, Any]:
    """
    Executes staged graceful close on a real GUI process:
      Stage 1: Post WM_CLOSE to main window(s).
      Stage 2: Poll for Win32 #32770 and Qt modal dialogs; record crash dialogs
               and dismiss non-save prompts safely.
      Stage 3: At 50% of timeout budget, if still alive and `prefer_alt_f4_fallback`,
               post SC_CLOSE / Alt+F4 to main window(s).
      Stage 4: If still alive after full `close_timeout_s`, escalate to `force_kill_fn`.
    """
    t0 = time.monotonic()
    budget = compute_close_budget(software, close_timeout_s)
    enum_fn = enum_windows_fn or _win32_enum_pid_windows
    close_fn = post_close_fn or _win32_post_close
    altf4_fn = alt_f4_fn or _win32_send_alt_f4
    dism_fn = dismiss_fn or _win32_dismiss_dialog

    modals_caught: List[Dict[str, Any]] = []
    crash_dialogs: List[Dict[str, Any]] = []
    dismissed_hwnds: set = set()
    alt_f4_sent = False
    modal_dismissed = False

    if not is_alive_fn():
        return {
            "ok": True,
            "close_mode": "already_exited",
            "close_ms": 0.0,
            "modals_detected": modals_caught,
            "crash_dialogs": crash_dialogs,
            "force_killed": False,
        }

    # Stage 1: Initial WM_CLOSE
    for w in enum_fn(pid):
        if not w.get("owned", False):
            close_fn(int(w["hwnd"]))

    while is_alive_fn():
        elapsed = time.monotonic() - t0
        if elapsed >= budget:
            break

        wins = enum_fn(pid)
        for w in wins:
            hwnd = int(w["hwnd"])
            title = str(w.get("title", ""))
            cls_name = str(w.get("class_name", ""))
            child_texts = w.get("child_texts", ())
            owned = bool(w.get("owned", False))

            if is_modal_or_qt_dialog(cls_name, title, child_texts, owned, dismiss_keywords):
                crash_flag = is_crash_dialog(title, child_texts)
                rec = {
                    "hwnd": hwnd,
                    "title": title,
                    "class_name": cls_name,
                    "is_crash": crash_flag,
                    "phase": "close",
                }
                if hwnd not in dismissed_hwnds:
                    modals_caught.append(rec)
                    if crash_flag:
                        crash_dialogs.append(rec)
                    dism_fn(hwnd, crash_flag)
                    dismissed_hwnds.add(hwnd)
                    modal_dismissed = True

        # Stage 3: Halfway fallback for Qt apps that ignore WM_CLOSE
        if prefer_alt_f4_fallback and (not alt_f4_sent) and elapsed >= (budget * 0.45):
            for w in wins:
                if not w.get("owned", False):
                    altf4_fn(int(w["hwnd"]))
            alt_f4_sent = True

        time.sleep(poll_interval_s)

    if not is_alive_fn():
        mode = (
            "graceful_alt_f4"
            if alt_f4_sent
            else ("graceful_modal_dismiss" if modal_dismissed else "graceful_wm_close")
        )
        return {
            "ok": len(crash_dialogs) == 0,
            "close_mode": mode,
            "close_ms": round((time.monotonic() - t0) * 1000.0, 1),
            "modals_detected": modals_caught,
            "crash_dialogs": crash_dialogs,
            "force_killed": False,
        }

    # Stage 4: Force kill fallback
    # v1.43 真机修正：原版 `subprocess.run([...], timeout=10)` 没有兜底。2026-12-13 实跑
    # PTV VISSIM 2026 时，`taskkill /F /T` 超过 10 s 未返回，抛出的 TimeoutExpired 直接
    # 冒泡到驱动主循环，**整个 soak 中断**——VISSIM 没有事件记录、Synchro 根本没被拉起、
    # status.json 也没写。强制关闭路径必须"杀不掉也要记账，绝不能让进程树卡死整轮测试"。
    force_kill_note = ""
    if force_kill_fn is not None:
        force_kill_fn(pid)
    elif WIN32_AVAILABLE:
        force_kill_note = _hard_kill_pid(pid)

    return {
        "ok": len(crash_dialogs) == 0,
        "close_mode": "force_kill",
        "close_ms": round((time.monotonic() - t0) * 1000.0, 1),
        "modals_detected": modals_caught,
        "crash_dialogs": crash_dialogs,
        "force_killed": True,
        "force_kill_note": force_kill_note,
    }
