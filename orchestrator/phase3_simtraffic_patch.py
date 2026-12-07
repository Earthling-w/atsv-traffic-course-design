# -*- coding: utf-8 -*-
"""Stage B runtime patch for SimTraffic real-machine driver (v1.00, Python 3.8.10).

Enforces the Phase-3 audit rulings without modifying the read-only
<legacy-root>\\Synchro tree:
  1. Wait for fresh *.hst files (>10 KB, mtime >= launch_ts) after Record Now.
  2. Explicitly select all recorded runs inside TfrmSelectRuns via LB_SETSEL /
     LVM_SETITEMSTATE before clicking Ok.
  3. Strictly audit the exported report (size > 2000 B, no Page 0, real queue rows).

Usage: call install() once after importing SimTrafficDriver, then build the
driver as usual. The patch wraps the original bound methods on the class.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

from typing import Any, Dict, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
FIX_KIT = KIT_ROOT / "phase3_fix_kit" / "ATSV_Workbuddy_Phase3_Fix_v1.00"
SYN_STUDIO = LEGACY_ROOT / "Synchro" / "synchro11_universal_studio"
SYN_SCRIPTS = LEGACY_ROOT / "Synchro" / "scripts"
for _p in (str(FIX_KIT), str(SYN_STUDIO), str(SYN_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from simtraffic_fix import simtraffic_empty_report_probe as st_probe  # noqa: E402

_INSTALLED = False


def _syn_dir_of(syn_path: str) -> Path:
    return Path(syn_path).parent


def install(verbose: bool = True) -> Dict[str, Any]:
    """Monkey-patch SimTrafficDriver methods in-place. Idempotent."""
    global _INSTALLED
    if _INSTALLED:
        return {"installed": True, "already": True}

    from src.drivers.simtraffic_driver import SimTrafficDriver  # noqa: E402
    from src.core import win32_core  # noqa: E402

    orig_record = SimTrafficDriver.record_and_export_reports
    orig_save = SimTrafficDriver.save_report_text

    def patched_record(self, syn_path, out_txt_path, report_names=None,
                       num_runs=3, timeout_sec=120.0, *args, **kwargs):
        launch_ts = time.time()
        if verbose:
            print("[STAGE-B] launch_ts=%.3f syn_dir=%s" % (launch_ts, _syn_dir_of(syn_path)), flush=True)
        res = orig_record(self, syn_path=syn_path, out_txt_path=out_txt_path,
                          report_names=report_names, num_runs=num_runs,
                          timeout_sec=timeout_sec, *args, **kwargs)
        syn_dir = _syn_dir_of(syn_path)
        hst = st_probe.wait_for_simtraffic_hst_completion(
            syn_dir=syn_dir, launch_ts=launch_ts,
            expected_runs=int(num_runs), timeout_sec=min(60.0, max(15.0, timeout_sec * 0.25)),
        )
        res["stage_b_hst"] = hst
        if verbose:
            print("[STAGE-B] hst completed=%s count=%s" % (hst.get("completed"), hst.get("hst_count")), flush=True)
        if not hst.get("completed"):
            # Hard gate: empty report is only admissible when no fresh history exists.
            res["ok"] = False
            res["stage_b_error"] = "fresh_hst_not_ready"
        return res

    def patched_save(self, dlg_hwnd, save_btn, out_txt_path, timeout=20.0,
                     report_names=None, multiple_runs=True, *args, **kwargs):
        # Install a transient TfrmSelectRuns watcher that selects every run row
        # via pure ctypes before Ok is processed by the original implementation.
        watcher_state = {"stop": False, "selected": [], "hwnds": []}

        import threading

        def watch():
            while not watcher_state["stop"]:
                try:
                    for w in win32_core.find_windows(class_substr="TfrmSelectRuns", visible_only=True):
                        srhwnd = int(w["hwnd"])
                        if srhwnd in watcher_state["hwnds"]:
                            continue
                        sel = st_probe.select_all_runs_in_modal(srhwnd)
                        watcher_state["hwnds"].append(srhwnd)
                        watcher_state["selected"].append({"hwnd": srhwnd, "result": sel})
                        if verbose:
                            print("[STAGE-B] TfrmSelectRuns select_all hwnd=%s items=%s" %
                                  (srhwnd, sel.get("items_selected")), flush=True)
                except Exception as exc:
                    watcher_state.setdefault("errors", []).append(str(exc))
                time.sleep(0.15)

        th = threading.Thread(target=watch, daemon=True)
        th.start()
        try:
            res = orig_save(self, dlg_hwnd=dlg_hwnd, save_btn=save_btn,
                            out_txt_path=out_txt_path, timeout=timeout,
                            report_names=report_names, multiple_runs=multiple_runs,
                            *args, **kwargs)
        finally:
            watcher_state["stop"] = True
            th.join(timeout=2.0)

        res["stage_b_select_runs"] = watcher_state["selected"]
        res["stage_b_select_runs_errors"] = watcher_state.get("errors", [])

        # Strict report audit: never accept a Page-0 placeholder or a tiny header-only file.
        try:
            txt = Path(out_txt_path).read_text(encoding="utf-8-sig", errors="replace")
            audit = st_probe.parse_simtraffic_queue_report_strict(txt)
        except Exception as exc:
            audit = {"simtraffic_data_available": False, "empty_reason": "read_failed",
                     "error": str(exc)}
        res["stage_b_report_audit"] = audit
        if res.get("ok") and not audit.get("simtraffic_data_available"):
            res["ok"] = False
            res["stage_b_error"] = "strict_report_audit_failed:%s" % audit.get("empty_reason")
        if verbose:
            print("[STAGE-B] report size=%s available=%s max_q=%s" %
                  (audit.get("report_bytes"), audit.get("simtraffic_data_available"),
                   audit.get("max_queue_m")), flush=True)
        return res

    SimTrafficDriver.record_and_export_reports = patched_record
    SimTrafficDriver.save_report_text = patched_save
    _INSTALLED = True
    return {"installed": True, "already": False,
            "probe": str(FIX_KIT / "simtraffic_fix" / "simtraffic_empty_report_probe.py")}


if __name__ == "__main__":
    import json
    print(json.dumps(install(verbose=True), ensure_ascii=False, indent=2))
