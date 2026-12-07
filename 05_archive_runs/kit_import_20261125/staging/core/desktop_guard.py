# -*- coding: utf-8 -*-
from __future__ import annotations

import ctypes
import logging
import platform
import subprocess
import threading
import time
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

IS_WINDOWS = platform.system().lower() == "windows"
LOGGER = logging.getLogger("atsv.desktop_guard")

DEFAULT_PROCESS_WHITELIST: FrozenSet[str] = frozenset({
    "arcmap.exe",
    "tcw.exe",
    "synchro11.exe",
    "vissim260.exe",
})

if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi

    # Per-Monitor DPI Awareness v2 (-4) for 1366p-4K & 100%-200% scaling
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
else:
    user32 = None
    kernel32 = None
    psapi = None


def assert_whitelisted(process_name: str, whitelist: FrozenSet[str] = DEFAULT_PROCESS_WHITELIST) -> str:
    norm = process_name.strip().lower()
    if norm not in whitelist:
        raise PermissionError(
            "Desktop safety violation: '%s' is not in process whitelist %s"
            % (process_name, sorted(whitelist))
        )
    return norm


def get_process_name_for_hwnd(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    hproc = kernel32.OpenProcess(0x0400 | 0x0010, False, pid.value)
    if not hproc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(260)
        psapi.GetModuleBaseNameW(hproc, None, buf, 260)
        return buf.value.lower()
    finally:
        kernel32.CloseHandle(hproc)


def get_window_text(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def get_window_class(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def terminate_whitelisted_process(process_name: str) -> None:
    norm = assert_whitelisted(process_name)
    if not IS_WINDOWS:
        return
    subprocess.run(
        ["taskkill", "/F", "/IM", norm],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


class BaseDesktopDriver:
    """Unified Win32 driver with Live Window Class Calibration & Mandatory Left-side Docking."""

    def __init__(
        self,
        process_name: str,
        expected_class_prefixes: Tuple[str, ...] = (),
        dock_width_ratio: float = 0.5,
        whitelist: FrozenSet[str] = DEFAULT_PROCESS_WHITELIST,
    ) -> None:
        self.process_name = assert_whitelisted(process_name, whitelist)
        self.expected_class_prefixes = expected_class_prefixes
        self.dock_width_ratio = dock_width_ratio
        self.hwnd: Optional[int] = None
        self.calibrated_class: Optional[str] = None

    def calibrate_live_window(self, timeout_sec: float = 30.0) -> Optional[int]:
        if not IS_WINDOWS:
            self.hwnd = 1001
            self.calibrated_class = "MockWindowClass"
            return self.hwnd

        deadline = time.time() + timeout_sec
        found: List[Tuple[int, str]] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                exe = get_process_name_for_hwnd(hwnd)
                if exe == self.process_name:
                    cls = get_window_class(hwnd)
                    if not self.expected_class_prefixes or cls.startswith(self.expected_class_prefixes):
                        found.append((hwnd, cls))
            return True

        while time.time() < deadline:
            found.clear()
            user32.EnumWindows(_enum_cb, 0)
            if found:
                self.hwnd, self.calibrated_class = found[0]
                LOGGER.info("Calibrated %s hwnd=%s class=%s", self.process_name, self.hwnd, self.calibrated_class)
                return self.hwnd
            time.sleep(0.4)
        raise TimeoutError("Could not calibrate live window for %s within %.1fs" % (self.process_name, timeout_sec))

    def dock_left_mandatory(self) -> Dict[str, Any]:
        if not self.hwnd:
            self.calibrate_live_window()
        if not IS_WINDOWS:
            return {"docked": True, "mock": True, "process": self.process_name}
        # Double-check process identity right before moving
        assert_whitelisted(get_process_name_for_hwnd(self.hwnd or 0))
        work_area = wintypes.RECT()
        user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work_area), 0)
        width = int((work_area.right - work_area.left) * self.dock_width_ratio)
        height = work_area.bottom - work_area.top
        user32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
        user32.MoveWindow(self.hwnd, work_area.left, work_area.top, width, height, True)
        return {
            "docked": True,
            "hwnd": self.hwnd,
            "class": self.calibrated_class,
            "rect": [work_area.left, work_area.top, width, height],
        }


class ModalDialogWatchdog:
    """Background watchdog that auto-dismisses #32770 dialogs ONLY for whitelisted processes."""

    ACCEPT_BUTTON_TEXTS = ("ok", "yes", "确定", "是", "继续", "continue", "close", "关闭")

    def __init__(
        self,
        target_processes: Tuple[str, ...],
        poll_interval: float = 0.5,
        on_dialog_seen: Optional[Callable[[Dict[str, str]], None]] = None,
    ) -> None:
        self.targets = frozenset(assert_whitelisted(p) for p in target_processes)
        self.poll_interval = poll_interval
        self.on_dialog_seen = on_dialog_seen
        self.events: List[Dict[str, str]] = []
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="ATSVModalWatchdog", daemon=True)
        self._thread.start()

    def stop(self) -> List[Dict[str, str]]:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        return list(self.events)

    def _loop(self) -> None:
        while not self._stop.is_set():
            if IS_WINDOWS:
                self._scan_once()
            self._stop.wait(self.poll_interval)

    def _scan_once(self) -> None:
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            if get_window_class(hwnd) != "#32770":
                return True
            exe = get_process_name_for_hwnd(hwnd)
            if exe not in self.targets:
                return True
            title = get_window_text(hwnd)
            clicked = self._click_accept_button(hwnd)
            ev = {"process": exe, "title": title, "clicked": clicked or "none"}
            self.events.append(ev)
            if self.on_dialog_seen:
                self.on_dialog_seen(ev)
            return True

        user32.EnumWindows(_enum_cb, 0)

    def _click_accept_button(self, dialog_hwnd: int) -> Optional[str]:
        clicked_label: List[str] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _child_cb(child: int, _lparam: int) -> bool:
            if get_window_class(child).lower() == "button":
                txt = get_window_text(child).replace("&", "").strip()
                if txt.lower() in self.ACCEPT_BUTTON_TEXTS:
                    user32.SendMessageW(child, 0x00F5, 0, 0)  # BM_CLICK
                    clicked_label.append(txt)
                    return False
            return True

        user32.EnumChildWindows(dialog_hwnd, _child_cb, 0)
        return clicked_label[0] if clicked_label else None
