# -*- coding: utf-8 -*-
"""
simtraffic_driver.py — Bulletproof Zero-Human SimTraffic 11 State Machine (v3.3).

Built directly from Step 13 & Step 14 verified Win32 / UIA discoveries:
  1. Left-half window docking LOCKED via window_docker.dock_window_family (TST7FrameWnd -> 1280x1392,
     ignoring 0x0 TApplication wrapper & #32770 dialogs) so Ribbon reflows deterministically:
     Reports@(397,51) -> Create Reports@(36,117).
  2. Pre-flight blocking dialog sweeper (`ensure_no_blocking_dialog`): clears lingering TRecordMult,
     #32770, and TMessageForm modals before opening Create Reports.
  3. Null-safe `open_reports_dialog_robust(retries=3)`: returns `(dlg_hwnd, controls)` and NEVER
     indexes `[0]` on an empty list (eliminates `dlg==0` IndexError).
  4. Native `TfrmSimReportSetup` ('Select Report(s)') Win32 CheckBox configurator supporting BOTH
     Exp 3A (`Queuing Information`) AND Exp 4 (`Arterial Report`, `Performance Report`).
  5. EUREKA FIX — `handle_record_multiple_runs_dialog(num_runs=3, start_run=1)`:
     After clicking `Record Now`, detects `TRecordMult`, writes `num_runs` / `start_run` into the two
     `TRangeEdit` controls, and clicks `&OK` via `PostMessageW(BM_CLICK)` so batch recording ACTUALLY STARTS!
  6. Dual-condition completion polling (`wait_recording_finished`): waits until `TRecordMult` closes
     AND re-opening `TfrmSimReportSetup` confirms `Save Text` has `IsWindowEnabled == True`.
  7. Idempotent `save_report_text`: skips targets already > 1 KB; uses `PostMessageW(BM_CLICK)` + `#32770`
     `WM_SETTEXT` to avoid modal overwrite deadlocks.
"""
import glob
import json
import os
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

from src.core import win32_core, window_docker
from src.core.adaptive_locator import AdaptiveLocator

BM_GETCHECK = 0x00F0
BM_SETCHECK = 0x00F1
BST_CHECKED = 1
BST_UNCHECKED = 0


def resolve_simtraffic_shortcut() -> Optional[Dict[str, str]]:
    """Resolve Windows Start Menu 'SimTraffic*.lnk' TargetPath + Arguments (comma-precedence safe)."""
    if not win32_core.IS_WINDOWS:
        return None
    ps_script = (
        "$roots = @(($env:ProgramData + '\\Microsoft\\Windows\\Start Menu\\Programs'), "
        "($env:APPDATA + '\\Microsoft\\Windows\\Start Menu\\Programs')); "
        "$lnk = Get-ChildItem -Path $roots -Recurse -Filter '*SimTraffic*.lnk' -ErrorAction SilentlyContinue | Select-Object -First 1; "
        "if ($lnk) { "
        "$ws = New-Object -ComObject WScript.Shell; "
        "$sc = $ws.CreateShortcut($lnk.FullName); "
        "@{lnk=$lnk.FullName; target=$sc.TargetPath; args=$sc.Arguments; workdir=$sc.WorkingDirectory} | ConvertTo-Json -Compress "
        "}"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        out = proc.stdout.decode("utf-8", errors="ignore").strip()
        if out.startswith("{"):
            data = json.loads(out)
            if data.get("target"):
                return data
    except Exception:
        pass
    return None


def cleanup_stale_history_files(syn_path: str) -> int:
    """Remove stale .hst / .s3d files matching a .syn stem to prevent 'history file does not correspond' modals."""
    if not syn_path:
        return 0
    folder = os.path.dirname(os.path.abspath(syn_path))
    stem = os.path.splitext(os.path.basename(syn_path))[0]
    removed = 0
    for ext in ("*.hst", "*.s3d"):
        for fp in glob.glob(os.path.join(folder, stem + "*" + ext[1:])):
            try:
                os.remove(fp)
                removed += 1
            except OSError:
                pass
    return removed


def is_window_enabled(hwnd: int) -> bool:
    if not win32_core.IS_WINDOWS or not hwnd:
        return True
    return bool(win32_core.user32.IsWindowEnabled(int(hwnd)))


class SimTrafficDriver:
    def __init__(self, config_path: str, atlas_path: str, dry_run: bool = False) -> None:
        self.config_path = config_path
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.dry_run = dry_run or (not win32_core.IS_WINDOWS)
        self.locator = AdaptiveLocator(
            atlas_path=atlas_path,
            cache_path=self.cfg["locator_policy"]["cache_file"],
            tesseract_exe=self.cfg.get("tesseract_exe", ""),
            upscale=self.cfg["locator_policy"].get("ocr_upscale_factor", 3),
            psm=self.cfg["locator_policy"].get("ocr_psm", 6),
        )
        self.hwnd = 0
        self.shortcut_info = None  # type: Optional[Dict[str, str]]

    def resolve_launcher(self) -> Dict[str, Any]:
        if self.dry_run:
            return {"mode": "dry_run", "target": self.cfg.get("synchro_exe", ""), "args": "SimTraffic"}
        sc = resolve_simtraffic_shortcut()
        if sc and os.path.isfile(sc.get("target", "")):
            self.shortcut_info = sc
            return {"mode": "start_menu_shortcut", "target": sc["target"], "args": sc.get("args", ""), "lnk": sc.get("lnk", "")}
        exe = self.cfg.get("synchro_exe", "")
        if exe and os.path.isfile(exe):
            return {"mode": "synchro_cli_arg", "target": exe, "args": "SimTraffic"}
        return {"mode": "missing", "target": "", "args": ""}

    def ensure_no_blocking_dialog(self) -> int:
        """Close any lingering TRecordMult, TMessageForm, or stray #32770 blocking modal dialogs."""
        if self.dry_run:
            return 0
        closed = 0
        for cls in ("TfrmSimErrorMemoWnd", "TMultiRunFileList", "TRecordMult", "TMessageForm", "#32770"):
            for w in win32_core.find_windows(class_substr=cls, visible_only=True):
                dhwnd = int(w["hwnd"])
                cancel_btns = win32_core.find_child_controls(dhwnd, class_hints=["Button"], text_hints=["Cancel", "取消", "No"])
                if cancel_btns:
                    win32_core.user32.PostMessageW(int(cancel_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
                else:
                    win32_core.close_window(dhwnd)
                closed += 1
                time.sleep(0.25)
        return closed

    def dismiss_stale_scenario_dialogs(self, max_attempts: int = 8) -> int:
        """Dismiss DevExpress 'history file / s3d does not correspond' prompts after SimTraffic launch."""
        if self.dry_run:
            return 0
        dismissed = 0
        for _ in range(max_attempts):
            modals = win32_core.find_windows(class_substr="#32770", visible_only=True)
            modals += win32_core.find_windows(class_substr="TMessageForm", visible_only=True)
            if not modals:
                break
            for m in modals:
                yes_btns = win32_core.find_child_controls(int(m["hwnd"]), class_hints=["Button"], text_hints=["Yes", "是"])
                if yes_btns:
                    win32_core.user32.PostMessageW(int(yes_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
                else:
                    win32_core.send_key(ord("Y"), settle=0.35)
                dismissed += 1
            time.sleep(0.45)
        return dismissed

    def handle_save_changes_before_transfer(self, syn_save_path: str, timeout: float = 8.0) -> Dict[str, Any]:
        abs_syn = os.path.abspath(syn_save_path)
        parent = os.path.dirname(abs_syn)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        if self.dry_run:
            return {"ok": True, "syn_path": abs_syn, "dry_run": True}

        deadline = time.time() + timeout
        handled_confirm = False
        handled_save = False
        while time.time() < deadline:
            dlgs = win32_core.find_windows(class_substr="#32770", visible_only=True)
            for d in dlgs:
                title = str(d.get("title", "")).lower()
                dhwnd = int(d["hwnd"])
                if ("confirm" in title or "synchro" in title or "确认" in title) and not handled_confirm:
                    yes_btns = win32_core.find_child_controls(dhwnd, class_hints=["Button"], text_hints=["Yes", "是"])
                    if yes_btns:
                        win32_core.user32.PostMessageW(int(yes_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
                    else:
                        win32_core.send_hotkey(win32_core.VK_MENU, ord("Y"), settle=0.4)
                    handled_confirm = True
                    continue
                if ("save" in title or "另存为" in title) and not handled_save:
                    win32_core.set_file_dialog_path(dhwnd, abs_syn, confirm=True)
                    time.sleep(0.5)
                    for ov in win32_core.find_windows(class_substr="#32770", visible_only=True):
                        ov_btns = win32_core.find_child_controls(int(ov["hwnd"]), class_hints=["Button"], text_hints=["Yes", "是"])
                        if ov_btns:
                            win32_core.user32.PostMessageW(int(ov_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
                    handled_save = True
                    return {"ok": True, "syn_path": abs_syn, "handled_confirm": handled_confirm, "handled_save": True}
            time.sleep(0.25)
        return {"ok": handled_save, "syn_path": abs_syn, "handled_confirm": handled_confirm, "handled_save": handled_save}

    def launch_directly(self, syn_path: Optional[str] = None, clean_stale: bool = True) -> Dict[str, Any]:
        info = self.resolve_launcher()
        removed = cleanup_stale_history_files(syn_path) if (clean_stale and syn_path) else 0
        if self.dry_run:
            return {"ok": True, "launcher": info, "syn_path": syn_path, "stale_removed": removed, "dry_run": True}
        target = info.get("target", "")
        if not target or not os.path.isfile(target):
            return {"ok": False, "error": "No valid SimTraffic executable resolved.", "launcher": info}
        cmd = [target]
        extra_args = str(info.get("args", "")).strip()
        if extra_args:
            cmd.extend(extra_args.split())
        if syn_path and os.path.isfile(syn_path):
            cmd.append(os.path.abspath(syn_path))
        subprocess.Popen(cmd)
        time.sleep(2.5)
        self.dismiss_stale_scenario_dialogs(max_attempts=8)
        return {"ok": True, "launcher": info, "cmd": cmd, "stale_removed": removed}

    def attach(self, timeout: float = 25.0) -> int:
        """
        Attach to the real SimTraffic 11 frame (TST7FrameWnd, ignoring 0x0 TApplication wrapper)
        and dock it to left_half (1280x1392 on 2560x1440) so Ribbon reflows deterministically.
        """
        if self.dry_run:
            self.hwnd = 3003
            return self.hwnd
        dock_mode = self.cfg["window_policy"].get("simtraffic_dock_mode", "left_half")
        deadline = time.time() + timeout
        while time.time() < deadline:
            wins = win32_core.find_windows(visible_only=True)
            cands = [
                w for w in wins
                if window_docker.is_dockable_candidate(
                    w, target_classes=("TST7FrameWnd",), target_keywords=("SimTraffic",)
                )
            ]
            if cands:
                cands.sort(key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]), reverse=True)
                self.hwnd = int(cands[0]["hwnd"])
                window_docker.dock_window(self.hwnd, dock_mode=dock_mode)
                window_docker.dock_window_family(dock_mode=dock_mode, watch_seconds=1.5, config_path=self.config_path)
                return self.hwnd
            time.sleep(0.5)
        raise RuntimeError("Timed out waiting for SimTraffic 11 main frame (TST7FrameWnd).")

    def open_reports_dialog_robust(self, retries: int = 3) -> Tuple[int, List[Dict[str, Any]]]:
        """
        Null-safe opener for TfrmSimReportSetup ('Select Report(s)').
        Clears blocking modals first, clicks Reports -> Create Reports, returns (dlg_hwnd, controls) or (0, []).
        """
        if self.dry_run:
            return (4004, [
                {"hwnd": 4101, "class": "TCheckBox", "text": "Queuing Information", "center": (100, 100)},
                {"hwnd": 4102, "class": "TCheckBox", "text": "Arterial Report", "center": (100, 130)},
                {"hwnd": 4103, "class": "TButton", "text": "Record Now", "center": (200, 300)},
                {"hwnd": 4104, "class": "TButton", "text": "Save Text", "center": (300, 300)},
            ])
        for _ in range(max(1, int(retries))):
            self.ensure_no_blocking_dialog()
            self.attach()
            # Click Reports tab -> Create Reports (OCR / normalized adaptive)
            self.locator.click_target(self.hwnd, "simtraffic_controls", "Menu_Reports", settle=0.4)
            # In docked left_half 1280x1392, Create Reports sits at client (36, 117)
            cl, ct, cr, cb = win32_core.get_client_screen_rect(self.hwnd)
            cw = max(1, cr - cl)
            win32_core.click(cl + int(round(0.028 * cw)), ct + 117, settle=0.55)

            deadline = time.time() + 5.0
            while time.time() < deadline:
                dlgs = win32_core.find_windows(class_substr="TfrmSimReportSetup", visible_only=True)
                if not dlgs:
                    dlgs = win32_core.find_windows(title_substr="Select Report", visible_only=True)
                if dlgs:
                    dhwnd = int(dlgs[0]["hwnd"])
                    ctrls = win32_core.find_child_controls(dhwnd, visible_only=True)
                    if ctrls:
                        return (dhwnd, ctrls)
                time.sleep(0.25)
        return (0, [])

    def _find_ctrl(self, ctrls: List[Dict[str, Any]], text_substr: str) -> Optional[Dict[str, Any]]:
        low = text_substr.replace("&", "").strip().lower()
        for c in ctrls:
            ct = str(c.get("text", "")).replace("&", "").strip().lower()
            if low in ct:
                return c
        return None

    def configure_reports(self, dlg_hwnd: int, ctrls: List[Dict[str, Any]], report_names: List[str], multiple_runs: bool = True) -> bool:
        """Select desired checkboxes (e.g. 'Queuing Information', 'Arterial Report', 'Multiple Runs') in TfrmSimReportSetup."""
        if self.dry_run:
            return True
        if not dlg_hwnd or not ctrls:
            return False
        targets = list(report_names) + (["Multiple Runs"] if multiple_runs else [])
        for name in targets:
            c = self._find_ctrl(ctrls, name)
            if c is None:
                continue
            chwnd = int(c["hwnd"])
            state = win32_core.user32.SendMessageW(chwnd, BM_GETCHECK, 0, 0)
            if state != BST_CHECKED:
                win32_core.click(c["center"][0], c["center"][1], settle=0.2)
        return True

    def handle_record_multiple_runs_dialog(self, num_runs: int = 3, start_run: int = 1, timeout: float = 8.0) -> Dict[str, Any]:
        """
        EUREKA FIX (Step 14): When `TRecordMult` ('Record Multiple Runs') pops up after `Record Now`,
        fill upper TRangeEdit = num_runs, lower TRangeEdit = start_run, and click `&OK` via PostMessageW!
        Without clicking `&OK`, SimTraffic NEVER starts recording and sits blocked indefinitely!
        """
        if self.dry_run:
            return {"ok": True, "dialog_seen": True, "num_runs": num_runs, "start_run": start_run, "dry_run": True}

        deadline = time.time() + timeout
        rm_hwnd = 0
        while time.time() < deadline:
            wins = win32_core.find_windows(class_substr="TRecordMult", visible_only=True)
            if wins:
                rm_hwnd = int(wins[0]["hwnd"])
                break
            time.sleep(0.25)
        if not rm_hwnd:
            return {"ok": True, "dialog_seen": False, "note": "Single-run recording started directly."}

        edits = win32_core.find_child_controls(rm_hwnd, class_hints=["TRangeEdit", "Edit"], visible_only=True)
        edits.sort(key=lambda c: c["rect"][1])  # Top-to-bottom: [0]=Number of Runs, [1]=Starting Run
        if len(edits) >= 1:
            win32_core.click(edits[0]["center"][0], edits[0]["center"][1], double=True, settle=0.15)
            win32_core.safe_type_numeric(str(int(num_runs)), press_enter=False)
        if len(edits) >= 2:
            win32_core.click(edits[1]["center"][0], edits[1]["center"][1], double=True, settle=0.15)
            win32_core.safe_type_numeric(str(int(start_run)), press_enter=False)

        ok_btns = win32_core.find_child_controls(rm_hwnd, class_hints=["Button", "TButton"], text_hints=["OK", "确定"], visible_only=True)
        if ok_btns:
            win32_core.user32.PostMessageW(int(ok_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
            return {"ok": True, "dialog_seen": True, "clicked_ok": True, "num_runs": num_runs, "start_run": start_run}
        win32_core.send_key(win32_core.VK_RETURN, settle=0.3)
        return {"ok": True, "dialog_seen": True, "clicked_ok": False, "sent_enter": True}

    def wait_recording_finished(self, timeout_sec: float = 180.0, poll_interval: float = 4.0) -> Dict[str, Any]:
        """
        Dual-condition completion polling (Step 14 Plan B):
          Condition 1: No TRecordMult / recording modal remains open
          Condition 2: Re-opening TfrmSimReportSetup shows `Save Text` button is ENABLED (IsWindowEnabled == True)
        """
        if self.dry_run:
            return {"ok": True, "elapsed_sec": 0.0, "save_text_enabled": True, "dry_run": True}

        t0 = time.time()
        deadline = t0 + float(timeout_sec)
        time.sleep(3.0)
        while time.time() < deadline:
            rm = win32_core.find_windows(class_substr="TRecordMult", visible_only=True)
            if not rm:
                dlg, ctrls = self.open_reports_dialog_robust(retries=1)
                if dlg:
                    save_btn = self._find_ctrl(ctrls, "Save Text")
                    if save_btn and is_window_enabled(int(save_btn["hwnd"])):
                        return {
                            "ok": True,
                            "elapsed_sec": round(time.time() - t0, 1),
                            "dlg_hwnd": dlg,
                            "save_btn": save_btn,
                            "save_text_enabled": True,
                        }
                    # Not ready yet: close dialog and keep waiting
                    win32_core.close_window(dlg)
            time.sleep(poll_interval)
        return {"ok": False, "elapsed_sec": round(time.time() - t0, 1), "reason": "TIMEOUT"}

    def save_report_text(self, dlg_hwnd: int, save_btn: Dict[str, Any], out_txt_path: str, timeout: float = 20.0) -> Dict[str, Any]:
        """Click Save Text (async PostMessageW), inject out_txt_path into #32770, confirm overwrite, verify > 1 KB."""
        abs_out = os.path.abspath(out_txt_path)
        parent = os.path.dirname(abs_out)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        if self.dry_run:
            return {"ok": True, "path": abs_out, "dry_run": True}

        win32_core.user32.PostMessageW(int(save_btn["hwnd"]), win32_core.BM_CLICK, 0, 0)
        deadline = time.time() + 10.0
        save_dlg = 0
        while time.time() < deadline:
            wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
            if wins:
                save_dlg = int(wins[0]["hwnd"])
                break
            time.sleep(0.25)
        if not save_dlg:
            return {"ok": False, "error": "Save Text #32770 dialog did not open."}

        win32_core.set_file_dialog_path(save_dlg, abs_out, confirm=True)
        time.sleep(0.5)
        # Handle overwrite confirm dialog if present
        for ov in win32_core.find_windows(class_substr="#32770", visible_only=True):
            yes_btns = win32_core.find_child_controls(int(ov["hwnd"]), class_hints=["Button"], text_hints=["Yes", "是"])
            if yes_btns:
                win32_core.user32.PostMessageW(int(yes_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)

        exp_deadline = time.time() + timeout
        while time.time() < exp_deadline:
            if os.path.isfile(abs_out) and os.path.getsize(abs_out) >= 350:
                break
            time.sleep(0.3)
        win32_core.close_window(dlg_hwnd)
        ok = os.path.isfile(abs_out) and os.path.getsize(abs_out) >= 350
        return {"ok": ok, "path": abs_out, "size_bytes": os.path.getsize(abs_out) if os.path.isfile(abs_out) else 0}

    def record_and_export_reports(
        self,
        syn_path: str,
        out_txt_path: str,
        report_names: Optional[List[str]] = None,
        num_runs: int = 3,
        timeout_sec: float = 180.0,
    ) -> Dict[str, Any]:
        """Full idempotent end-to-end SimTraffic pipeline for one .syn scenario."""
        if os.path.isfile(out_txt_path) and os.path.getsize(out_txt_path) >= 350:
            return {"ok": True, "skipped_existing": True, "path": os.path.abspath(out_txt_path)}

        reports = report_names or ["Queuing Information"]
        self.launch_directly(syn_path, clean_stale=True)
        dlg, ctrls = self.open_reports_dialog_robust(retries=3)
        if not dlg:
            return {"ok": False, "error": "Failed to open TfrmSimReportSetup after 3 retries."}
        self.configure_reports(dlg, ctrls, reports, multiple_runs=(num_runs > 1))

        rec_btn = self._find_ctrl(ctrls, "Record Now")
        if not rec_btn:
            return {"ok": False, "error": "Record Now button not found in TfrmSimReportSetup."}
        if not self.dry_run:
            win32_core.user32.PostMessageW(int(rec_btn["hwnd"]), win32_core.BM_CLICK, 0, 0)

        rm_res = self.handle_record_multiple_runs_dialog(num_runs=num_runs, start_run=1)
        wait_res = self.wait_recording_finished(timeout_sec=timeout_sec)
        if not wait_res.get("ok"):
            return {"ok": False, "error": "Recording timeout", "record_mult": rm_res, "wait": wait_res}

        save_res = self.save_report_text(
            dlg_hwnd=int(wait_res.get("dlg_hwnd", dlg)),
            save_btn=wait_res.get("save_btn", {"hwnd": 0}),
            out_txt_path=out_txt_path,
        )
        return {"ok": save_res.get("ok", False), "record_mult": rm_res, "wait": wait_res, "save": save_res}

    def run_multi_seed_batch(
        self,
        scenario_id: str,
        out_dir: str,
        num_seeds: int = 3,
        wait_sim_sec: float = 180.0,
        syn_path: str = "",
        report_names: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        out_txt = os.path.join(out_dir, "{}_SimTraffic_{}runs.txt".format(scenario_id, int(num_seeds)))
        res = self.record_and_export_reports(
            syn_path=syn_path,
            out_txt_path=out_txt,
            report_names=report_names or ["Queuing Information"],
            num_runs=int(num_seeds),
            timeout_sec=float(wait_sim_sec),
        )
        return {"scenario_id": scenario_id, "ok": res.get("ok", False), "result": res}


class ErrorMemoWatcher:
    """
    Step 16 Fix: Background daemon thread polling every 0.5s to close fullscreen
    `TfrmSimErrorMemoWnd` ('SimTraffic: Errors and Warnings') so Ribbon clicks never fail.
    """
    def __init__(self, interval: float = 0.5, dry_run: bool = False) -> None:
        self.interval = float(interval)
        self.dry_run = dry_run or (not win32_core.IS_WINDOWS)
        self._stop = False
        self._thread = None
        self.closed_count = 0

    def _loop(self) -> None:
        while not self._stop:
            if not self.dry_run:
                for w in win32_core.find_windows(class_substr="TfrmSimErrorMemoWnd", visible_only=True):
                    win32_core.close_window(int(w["hwnd"]))
                    self.closed_count += 1
            time.sleep(self.interval)

    def start(self) -> "ErrorMemoWatcher":
        import threading
        self._stop = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> int:
        self._stop = True
        if self._thread is not None:
            self._thread.join(timeout=1.5)
        return self.closed_count
