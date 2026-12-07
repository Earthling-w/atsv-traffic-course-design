# -*- coding: utf-8 -*-
"""
synchro_driver.py — Zero-Human Resolution-Independent Synchro 11 Driver.

Features:
  - Works at ANY screen resolution, DPI scaling, and window size via AdaptiveLocator
  - Direct Win32 '#32770' Edit injection for UTDF import & text report export
  - Automatic Dual Native Export (LVT + HCM 2000/2010/6th) with Split-phasing HCM 2000 routing
  - Safe Pretimed F5 switching & safe numeric typing (strictly zero Ctrl+A)
  - Network/Arterial optimization (Splits, Cycle, Offsets, Partition) & Transfer to SimTraffic
"""
import json
import os
import subprocess
import time
from typing import Any, Dict, List, Optional

from core import win32_core
from core.adaptive_locator import AdaptiveLocator


class SynchroDriver:
    def __init__(self, config_path: str, atlas_path: str, dry_run: bool = False) -> None:
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.dry_run = dry_run or (not win32_core.IS_WINDOWS)
        self.dpi_mode = win32_core.enable_dpi_awareness()
        self.locator = AdaptiveLocator(
            atlas_path=atlas_path,
            cache_path=self.cfg["locator_policy"]["cache_file"],
            tesseract_exe=self.cfg.get("tesseract_exe", ""),
            upscale=self.cfg["locator_policy"].get("ocr_upscale_factor", 3),
            psm=self.cfg["locator_policy"].get("ocr_psm", 6),
        )
        self.hwnd = 0

    def ensure_launched(self) -> int:
        if self.dry_run:
            self.hwnd = 1001
            return self.hwnd
        wins = win32_core.find_windows(class_substr="TfrmSynchroMain")
        if not wins:
            exe = self.cfg.get("synchro_exe", "")
            if not exe or not os.path.isfile(exe):
                raise FileNotFoundError("Synchro11.exe not found at: {}".format(exe))
            subprocess.Popen([exe])
            deadline = time.time() + 30.0
            while time.time() < deadline:
                wins = win32_core.find_windows(class_substr="TfrmSynchroMain")
                if wins:
                    break
                time.sleep(0.8)
        if not wins:
            raise RuntimeError("Timed out waiting for Synchro 11 main window (TfrmSynchroMain).")
        self.hwnd = int(wins[0]["hwnd"])
        # Dismiss splash if lingering
        for sp in win32_core.find_windows(class_substr="TfrmSplash"):
            win32_core.close_window(int(sp["hwnd"]))
        wp = self.cfg["window_policy"]
        win32_core.focus_window(self.hwnd, dock_mode=wp.get("dock_mode", "preserve"), custom_ratio=wp.get("custom_ratio"))
        win32_core.close_stray_save_dialogs()
        return self.hwnd

    def _wait_for_window(self, class_substr: str, timeout: float = 12.0) -> Optional[int]:
        if self.dry_run:
            return 2002
        deadline = time.time() + timeout
        while time.time() < deadline:
            wins = win32_core.find_windows(class_substr=class_substr, visible_only=True)
            if wins:
                return int(wins[0]["hwnd"])
            time.sleep(0.25)
        return None

    def _click_ribbon_action(self, action_key: str) -> Dict[str, Any]:
        spec = self.locator.atlas["synchro_ribbon_actions"][action_key]
        tab = spec["tab"]
        if self.dry_run:
            return {"action": action_key, "tab": tab, "dry_run": True}
        self.locator.click_target(self.hwnd, "synchro_ribbon_tabs", tab, settle=0.35)
        return self.locator.click_target(self.hwnd, "synchro_ribbon_actions", action_key, settle=0.45)

    def import_utdf(self, utdf_path: str) -> Dict[str, Any]:
        """Import a UTDF .csv file via Transfer -> Data Access -> Combined UTDF using #32770 direct Edit injection."""
        abs_path = os.path.abspath(utdf_path)
        if self.dry_run:
            return {"ok": True, "action": "import_utdf", "path": abs_path, "dry_run": True}
        self.ensure_launched()
        self._click_ribbon_action("Transfer_UTDF_Import")
        dlg = self._wait_for_window("#32770", timeout=10.0)
        if not dlg:
            return {"ok": False, "error": "UTDF Open dialog (#32770) did not appear."}
        win32_core.set_file_dialog_path(dlg, abs_path, confirm=True)
        time.sleep(1.8)
        # Confirm any Synchro import summary dialog with Enter
        win32_core.send_key(win32_core.VK_RETURN, settle=0.5)
        return {"ok": True, "action": "import_utdf", "path": abs_path}

    def set_pretimed_in_f5(self, cycle_sec: Optional[int] = None) -> Dict[str, Any]:
        """Open F5 Timing window, switch Control Type to Pretimed, and optionally set Cycle Length safely."""
        if self.dry_run:
            return {"ok": True, "action": "set_pretimed_in_f5", "cycle_sec": cycle_sec, "dry_run": True}
        self.ensure_launched()
        win32_core.send_key(win32_core.VK_F5, settle=0.6)
        self.locator.click_target(self.hwnd, "F5_Timing_Window", "Control_Type", settle=0.25)
        # Select Pretimed cleanly via Home + Enter
        win32_core.send_key(win32_core.VK_HOME, settle=0.1)
        win32_core.send_key(win32_core.VK_RETURN, settle=0.25)
        if cycle_sec is not None:
            self.locator.click_target(self.hwnd, "F5_Timing_Window", "Cycle_Length", double=True, settle=0.2)
            win32_core.safe_type_numeric(str(int(cycle_sec)))
        return {"ok": True, "action": "set_pretimed_in_f5", "cycle_sec": cycle_sec}

    def optimize(self, mode: str = "splits") -> Dict[str, Any]:
        """Run Synchro optimization: 'splits', 'cycle', 'offsets', or 'network' (splits+cycle+offsets)."""
        if self.dry_run:
            return {"ok": True, "action": "optimize", "mode": mode, "dry_run": True}
        self.ensure_launched()
        steps = []  # type: List[str]
        if mode == "splits":
            steps = ["Optimize_Splits"]
        elif mode == "cycle":
            steps = ["Optimize_Cycle"]
        elif mode == "offsets":
            steps = ["Optimize_Offsets"]
        elif mode == "network":
            steps = ["Optimize_Splits", "Optimize_Cycle", "Optimize_Offsets"]
        for st in steps:
            self._click_ribbon_action(st)
            time.sleep(0.8)
            win32_core.send_key(win32_core.VK_RETURN, settle=0.6)
        return {"ok": True, "action": "optimize", "mode": mode, "steps": steps}

    def export_single_report(self, report_action_key: str, out_txt_path: str) -> Dict[str, Any]:
        """Export one native Synchro text report via TfrmReportSetup -> Save Text -> #32770."""
        abs_out = os.path.abspath(out_txt_path)
        parent = os.path.dirname(abs_out)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        if self.dry_run:
            return {"ok": True, "report": report_action_key, "path": abs_out, "dry_run": True}
        self.ensure_launched()
        self._click_ribbon_action(report_action_key)
        setup_hwnd = self._wait_for_window("TfrmReportSetup", timeout=10.0)
        if not setup_hwnd:
            return {"ok": False, "error": "TfrmReportSetup dialog did not appear for {}".format(report_action_key)}
        self.locator.click_target(setup_hwnd, "TfrmReportSetup", "Save_Text", settle=0.45)
        save_dlg = self._wait_for_window("#32770", timeout=8.0)
        if not save_dlg:
            return {"ok": False, "error": "Save Text file dialog (#32770) did not appear."}
        win32_core.set_file_dialog_path(save_dlg, abs_out, confirm=True)
        # Wait for file creation
        deadline = time.time() + float(self.cfg["safety_policy"].get("report_export_timeout_sec", 25.0))
        while time.time() < deadline:
            if os.path.isfile(abs_out) and os.path.getsize(abs_out) > 20:
                break
            time.sleep(0.3)
        # Close preview/setup if still open
        for cls in ("SIM_ReportPreview", "TfrmReportSetup"):
            for w in win32_core.find_windows(class_substr=cls):
                win32_core.close_window(int(w["hwnd"]))
        ok = os.path.isfile(abs_out) and os.path.getsize(abs_out) > 20
        return {"ok": ok, "report": report_action_key, "path": abs_out}

    def dual_native_export(
        self,
        merged_txt_path: str,
        hcm_version: str = "HCM 6th",
        is_split_phasing: bool = False,
    ) -> Dict[str, Any]:
        """
        Verified Dual Native Export: exports LVT (Intersection) + HCM report separately and merges them.
        Automatically routes Split phasing to HCM 2000 (since HCM 2010/6th reject Split phasing).
        """
        effective_hcm = "HCM 2000" if is_split_phasing else hcm_version
        hcm_map = {
            "HCM 2000": "Report_HCM2000",
            "HCM 2010": "Report_HCM2010",
            "HCM 6th": "Report_HCM6th",
        }
        hcm_key = hcm_map.get(effective_hcm, "Report_HCM6th")
        base, ext = os.path.splitext(os.path.abspath(merged_txt_path))
        lvt_tmp = base + "__lvt.txt"
        hcm_tmp = base + "__hcm.txt"

        if self.dry_run:
            return {
                "ok": True,
                "merged_path": os.path.abspath(merged_txt_path),
                "effective_hcm": effective_hcm,
                "dry_run": True,
            }

        r1 = self.export_single_report("Report_Intersection", lvt_tmp)
        r2 = self.export_single_report(hcm_key, hcm_tmp)
        if not (r1.get("ok") and r2.get("ok")):
            return {"ok": False, "lvt": r1, "hcm": r2}

        with open(lvt_tmp, "r", encoding="utf-8", errors="replace") as f1:
            t1 = f1.read()
        with open(hcm_tmp, "r", encoding="utf-8", errors="replace") as f2:
            t2 = f2.read()
        with open(merged_txt_path, "w", encoding="utf-8", newline="\r\n") as fm:
            fm.write(t1.strip() + "\r\n\r\n" + t2.strip() + "\r\n")
        return {"ok": True, "merged_path": os.path.abspath(merged_txt_path), "effective_hcm": effective_hcm}

    def launch_simtraffic(self) -> Dict[str, Any]:
        """Click Transfer -> SimTraffic to hand off the active Synchro network to SimTraffic 11."""
        if self.dry_run:
            return {"ok": True, "action": "launch_simtraffic", "dry_run": True}
        self.ensure_launched()
        self._click_ribbon_action("Transfer_SimTraffic")
        time.sleep(2.5)
        return {"ok": True, "action": "launch_simtraffic"}


    def utdf_to_syn(self, utdf_path: str, syn_out_path: str, lock_cycle_sec: Optional[int] = None) -> Dict[str, Any]:
        """
        Step 15 P2-A Fix: Import a distinct UTDF into Synchro 11, optionally lock its Cycle Length,
        and save as its own dedicated .syn file via Ctrl+S / File Save As (#32770 WM_SETTEXT + PostMessageW).
        Prevents SimTraffic batch runs from reusing the same .syn file across scenarios.
        """
        abs_utdf = os.path.abspath(utdf_path)
        abs_syn = os.path.abspath(syn_out_path)
        parent = os.path.dirname(abs_syn)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        if self.dry_run:
            return {"ok": True, "utdf": abs_utdf, "syn": abs_syn, "lock_cycle_sec": lock_cycle_sec, "dry_run": True}

        imp = self.import_utdf(abs_utdf)
        if not imp.get("ok"):
            return {"ok": False, "error": "UTDF import failed", "detail": imp}
        if lock_cycle_sec is not None:
            self.set_pretimed_in_f5(cycle_sec=int(lock_cycle_sec))
        # Save As via Ctrl+S (freshly imported UTDF opens #32770 Save File As)
        win32_core.send_hotkey(win32_core.VK_CONTROL, ord("S"), settle=0.6)
        dlg = self._wait_for_window("#32770", timeout=8.0)
        if not dlg:
            return {"ok": False, "error": "Save .syn dialog (#32770) did not appear."}
        win32_core.set_file_dialog_path(dlg, abs_syn, confirm=True)
        time.sleep(0.6)
        for ov in win32_core.find_windows(class_substr="#32770", visible_only=True):
            yes_btns = win32_core.find_child_controls(int(ov["hwnd"]), class_hints=["Button"], text_hints=["Yes", "是"])
            if yes_btns:
                win32_core.user32.PostMessageW(int(yes_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
        deadline = time.time() + 12.0
        while time.time() < deadline:
            if os.path.isfile(abs_syn) and os.path.getsize(abs_syn) > 100:
                break
            time.sleep(0.3)
        ok = os.path.isfile(abs_syn) and os.path.getsize(abs_syn) > 100
        return {"ok": ok, "utdf": abs_utdf, "syn": abs_syn, "lock_cycle_sec": lock_cycle_sec}

    def export_entire_network_report(
        self,
        utdf_path: str,
        out_txt_path: str,
        lock_cycle_sec: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Step 15 P3-B Fix: Import corridor UTDF, optionally lock Cycle Length, open Reports -> Intersection
        (TfrmReportSetup), select RadioButton 'Entire &Network' under '&Scope', and Save Text.
        """
        abs_out = os.path.abspath(out_txt_path)
        parent = os.path.dirname(abs_out)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        if self.dry_run:
            return {"ok": True, "utdf": os.path.abspath(utdf_path), "out_txt": abs_out, "scope": "Entire Network", "dry_run": True}

        self.import_utdf(utdf_path)
        if lock_cycle_sec is not None:
            self.set_pretimed_in_f5(cycle_sec=int(lock_cycle_sec))
        self._click_ribbon_action("Report_Intersection")
        setup_hwnd = self._wait_for_window("TfrmReportSetup", timeout=10.0)
        if not setup_hwnd:
            return {"ok": False, "error": "TfrmReportSetup did not appear."}
        # Select 'Entire &Network' radio button via Win32 child control tree
        radios = win32_core.find_child_controls(setup_hwnd, text_hints=["Entire Network", "Entire &Network"], visible_only=True)
        if radios:
            win32_core.click(radios[0]["center"][0], radios[0]["center"][1], settle=0.25)
        self.locator.click_target(setup_hwnd, "TfrmReportSetup", "Save_Text", settle=0.45)
        save_dlg = self._wait_for_window("#32770", timeout=8.0)
        if not save_dlg:
            return {"ok": False, "error": "Save Text #32770 did not appear."}
        win32_core.set_file_dialog_path(save_dlg, abs_out, confirm=True)
        deadline = time.time() + 20.0
        while time.time() < deadline:
            if os.path.isfile(abs_out) and os.path.getsize(abs_out) > 100:
                break
            time.sleep(0.3)
        for cls in ("SIM_ReportPreview", "TfrmReportSetup"):
            for w in win32_core.find_windows(class_substr=cls):
                win32_core.close_window(int(w["hwnd"]))
        ok = os.path.isfile(abs_out) and os.path.getsize(abs_out) > 100
        return {"ok": ok, "out_txt": abs_out, "scope": "Entire Network"}


    def set_cycle_and_verify(self, target_cycle_sec: int, verify_report_path: str) -> Dict[str, Any]:
        """
        Step 16 Fix: Set Cycle Length in F5 and verify by exporting & parsing back `Cycle Length`
        from the Synchro report (eliminates silent F5 coordinate misses).
        """
        if self.dry_run:
            return {"ok": True, "target_cycle_sec": int(target_cycle_sec), "observed_cycle_sec": float(target_cycle_sec), "dry_run": True}
        from adapters.synchro_reference import report_parser
        self.set_pretimed_in_f5(cycle_sec=int(target_cycle_sec))
        exp = self.export_single_report("Report_Intersection", verify_report_path)
        if not exp.get("ok"):
            return {"ok": False, "error": "Verification export failed", "export": exp}
        with open(verify_report_path, "r", encoding="utf-8", errors="replace") as f:
            parsed = report_parser.parse_intersection_report(f.read())
        obs = parsed.get("cycle_s")
        matched = (obs is not None and abs(float(obs) - float(target_cycle_sec)) <= 1.0)
        return {"ok": matched, "target_cycle_sec": int(target_cycle_sec), "observed_cycle_sec": obs}
