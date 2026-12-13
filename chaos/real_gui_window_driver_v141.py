# -*- coding: utf-8 -*-
"""ATSV v1.41 Real-GUI Window Driver (ArcMap 10.8 / TransCAD 6.0 / VISSIM 2026 / Synchro 11).

Pure Python 3.8.10 stdlib (ctypes + subprocess). Launches real foreground Windows GUI
processes visibly on the active desktop session, probes HWNDs, detects modal #32770
dialogs and hung windows, exercises resize/minimize/restore user actions, and performs
graceful WM_CLOSE + forced taskkill reaping strictly within the 4-app whitelist.
"""

from __future__ import print_function

import csv
import io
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
        "launch_timeout_s": 55.0,
        "close_timeout_s": 12.0,
        "candidate_paths": [
            r"C:\path\to\software\traffic\ArcGIS\Desktop10.8\bin\ArcMap.exe",
            r"C:\Program Files (x86)\ArcGIS\Desktop10.8\bin\ArcMap.exe",
            r"C:\Program Files\ArcGIS\Desktop10.8\bin\ArcMap.exe",
        ],
    },
    "transcad": {
        "display_name": "TransCAD 6.0",
        "process_name": "tcw.exe",
        "env_var": "ATSV_TRANSCAD_EXE",
        "launch_timeout_s": 35.0,
        "close_timeout_s": 10.0,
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
        "launch_timeout_s": 55.0,
        "close_timeout_s": 12.0,
        "candidate_paths": [
            r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe",
            r"C:\Program Files\PTV Vision\PTV VISSIM 2026\Exe\Vissim260.exe",
        ],
    },
    "synchro": {
        "display_name": "Synchro 11",
        "process_name": "Synchro11.exe",
        "env_var": "ATSV_SYNCHRO_EXE",
        "launch_timeout_s": 35.0,
        "close_timeout_s": 10.0,
        "candidate_paths": [
            r"C:\path\to\software\traffic\Synchro11\Synchro11.exe",
            r"C:\Program Files (x86)\Trafficware\Synchro 11\Synchro11.exe",
            r"C:\Program Files\Trafficware\Synchro 11\Synchro11.exe",
        ],
    },
}


def is_whitelisted_process(exe_or_name):
    # type: (str) -> bool
    base = os.path.basename(str(exe_or_name or "").replace("\\", "/")).lower()
    return any(base == w.lower() for w in PROCESS_WHITELIST)


def discover_4software_executables(repo_root=None, config_path=None):
    # type: (Optional[Path], Optional[Path]) -> Dict[str, Dict[str, Any]]
    """Discover installed Windows executables for ArcMap, TransCAD, VISSIM, Synchro."""
    overrides = {}  # type: Dict[str, str]
    candidate_cfgs = []  # type: List[Path]
    if config_path is not None:
        candidate_cfgs.append(Path(config_path))
    if repo_root is not None:
        root = Path(repo_root)
        candidate_cfgs.append(root / "presets" / "real_gui_paths_v141.json")
        candidate_cfgs.append(root / "config" / "machine_profile_v130.json")

    for cfg in candidate_cfgs:
        if cfg.exists():
            try:
                raw = json.loads(cfg.read_text(encoding="utf-8"))
                # Support both flat dict and machine_profile_v130 nested dict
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


def wait_pid_exit(pid, timeout_s=10.0, poll_s=0.15):
    # type: (int, float, float) -> bool
    """Wait until an OS PID has fully exited (cross-platform)."""
    deadline = time.monotonic() + max(0.2, float(timeout_s))
    while time.monotonic() < deadline:
        if not is_pid_alive(pid):
            return True
        time.sleep(poll_s)
    return not is_pid_alive(pid)


def is_pid_alive(pid):
    # type: (int) -> bool
    if pid <= 0:
        return False
    if IS_WINDOWS:
        try:
            import ctypes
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


def query_process_memory_mb(pid):
    # type: (int) -> Optional[float]
    """Sample Working Set memory (MB) for a running PID on Windows."""
    if not IS_WINDOWS or pid <= 0:
        return None
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "PID eq %d" % int(pid), "/FO", "CSV", "/NH"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5.0,
        )
        for row in csv.reader(io.StringIO(proc.stdout or "")):
            if len(row) >= 5 and row[1].strip() == str(int(pid)):
                mem_digits = "".join(ch for ch in row[4] if ch.isdigit())
                if mem_digits:
                    return round(float(mem_digits) / 1024.0, 2)
    except Exception:
        return None
    return None


class WindowsRealGuiDriver(object):
    """Real Windows Desktop GUI driver using pure stdlib ctypes.windll.user32."""

    mode_name = "REAL_GUI"

    def __init__(self, settle_after_window_s=2.5, action_delay_s=0.35):
        # type: (float, float) -> None
        self.settle_after_window_s = float(settle_after_window_s)
        self.action_delay_s = float(action_delay_s)

    def _enum_pid_windows(self, target_pid):
        # type: (int) -> List[Dict[str, Any]]
        if not IS_WINDOWS:
            return []
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        windows = []  # type: List[Dict[str, Any]]

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lparam):
            pid_val = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
            if int(pid_val.value) != int(target_pid):
                return True
            visible = bool(user32.IsWindowVisible(hwnd))
            if not visible:
                return True

            title_buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title_buf, 512)
            class_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_buf, 256)

            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            width = max(0, int(rect.right - rect.left))
            height = max(0, int(rect.bottom - rect.top))

            windows.append({
                "hwnd": int(hwnd),
                "title": title_buf.value.strip(),
                "class_name": class_buf.value.strip(),
                "rect": [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
                "width": width,
                "height": height,
                "is_modal_dialog": class_buf.value.strip() == "#32770",
            })
            return True

        cb_ref = WNDENUMPROC(_cb)
        user32.EnumWindows(cb_ref, 0)
        return windows

    def _read_dialog_texts(self, hwnd):
        # type: (int) -> List[str]
        if not IS_WINDOWS:
            return []
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        texts = []  # type: List[str]
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _child_cb(ch_hwnd, _lparam):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(ch_hwnd, buf, 512)
            txt = buf.value.strip()
            if txt and txt not in texts:
                texts.append(txt)
            return True

        cb_ref = WNDENUMPROC(_child_cb)
        user32.EnumChildWindows(int(hwnd), cb_ref, 0)
        return texts[:12]

    def _check_window_responsive(self, hwnd, timeout_ms=3000):
        # type: (int, int) -> bool
        if not IS_WINDOWS:
            return True
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        WM_NULL = 0x0000
        SMTO_ABORTIFHUNG = 0x0002
        result = ctypes.c_ulong(0)
        ret = user32.SendMessageTimeoutW(
            int(hwnd), WM_NULL, 0, 0, SMTO_ABORTIFHUNG, int(timeout_ms), ctypes.byref(result)
        )
        return bool(ret != 0)

    def _dismiss_modal_safely(self, hwnd):
        # type: (int) -> str
        """Safely dismiss a #32770 dialog without saving (IDNO=7 -> IDCANCEL=2 -> WM_CLOSE)."""
        if not IS_WINDOWS:
            return "noop"
        import ctypes

        user32 = ctypes.windll.user32
        BM_CLICK = 0x00F5
        WM_CLOSE = 0x0010
        # Prefer "No" (7) so we never overwrite anything, then "Cancel" (2), else WM_CLOSE
        for btn_id, label in ((7, "IDNO"), (2, "IDCANCEL")):
            btn = user32.GetDlgItem(int(hwnd), btn_id)
            if btn:
                user32.SendMessageW(btn, BM_CLICK, 0, 0)
                return label
        user32.PostMessageW(int(hwnd), WM_CLOSE, 0, 0)
        return "WM_CLOSE"

    def _exercise_window_actions(self, hwnd, persona_action):
        # type: (int, str) -> Dict[str, Any]
        """Exercise real foreground GUI actions (focus, resize, minimize/restore) safely."""
        if not IS_WINDOWS:
            return {"actions": [], "responsive_after": True}
        import ctypes

        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        SW_MINIMIZE = 6
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010

        actions_done = []  # type: List[str]
        try:
            user32.ShowWindow(int(hwnd), SW_RESTORE)
            actions_done.append("restore")
            time.sleep(self.action_delay_s)

            if persona_action in ("resize_stress", "rapid_toggle"):
                for w, h in ((1024, 720), (1280, 800)):
                    user32.SetWindowPos(int(hwnd), 0, 60, 40, w, h, SWP_NOZORDER | SWP_NOACTIVATE)
                    actions_done.append("resize_%dx%d" % (w, h))
                    time.sleep(self.action_delay_s)

            if persona_action in ("rapid_toggle", "abrupt_close"):
                user32.ShowWindow(int(hwnd), SW_MINIMIZE)
                actions_done.append("minimize")
                time.sleep(self.action_delay_s)
                user32.ShowWindow(int(hwnd), SW_RESTORE)
                actions_done.append("restore_after_min")
                time.sleep(self.action_delay_s)
        except Exception as exc:
            actions_done.append("action_error:%s" % exc)

        responsive = self._check_window_responsive(hwnd, timeout_ms=3000)
        return {"actions": actions_done, "responsive_after": responsive}

    def run_gui_session(self, sw_info, fixture_path, persona_action="standard"):
        # type: (Dict[str, Any], Optional[Path], str) -> Dict[str, Any]
        """Launch real GUI app visibly, probe windows/modals, exercise actions, and reap cleanly."""
        sw_key = str(sw_info["software"])
        exe_path = sw_info.get("exe_path")
        t0 = time.monotonic()

        record = {
            "mode": self.mode_name,
            "software": sw_key,
            "display_name": sw_info.get("display_name", sw_key),
            "exe_path": exe_path,
            "fixture_path": str(fixture_path) if fixture_path else None,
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
        if fixture_path is not None and os.path.isfile(str(fixture_path)):
            # Pass fixture argument only for apps that accept direct file CLI open cleanly
            if sw_key in ("vissim", "synchro", "arcgis", "transcad"):
                cmd.append(str(fixture_path))

        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 1  # SW_SHOWNORMAL (visibly in foreground, NOT hidden!)

        proc = None
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(Path(exe_path).parent),
                startupinfo=si,
            )
            record["pid"] = int(proc.pid)
            record["launched"] = True
        except Exception as exc:
            record["anomalies"].append("LAUNCH_EXCEPTION:%s" % exc)
            record["elapsed_s"] = round(time.monotonic() - t0, 3)
            return record

        launch_timeout = float(sw_info.get("launch_timeout_s", 40.0))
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
                            action_taken = self._dismiss_modal_safely(w["hwnd"])
                            seen_modals.append({
                                "title": w["title"],
                                "texts": texts,
                                "dismiss_action": action_taken,
                            })
                    elif w["width"] >= 200 and w["height"] >= 150 and w["title"]:
                        main_win = w

                if main_win is not None:
                    record["window_appeared"] = True
                    record["main_window_title"] = main_win["title"]
                    record["main_hwnd"] = main_win["hwnd"]
                    record["window_rect"] = main_win["rect"]
                    record["launch_to_window_ms"] = round((time.monotonic() - t0) * 1000.0, 1)
                    break
                time.sleep(0.4)

            if not record["window_appeared"] and not record["anomalies"]:
                record["anomalies"].append("LAUNCH_TIMEOUT_%ds" % int(launch_timeout))

            if seen_modals:
                record["modals_detected"] = seen_modals
                record["anomalies"].append("MODAL_DIALOG_DETECTED_%d" % len(seen_modals))

            if main_win is not None and proc.poll() is None:
                time.sleep(self.settle_after_window_s)
                record["peak_memory_mb"] = query_process_memory_mb(proc.pid)
                act = self._exercise_window_actions(main_win["hwnd"], persona_action)
                record["ui_actions"] = act["actions"]
                record["responsive"] = bool(act["responsive_after"])
                if not act["responsive_after"]:
                    record["anomalies"].append("WINDOW_HUNG")

                # Re-check for any modal dialogs triggered by user actions
                for w in self._enum_pid_windows(proc.pid):
                    if w["is_modal_dialog"]:
                        texts = self._read_dialog_texts(w["hwnd"])
                        action_taken = self._dismiss_modal_safely(w["hwnd"])
                        seen_modals.append({
                            "title": w["title"],
                            "texts": texts,
                            "dismiss_action": action_taken,
                        })
                record["modals_detected"] = seen_modals
        finally:
            close_res = self._close_and_reap(proc, float(sw_info.get("close_timeout_s", 10.0)))
            record["graceful_close_ok"] = close_res["graceful_close_ok"]
            record["force_killed"] = close_res["force_killed"]
            record["zombie_after_reap"] = close_res["zombie_after_reap"]
            if close_res["force_killed"]:
                record["anomalies"].append("CLOSE_REQUIRED_FORCE_KILL")
            if close_res["zombie_after_reap"]:
                record["anomalies"].append("ZOMBIE_PROCESS_REMAINS")

        # Pass criterion: real window appeared, stayed responsive, no premature crash, no zombie
        critical = (
            "EXE_NOT_FOUND",
            "NON_WINDOWS_HOST",
            "NOT_IN_PROCESS_WHITELIST",
            "WINDOW_HUNG",
            "ZOMBIE_PROCESS_REMAINS",
        )
        has_critical = any(
            a in critical or a.startswith("PREMATURE_CRASH") or a.startswith("LAUNCH_TIMEOUT") or a.startswith("LAUNCH_EXCEPTION")
            for a in record["anomalies"]
        )
        record["passed"] = bool(record["window_appeared"] and not has_critical)
        record["elapsed_s"] = round(time.monotonic() - t0, 3)
        return record

    def _close_and_reap(self, proc, close_timeout_s=10.0):
        # type: (Any, float) -> Dict[str, bool]
        if proc is None:
            return {"graceful_close_ok": True, "force_killed": False, "zombie_after_reap": False}
        if proc.poll() is not None:
            return {"graceful_close_ok": True, "force_killed": False, "zombie_after_reap": False}

        import ctypes
        user32 = ctypes.windll.user32
        WM_CLOSE = 0x0010

        for w in self._enum_pid_windows(proc.pid):
            user32.PostMessageW(int(w["hwnd"]), WM_CLOSE, 0, 0)

        deadline = time.monotonic() + max(2.0, float(close_timeout_s))
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                return {"graceful_close_ok": True, "force_killed": False, "zombie_after_reap": False}
            # Dismiss any "Save changes?" modal with IDNO so it never hangs overnight!
            for w in self._enum_pid_windows(proc.pid):
                if w["is_modal_dialog"]:
                    self._dismiss_modal_safely(w["hwnd"])
            time.sleep(0.3)

        # Forced reap of process tree to guarantee zero zombies overnight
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
        }


class DryRunGuiDriver(object):
    """Deterministic DryRun GUI driver strictly for headless/Linux unit testing.

    Never silently used when --gui-driver real is requested. Supports injecting
    simulated anomalies (modal_dialog, hung_window, force_kill, premature_crash)
    to verify the runner's anomaly classification and live reporting pipeline.
    """

    mode_name = "DRYRUN_TEST_ONLY"

    def __init__(self, fault_injection=None):
        # type: (Optional[Dict[str, str]]) -> None
        self.fault_injection = dict(fault_injection or {})

    def run_gui_session(self, sw_info, fixture_path, persona_action="standard"):
        # type: (Dict[str, Any], Optional[Path], str) -> Dict[str, Any]
        sw_key = str(sw_info["software"])
        fault = self.fault_injection.get(sw_key, "")
        anomalies = []  # type: List[str]
        modals = []  # type: List[Dict[str, Any]]
        window_appeared = True
        responsive = True
        graceful = True
        force_killed = False

        if fault == "modal_dialog":
            modals.append({
                "title": "%s Startup Notice" % sw_info.get("display_name", sw_key),
                "texts": ["Demo / Student Edition Notice"],
                "dismiss_action": "IDNO",
            })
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
            "pid": 90000 + SOFTWARE_ORDER.index(sw_key),
            "launched": True,
            "window_appeared": window_appeared,
            "main_window_title": "%s - [DryRun %s]" % (sw_info.get("display_name", sw_key), persona_action),
            "main_hwnd": 100001 + SOFTWARE_ORDER.index(sw_key),
            "window_rect": [60, 40, 1340, 840],
            "launch_to_window_ms": 120.5,
            "peak_memory_mb": 148.2,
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
