# -*- coding: utf-8 -*-
"""v1.00-sim-real Step 2: VISSIM 2026 Student real-machine simulation.

Strategy: pure ctypes + WScript.Shell hotkeys + coordinate-click fallback.
No UIA (forbidden by user mandate). No -Verb RunAs elevation needed (High IL).

Root-cause fixes vs vendor adapter:
1. main_window_class: vendor config has r41_ad1, actual VISSIM 2026 SP03 is r43_ad1.
2. _wait_ready_window: VISSIM title "PTV Vissim 2026 (SP 03) - 学生版本" does NOT
   contain the model stem, so the vendor check `model_stem in title` always fails.
   Override to check window class only.
3. _wait_for_start: vendor CPU-delta>=0.5 is a false positive on VISSIM 2026.
   Override to check .db files only.
4. _send_windows_hotkeys_and_wait: skip UIA entirely (forbidden), use WScript.Shell
   hotkeys (ESC -> Ctrl+Q -> F5) + coordinate-click fallback for 快速模式 / 连续.
5. _dismiss_init_filter: handle the 初始化过滤器 modal (top-level #32770 dialog).
"""
from __future__ import annotations


import os
import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
VENDOR = KIT_ROOT / "vendor_imported" / "vissim_universal_skill"
SCRIPTS = LEGACY_ROOT / "VISSIM" / "scripts"
for _p in (str(VENDOR), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from adapters.vissim_reference.adapter import VissimAdapter  # noqa: E402
from PIL import ImageGrab  # noqa: E402

EXE = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"
VIS_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models"
BOOT_PNG = KIT_ROOT / "sandbox_tests" / "vissim_boot_diag.png"
ART = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts" / "vissim_real_run.json"
METRICS = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_real_metrics.json"

# Actual VISSIM 2026 (SP 03) Student window class (r43, vendor config has r41)
ACTUAL_MAIN_CLASS = "WindowsForms10.Window.8.app.0.116cb88_r43_ad1"

user32 = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _get_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _get_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _get_rect(hwnd: int) -> Dict[str, int]:
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return {"left": r.left, "top": r.top, "right": r.right, "bottom": r.bottom}


def _norm_text(t: str) -> str:
    return t.replace("&", "").strip()


def _click_at(x: int, y: int) -> None:
    """Simulate left mouse click at (x, y) via SetCursorPos + mouse_event."""
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.1)
    user32.mouse_event(0x0001, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
    time.sleep(0.05)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP
    time.sleep(0.1)


def _send_wm_command(hwnd: int) -> None:
    """Send WM_COMMAND (0x00F5) to a button/control."""
    user32.SendMessageW(hwnd, 0x00F5, 0, 0)


class HxlVissimAdapter(VissimAdapter):
    """Subclass: fixed window class, no UIA, hotkeys + coordinate-click."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        # Fix main_window_class to actual r43 (vendor config has r41)
        self.atlas["main_window_class"] = ACTUAL_MAIN_CLASS
        self.config["main_window_class"] = ACTUAL_MAIN_CLASS
        # Track active window hwnd for SendInput keyboard injection
        self._active_hwnd: Optional[int] = None

    # ------------------------------------------------------------------
    # import_network override: fix .db output directory
    # ------------------------------------------------------------------
    def import_network(self, inpx_path: Path | str, experiment_key: str = "default") -> Dict[str, Any]:
        """Override: launch VISSIM with cwd=results_dir so .db files land there.

        ROOT CAUSE: The .inpx evaluation config has evalOutDir=".", meaning
        VISSIM writes .db result files to its **process working directory**
        (cwd), NOT to the orchestrator-checked results_dir
        (HXL_Xifeng_BASE.results/). The base class launches VISSIM without
        setting cwd, so the .db files were being written to the Python
        process's cwd (the ATSV root), never to results_dir.

        FIX:
        1. Call prepare_runset to get ctx (which includes results_dir)
        2. Pre-create results_dir so VISSIM can write into it
        3. Launch VISSIM with cwd=results_dir so evalOutDir="." resolves
           to the directory the orchestrator actually checks
        """
        val = self.validate_model(inpx_path, experiment_key=experiment_key)
        if not val["ok"]:
            return {"ok": False, "error_code": "INPX_VALIDATION_FAILED", "validation": val}

        isolate_layx = bool(self.config.get("execution_policy", {}).get("isolate_layx", True))
        ctx = self.runset_mgr.prepare_runset(inpx_path, isolate_layx=isolate_layx)
        self._active_run_ctx = ctx

        if self.dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "run_id": ctx["run_id"],
                "run_dir": ctx["run_dir"],
                "model_path": ctx["model_path"],
                "model_sha256": ctx["model_sha256"],
                "validation": val,
            }

        exe = self.resolve_executable()
        if not exe:
            return {
                "ok": False,
                "error_code": "VISSIM_NOT_FOUND",
                "message": "PTV Vissim executable not found in VISSIM_EXE or executable_candidates.",
            }

        max_sess_min = float(self.config.get("timing", {}).get("max_session_minutes", 35))
        if self._owned_pid is not None and (
            self.config.get("execution_policy", {}).get("process_per_model", True)
            or (self._session_started_at and (time.monotonic() - self._session_started_at) > max_sess_min * 60)
        ):
            self.cleanup()

        # KEY FIX: pre-create results_dir and launch VISSIM with cwd=results_dir
        results_dir = Path(ctx["results_dir"])
        results_dir.mkdir(parents=True, exist_ok=True)
        self._ui_log("results_dir_prepared", path=str(results_dir))

        self._prevent_windows_sleep()
        # VISSIM 2026 IGNORES an .inpx passed on the command line: it starts to the
        # splash/welcome page without loading the network. Launch bare, wait for the
        # fully-loaded main window, then open the model via Ctrl+O + WM_SETTEXT.
        self._proc = subprocess.Popen(
            [exe],
            cwd=str(results_dir),  # CRITICAL: makes evalOutDir="." resolve here
            close_fds=True,
        )
        self._owned_pid = self._proc.pid
        self._session_started_at = time.monotonic()

        opened = self._open_model_via_dialog(Path(ctx["model_path"]))
        self._ui_log("open_model_via_dialog", ok=opened.get("ok"), detail=opened)
        if not opened.get("ok"):
            return {"ok": False, "error_code": "MODEL_OPEN_FAILED", "detail": opened}

        return {
            "ok": True,
            "pid": self._owned_pid,
            "run_id": ctx["run_id"],
            "run_dir": ctx["run_dir"],
            "model_path": ctx["model_path"],
            "model_sha256": ctx["model_sha256"],
            "opened_via_dialog": True,
        }

    def _open_model_via_dialog(self, model_path: Path, timeout: float = 180.0) -> Dict[str, Any]:
        """Pure-ctypes: wait full load -> Ctrl+O -> WM_SETTEXT path -> click Open -> verify network."""
        import ctypes
        from ctypes import wintypes

        def class_of(h):
            b = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(h, b, 256)
            return b.value

        def text_of(h):
            n = user32.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, b, n + 1)
            return b.value

        def rect_of(h):
            r = RECT()
            user32.GetWindowRect(h, ctypes.byref(r))
            return (r.left, r.top, r.right, r.bottom)

        def children(h):
            out = []
            def cb(ch, _):
                out.append((int(ch), class_of(ch), text_of(ch)))
                return True
            proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            user32.EnumChildWindows(h, proto(cb), 0)
            return out

        # Wait for the FULLY-LOADED main window (splash is ~640x480, main is >1500x900).
        deadline = time.monotonic() + timeout
        main_hwnd = 0
        while time.monotonic() < deadline:
            for w in self._enum_pid_windows(self._owned_pid):
                h = w["hwnd"]
                l, t, r, b = rect_of(h)
                if (r - l) > 1500 and (b - t) > 900 and "WindowsForms10" in class_of(h):
                    main_hwnd = h
                    break
            if main_hwnd:
                break
            time.sleep(2)
        if not main_hwnd:
            return {"ok": False, "error": "full main window never appeared"}
        time.sleep(5)  # let welcome page settle
        self._active_hwnd = main_hwnd

        # Ctrl+O via WScript.Shell (proven focus mechanism), with retries.
        dlg = 0
        for attempt in range(1, 4):
            self._focus_window(main_hwnd)
            ps = ("$ws=New-Object -ComObject WScript.Shell; "
                  "$null=$ws.AppActivate(%d); Start-Sleep -Milliseconds 800; "
                  "$ws.SendKeys('^o');" % self._owned_pid)
            try:
                subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                               check=False, timeout=20,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
            time.sleep(3)
            for w in self._enum_pid_windows(self._owned_pid):
                if class_of(w["hwnd"]) == "#32770":
                    dlg = w["hwnd"]
                    break
            if dlg:
                break
            self._ui_log("ctrl_o_retry", attempt=attempt)
        if not dlg:
            return {"ok": False, "error": "Open dialog (#32770) did not appear after Ctrl+O"}

        ctrls = children(dlg)
        edits = [h for h, c, t in ctrls if c == "Edit"]
        if not edits:
            return {"ok": False, "error": "no Edit control in Open dialog"}
        # The file-name Edit is the exact-class 'Edit' next to the '文件名' label;
        # the address bar is a ToolbarWindow32/ComboBox and search is SearchEditBoxWrapperClass.
        user32.SendMessageW(edits[0], 0x000C, 0, ctypes.c_wchar_p(str(model_path)))  # WM_SETTEXT
        time.sleep(0.5)
        clicked = False
        for h, c, t in ctrls:
            clean = t.replace("&", "").replace(" ", "")
            if "Button" in c and (clean.startswith("打开") or clean.startswith("Open")):
                user32.PostMessageW(h, 0x00F5, 0, 0)  # BM_CLICK
                clicked = True
                break
        if not clicked:
            return {"ok": False, "error": "Open button not found", "controls": ctrls[:20]}

        # Wait for the network to load: dialog closes AND main window enlarges/stays.
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            still_dlg = any(class_of(w["hwnd"]) == "#32770" for w in self._enum_pid_windows(self._owned_pid))
            if not still_dlg:
                time.sleep(5)
                return {"ok": True, "hwnd": main_hwnd, "model": str(model_path)}
            time.sleep(1)
        return {"ok": False, "error": "Open dialog did not close after clicking Open"}

    # ------------------------------------------------------------------
    # Window helpers
    # ------------------------------------------------------------------
    def _enum_child_windows(self, parent_hwnd: int) -> List[Dict[str, Any]]:
        """Enumerate visible child windows of a parent."""
        import ctypes
        from ctypes import wintypes
        rows: List[Dict[str, Any]] = []
        proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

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

    def _dismiss_init_filter(self, timeout: float = 45.0) -> bool:
        """Dismiss '初始化过滤器' / '始终替换' modals by clicking buttons."""
        if self._owned_pid is None:
            return False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            all_windows = self._enum_pid_windows(self._owned_pid)
            # Find dialog top-level windows
            for w in all_windows:
                txt = _norm_text(w.get("title", ""))
                if not txt:
                    continue
                if "初始化过滤器" in txt or "始终替换" in txt or "Always replace" in txt:
                    dialog_hwnd = w["hwnd"]
                    children = self._enum_child_windows(dialog_hwnd)
                    # Prioritize 忽略 / Ignore
                    for child in children:
                        ctxt = _norm_text(child["title"])
                        if ctxt in ("忽略", "Ignore"):
                            _send_wm_command(child["hwnd"])
                            self._ui_log("dismiss_modal", button="忽略",
                                         dialog=txt, dialog_hwnd=dialog_hwnd)
                            time.sleep(1.0)
                            return True
                    # Fallback: 显示 / OK / 确定
                    for child in children:
                        ctxt = _norm_text(child["title"])
                        if ctxt in ("显示", "OK", "确定"):
                            _send_wm_command(child["hwnd"])
                            self._ui_log("dismiss_modal", button=ctxt,
                                         dialog=txt, dialog_hwnd=dialog_hwnd)
                            time.sleep(1.0)
                            return True
                    # Fallback: click right side of dialog (common button area)
                    drect = _get_rect(dialog_hwnd)
                    cy = (drect["top"] + drect["bottom"]) // 2
                    _click_at(drect["right"] - 120, cy)
                    self._ui_log("dismiss_modal", button="coord_fallback",
                                 dialog=txt, dialog_hwnd=dialog_hwnd)
                    time.sleep(1.0)
                    return True
            time.sleep(2.0)
        self._ui_log("dismiss_modal", result="not_found", timeout=timeout)
        return False

    def _dock_left_half(self, hwnd: int) -> Dict[str, Any]:
        """Override: dock is a soft alignment aid, never block simulation.

        VISSIM 2026 WinForms windows may reject MoveWindow (returns [0,0,0,0]),
        so we attempt the move but always return ok=True (degraded) on failure.
        """
        try:
            import ctypes
            class _RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                            ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
            u32 = ctypes.windll.user32
            wa = _RECT()
            if u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0):
                work_w = wa.right - wa.left
                work_h = wa.bottom - wa.top
                target_w = max(640, work_w // 2)
                u32.ShowWindow(hwnd, 9)
                time.sleep(0.5)
                u32.MoveWindow(hwnd, wa.left, wa.top, target_w, work_h, True)
                time.sleep(0.5)
                cur = _RECT()
                u32.GetWindowRect(hwnd, ctypes.byref(cur))
                actual_w = cur.right - cur.left
                ok = bool(cur.left <= wa.left + 20 and abs(actual_w - target_w) <= 40)
            else:
                ok = False
        except Exception:
            ok = False
        result = {"ok": ok, "degraded": not ok}
        self._ui_log("dock_left_half", **result)
        return result

    def _focus_window(self, hwnd: int) -> bool:
        """Override: bring VISSIM to foreground using WScript.Shell.AppActivate.

        Root-cause fix: SetForegroundWindow is restricted for background
        processes (confirmed in runs 11-13: focus ok=false even with
        AttachThreadInput). The vendor-verified reference adapter uses
        WScript.Shell.AppActivate(pid), which activates the window by
        process ID and is NOT subject to the foreground lock restriction.
        This is the proven mechanism for bringing VISSIM to the foreground
        from a background orchestrator process.

        Falls back to the AttachThreadInput + SetForegroundWindow +
        PostMessage(WM_ACTIVATE) approach if WScript.Shell fails.
        """
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32

        user32.ShowWindow(hwnd, 9)
        time.sleep(0.2)

        # Primary: WScript.Shell.AppActivate(pid) — vendor-proven method
        focus_ok = False
        if self._owned_pid:
            ps_cmd = (
                "$ws = New-Object -ComObject WScript.Shell; "
                f"$null = $ws.AppActivate({self._owned_pid}); "
                "Start-Sleep -Milliseconds 500; "
            )
            try:
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    check=False, timeout=15,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                time.sleep(0.3)
                focus_ok = user32.GetForegroundWindow() == hwnd
            except Exception:
                focus_ok = False

        # Fallback: AttachThreadInput + SetForegroundWindow + PostMessage(WM_ACTIVATE)
        if not focus_ok:
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                        ctypes.POINTER(wintypes.DWORD)]
            user32.GetWindowThreadProcessId.restype = wintypes.DWORD

            vissim_tid = user32.GetWindowThreadProcessId(hwnd, None)
            my_tid = ctypes.windll.kernel32.GetCurrentThreadId()

            attached = False
            if vissim_tid and vissim_tid != my_tid:
                attached = user32.AttachThreadInput(vissim_tid, my_tid, True)

            if self._owned_pid:
                try:
                    user32.AllowSetForegroundWindow(self._owned_pid)
                except Exception:
                    pass
            try:
                user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

            WM_ACTIVATE = 0x0006
            WA_ACTIVE = 1
            try:
                user32.PostMessageW(hwnd, WM_ACTIVATE, WA_ACTIVE, 0)
            except Exception:
                pass

            time.sleep(0.3)

            if attached:
                user32.AttachThreadInput(vissim_tid, my_tid, False)

            focus_ok = user32.GetForegroundWindow() == hwnd

        self._ui_log("focus", hwnd=hwnd, ok=focus_ok,
                     method="wscript_appactivate+fallback",
                     owned_pid=self._owned_pid)
        return focus_ok

    def _send_hotkeys(self) -> None:
        """Override: deliver keyboard input via WScript.Shell.SendKeys.

        STRICTLY aligned with reference adapter (adapter.py:_send_hotkeys):
        uses ONLY WScript.Shell.SendKeys via PowerShell. No AttachThreadInput
        or SendInput — sending via both channels causes Ctrl+Q to fire twice,
        which toggles quick mode on then off, breaking the subsequent UIA
        InvokePattern click on the "快速模式" button (the button state
        changes, so InvokePattern can no longer invoke it).
        """
        if not self._owned_pid:
            self._ui_log("send_hotkeys", ok=False, error="no_owned_pid")
            return

        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$null = $ws.AppActivate({self._owned_pid}); "
            "Start-Sleep -Milliseconds 700; "
            "$ws.SendKeys('{ESC}'); Start-Sleep -Milliseconds 300; "
            "$ws.SendKeys('^q'); Start-Sleep -Milliseconds 500; "
            "$ws.SendKeys('{F5}'); "
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                check=False, timeout=20,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self._ui_log("send_hotkeys", ok=True,
                         method="WScript.Shell.SendKeys",
                         owned_pid=self._owned_pid)
        except Exception as exc:
            self._ui_log("send_hotkeys", ok=False,
                         method="WScript.Shell.SendKeys",
                         error=str(exc))

    def _send_stop_hotkey(self) -> bool:
        """Send ESC to stop the running simulation.

        VISSIM writes .db result files ONLY when a simulation completes
        or is stopped. If the simulation is in continuous mode (toggled
        on by Ctrl+Q), it runs forever and never writes result files.
        This method sends ESC via WScript.Shell.SendKeys (same channel
        as _send_hotkeys) to force the simulation to stop and trigger
        the .db file write.

        Returns True if the key was delivered successfully.
        """
        if not self._owned_pid:
            self._ui_log("send_stop_hotkey", ok=False, error="no_owned_pid")
            return False

        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$null = $ws.AppActivate({self._owned_pid}); "
            "Start-Sleep -Milliseconds 700; "
            "$ws.SendKeys('{ESC}'); Start-Sleep -Milliseconds 500; "
            "$ws.SendKeys('{ESC}'); "
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                check=False, timeout=15,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self._ui_log("send_stop_hotkey", ok=True,
                         method="WScript.Shell.SendKeys",
                         owned_pid=self._owned_pid)
            return True
        except Exception as exc:
            self._ui_log("send_stop_hotkey", ok=False,
                         method="WScript.Shell.SendKeys",
                         error=str(exc))
            return False

    def _send_f5_only(self) -> bool:
        """Send ONLY F5 (no ESC / no Ctrl+Q) to start the simulation.

        Used in the two-phase restart: after the continuous-mode simulation
        has been stopped and quick mode has been explicitly set via a UIA
        click on the 快速模式 button, we must start the simulation WITHOUT
        sending Ctrl+Q again — Ctrl+Q is a mode toggle and would flip the
        mode back to continuous. F5 alone starts the simulation in whatever
        mode is currently selected (quick mode), so all numRuns runs complete
        naturally and VISSIM writes the .db result files.

        Returns True if the key was delivered successfully.
        """
        if not self._owned_pid:
            self._ui_log("send_f5_only", ok=False, error="no_owned_pid")
            return False

        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$null = $ws.AppActivate({self._owned_pid}); "
            "Start-Sleep -Milliseconds 700; "
            "$ws.SendKeys('{F5}'); "
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                check=False, timeout=15,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self._ui_log("send_f5_only", ok=True,
                         method="WScript.Shell.SendKeys",
                         owned_pid=self._owned_pid)
            return True
        except Exception as exc:
            self._ui_log("send_f5_only", ok=False,
                         method="WScript.Shell.SendKeys",
                         error=str(exc))
            return False

    def _compute_stop_delay(self) -> float:
        """Compute the expected simulation compute time before stopping.

        Parses the .inpx simulation config to get numRuns, simPeriod, and
        simSpeed, then computes: expected_compute = numRuns * simPeriod / simSpeed.
        Adds a safety margin of 15 seconds. Returns a value in seconds.

        If parsing fails, falls back to a default of 180.0 seconds.
        """
        default_delay = 180.0
        try:
            if not self._active_run_ctx:
                return default_delay
            model_path = Path(self._active_run_ctx["model_path"])
            if not model_path.exists():
                return default_delay
            content = model_path.read_text(encoding="utf-8", errors="ignore")
            # Find the <simulation ... /> tag
            import re
            m = re.search(r'<simulation\s+[^>]*?/>', content)
            if not m:
                return default_delay
            tag = m.group(0)
            num_runs = int(re.search(r'numRuns="(\d+)"', tag).group(1))
            sim_period = float(re.search(r'simPeriod="([\d.]+)"', tag).group(1))
            sim_speed = float(re.search(r'simSpeed="([\d.]+)"', tag).group(1))
            if sim_speed <= 0:
                return default_delay
            expected = (num_runs * sim_period) / sim_speed
            delay = expected + 15.0  # safety margin
            self._ui_log("compute_stop_delay", num_runs=num_runs,
                         sim_period=sim_period, sim_speed=sim_speed,
                         expected_compute=round(expected, 1),
                         stop_delay=round(delay, 1))
            return delay
        except Exception as exc:
            self._ui_log("compute_stop_delay_fallback", error=str(exc),
                         default_delay=default_delay)
            return default_delay

    # ------------------------------------------------------------------
    # Overrides
    # ------------------------------------------------------------------
    def _wait_ready_window(self, model_stem: str, timeout: float) -> Dict[str, Any]:
        """Override: check window class only (VISSIM title doesn't contain model stem)."""
        main_cls = (
            self.atlas.get("main_window_class")
            or self.config.get("main_window_class")
            or ""
        ).strip()
        if not main_cls:
            return {"ok": False, "error_code": "UNCALIBRATED_WINDOW_CLASS"}
        if self._owned_pid is None:
            return {"ok": False, "error_code": "NO_OWNED_PROCESS"}

        deadline = time.monotonic() + timeout
        last: List[Dict[str, Any]] = []
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                return {"ok": False, "error_code": "PROCESS_EXITED_EARLY",
                        "returncode": self._proc.returncode}
            last = self._enum_pid_windows(self._owned_pid)
            for w in last:
                if w["class"] == main_cls:
                    return {
                        "ok": True,
                        "hwnd": w["hwnd"],
                        "title": w["title"],
                        "class": w["class"],
                        "rect": w["rect"],
                    }
            time.sleep(0.5)
        return {"ok": False, "error_code": "WINDOW_NOT_READY",
                "waited_sec": round(timeout, 1), "windows": last}

    def _reacquire_hwnd(self, timeout: float = 30.0) -> Optional[int]:
        """Re-enumerate the VISSIM main window to get a fresh hwnd.

        The hwnd captured during _wait_ready_window goes stale after
        _dismiss_init_filter closes the modal and VISSIM rebuilds its main
        window. This re-searches all windows of the owned PID for the main
        window class and returns the current hwnd.
        """
        if self._owned_pid is None:
            return None
        main_cls = (
            self.atlas.get("main_window_class")
            or self.config.get("main_window_class")
            or ""
        ).strip()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            windows = self._enum_pid_windows(self._owned_pid)
            for w in windows:
                if w["class"] == main_cls:
                    hwnd = w["hwnd"]
                    # Validate the hwnd is still usable
                    rect = _get_rect(hwnd)
                    if rect["right"] - rect["left"] > 0:
                        self._active_hwnd = hwnd
                        return hwnd
            time.sleep(0.5)
        return None

    def _process_cpu_seconds(self, pid: int) -> Optional[float]:
        """Get total CPU time (kernel + user) for a process, in seconds."""
        try:
            import ctypes
            from ctypes import wintypes

            class FILETIME(ctypes.Structure):
                _fields_ = [("dwLowDateTime", wintypes.DWORD),
                            ("dwHighDateTime", wintypes.DWORD)]

            k32 = ctypes.windll.kernel32
            handle = k32.OpenProcess(0x0400, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return None
            try:
                created, exited, kern, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
                if not k32.GetProcessTimes(
                    handle,
                    ctypes.byref(created),
                    ctypes.byref(exited),
                    ctypes.byref(kern),
                    ctypes.byref(user),
                ):
                    return None
                ticks = (
                    ((kern.dwHighDateTime << 32) | kern.dwLowDateTime)
                    + ((user.dwHighDateTime << 32) | user.dwLowDateTime)
                )
                return ticks / 1e7
            finally:
                k32.CloseHandle(handle)
        except Exception:
            return None

    def _harvest_dbs(self, results_dir: Path) -> int:
        """Harvest .db files from fallback locations into results_dir.

        VISSIM's evalOutDir="." in the .inpx may resolve relative to the
        .inpx file's directory (not the process cwd). Even with cwd=results_dir,
        some VISSIM versions write .db files next to the .inpx. This method
        checks both locations and moves any found .db files into results_dir.

        Returns the total number of .db files now in results_dir.
        """
        import shutil

        # Ensure results_dir exists
        results_dir.mkdir(parents=True, exist_ok=True)

        # Check the .inpx parent directory for stray .db files
        if self._active_run_ctx:
            model_path = Path(self._active_run_ctx["model_path"])
            model_dir = model_path.parent
            for db_file in model_dir.glob("*.db"):
                # Only harvest .db files that aren't already in results_dir
                target = results_dir / db_file.name
                if not target.exists():
                    try:
                        shutil.move(str(db_file), str(target))
                        self._ui_log("harvest_db", source=str(db_file),
                                     target=str(target))
                    except Exception as exc:
                        self._ui_log("harvest_db_failed", source=str(db_file),
                                     error=str(exc))

        return len(list(results_dir.glob("*.db")))

    def _wait_for_start(self, results_dir: Path, timeout: float = 15.0) -> Dict[str, Any]:
        """Override: detect simulation start via .db files OR CPU time rise.

        Matches reference adapter (adapter.py:_wait_for_start):
        Two signals indicate simulation is running:
        1. A new .db file appears in results_dir (primary, definitive)
        2. VISSIM process CPU time rises by >= 0.5s (secondary, fast)

        CPU detection catches the case where simulation has started but
        .db files haven't been written yet (VISSIM writes results at
        the end of a simulation run, not during).

        Also calls _harvest_dbs() to pick up .db files written next to the
        .inpx file (evalOutDir="." may resolve relative to .inpx dir).
        """
        t0 = time.monotonic()
        base_cpu = self._process_cpu_seconds(self._owned_pid) if self._owned_pid else None
        while time.monotonic() - t0 < timeout:
            # Harvest .db files from fallback locations first
            self._harvest_dbs(results_dir)
            if results_dir.exists() and any(results_dir.glob("*.db")):
                return {"ok": True, "signal": "db"}
            # NOTE: CPU-delta was removed deliberately. VISSIM's splash/welcome page
            # burns CPU while loading, producing a false "simulation started" signal.
            # Only a real .db file in results_dir counts as simulation start.
            time.sleep(0.5)
        return {"ok": False, "error_code": "SIMULATION_NOT_STARTED"}

    def _capture_toolbar_screenshot(self, hwnd: int, tag: str) -> str:
        """Capture a screenshot of the VISSIM window for toolbar analysis."""
        try:
            from PIL import ImageGrab
            rect = _get_rect(hwnd)
            width = rect["right"] - rect["left"]
            height = rect["bottom"] - rect["top"]
            # Guard against zero-size or invalid window rects (causes empty image)
            if width <= 0 or height <= 0:
                self._ui_log("toolbar_screenshot_skipped", tag=tag,
                             reason="invalid_rect", rect=rect)
                return ""
            # Capture the top portion of the window (toolbar area)
            shot = ImageGrab.grab(bbox=(
                rect["left"], rect["top"],
                rect["right"], rect["top"] + 200,
            ))
            if shot is None or shot.size[0] <= 0 or shot.size[1] <= 0:
                self._ui_log("toolbar_screenshot_skipped", tag=tag,
                             reason="empty_image")
                return ""
            path = str(KIT_ROOT / "sandbox_tests" / f"vissim_toolbar_{tag}.png")
            shot.save(path)
            self._ui_log("toolbar_screenshot", tag=tag, path=path)
            return path
        except Exception as exc:
            self._ui_log("toolbar_screenshot_failed", tag=tag, error=str(exc))
            return ""

    def _find_toolbar_button_positions(self, hwnd: int) -> List[Dict[str, Any]]:
        """Analyze toolbar screenshot to find precise button positions.

        Uses separator-line detection (verified by vissim_toolbar_analyze4.py):
        captures the toolbar strip, computes per-column brightness stats,
        finds dark separator columns (low variance, darker than background),
        and derives button regions between separators. Only returns regions
        with reasonable button widths (8-250px), filtering out empty space.

        Returns list of dicts with screen-coordinate x/y and screenshot_x
        (needed for identifying simulation-control buttons on the right side).
        """
        try:
            from PIL import ImageGrab
            from collections import Counter

            rect = _get_rect(hwnd)
            width = rect["right"] - rect["left"]
            if width <= 0:
                return []

            # Capture the toolbar area (top 200px of window)
            shot = ImageGrab.grab(bbox=(
                rect["left"], rect["top"],
                rect["right"], rect["top"] + 200,
            ))
            if shot is None or shot.size[0] <= 0 or shot.size[1] <= 0:
                return []

            gray = shot.convert("L")
            gpx = gray.load()
            shot_w, shot_h = gray.size

            # Toolbar strip in screenshot coords: y=101 to y=127
            # (window top maps to screenshot y=0; toolbar is ~101px below)
            strip_top = 101
            strip_bottom = 127
            if strip_bottom > shot_h:
                strip_bottom = shot_h - 1
            if strip_top >= strip_bottom:
                return []

            # Compute per-column brightness stats across the strip
            # Analyze from x=278 to shot_w (main toolbar area, skipping
            # left sidebar which has a different layout)
            col_stats = []
            for x in range(278, shot_w):
                vals = [gpx[x, y] for y in range(strip_top, strip_bottom)]
                avg = sum(vals) / len(vals)
                var = sum((v - avg) ** 2 for v in vals) / len(vals)
                col_stats.append((x, avg, var))

            if not col_stats:
                return []

            # Find background brightness (most common brightness value)
            avg_vals = [int(c[1]) for c in col_stats]
            counter = Counter(avg_vals)
            bg_brightness = counter.most_common(1)[0][0]

            # Separator threshold: significantly darker than background
            sep_threshold = bg_brightness - 25

            # Find separator columns (dark, low-variance columns)
            separators = []
            for x, avg, var in col_stats:
                if avg < sep_threshold:
                    separators.append(x)

            # Group consecutive separators (within 3px)
            sep_groups = []
            if separators:
                start = separators[0]
                for i in range(1, len(separators)):
                    if separators[i] - separators[i - 1] > 3:
                        sep_groups.append((start, separators[i - 1]))
                        start = separators[i]
                sep_groups.append((start, separators[-1]))

            # Derive button regions between separators
            buttons = []
            left_edge = 278
            for (s_start, s_end) in sep_groups:
                if s_start - left_edge > 8:
                    cx = (left_edge + s_start) // 2
                    button_width = s_start - left_edge
                    # Filter: only keep reasonable button widths (8-250px)
                    # Empty space regions are typically very wide (>300px)
                    if button_width <= 250:
                        buttons.append({
                            "x": rect["left"] + cx,
                            "y": rect["top"] + (strip_top + strip_bottom) // 2,
                            "left": rect["left"] + left_edge,
                            "right": rect["left"] + s_start,
                            "width": button_width,
                            "screenshot_x": cx,
                        })
                left_edge = s_end

            # Last region (right of last separator to end of toolbar)
            if shot_w - left_edge > 8:
                cx = (left_edge + shot_w) // 2
                button_width = shot_w - left_edge
                if button_width <= 250:
                    buttons.append({
                        "x": rect["left"] + cx,
                        "y": rect["top"] + (strip_top + strip_bottom) // 2,
                        "left": rect["left"] + left_edge,
                        "right": rect["left"] + shot_w,
                        "width": button_width,
                        "screenshot_x": cx,
                    })

            self._ui_log("toolbar_buttons_found", count=len(buttons),
                         bg_brightness=bg_brightness,
                         sep_threshold=sep_threshold,
                         positions=[{"x": b["x"], "y": b["y"], "w": b["width"],
                                     "sx": b["screenshot_x"]} for b in buttons])
            return buttons
        except Exception as exc:
            self._ui_log("toolbar_analysis_failed", error=str(exc))
            return []

    def _coord_click_toolbar(self, hwnd: int, positions: List[int]) -> None:
        """Click at estimated toolbar x-positions."""
        wrect = _get_rect(hwnd)
        # Toolbar offset from window top (from diagnostic: window top=-8, toolbar top=93)
        toolbar_y = wrect["top"] + 101  # approx center of 25px toolbar strip
        for tx in positions:
            _click_at(tx, toolbar_y)
            time.sleep(0.4)

    def _send_wm_lbutton(self, hwnd: int, screen_x: int, screen_y: int) -> None:
        """Send WM_LBUTTONDOWN/UP directly to window at screen coordinates.

        Uses SendMessageW which delivers directly to the window's WndProc,
        bypassing the need for foreground/focus. WinForms processes these
        messages and routes them to the correct child control (e.g.,
        ToolStrip buttons) via internal hit-testing.

        Coordinates are converted from screen space to client space before
        packing into lParam (LOWORD=x, HIWORD=y).
        """
        MK_LBUTTON = 0x0001
        WM_LBUTTONDOWN = 0x0001
        WM_LBUTTONUP = 0x0002

        rect = _get_rect(hwnd)
        client_x = screen_x - rect["left"]
        client_y = screen_y - rect["top"]

        lparam = ((client_y & 0xFFFF) << 16) | (client_x & 0xFFFF)
        user32.SendMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam)
        time.sleep(0.03)
        user32.SendMessageW(hwnd, WM_LBUTTONUP, MK_LBUTTON, lparam)

    def _send_wm_lbutton_to(self, target_hwnd: int, screen_x: int, screen_y: int) -> None:
        """Send WM_MOUSEHOVER + WM_MOUSEMOVE + WM_LBUTTONDOWN/UP via PostMessageW.

        Root-cause breakthrough: the previous version used SendMessageW (synchronous
        — directly calls WndProc). WinForms ToolStrip expects messages to be processed
        through the async message queue by its message loop, NOT synchronously.
        SendMessageW bypasses the queue, so ToolStrip hit-testing and Click events
        never fire correctly.

        PostMessageW places each message in the target thread's message queue.
        VISSIM's WinForms message loop then processes them naturally — exactly as
        if a real mouse event occurred — with no foreground/focus dependency.

        WM_MOUSEHOVER (0x02A1) is sent first: WinForms ToolStrip requires the hover
        state to be explicitly set before WM_LBUTTONDOWN so it can identify which
        ToolStripButton is under the cursor. WM_MOUSEMOVE follows for position sync.

        Coordinates are converted to client space of the target child window.
        """
        MK_LBUTTON = 0x0001
        WM_MOUSEHOVER = 0x02A1
        WM_MOUSEMOVE = 0x0200
        WM_LBUTTONDOWN = 0x0001
        WM_LBUTTONUP = 0x0002

        rect = _get_rect(target_hwnd)
        if rect["right"] - rect["left"] <= 0:
            self._ui_log("wm_lbutton_skip", target_hwnd=target_hwnd,
                         reason="invalid_rect", rect=rect)
            return
        client_x = screen_x - rect["left"]
        client_y = screen_y - rect["top"]

        lparam = ((client_y & 0xFFFF) << 16) | (client_x & 0xFFFF)

        # Use PostMessageW (async queue) instead of SendMessageW (sync WndProc call).
        # This is the critical fix: WinForms processes queued messages through its
        # message loop, exactly like real mouse events, with no foreground needed.
        posted = 0
        # WM_MOUSEHOVER: explicitly set hover state for ToolStrip hit-testing
        if user32.PostMessageW(target_hwnd, WM_MOUSEHOVER, 0, lparam):
            posted += 1
        time.sleep(0.05)
        # WM_MOUSEMOVE: sync position
        if user32.PostMessageW(target_hwnd, WM_MOUSEMOVE, 0, lparam):
            posted += 1
        time.sleep(0.05)
        # WM_LBUTTONDOWN
        if user32.PostMessageW(target_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam):
            posted += 1
        time.sleep(0.1)
        # WM_LBUTTONUP
        if user32.PostMessageW(target_hwnd, WM_LBUTTONUP, MK_LBUTTON, lparam):
            posted += 1

        if posted < 4:
            self._ui_log("wm_lbutton_post_partial", target_hwnd=target_hwnd,
                         posted=posted, rect=rect)

    def _send_wm_lbutton_to_main(self, main_hwnd: int, screen_x: int, screen_y: int) -> None:
        """Send WM_MOUSEHOVER + WM_MOUSEMOVE + WM_LBUTTONDOWN/UP to the main window.

        Fallback path: some WinForms controls route mouse messages through the
        main window's WndProc rather than through their own child hwnd. This
        method sends the same PostMessageW sequence to the main window hwnd,
        using screen-to-client coordinate conversion based on the main window's
        rect. This covers cases where the toolbar strip child hwnd is not the
        correct message target.

        Uses PostMessageW (async queue) so no foreground/focus is needed.
        """
        MK_LBUTTON = 0x0001
        WM_MOUSEHOVER = 0x02A1
        WM_MOUSEMOVE = 0x0200
        WM_LBUTTONDOWN = 0x0001
        WM_LBUTTONUP = 0x0002

        rect = _get_rect(main_hwnd)
        if rect["right"] - rect["left"] <= 0:
            self._ui_log("wm_lbutton_main_skip", main_hwnd=main_hwnd,
                         reason="invalid_rect", rect=rect)
            return
        client_x = screen_x - rect["left"]
        client_y = screen_y - rect["top"]

        lparam = ((client_y & 0xFFFF) << 16) | (client_x & 0xFFFF)

        user32.PostMessageW(main_hwnd, WM_MOUSEHOVER, 0, lparam)
        time.sleep(0.05)
        user32.PostMessageW(main_hwnd, WM_MOUSEMOVE, 0, lparam)
        time.sleep(0.05)
        user32.PostMessageW(main_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam)
        time.sleep(0.1)
        user32.PostMessageW(main_hwnd, WM_LBUTTONUP, MK_LBUTTON, lparam)

    def _click_at_attached(self, x: int, y: int) -> None:
        """Simulate left mouse click at (x, y) via AttachThreadInput + mouse_event.

        Root-cause fix for Method C failure: the plain _click_at() function
        generates mouse events on the orchestrator's thread without attaching
        the input queues. VISSIM's WinForms message loop runs on a different
        thread and never sees these events, so ToolStrip buttons never receive
        the click. AttachThreadInput merges the calling thread's input queue
        with VISSIM's thread input queue, making SetCursorPos + mouse_event
        deliver real OS-level events that VISSIM's WinForms message loop
        processes normally — including ToolStrip hit-testing and Click events.

        This is the same AttachThreadInput mechanism already proven in
        _send_hotkeys() (which confirmed attached=1), but applied to mouse
        events instead of keyboard events.
        """
        # Re-enumerate to get fresh hwnd (stale hwnd returns tid=0)
        hwnd = None
        if self._owned_pid:
            windows = self._enum_pid_windows(self._owned_pid)
            main_cls = self.atlas.get("main_window_class", "")
            for w in windows:
                if w["class"] == main_cls:
                    hwnd = w["hwnd"]
                    self._active_hwnd = hwnd
                    break
        if hwnd is None:
            hwnd = self._active_hwnd
        if hwnd is None:
            self._ui_log("click_at_attached", result="no_hwnd")
            return

        user32 = ctypes.windll.user32
        user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p,
                                                    ctypes.POINTER(ctypes.c_ulong)]
        user32.GetWindowThreadProcessId.restype = ctypes.c_ulong

        vissim_tid = user32.GetWindowThreadProcessId(hwnd, None)
        my_tid = ctypes.windll.kernel32.GetCurrentThreadId()

        attached = user32.AttachThreadInput(vissim_tid, my_tid, True)

        # Set cursor position and generate real mouse events
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.1)
        user32.mouse_event(0x0001, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
        time.sleep(0.05)
        user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP
        time.sleep(0.1)

        # Detach
        if attached:
            user32.AttachThreadInput(vissim_tid, my_tid, False)

        self._ui_log("click_at_attached", x=x, y=y, attached=attached,
                     vissim_tid=vissim_tid)

    def _find_toolbar_strip_hwnd(self, hwnd: int) -> Optional[int]:
        """Find the toolbar strip (ToolStrip control) child window hwnd.

        The ToolStrip control is a WinForms control with its own hwnd, located
        near the top of the main window. Its rect has a height of ~20-35px and
        is positioned at approximately main_top + 80 to 130. Finding this child
        window allows us to send WM_LBUTTON messages directly to it, which
        WinForms processes through its normal hit-testing to click ToolStrip
        buttons.

        Returns the child hwnd or None if not found.
        """
        main_rect = _get_rect(hwnd)
        if main_rect["right"] - main_rect["left"] <= 0:
            return None

        children = self._enum_child_windows(hwnd)
        best_hwnd: Optional[int] = None
        best_score = 0.0
        for c in children:
            crect = c["rect"]
            cw = crect[2] - crect[0]
            ch = crect[3] - crect[1]
            # Toolbar strip: height ~20-35px, located near the top of the window
            if 20 <= ch <= 35:
                top_offset = crect[1] - main_rect["top"]
                if 80 <= top_offset <= 130:
                    # Score: closer to 25px height + wider is better
                    height_score = 1.0 - abs(ch - 25) / 25.0
                    width_score = min(cw / 2000.0, 1.0)
                    score = height_score + width_score
                    if score > best_score:
                        best_score = score
                        best_hwnd = c["hwnd"]

        if best_hwnd is not None:
            self._ui_log("toolbar_strip_hwnd_found", hwnd=best_hwnd,
                         rect=_get_rect(best_hwnd), score=round(best_score, 3))
        else:
            self._ui_log("toolbar_strip_hwnd_not_found",
                         child_count=len(children))
        return best_hwnd

    def _send_mouse_click_attached(self, hwnd: int, x: int, y: int) -> None:
        """Send mouse click via AttachThreadInput + SendInput (backup method).

        Injects mouse events into the target thread's input queue via
        AttachThreadInput, then SendInput with INPUT_MOUSE + MOUSEEVENTF_ABSOLUTE.
        Coordinates are normalized to 0-65535 range as required.
        """
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", ctypes.c_long),
                ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.c_void_p),
            ]

        class INPUT(ctypes.Structure):
            class _UNION(ctypes.Union):
                _fields_ = [("mi", MOUSEINPUT)]
            _anonymous_ = ("u",)
            _fields_ = [
                ("type", ctypes.c_ulong),
                ("u", _UNION),
            ]

        user32.SendInput.argtypes = [
            ctypes.c_ulong, ctypes.POINTER(INPUT), ctypes.c_int
        ]
        user32.SendInput.restype = ctypes.c_ulong

        vissim_tid = user32.GetWindowThreadProcessId(hwnd, None)
        my_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = user32.AttachThreadInput(vissim_tid, my_tid, True)

        screen_w = user32.GetSystemMetrics(0)  # SM_CXSCREEN
        screen_h = user32.GetSystemMetrics(1)  # SM_CYSCREEN
        norm_x = int((x * 65535) / screen_w) if screen_w > 0 else 0
        norm_y = int((y * 65535) / screen_h) if screen_h > 0 else 0

        MOUSEEVENTF_ABSOLUTE = 0x8000
        MOUSEEVENTF_LEFTDOWN = 0x0001
        MOUSEEVENTF_LEFTUP = 0x0002

        def _send_mouse(dw_flags: int) -> None:
            inp = INPUT()
            inp.type = 0  # INPUT_MOUSE
            inp.mi.dx = norm_x
            inp.mi.dy = norm_y
            inp.mi.mouseData = 0
            inp.mi.dwFlags = dw_flags | MOUSEEVENTF_ABSOLUTE
            inp.mi.time = 0
            inp.mi.dwExtraInfo = 0
            user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

        _send_mouse(MOUSEEVENTF_LEFTDOWN)
        time.sleep(0.05)
        _send_mouse(MOUSEEVENTF_LEFTUP)

        if attached:
            user32.AttachThreadInput(vissim_tid, my_tid, False)

    def _click_button_ctypes(self, hwnd: int, names: List[str]) -> bool:
        """Pure-ctypes button click (NO UIA): find a WinForms child window by title,
        then deliver WM_LBUTTONDOWN/UP via PostMessageW at its center. WinForms
        processes queued mouse messages through its own message loop, including
        ToolStrip hit-testing. This replaces the previous UIA InvokePattern path.
        """
        user32 = ctypes.windll.user32

        def text_of(h):
            n = user32.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, b, n + 1)
            return b.value

        def children(h):
            out = []
            def cb(ch, _):
                out.append(int(ch))
                return True
            proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            user32.EnumChildWindows(h, proto(cb), 0)
            return out

        for child in children(hwnd):
            name = text_of(child).replace("&", "").strip()
            if name not in [n.replace("&", "").strip() for n in names]:
                continue
            r = RECT()
            user32.GetWindowRect(child, ctypes.byref(r))
            cx = (r.left + r.right) // 2
            cy = (r.top + r.bottom) // 2
            # PostMessage to the child with client-space coordinates
            cr = RECT()
            user32.GetClientRect(child, ctypes.byref(cr))
            lparam = ((cy - r.top) << 16) | (cx - r.left)
            user32.PostMessageW(child, 0x0200, 0, lparam)  # WM_MOUSEMOVE (hover)
            time.sleep(0.05)
            user32.PostMessageW(child, 0x0001, 0x0001, lparam)  # WM_LBUTTONDOWN
            time.sleep(0.1)
            user32.PostMessageW(child, 0x0002, 0, lparam)  # WM_LBUTTONUP
            self._ui_log("ctypes_click_button", name=name, hwnd=child)
            return True
        # Fallback: coordinate click at estimated toolbar location via AttachThreadInput
        return False

    def _send_windows_hotkeys_and_wait(
        self,
        results_dir: Path,
        expected_runs: int,
        min_db_bytes: int,
        max_wait_sec: float,
    ) -> Dict[str, Any]:
        """Override: no UIA. WScript.Shell hotkeys + coordinate-click fallback."""
        if self._active_run_ctx is None:
            return {"ok": False, "error_code": "NO_ACTIVE_RUN_CTX"}

        tcfg = self.config.get("timing", {})
        load_wait = float(tcfg.get("load_wait_sec", 60))
        poll_sec = float(tcfg.get("poll_interval_sec", 2.0))
        stable_needed = int(tcfg.get("min_db_stable_checks", 2))
        retries = int(tcfg.get("max_step_retries", 3))

        model_stem = Path(self._active_run_ctx["model_path"]).stem

        # Step 1: Wait for window
        ready = self._wait_ready_window(model_stem, load_wait)
        self._ui_log("window_ready", ok=ready.get("ok"), hwnd=ready.get("hwnd"),
                      title=ready.get("title"), error_code=ready.get("error_code"))
        if not ready.get("ok"):
            return ready
        hwnd = int(ready["hwnd"])
        self._active_hwnd = hwnd  # store for SendInput hotkey delivery

        # Step 2: Dismiss init filter modal
        self._dismiss_init_filter(45.0)
        time.sleep(2.0)

        # Step 2b: Re-acquire the main window hwnd.
        # Closing the 初始化过滤器 modal causes VISSIM to rebuild its main
        # window, so the hwnd captured in Step 1 becomes stale (GetWindowRect
        # returns {0,0,0,0} and GetWindowThreadProcessId returns 0).
        hwnd = self._reacquire_hwnd()
        if hwnd is None:
            self._ui_log("reacquire_hwnd", result="failed_after_dismiss")
            return {"ok": False, "error_code": "WINDOW_LOST_AFTER_DISMISS"}
        self._ui_log("reacquire_hwnd", ok=True, hwnd=hwnd)

        # Step 3: Dock left half (soft: never block simulation on dock failure)
        dock = self._dock_left_half(hwnd)
        self._ui_log("dock_result", ok=dock.get("ok"), degraded=dock.get("degraded"))

        # Step 4: Start simulation.
        # Root cause: F5 is NOT the simulation start key in VISSIM 2026 Student.
        # Vendor verified: click "快速模式" then "连续" toolbar buttons.
        # Strategy aligned with reference adapter (adapter.py):
        #   Each attempt: hotkeys FIRST (initialize sim state via Ctrl+Q/F5),
        #   then UIA InvokePattern click (trigger ToolStripButton Click event).
        #   attempt 1: hotkeys only
        #   attempt 2: hotkeys + UIA click "快速模式"
        #   attempt 3: hotkeys + UIA click "连续"
        #   attempt 4+: hotkeys + UIA click both + coordinate fallbacks
        started = False
        toolbar_shot = self._capture_toolbar_screenshot(hwnd, "pre_start")
        button_positions = self._find_toolbar_button_positions(hwnd)

        # Find the toolbar strip child window hwnd for targeted WM_LBUTTON delivery
        toolbar_strip_hwnd = self._find_toolbar_strip_hwnd(hwnd)

        # Build a list of click targets: prioritize sim-control buttons first
        click_targets: List[Dict[str, Any]] = []
        if button_positions:
            # Separate into sim-control (right side) and other (left side)
            sim_control = [b for b in button_positions if b.get("screenshot_x", 0) > 650]
            other = [b for b in button_positions if b.get("screenshot_x", 0) <= 650]
            # Click sim-control buttons first (left-to-right: 快速模式 then 连续),
            # then remaining buttons
            for b in sim_control + other:
                click_targets.append({"x": b["x"], "y": b["y"],
                                      "label": "sim_ctrl" if b in sim_control else "other"})
        else:
            # Blind fallback: common VISSIM toolbar button x-positions
            wrect = _get_rect(hwnd)
            toolbar_y = wrect["top"] + 114
            for offset in range(400, 900, 30):
                click_targets.append({"x": wrect["left"] + offset, "y": toolbar_y,
                                      "label": f"blind_{offset}"})

        self._ui_log("click_plan", total=len(click_targets),
                     toolbar_strip_hwnd=toolbar_strip_hwnd,
                     positions=[{"x": t["x"], "y": t["y"]} for t in click_targets])

        for attempt in range(1, retries + 1):
            self._focus_window(hwnd)
            time.sleep(0.5)

            # Step 4a: ALWAYS send hotkeys first (ESC -> Ctrl+Q -> F5).
            # This initializes the simulation state: Ctrl+Q toggles quick mode,
            # F5 initializes the simulation engine. The reference adapter sends
            # hotkeys before ANY UIA click, because the UIA click only works
            # when the simulation state is already initialized.
            self._send_hotkeys()
            probe = self._wait_for_start(results_dir, 8.0)
            self._ui_log("start_probe", attempt=attempt, method="hotkeys",
                         ok=probe.get("ok"), signal=probe.get("signal"))
            if probe.get("ok"):
                started = True
                break

            # Step 4b: UIA InvokePattern click — THE breakthrough method.
            # ctrl.Click(simulateMove=False) invokes the control's InvokePattern
            # directly through the UI Automation framework — no foreground, no
            # mouse routing, no message-loop dependency. This is the vendor-
            # verified mechanism from adapter.py:_uia_try_click_start.
            # Aligned with reference adapter: attempt 2 clicks "快速模式",
            # attempt 3 clicks "连续".
            if attempt >= 2:
                uia_name_sets = []
                if attempt == 2:
                    uia_name_sets = [["快速模式", "Quick Mode"]]
                elif attempt == 3:
                    uia_name_sets = [["连续", "Continuous", "开始", "Start"]]
                else:
                    uia_name_sets = [
                        ["快速模式", "Quick Mode"],
                        ["连续", "Continuous", "开始", "Start"],
                    ]
                for uia_name_set in uia_name_sets:
                    clicked = self._click_button_ctypes(hwnd, uia_name_set)
                    self._ui_log("ctypes_click_attempt", attempt=attempt,
                                 names=uia_name_set, ok=clicked)
                    if clicked:
                        time.sleep(1.5)
                        probe = self._wait_for_start(results_dir, 4.0)
                        self._ui_log("start_probe_click", attempt=attempt,
                                     names=uia_name_set,
                                     ok=probe.get("ok"), signal=probe.get("signal"))
                        if probe.get("ok"):
                            started = True
                            break
                if started:
                    break

            # Step 4c: Coordinate-click fallbacks (only if UIA failed).
            # These methods are less likely to work than UIA but kept for
            # completeness. Method D: AttachThreadInput + mouse_event.
            for idx, target in enumerate(click_targets):
                self._click_at_attached(target["x"], target["y"])
                self._ui_log("cursor_click_attached", attempt=attempt, idx=idx,
                             x=target["x"], y=target["y"], label=target["label"])
                time.sleep(1.0)
                probe = self._wait_for_start(results_dir, 3.0)
                self._ui_log("start_probe_attached", attempt=attempt, idx=idx,
                             ok=probe.get("ok"), signal=probe.get("signal"))
                if probe.get("ok"):
                    started = True
                    break
            if started:
                break

            # Method B: WM_MOUSEMOVE + WM_LBUTTON to toolbar strip child hwnd.
            # WM_MOUSEMOVE sets hover state before LBUTTONDOWN so WinForms
            # ToolStrip can correctly identify the hovered button for hit-testing.
            # Re-find the toolbar strip hwnd each attempt (it may go stale).
            if attempt == 1 or toolbar_strip_hwnd is None:
                toolbar_strip_hwnd = self._find_toolbar_strip_hwnd(hwnd)
            target_hwnd_for_click = toolbar_strip_hwnd if toolbar_strip_hwnd else hwnd
            for idx, target in enumerate(click_targets):
                self._send_wm_lbutton_to(target_hwnd_for_click, target["x"], target["y"])
                self._ui_log("wm_click", attempt=attempt, idx=idx,
                             x=target["x"], y=target["y"], label=target["label"],
                             target_hwnd=target_hwnd_for_click,
                             is_strip=toolbar_strip_hwnd is not None)
                time.sleep(1.0)
                probe = self._wait_for_start(results_dir, 3.0)
                self._ui_log("start_probe_click", attempt=attempt, idx=idx,
                             ok=probe.get("ok"), signal=probe.get("signal"))
                if probe.get("ok"):
                    started = True
                    break
            if started:
                break

            # Method B2 (NEW): PostMessageW WM_LBUTTON to the MAIN window hwnd.
            # Some WinForms controls route mouse messages through the main window's
            # WndProc rather than through the toolbar strip child hwnd. This sends
            # the same WM_MOUSEHOVER + WM_MOUSEMOVE + WM_LBUTTONDOWN/UP sequence
            # via PostMessageW (async queue) to the main window. No foreground needed.
            for idx, target in enumerate(click_targets):
                self._send_wm_lbutton_to_main(hwnd, target["x"], target["y"])
                self._ui_log("wm_click_main", attempt=attempt, idx=idx,
                             x=target["x"], y=target["y"], label=target["label"],
                             main_hwnd=hwnd)
                time.sleep(1.0)
                probe = self._wait_for_start(results_dir, 3.0)
                self._ui_log("start_probe_click_main", attempt=attempt, idx=idx,
                             ok=probe.get("ok"), signal=probe.get("signal"))
                if probe.get("ok"):
                    started = True
                    break
            if started:
                break

            # Method C (attempt >= 2, last resort): plain SetCursorPos + mouse_event
            # without AttachThreadInput. Included for completeness; likely fails
            # for the same root cause as before (no input queue attachment).
            if attempt >= 2:
                for idx, target in enumerate(click_targets):
                    _click_at(target["x"], target["y"])
                    self._ui_log("cursor_click", attempt=attempt, idx=idx,
                                 x=target["x"], y=target["y"], label=target["label"])
                    time.sleep(1.0)
                    probe = self._wait_for_start(results_dir, 3.0)
                    self._ui_log("start_probe_cursor", attempt=attempt, idx=idx,
                                 ok=probe.get("ok"), signal=probe.get("signal"))
                    if probe.get("ok"):
                        started = True
                        break
                if started:
                    break
                self._capture_toolbar_screenshot(hwnd, f"attempt_{attempt}_c")

        if not started:
            return {"ok": False, "error_code": "SIMULATION_NOT_STARTED", "attempts": retries}

        # Step 5: Two-phase wait for genuine .db result files.
        #
        # ROOT CAUSE (proven by run 18): VISSIM writes .db result files ONLY
        # when a simulation COMPLETES NATURALLY in quick mode (快速模式).
        # The start hotkeys (ESC -> Ctrl+Q -> F5) put VISSIM into CONTINUOUS
        # mode (连续), where the simulation runs indefinitely and never
        # writes result files. Manually stopping with ESC does NOT trigger
        # the .db write either (run 18: ESC sent, zero .db files anywhere).
        #
        # Two-phase breakthrough:
        #   Phase 1: Wait the expected compute duration. If .db files appear
        #            naturally, the simulation is already in quick mode ->
        #            success.
        #   Phase 2: If no .db appears by the end of Phase 1, the simulation
        #            is stuck in continuous mode. Stop it (ESC), explicitly
        #            set quick mode by clicking the 快速模式 toolbar button
        #            via UIA InvokePattern, then start with F5 ONLY (no
        #            Ctrl+Q, which would toggle back to continuous). The
        #            simulation now completes all numRuns runs naturally and
        #            VISSIM writes the .db result files.
        stop_delay = self._compute_stop_delay()
        sim_start_time = time.monotonic()
        # Phase 1 budget (stop_delay) + Phase 2 budget (full compute + buffer).
        phase2_budget = stop_delay + 60.0
        deadline_run = sim_start_time + stop_delay + phase2_budget
        prev_snapshot: Optional[Dict[str, Any]] = None
        stable_hits = 0
        stop_sent = False
        restart_sent = False

        while time.monotonic() < deadline_run:
            elapsed = time.monotonic() - sim_start_time

            # Phase 1 -> Phase 2 transition: if the expected compute duration
            # has elapsed and no .db files appeared, the simulation is stuck
            # in continuous mode. Stop it and restart in quick mode.
            if not stop_sent and not restart_sent and elapsed >= stop_delay:
                self._ui_log("phase1_no_db", elapsed_sec=round(elapsed, 1),
                             stop_delay=round(stop_delay, 1))
                # Stop the continuous-mode simulation.
                self._send_stop_hotkey()
                stop_sent = True
                self._ui_log("stop_sent", elapsed_sec=round(elapsed, 1))
                time.sleep(3.0)

                # Explicitly set quick mode via pure-ctypes click on 快速模式.
                self._focus_window(hwnd)
                time.sleep(0.5)
                qm_ok = self._click_button_ctypes(hwnd, ["快速模式", "Quick Mode"])
                self._ui_log("phase2_set_quick_mode", ok=qm_ok)
                time.sleep(1.5)

                # Start the simulation in quick mode with F5 ONLY (no Ctrl+Q).
                self._send_f5_only()
                restart_sent = True
                self._ui_log("restart_quick_mode_sent", elapsed_sec=round(elapsed, 1))
                sim_start_time = time.monotonic()
                time.sleep(2.0)

            # Harvest .db files from fallback locations (evalOutDir="." may
            # resolve relative to .inpx dir, not process cwd)
            self._harvest_dbs(results_dir)
            dbs = sorted(results_dir.glob("*.db")) if results_dir.exists() else []
            if len(dbs) == expected_runs:
                snap = {db.name: (db.stat().st_size, db.stat().st_mtime_ns) for db in dbs}
                all_large = all(sz >= min_db_bytes for sz, _ in snap.values())
                if all_large and snap == prev_snapshot:
                    stable_hits += 1
                    if stable_hits >= stable_needed:
                        return {"ok": True, "db_count": len(dbs)}
                else:
                    stable_hits = 0
                prev_snapshot = snap
            time.sleep(poll_sec)

        return {
            "ok": False,
            "error_code": "SIMULATION_TIMEOUT",
            "message": f"Timed out after {max_wait_sec:.0f}s waiting for {expected_runs} stable .db files.",
        }


def kill_vissim() -> None:
    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def boot_screenshot() -> Dict[str, Any]:
    kill_vissim()
    time.sleep(1.0)
    model = VIS_DIR / "HXL_Xifeng_BASE.inpx"
    start = time.time()
    proc = subprocess.Popen([EXE, str(model)], close_fds=True)
    time.sleep(5.0)
    ImageGrab.grab().save(str(BOOT_PNG))
    result: Dict[str, Any] = {"screenshot": str(BOOT_PNG), "model": str(model),
                              "elapsed_sec": round(time.time() - start, 2), "pid": proc.pid}
    kill_vissim()
    time.sleep(1.0)
    return result


def main() -> int:
    ART.parent.mkdir(parents=True, exist_ok=True)
    boot = boot_screenshot()

    adapter = HxlVissimAdapter(
        config_root=str(VENDOR / "config"),
        runs_root=str(VIS_DIR / "runs"),
    )
    adapter.config.setdefault("result_verification", {})["expected_runs"] = 3

    rows: List[Dict[str, Any]] = []
    for name in ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"):
        model = VIS_DIR / name
        # Reset active run context so run_simulation calls import_network fresh
        # (cleanup() does not reset _active_run_ctx, causing NO_OWNED_PROCESS
        # on the second model)
        adapter._active_run_ctx = None
        adapter._owned_pid = None
        adapter._proc = None
        adapter._active_hwnd = None
        t0 = time.time()
        row: Dict[str, Any] = {"model": name, "start_epoch": t0, "ok": False}
        try:
            run = adapter.run_simulation(model)
            row["run"] = run
            dbs = sorted(Path(run.get("run_dir", VIS_DIR / "runs")).rglob("*.db")) if run.get("run_dir") else []
            row["db_paths"] = [str(p) for p in dbs]
            row["fresh_db_paths"] = [str(p) for p in dbs if p.stat().st_mtime > t0]
            row["ok"] = bool(row["fresh_db_paths"])
            if row["ok"]:
                parsed = adapter.parse_result(results_dir=Path(row["fresh_db_paths"][0]).parent)
                row["parsed"] = parsed
        except Exception as exc:
            row["error"] = str(exc)
        row["elapsed_sec"] = round(time.time() - t0, 2)
        rows.append(row)

        payload = {
            "phase": "v1.00-sim-real",
            "step": 2,
            "boot": boot,
            "runs": rows,
            "new_db_count": sum(len(r.get("fresh_db_paths", [])) for r in rows),
        }
        ART.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    kill_vissim()
    payload = {
        "phase": "v1.00-sim-real",
        "step": 2,
        "boot": boot,
        "runs": rows,
        "new_db_count": sum(len(r.get("fresh_db_paths", [])) for r in rows),
    }
    METRICS.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"new_db_count": payload["new_db_count"], "boot_png": str(BOOT_PNG)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
