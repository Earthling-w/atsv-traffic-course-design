# -*- coding: utf-8 -*-
"""ATSV v1.42 Hardened Real-GUI Window Driver (ArcMap 10.8 / TransCAD 6.0 / VISSIM 2026 / Synchro 11).

Fixes all 5 real-machine GUI defects uncovered during v1.41 live 24-run testing:
  - BUG-GUI-01: Verified machine paths pre-configured first (ArcGIS/ArcGIS, SynchroplusSimTraffic).
  - BUG-GUI-02: True main-window selector rejects Synchro 'Splash' and ArcMap 'Table Of Contents'.
  - BUG-GUI-03: Native CLI arg policy (no accidental .csv passed to ArcMap/TransCAD/Synchro on clean runs;
                controlled malformed CLI preserved for U04 destructive testing).
  - BUG-GUI-04: Owned-popup unblocker via GetLastActivePopup + IsWindowEnabled fixes TransCAD Demo
                modal-blocked false WINDOW_HUNG, plus 5000ms x 2 SendMessageTimeoutW retry.
  - BUG-GUI-05: Native ctypes K32GetProcessMemoryInfo WorkingSetSize (24/24 exact RAM MB, zero tasklist drops)
                + owned-popup-aware graceful WM_CLOSE before forced taskkill reaping.
"""

from __future__ import print_function

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

IS_WINDOWS = sys.platform.startswith("win")

PROCESS_WHITELIST = (
    "ArcMap.exe",
    "tcw.exe",
    "Vissim260.exe",
    "Synchro11.exe",
)

SOFTWARE_ORDER = ("arcgis", "transcad", "vissim", "synchro")

DEFAULT_SOFTWARE_CATALOG = {
    "arcgis": {
        "display_name": "ArcMap 10.8",
        "process_name": "ArcMap.exe",
        "env_var": "ATSV_ARCMAP_EXE",
        "launch_timeout_s": 60.0,
        "close_timeout_s": 14.0,
        "native_cli_exts": (".mxd",),
        "main_title_keywords": ("arcmap",),
        "ignore_titles": (
            "splash",
            "table of contents",
            "arcmap - getting started",
            "catalog",
            "search",
        ),
        "candidate_paths": [
            r"C:\path\to\software\Traffic\ArcGIS\ArcGIS\Desktop10.8\bin\ArcMap.exe",
            r"C:\path\to\software\traffic\ArcGIS\Desktop10.8\bin\ArcMap.exe",
            r"C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe",
        ],
    },
    "transcad": {
        "display_name": "TransCAD 6.0",
        "process_name": "tcw.exe",
        "env_var": "ATSV_TRANSCAD_EXE",
        "launch_timeout_s": 40.0,
        "close_timeout_s": 12.0,
        "native_cli_exts": (".map", ".wrk", ".dbd"),
        "main_title_keywords": ("transcad",),
        "ignore_titles": ("splash", "loading"),
        "candidate_paths": [
            r"C:\path\to\software\traffic\TransCAD6.0\tcw.exe",
            r"C:\Program Files\TransCAD 6.0\tcw.exe",
            r"C:\Program Files (x86)\TransCAD 6.0\tcw.exe",
        ],
    },
    "vissim": {
        "display_name": "PTV VISSIM 2026 Student",
        "process_name": "Vissim260.exe",
        "env_var": "ATSV_VISSIM_EXE",
        "launch_timeout_s": 60.0,
        "close_timeout_s": 16.0,
        "native_cli_exts": (".inpx",),
        "main_title_keywords": ("vissim",),
        "ignore_titles": ("splash", "loading"),
        "candidate_paths": [
            r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe",
            r"C:\Program Files\PTV Vision\PTV VISSIM 2026\Exe\Vissim260.exe",
        ],
    },
    "synchro": {
        "display_name": "Synchro 11",
        "process_name": "Synchro11.exe",
        "env_var": "ATSV_SYNCHRO_EXE",
        "launch_timeout_s": 45.0,
        "close_timeout_s": 14.0,
        "native_cli_exts": (".syn",),
        "main_title_keywords": ("synchro",),
        "ignore_titles": ("splash", "loading", "starting"),
        "candidate_paths": [
            r"C:\path\to\software\Traffic\SynchroplusSimTraffic\Synchro11.exe",
            r"C:\path\to\software\traffic\Synchro11\Synchro11.exe",
            r"C:\Program Files (x86)\Trafficware\Synchro 11\Synchro11.exe",
        ],
    },
}


def is_whitelisted_process(exe_or_name):
    # type: (str) -> bool
    base = os.path.basename(str(exe_or_name or "").replace("\\", "/")).lower()
    return any(base == w.lower() for w in PROCESS_WHITELIST)


def is_valid_main_window(sw_key, win):
    # type: (str, Dict[str, Any]) -> bool
    """Filter out Splash screens, ArcMap floating TOC panes, and modal dialogs."""
    if win.get("is_modal_dialog"):
        return False
    title = str(win.get("title") or "").strip()
    if not title:
        return False
    t_low = title.lower()
    meta = DEFAULT_SOFTWARE_CATALOG.get(sw_key, {})
    for ig in meta.get("ignore_titles", ()):
        if t_low == ig or (ig == "splash" and "splash" in t_low):
            return False
    if int(win.get("width", 0)) < 320 or int(win.get("height", 0)) < 220:
        return False
    kws = meta.get("main_title_keywords", ())
    if kws and not any(kw in t_low for kw in kws):
        return False
    return True


def select_true_main_window(sw_key, windows):
    # type: (str, List[Dict[str, Any]]) -> Optional[Dict[str, Any]]
    """Pick the largest valid non-splash, non-dock main application window."""
    candidates = [w for w in windows if is_valid_main_window(sw_key, w)]
    if not candidates:
        return None
    candidates.sort(key=lambda w: int(w.get("width", 0)) * int(w.get("height", 0)), reverse=True)
    return candidates[0]


def looks_like_crash_dialog(title, texts=None):
    # type: (str, Optional[List[str]]) -> bool
    """True when a dialog reads like an application crash / unhandled exception.

    ATSV v1.42-R3: Synchro 11 raises a Delphi box reading
    "Access violation at address 01F8152D in module 'Synchro11.exe'".
    Before this check the harness dismissed it (or force-killed around it) and
    still counted the step as passed, so a genuine software crash was invisible
    in the ledger. Any such box now fails the step instead of hiding behind
    CLOSE_REQUIRED_FORCE_KILL.
    """
    blob = (str(title or "") + " " + " ".join(texts or [])).lower()
    if "access violation" in blob or "0xc0000005" in blob:
        return True
    return "module" in blob and ".exe" in blob


def should_pass_fixture_on_cli(sw_key, fixture_path, force_destructive_cli=False):
    # type: (str, Optional[Path], bool) -> bool
    """Pass fixture on CLI only when native extension matches, or intentionally for U04 destructive test."""
    if fixture_path is None or not os.path.isfile(str(fixture_path)):
        return False
    if force_destructive_cli:
        return True
    ext = Path(str(fixture_path)).suffix.lower()
    meta = DEFAULT_SOFTWARE_CATALOG.get(sw_key, {})
    return ext in meta.get("native_cli_exts", ())


def discover_4software_executables(repo_root=None, config_path=None):
    # type: (Optional[Path], Optional[Path]) -> Dict[str, Dict[str, Any]]
    overrides = {}  # type: Dict[str, str]
    candidate_cfgs = []  # type: List[Path]
    if config_path is not None:
        candidate_cfgs.append(Path(config_path))
    if repo_root is not None:
        root = Path(repo_root)
        candidate_cfgs.append(root / "presets" / "real_gui_paths_v142.json")
        candidate_cfgs.append(root / "presets" / "real_gui_paths_v141.json")
        candidate_cfgs.append(root / "config" / "machine_profile_v130.json")

    for cfg in candidate_cfgs:
        if cfg.exists():
            try:
                raw = json.loads(cfg.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    src = raw.get("executables", raw.get("software_paths", raw))
                    if isinstance(src, dict):
                        for sw in SOFTWARE_ORDER:
                            val = src.get(sw)
                            if isinstance(val, str) and val.strip() and sw not in overrides:
                                overrides[sw] = val.strip()
            except Exception:
                pass

    result = {}  # type: Dict[str, Dict[str, Any]]
    for sw in SOFTWARE_ORDER:
        meta = DEFAULT_SOFTWARE_CATALOG[sw]
        checked = []  # type: List[str]
        found_path = None  # type: Optional[str]

        env_val = os.environ.get(meta["env_var"], "").strip()
        if env_val:
            checked.append(env_val)
            if os.path.isfile(env_val):
                found_path = env_val

        if found_path is None and sw in overrides:
            ov = overrides[sw]
            checked.append(ov)
            if os.path.isfile(ov):
                found_path = ov

        if found_path is None:
            for cand in meta["candidate_paths"]:
                checked.append(cand)
                if os.path.isfile(cand):
                    found_path = cand
                    break

        whitelisted = is_whitelisted_process(found_path or meta["process_name"])
        result[sw] = {
            "software": sw,
            "display_name": meta["display_name"],
            "process_name": meta["process_name"],
            "exe_path": found_path,
            "exists": bool(found_path),
            "whitelisted": whitelisted,
            "launch_timeout_s": float(meta["launch_timeout_s"]),
            "close_timeout_s": float(meta["close_timeout_s"]),
            "checked_paths": checked,
        }
    return result


def is_pid_alive(pid):
    # type: (int) -> bool
    if pid <= 0:
        return False
    if IS_WINDOWS:
        try:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                return False
            try:
                code = ctypes.c_ulong(0)
                ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
                return bool(ok and code.value == STILL_ACTIVE)
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def wait_pid_exit(pid, timeout_s=10.0, poll_s=0.15):
    # type: (int, float, float) -> bool
    deadline = time.monotonic() + max(0.2, float(timeout_s))
    while time.monotonic() < deadline:
        if not is_pid_alive(pid):
            return True
        time.sleep(poll_s)
    return not is_pid_alive(pid)


def query_process_memory_mb(pid):
    # type: (int) -> Optional[float]
    """Native instant WorkingSetSize sampler via K32GetProcessMemoryInfo (zero tasklist flakiness)."""
    if not IS_WINDOWS or pid <= 0:
        return None
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        PROCESS_VM_READ = 0x0010
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, int(pid))
        if not handle:
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return None
        try:
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            ok = False
            if hasattr(kernel32, "K32GetProcessMemoryInfo"):
                ok = bool(kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb))
            if not ok:
                psapi = ctypes.windll.psapi
                ok = bool(psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb))
            if ok and counters.WorkingSetSize > 0:
                return round(float(counters.WorkingSetSize) / (1024.0 * 1024.0), 2)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return None
    return None


class WindowsRealGuiDriverV142(object):
    """Hardened real Windows Desktop GUI driver using pure stdlib ctypes.windll.user32."""

    mode_name = "REAL_GUI"

    def __init__(self, settle_after_window_s=2.0, action_delay_s=0.35, ready_timeout_s=30.0,
                 ready_stable_samples=3):
        # type: (float, float, float, int) -> None
        self.settle_after_window_s = float(settle_after_window_s)
        self.action_delay_s = float(action_delay_s)
        # ATSV v1.42-R1: startup readiness budget. TransCAD Demo appears in ~3s but only
        # answers window messages 10-35s later; a single early answer is a gap in startup,
        # not readiness. Require several consecutive answers before acting on the window.
        self.ready_timeout_s = float(ready_timeout_s)
        self.ready_stable_samples = max(1, int(ready_stable_samples))

    def _enum_pid_windows(self, target_pid):
        # type: (int) -> List[Dict[str, Any]]
        if not IS_WINDOWS:
            return []
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        windows = []  # type: List[Dict[str, Any]]
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lparam):
            pid_val = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
            if int(pid_val.value) != int(target_pid):
                return True
            if not user32.IsWindowVisible(hwnd):
                return True
            title_buf = ctypes.create_unicode_buffer(512)
            # Bounded: skip the blocking WM_GETTEXT round-trip on a stuck window.
            if self._window_answers_messages(hwnd, timeout_ms=300):
                user32.GetWindowTextW(hwnd, title_buf, 512)
            class_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_buf, 256)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            cls = class_buf.value.strip()
            title = title_buf.value.strip()
            windows.append({
                "hwnd": int(hwnd),
                "title": title,
                "class_name": cls,
                "rect": [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
                "width": max(0, int(rect.right - rect.left)),
                "height": max(0, int(rect.bottom - rect.top)),
                "is_modal_dialog": (cls == "#32770") or ("getting started" in title.lower()),
                "is_enabled": bool(user32.IsWindowEnabled(hwnd)),
            })
            return True

        cb_ref = WNDENUMPROC(_cb)
        user32.EnumWindows(cb_ref, 0)
        return windows

    def _read_dialog_texts(self, hwnd):
        # type: (int) -> List[str]
        if not IS_WINDOWS:
            return []
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        texts = []  # type: List[str]
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _child_cb(ch_hwnd, _lparam):
            buf = ctypes.create_unicode_buffer(512)
            if self._window_answers_messages(ch_hwnd, timeout_ms=300):
                user32.GetWindowTextW(ch_hwnd, buf, 512)
            txt = buf.value.strip()
            if txt and txt not in texts:
                texts.append(txt)
            return True

        cb_ref = WNDENUMPROC(_child_cb)
        user32.EnumChildWindows(int(hwnd), cb_ref, 0)
        return texts[:12]

    def _dismiss_popup_safely(self, hwnd, allow_ok_for_demo=False):
        # type: (int, bool) -> str
        if not IS_WINDOWS:
            return "noop"
        user32 = ctypes.windll.user32
        BM_CLICK = 0x00F5
        WM_CLOSE = 0x0010
        # Never click Save/Yes (6). Prefer No (7), Cancel (2), or OK (1) only for demo/info notice.
        order = [(7, "IDNO"), (2, "IDCANCEL")]
        if allow_ok_for_demo:
            order.append((1, "IDOK"))
        for btn_id, label in order:
            btn = user32.GetDlgItem(int(hwnd), btn_id)
            if btn:
                # ATSV v1.42-R2: BM_CLICK must never block. SendMessageW waits until the
                # dialog thread pumps the click, and a busy Synchro/VISSIM thread held the
                # soak for 89 minutes. Post instead; the bounded close/reap loop polls and
                # force-kills if the dialog never handles it.
                user32.PostMessageW(btn, BM_CLICK, 0, 0)
                return label
        user32.PostMessageW(int(hwnd), WM_CLOSE, 0, 0)
        return "WM_CLOSE"

    def _unblock_owned_popups(self, main_hwnd, target_pid, seen_modals):
        # type: (int, int, List[Dict[str, Any]]) -> int
        """Detect & clear owned modal dialogs (fixes TransCAD Demo & ArcMap Getting Started)."""
        if not IS_WINDOWS:
            return 0
        user32 = ctypes.windll.user32
        cleared = 0
        for _ in range(3):
            popup = int(user32.GetLastActivePopup(int(main_hwnd)))
            if popup and popup != int(main_hwnd) and user32.IsWindowVisible(popup):
                tbuf = ctypes.create_unicode_buffer(256)
                if self._window_answers_messages(popup, timeout_ms=300):
                    user32.GetWindowTextW(popup, tbuf, 256)
                ptitle = tbuf.value.strip()
                texts = self._read_dialog_texts(popup)
                blob = (ptitle + " " + " ".join(texts)).lower()
                is_crash = looks_like_crash_dialog(ptitle, texts)
                is_demo = any(k in blob for k in ("demo", "evaluation", "student", "license", "notice"))
                # A crash notice has a single OK button; leaving it untouched means the
                # process never exits and the ledger never learns the app died.
                act = self._dismiss_popup_safely(popup, allow_ok_for_demo=(is_demo or is_crash))
                seen_modals.append({"title": ptitle, "texts": texts,
                                    "dismiss_action": act, "app_crash": is_crash})
                cleared += 1
                time.sleep(0.4)
            else:
                break
        # Also clear any unowned #32770 modal dialogs on the same PID
        for w in self._enum_pid_windows(target_pid):
            if w["is_modal_dialog"] and w["hwnd"] != int(main_hwnd):
                texts = self._read_dialog_texts(w["hwnd"])
                blob = (w["title"] + " " + " ".join(texts)).lower()
                is_crash = looks_like_crash_dialog(w["title"], texts)
                is_demo = any(k in blob for k in ("demo", "evaluation", "student"))
                act = self._dismiss_popup_safely(w["hwnd"], allow_ok_for_demo=(is_demo or is_crash))
                seen_modals.append({"title": w["title"], "texts": texts,
                                    "dismiss_action": act, "app_crash": is_crash})
                cleared += 1
                time.sleep(0.3)
        return cleared

    def _window_answers_messages(self, hwnd, timeout_ms=300):
        # type: (int, int) -> bool
        """Bounded liveness probe (WM_NULL). Never blocks longer than timeout_ms.

        ATSV v1.42-R2: cross-process GetWindowTextW delivers WM_GETTEXT synchronously and
        can block forever when the owner thread is busy, which stalled one soak cycle for
        89 minutes. Probe first, read the title only when the window actually answers.
        """
        if not IS_WINDOWS:
            return True
        try:
            return bool(self._check_window_responsive(hwnd, timeout_ms=timeout_ms, retries=1))
        except Exception:
            return False

    def _check_window_responsive(self, hwnd, timeout_ms=5000, retries=2):
        # type: (int, int, int) -> bool
        if not IS_WINDOWS:
            return True
        user32 = ctypes.windll.user32
        WM_NULL = 0x0000
        SMTO_ABORTIFHUNG = 0x0002
        for _ in range(max(1, int(retries))):
            if not user32.IsWindow(int(hwnd)):
                return False
            result = ctypes.c_ulong(0)
            ret = user32.SendMessageTimeoutW(
                int(hwnd), WM_NULL, 0, 0, SMTO_ABORTIFHUNG, int(timeout_ms), ctypes.byref(result)
            )
            if ret != 0:
                return True
            time.sleep(0.4)
        return False

    def _wait_window_ready(self, hwnd, timeout_s=None):
        # type: (int, Optional[float]) -> Optional[float]
        """Wait until the main frame answers WM_NULL for several consecutive samples.

        Returns elapsed seconds when ready, or None if the budget expired.
        Keeps the legacy settle gap as a floor so early startup is still skipped.
        """
        if not IS_WINDOWS:
            return 0.0
        user32 = ctypes.windll.user32
        budget = float(self.ready_timeout_s if timeout_s is None else timeout_s)
        start = time.monotonic()
        streak = 0
        while (time.monotonic() - start) < budget:
            if not user32.IsWindow(int(hwnd)):
                return None
            elapsed = time.monotonic() - start
            if elapsed >= self.settle_after_window_s:
                # Do NOT require IsWindowEnabled: ArcMap disables its frame while the
                # Getting Started modal is up, which is normal, not a startup stall.
                if self._check_window_responsive(hwnd, timeout_ms=2000, retries=1):
                    streak += 1
                    if streak >= self.ready_stable_samples:
                        return round(elapsed, 2)
                else:
                    streak = 0
            time.sleep(1.0)
        return None

    def _exercise_window_actions(self, hwnd, target_pid, persona_action, seen_modals):
        # type: (int, int, str, List[Dict[str, Any]]) -> Dict[str, Any]
        if not IS_WINDOWS:
            return {"actions": [], "responsive_after": True}
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        SW_MINIMIZE = 6
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        SWP_ASYNCWINDOWPOS = 0x4000

        self._unblock_owned_popups(hwnd, target_pid, seen_modals)

        actions_done = []  # type: List[str]
        try:
            # ATSV v1.42-R3: ShowWindow/SetWindowPos deliver messages synchronously to
            # another process's thread and can block for minutes when that thread is
            # busy. The Async variants only queue the request.
            user32.ShowWindowAsync(int(hwnd), SW_RESTORE)
            actions_done.append("restore")
            time.sleep(self.action_delay_s)

            if persona_action in ("resize_stress", "rapid_toggle"):
                for w, h in ((1080, 740), (1280, 820)):
                    user32.SetWindowPos(int(hwnd), 0, 50, 40, w, h,
                                        SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)
                    actions_done.append("resize_%dx%d" % (w, h))
                    time.sleep(self.action_delay_s)

            if persona_action in ("rapid_toggle", "abrupt_close"):
                user32.ShowWindowAsync(int(hwnd), SW_MINIMIZE)
                actions_done.append("minimize")
                time.sleep(self.action_delay_s)
                user32.ShowWindowAsync(int(hwnd), SW_RESTORE)
                actions_done.append("restore_after_min")
                time.sleep(self.action_delay_s)
        except Exception as exc:
            actions_done.append("action_error:%s" % exc)

        self._unblock_owned_popups(hwnd, target_pid, seen_modals)
        responsive = self._check_window_responsive(hwnd, timeout_ms=5000, retries=2)
        return {"actions": actions_done, "responsive_after": responsive}

    def run_gui_session(self, sw_info, fixture_path, persona_action="standard", force_destructive_cli=False):
        # type: (Dict[str, Any], Optional[Path], str, bool) -> Dict[str, Any]
        sw_key = str(sw_info["software"])
        exe_path = sw_info.get("exe_path")
        t0 = time.monotonic()

        pass_cli = should_pass_fixture_on_cli(sw_key, fixture_path, force_destructive_cli=force_destructive_cli)
        record = {
            "mode": self.mode_name,
            "software": sw_key,
            "display_name": sw_info.get("display_name", sw_key),
            "exe_path": exe_path,
            "fixture_path": str(fixture_path) if fixture_path else None,
            "cli_fixture_passed": pass_cli,
            "pid": None,
            "launched": False,
            "window_appeared": False,
            "main_window_title": "",
            "main_hwnd": None,
            "window_rect": None,
            "launch_to_window_ms": None,
            "peak_memory_mb": None,
            "modals_detected": [],
            "ui_actions": [],
            "responsive": None,
            "graceful_close_ok": False,
            "force_killed": False,
            "zombie_after_reap": False,
            "anomalies": [],
            "passed": False,
            "elapsed_s": 0.0,
        }

        if not IS_WINDOWS:
            record["anomalies"].append("NON_WINDOWS_HOST")
            record["elapsed_s"] = round(time.monotonic() - t0, 3)
            return record

        if not exe_path or not os.path.isfile(exe_path):
            record["anomalies"].append("EXE_NOT_FOUND")
            record["elapsed_s"] = round(time.monotonic() - t0, 3)
            return record

        if not is_whitelisted_process(exe_path):
            record["anomalies"].append("NOT_IN_PROCESS_WHITELIST")
            record["elapsed_s"] = round(time.monotonic() - t0, 3)
            return record

        cmd = [exe_path]
        if pass_cli and fixture_path is not None:
            cmd.append(str(fixture_path))

        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 1  # SW_SHOWNORMAL (visibly in foreground)

        proc = None
        try:
            proc = subprocess.Popen(cmd, cwd=str(Path(exe_path).parent), startupinfo=si)
            record["pid"] = int(proc.pid)
            record["launched"] = True
        except Exception as exc:
            record["anomalies"].append("LAUNCH_EXCEPTION:%s" % exc)
            record["elapsed_s"] = round(time.monotonic() - t0, 3)
            return record

        launch_timeout = float(sw_info.get("launch_timeout_s", 45.0))
        deadline = time.monotonic() + launch_timeout
        main_win = None  # type: Optional[Dict[str, Any]]
        seen_modals = []  # type: List[Dict[str, Any]]

        try:
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    record["anomalies"].append("PREMATURE_CRASH_RC_%s" % proc.returncode)
                    break

                wins = self._enum_pid_windows(proc.pid)
                for w in wins:
                    if w["is_modal_dialog"]:
                        texts = self._read_dialog_texts(w["hwnd"])
                        sig = (w["title"], tuple(texts))
                        if not any((m["title"], tuple(m["texts"])) == sig for m in seen_modals):
                            is_demo = any(k in (w["title"] + " " + " ".join(texts)).lower() for k in ("demo", "evaluation", "student"))
                            act = self._dismiss_popup_safely(w["hwnd"], allow_ok_for_demo=is_demo)
                            seen_modals.append({"title": w["title"], "texts": texts, "dismiss_action": act})

                cand = select_true_main_window(sw_key, wins)
                if cand is not None:
                    # Stability check (0.8s) to ensure it's not a vanishing splash frame
                    time.sleep(0.8)
                    if proc.poll() is None and ctypes.windll.user32.IsWindow(int(cand["hwnd"])):
                        main_win = cand
                        record["window_appeared"] = True
                        record["main_window_title"] = main_win["title"]
                        record["main_hwnd"] = main_win["hwnd"]
                        record["window_rect"] = main_win["rect"]
                        record["launch_to_window_ms"] = round((time.monotonic() - t0) * 1000.0, 1)
                        break
                time.sleep(0.4)

            if not record["window_appeared"] and not record["anomalies"]:
                record["anomalies"].append("LAUNCH_TIMEOUT_%ds" % int(launch_timeout))

            if main_win is not None and proc.poll() is None:
                ready_after = self._wait_window_ready(main_win["hwnd"])
                record["ready_after_s"] = ready_after
                if ready_after is None and proc.poll() is not None:
                    # Window died before it ever became usable: that is a crash, not a hang.
                    record["anomalies"].append("PREMATURE_CRASH_RC_%s" % proc.returncode)
                    record["responsive"] = False
                elif ready_after is None:
                    record["anomalies"].append("READY_TIMEOUT_%ds" % int(self.ready_timeout_s))
            if main_win is not None and proc.poll() is None:
                record["peak_memory_mb"] = query_process_memory_mb(proc.pid)
                act = self._exercise_window_actions(main_win["hwnd"], proc.pid, persona_action, seen_modals)
                record["ui_actions"] = act["actions"]
                record["responsive"] = bool(act["responsive_after"])
                if not act["responsive_after"]:
                    record["anomalies"].append("WINDOW_HUNG")
                # Sample memory again after actions to capture peak
                m2 = query_process_memory_mb(proc.pid)
                if m2 is not None and (record["peak_memory_mb"] is None or m2 > record["peak_memory_mb"]):
                    record["peak_memory_mb"] = m2

            if seen_modals:
                record["modals_detected"] = seen_modals
                record["anomalies"].append("MODAL_DIALOG_DETECTED_%d" % len(seen_modals))
        finally:
            close_res = self._close_and_reap(proc, main_win["hwnd"] if main_win else None,
                                             float(sw_info.get("close_timeout_s", 12.0)),
                                             seen_modals=seen_modals)
            record["graceful_close_ok"] = close_res["graceful_close_ok"]
            record["force_killed"] = close_res["force_killed"]
            record["zombie_after_reap"] = close_res["zombie_after_reap"]
            record["close_ms"] = close_res.get("close_ms")
            if seen_modals:
                record["modals_detected"] = seen_modals
            # A crash notice is a failed session, not a pass dressed up as a force kill.
            if any(m.get("app_crash") for m in seen_modals):
                record["anomalies"].append("APP_CRASH_DIALOG_ACCESS_VIOLATION")
            if close_res["force_killed"]:
                record["anomalies"].append("CLOSE_REQUIRED_FORCE_KILL")
            if close_res["zombie_after_reap"]:
                record["anomalies"].append("ZOMBIE_PROCESS_REMAINS")

        critical = (
            "EXE_NOT_FOUND",
            "NON_WINDOWS_HOST",
            "NOT_IN_PROCESS_WHITELIST",
            "WINDOW_HUNG",
            "ZOMBIE_PROCESS_REMAINS",
            "APP_CRASH_DIALOG_ACCESS_VIOLATION",
        )
        has_critical = any(
            a in critical or a.startswith("PREMATURE_CRASH") or a.startswith("LAUNCH_TIMEOUT") or a.startswith("LAUNCH_EXCEPTION")
            for a in record["anomalies"]
        )
        record["passed"] = bool(record["window_appeared"] and not has_critical)
        record["elapsed_s"] = round(time.monotonic() - t0, 3)
        return record

    def _record_and_dismiss(self, hwnd, seen_modals):
        # type: (int, Optional[List[Dict[str, Any]]]) -> str
        """Read, record, then dismiss a dialog. Used on the close path.

        ATSV v1.42-R3: close-time popups used to be dismissed without a trace, so a
        crash box raised while the app was shutting down left no evidence at all.
        """
        user32 = ctypes.windll.user32
        tbuf = ctypes.create_unicode_buffer(256)
        if self._window_answers_messages(hwnd, timeout_ms=300):
            user32.GetWindowTextW(hwnd, tbuf, 256)
        title = tbuf.value.strip()
        texts = self._read_dialog_texts(hwnd)
        is_crash = looks_like_crash_dialog(title, texts)
        act = self._dismiss_popup_safely(hwnd, allow_ok_for_demo=is_crash)
        if seen_modals is not None:
            sig = (title, tuple(texts))
            dup = any((m.get("title"), tuple(m.get("texts") or [])) == sig for m in seen_modals)
            if not dup:
                seen_modals.append({
                    "title": title,
                    "texts": texts,
                    "dismiss_action": act,
                    "app_crash": is_crash,
                    "phase": "close",
                })
        return act

    def _close_and_reap(self, proc, main_hwnd, close_timeout_s=12.0, seen_modals=None):
        # type: (Any, Optional[int], float, Optional[List[Dict[str, Any]]]) -> Dict[str, Any]
        if proc is None or proc.poll() is not None:
            return {"graceful_close_ok": True, "force_killed": False, "zombie_after_reap": False,
                    "close_ms": 0.0}

        t_close = time.monotonic()
        user32 = ctypes.windll.user32
        WM_CLOSE = 0x0010

        # Send WM_CLOSE to main_hwnd and all visible top-level windows of PID
        if main_hwnd and user32.IsWindow(int(main_hwnd)):
            user32.PostMessageW(int(main_hwnd), WM_CLOSE, 0, 0)
        for w in self._enum_pid_windows(proc.pid):
            user32.PostMessageW(int(w["hwnd"]), WM_CLOSE, 0, 0)

        deadline = time.monotonic() + max(2.0, float(close_timeout_s))
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                return {"graceful_close_ok": True, "force_killed": False,
                        "zombie_after_reap": False,
                        "close_ms": round((time.monotonic() - t_close) * 1000.0, 1)}
            # Dismiss any owned "Save changes?" / "Exit?" popup (including Qt/MFC non-#32770 popups!)
            if main_hwnd and user32.IsWindow(int(main_hwnd)):
                popup = int(user32.GetLastActivePopup(int(main_hwnd)))
                if popup and popup != int(main_hwnd) and user32.IsWindowVisible(popup):
                    self._record_and_dismiss(popup, seen_modals)
            for w in self._enum_pid_windows(proc.pid):
                if w["is_modal_dialog"]:
                    self._record_and_dismiss(w["hwnd"], seen_modals)
            time.sleep(0.35)

        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(int(proc.pid))],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=8.0,
            )
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

        exited = wait_pid_exit(int(proc.pid), timeout_s=5.0)
        return {
            "graceful_close_ok": False,
            "force_killed": True,
            "zombie_after_reap": not exited,
            "close_ms": round((time.monotonic() - t_close) * 1000.0, 1),
        }


class DryRunGuiDriverV142(object):
    """Deterministic DryRun GUI driver strictly for headless/Linux unit testing."""

    mode_name = "DRYRUN_TEST_ONLY"

    def __init__(self, fault_injection=None):
        # type: (Optional[Dict[str, str]]) -> None
        self.fault_injection = dict(fault_injection or {})

    def run_gui_session(self, sw_info, fixture_path, persona_action="standard", force_destructive_cli=False):
        # type: (Dict[str, Any], Optional[Path], str, bool) -> Dict[str, Any]
        sw_key = str(sw_info["software"])
        fault = self.fault_injection.get(sw_key, "")
        anomalies = []  # type: List[str]
        modals = []  # type: List[Dict[str, Any]]
        window_appeared = True
        responsive = True
        graceful = True
        force_killed = False

        if fault == "modal_dialog":
            modals.append({"title": "%s Notice" % sw_info.get("display_name", sw_key), "texts": ["Demo"], "dismiss_action": "IDOK"})
            anomalies.append("MODAL_DIALOG_DETECTED_1")
        elif fault == "hung_window":
            responsive = False
            anomalies.append("WINDOW_HUNG")
        elif fault == "force_kill":
            graceful = False
            force_killed = True
            anomalies.append("CLOSE_REQUIRED_FORCE_KILL")
        elif fault == "premature_crash":
            window_appeared = False
            anomalies.append("PREMATURE_CRASH_RC_1")

        passed = bool(window_appeared and responsive and fault != "premature_crash")
        return {
            "mode": self.mode_name,
            "software": sw_key,
            "display_name": sw_info.get("display_name", sw_key),
            "exe_path": sw_info.get("exe_path") or ("DRYRUN://" + sw_info.get("process_name", sw_key)),
            "fixture_path": str(fixture_path) if fixture_path else None,
            "cli_fixture_passed": should_pass_fixture_on_cli(sw_key, fixture_path, force_destructive_cli),
            "pid": 92000 + SOFTWARE_ORDER.index(sw_key),
            "launched": True,
            "window_appeared": window_appeared,
            "main_window_title": "%s - [DryRun %s]" % (sw_info.get("display_name", sw_key), persona_action),
            "main_hwnd": 200001 + SOFTWARE_ORDER.index(sw_key),
            "window_rect": [50, 40, 1330, 860],
            "launch_to_window_ms": 185.0,
            "peak_memory_mb": 215.4,
            "modals_detected": modals,
            "ui_actions": ["restore", persona_action],
            "responsive": responsive,
            "graceful_close_ok": graceful,
            "force_killed": force_killed,
            "zombie_after_reap": False,
            "anomalies": anomalies,
            "passed": passed,
            "elapsed_s": 0.015,
        }
