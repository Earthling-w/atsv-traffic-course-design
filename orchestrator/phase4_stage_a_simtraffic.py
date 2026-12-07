# -*- coding: utf-8 -*-
"""Phase 4 Stage A: SimTraffic IntSel=0 fixed, 8/8 real queue export.

Integrates the Phase-4 fix-kit `configure_simtraffic_report_setup_modal()` (full
selection of reporting intervals / intersections) into the proven SimTrafficDriver
state machine, then runs all 8 HXL scenarios and audits the queue reports.

Python 3.8.10 only (ATSV .venv).  Runs on the real machine via pure Win32 messages.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
SYN_STUDIO = LEGACY_ROOT / "Synchro" / "synchro11_universal_studio"
SYN_SCRIPTS = LEGACY_ROOT / "Synchro" / "scripts"
PHASE4_KIT = KIT_ROOT / "phase4_fix_kit" / "ATSV_Workbuddy_Phase4_Fix_v1.00"

for p in (str(SYN_STUDIO), str(SYN_SCRIPTS), str(PHASE4_KIT / "simtraffic_fix")):
    if p not in sys.path:
        sys.path.insert(0, p)

import v34_syn_and_sim as v34  # noqa: E402
from src.core import win32_core  # noqa: E402
from src.drivers.simtraffic_driver import SimTrafficDriver, cleanup_stale_history_files  # noqa: E402
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from simtraffic_intsel_fixer import (  # noqa: E402
    configure_simtraffic_report_setup_modal,
    parse_simtraffic_queue_report_strict,
    audit_simtraffic_batch_8,
    patch_sim_file_intsel,
)

# .sim patch targets for Phase 4 Stage A.
# IntSel is a bitmask over intersections; the HXL network has 4 intersections
# (Corridor_Int_1..4), so the all-selected mask is (1<<4)-1 = 15 (0b1111).
# Options is a bitmask over data categories; the shipped Options=16777220
# (0x1000004, bits 2+24) omits queuing-collection bits, so we widen it.
# Lines caps data lines per section; 0 removes the cap.
TARGET_INTSEL = 15
TARGET_OPTIONS = 16777223
TARGET_LINES = 0

CFG_PATH = SYN_STUDIO / "config" / "default_platform_config.json"
ATLAS_PATH = SYN_STUDIO / "config" / "ui_atlas_normalized.json"
CFG = json.loads(CFG_PATH.read_text(encoding="utf-8"))
EXE = CFG["synchro_exe"]
SYN_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro"
REP_DIR = SYN_DIR / "reports" / "hxl_real"
METRICS = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro_real_metrics.json"
ART = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts" / "phase4_stage_a_simtraffic.json"

# 8 HXL scenarios, ordered Year_5 first then Current, Xifeng first then Xibu, BASE then OPT.
SCENARIOS = [
    "Xifeng_Rd__Year_5_with_HXL__BASE",
    "Xifeng_Rd__Year_5_with_HXL__OPT",
    "Xibu_Dadao__Year_5_with_HXL__BASE",
    "Xibu_Dadao__Year_5_with_HXL__OPT",
    "Xifeng_Rd__Current_with_HXL__BASE",
    "Xifeng_Rd__Current_with_HXL__OPT",
    "Xibu_Dadao__Current_with_HXL__BASE",
    "Xibu_Dadao__Current_with_HXL__OPT",
]


def _log(msg: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    print("[%s] %s" % (stamp, msg), flush=True)


def _clear_old_report(que: Path) -> None:
    if que.exists():
        que.unlink()


def utdf_to_syn_safe(synchro: SynchroDriver, utdf_path: str, syn_out_path: str) -> Dict[str, Any]:
    """Import UTDF into Synchro and save as a dedicated .syn, handling the full dialog chain.

    PRIMARY PATH: launch Synchro11.exe with the UTDF CSV as a command-line argument
    (verified by Phase-2/3 replay_test.py).  This loads the corridor network directly
    with no Confirm / Save File As / file-open dialog chain at all — Synchro simply
    starts with the UTDF network already loaded, so Ctrl+S immediately opens a
    clean Save File As dialog for the dedicated .syn.

    FALLBACK PATH: if the command-line launch fails to produce TfrmSynchroMain,
    fall back to clicking Transfer_UTDF_Import through the dialog chain
    (Confirm -> Save File As -> file open).  Note: this chain is known to be
    fragile — dismissing Save File As aborts the import — so it is only used
    as a last resort.
    """
    abs_utdf = os.path.abspath(utdf_path)
    abs_syn = os.path.abspath(syn_out_path)
    parent = os.path.dirname(abs_syn)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)

    # ---- PRIMARY: command-line launch with UTDF CSV ----
    # Kill any lingering Synchro suite so the new instance starts clean with no
    # pre-loaded network (which would trigger the Confirm dialog on import).
    win32_core.kill_synchro_suite()
    time.sleep(1.0)
    v34.kill()
    time.sleep(1.0)

    _log("Launching Synchro11.exe with UTDF cmdline: %s" % abs_utdf)
    proc = subprocess.Popen([EXE, abs_utdf])
    row_pid = proc.pid
    _log("Synchro11.exe pid=%d launched with UTDF" % row_pid)

    main_hwnd = 0
    deadline = time.time() + 45.0
    while time.time() < deadline:
        wins = win32_core.find_windows(class_substr="TfrmSynchroMain", visible_only=True)
        if wins:
            main_hwnd = int(wins[0]["hwnd"])
            break
        time.sleep(0.5)

    if main_hwnd:
        _log("TfrmSynchroMain appeared (hwnd=%d) via cmdline launch" % main_hwnd)
        synchro.hwnd = main_hwnd
        # Dismiss splash if lingering.
        for sp in win32_core.find_windows(class_substr="TfrmSplash"):
            win32_core.close_window(int(sp["hwnd"]))
        # Dock to standard geometry so atlas coordinates align.
        wp = CFG["window_policy"]
        win32_core.focus_window(
            main_hwnd,
            dock_mode=wp.get("dock_mode", "preserve"),
            custom_ratio=wp.get("custom_ratio"),
        )
        win32_core.close_stray_save_dialogs()
        # Wait for ribbon to fully render after dock.
        time.sleep(5.0)

        # Ctrl+S to save as dedicated .syn (UTDF network is loaded, so this
        # opens a clean Save File As dialog — no Confirm chain).
        _log("Cmdline launch OK, pressing Ctrl+S to save .syn")
        win32_core.send_hotkey(win32_core.VK_CONTROL, ord("S"), settle=0.8)
        dlg = synchro._wait_for_window("#32770", timeout=10.0)
        if not dlg:
            return {"ok": False, "error": "Save .syn dialog (#32770) did not appear after cmdline launch.",
                    "launch_mode": "cmdline"}
        win32_core.set_file_dialog_path(dlg, abs_syn, confirm=True)
        time.sleep(0.6)
        # Handle overwrite confirmation if the .syn already exists.
        for ov in win32_core.find_windows(class_substr="#32770", visible_only=True):
            yes_btns = win32_core.find_child_controls(int(ov["hwnd"]), class_hints=["Button"], text_hints=["Yes", "是"])
            if yes_btns:
                win32_core.user32.PostMessageW(int(yes_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
        deadline_save = time.time() + 12.0
        while time.time() < deadline_save:
            if os.path.isfile(abs_syn) and os.path.getsize(abs_syn) > 100:
                break
            time.sleep(0.3)
        ok = os.path.isfile(abs_syn) and os.path.getsize(abs_syn) > 100
        return {"ok": ok, "utdf": abs_utdf, "syn": abs_syn, "launch_mode": "cmdline", "pid": row_pid}

    # ---- FALLBACK: dialog chain via ribbon click ----
    _log("Cmdline launch did not produce TfrmSynchroMain, falling back to dialog chain")
    win32_core.kill_synchro_suite()
    time.sleep(1.0)
    synchro.ensure_launched()
    # The dock (left_half) resizes the Synchro window to a new pixel signature
    # that differs from the atlas calibration cache, so calibrated coordinates
    # misalign and ribbon action clicks fall back to inaccurate fallback
    # positions.  Wait for the ribbon to fully render, then force a fresh
    # re-calibration before clicking.
    time.sleep(5.0)
    _log("Ribbons settled, clicking Transfer tab with force_refresh")
    synchro.locator.click_target(synchro.hwnd, "synchro_ribbon_tabs", "Transfer",
                                 settle=0.4, force_refresh=True)
    time.sleep(0.8)
    _log("Clicking Transfer_UTDF_Import with force_refresh")
    synchro.locator.click_target(synchro.hwnd, "synchro_ribbon_actions",
                                 "Transfer_UTDF_Import", settle=0.5, force_refresh=True)

    def _classify_dialog(hwnd: int) -> str:
        """Classify a #32770 dialog by its child controls."""
        ctrls = win32_core.find_child_controls(hwnd, visible_only=True)
        has_yes = any(c.get("class") == "Button" and "Yes" in c.get("text", "") for c in ctrls)
        has_save = any(c.get("class") == "Button" and ("保存" in c.get("text", "") or "Save" in c.get("text", "")) for c in ctrls)
        has_open = any(c.get("class") == "Button" and ("打开" in c.get("text", "") or "Open" in c.get("text", "")) for c in ctrls)
        has_edit = any(c.get("class") == "Edit" for c in ctrls)
        if has_yes:
            return "confirm"
        if has_save:
            return "save_as"
        if has_open or (has_edit and not has_save):
            return "file_open"
        return "unknown"

    def _click_button_msg(hwnd: int, text_match: str) -> bool:
        """Click a button via PostMessageW(BM_CLICK)."""
        ctrls = win32_core.find_child_controls(hwnd, visible_only=True)
        for c in ctrls:
            if c.get("class") == "Button" and text_match in c.get("text", ""):
                win32_core.user32.PostMessageW(int(c["hwnd"]), win32_core.BM_CLICK, 0, 0)
                return True
        return False

    def _dismiss_save_as(hwnd: int) -> None:
        """Try multiple ways to dismiss a Save File As dialog (VCL/standard dialogs
        may not respond to BM_CLICK on Cancel).  Order: Esc key, Cancel real click,
        WM_CLOSE."""
        # Method 1: Esc key via SendInput — standard Windows Save dialogs close on Esc.
        win32_core.send_key(win32_core.VK_ESCAPE, settle=0.5)
        time.sleep(0.8)
        # Check if the dialog is still alive.
        still = bool(win32_core.user32.IsWindow(int(hwnd)))
        if not still:
            return
        # Method 2: Real mouse click on Cancel button (BM_CLICK may not work on VCL).
        ctrls = win32_core.find_child_controls(hwnd, visible_only=True)
        for c in ctrls:
            if c.get("class") == "Button" and ("Cancel" in c.get("text", "") or "取消" in c.get("text", "")):
                rect = c.get("rect", [0, 0, 0, 0])
                if len(rect) >= 4:
                    cx = (rect[0] + rect[2]) // 2
                    cy = (rect[1] + rect[3]) // 2
                    win32_core.click(cx, cy, settle=0.8)
                    time.sleep(0.8)
                    if not bool(win32_core.user32.IsWindow(int(hwnd))):
                        return
        # Method 3: WM_CLOSE as last resort.
        win32_core.user32.PostMessageW(int(hwnd), 0x0010, 0, 0)  # WM_CLOSE
        time.sleep(0.8)

    # Wait for the first #32770 dialog.
    dlg = synchro._wait_for_window("#32770", timeout=10.0)
    if not dlg:
        return {"ok": False, "error": "UTDF dialog (#32770) did not appear.", "launch_mode": "dialog_chain"}

    file_open_hwnd = 0
    # Chain deadline: generous to handle slow dialog transitions between runs.
    deadline = time.time() + 45.0
    while time.time() < deadline:
        kind = _classify_dialog(dlg)
        _log("Dialog classified as: %s (hwnd=%s)" % (kind, dlg))
        if kind == "confirm":
            _click_button_msg(dlg, "Yes")
            _log("Clicked Yes on Confirm dialog")
            time.sleep(1.5)
        elif kind == "save_as":
            _log("Dismissing Save File As dialog")
            _dismiss_save_as(dlg)
            time.sleep(1.5)
        elif kind == "file_open":
            file_open_hwnd = dlg
            break
        else:
            # Unknown dialog — try Enter to dismiss.
            win32_core.send_key(win32_core.VK_RETURN, settle=0.5)
            time.sleep(1.0)
        # Check for the next #32770 dialog.  If none appears immediately,
        # poll for up to 8 s — VCL dialog transitions can be slow.
        dlg = synchro._wait_for_window("#32770", timeout=8.0)
        if not dlg:
            # Dialog may have closed and a new one will appear shortly.
            # Wait briefly and re-check.
            time.sleep(1.0)
            dlg = synchro._wait_for_window("#32770", timeout=5.0)
            if not dlg:
                break

    if not file_open_hwnd:
        # Fallback: re-click the ribbon action and try the chain again.
        _log("File open dialog not found, re-clicking ribbon as fallback")
        synchro.locator.click_target(synchro.hwnd, "synchro_ribbon_tabs", "Transfer",
                                     settle=0.4, force_refresh=True)
        time.sleep(0.8)
        synchro.locator.click_target(synchro.hwnd, "synchro_ribbon_actions",
                                     "Transfer_UTDF_Import", settle=0.5, force_refresh=True)
        dlg = synchro._wait_for_window("#32770", timeout=10.0)
        if dlg:
            deadline2 = time.time() + 30.0
            while time.time() < deadline2:
                kind = _classify_dialog(dlg)
                _log("Fallback dialog classified as: %s (hwnd=%s)" % (kind, dlg))
                if kind == "confirm":
                    _click_button_msg(dlg, "Yes")
                    time.sleep(1.5)
                elif kind == "save_as":
                    _dismiss_save_as(dlg)
                    time.sleep(1.5)
                elif kind == "file_open":
                    file_open_hwnd = dlg
                    break
                else:
                    win32_core.send_key(win32_core.VK_RETURN, settle=0.5)
                    time.sleep(1.0)
                dlg = synchro._wait_for_window("#32770", timeout=8.0)
                if not dlg:
                    time.sleep(1.0)
                    dlg = synchro._wait_for_window("#32770", timeout=5.0)
                    if not dlg:
                        break

    if not file_open_hwnd:
        return {"ok": False, "error": "UTDF file open dialog never appeared after dialog chain.",
                "launch_mode": "dialog_chain"}

    # Set the UTDF file path in the file open dialog and confirm.
    win32_core.set_file_dialog_path(file_open_hwnd, abs_utdf, confirm=True)
    time.sleep(1.8)
    win32_core.send_key(win32_core.VK_RETURN, settle=0.5)

    # Ctrl+S to save as dedicated .syn (opens #32770 Save File As dialog).
    win32_core.send_hotkey(win32_core.VK_CONTROL, ord("S"), settle=0.6)
    dlg = synchro._wait_for_window("#32770", timeout=8.0)
    if not dlg:
        return {"ok": False, "error": "Save .syn dialog (#32770) did not appear.", "launch_mode": "dialog_chain"}
    win32_core.set_file_dialog_path(dlg, abs_syn, confirm=True)
    time.sleep(0.6)
    # Handle overwrite confirmation if the .syn already exists.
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
    return {"ok": ok, "utdf": abs_utdf, "syn": abs_syn, "launch_mode": "dialog_chain"}


def run_one_scenario(synchro: SynchroDriver, sim: SimTrafficDriver, sid: str) -> Dict[str, Any]:
    """Run the full SimTraffic record+export pipeline for one scenario with IntSel fix.

    Flow: launch Synchro -> import UTDF (saves flow-bearing .syn) -> launch SimTraffic
    from within Synchro (inherits UTDF vehicle demand) -> configure report setup
    -> record -> save queue report.
    """
    syn = SYN_DIR / (sid + ".syn")
    utdf = SYN_DIR / (sid + ".utdf.csv")
    que = REP_DIR / ("%s__SIMTRAFFIC.txt" % sid)
    row: Dict[str, Any] = {"scenario_id": sid, "syn": str(syn), "ok": False}

    if not syn.exists():
        row["error"] = "syn_missing"
        return row
    if not utdf.exists():
        row["error"] = "utdf_missing"
        return row

    # Clean slate: kill any lingering Synchro suite, remove old report + stale history.
    v34.kill()
    time.sleep(1.2)
    _clear_old_report(que)
    stale = cleanup_stale_history_files(str(syn))
    row["stale_history_removed"] = stale

    # PRE-PATCH: SimTraffic resets the main .sim's IntSel back to 0 after every run,
    # so we must re-apply the IntSel/Options/Lines patch before each launch.
    sim_cfg = SYN_DIR / (sid + ".sim")
    patch_res = patch_sim_file_intsel(
        sim_cfg,
        target_intsel=TARGET_INTSEL,
        backup=False,
        target_options=TARGET_OPTIONS,
        target_lines=TARGET_LINES,
    )
    row["sim_prepatch"] = patch_res
    _log("%s pre-patch .sim -> %s" % (sid, patch_res.get("changes", [])))

    # Start MemoWatcher to auto-dismiss SimTraffic error/warning memo windows.
    watcher = v34.MemoWatcher()
    watcher.start()
    try:
        # PHASE-4 CORE FIX: instead of launch_directly (which loads a .syn with no
        # UTDF vehicle demand -> Vehs Entered 0), we import the UTDF into Synchro
        # (saves a flow-bearing .syn), then transfer to SimTraffic from within
        # Synchro so it inherits the UTDF vehicle demand.
        # Step 1: import UTDF -> save flow-bearing .syn (handles Confirm dialog).
        utdf_syn = utdf_to_syn_safe(synchro, str(utdf), str(syn))
        row["utdf_to_syn"] = utdf_syn
        _log("%s utdf_to_syn_safe -> ok=%s syn=%s" % (sid, utdf_syn.get("ok"), utdf_syn.get("syn")))
        if not utdf_syn.get("ok"):
            row["error"] = "utdf_import_failed"
            return row

        # Step 2: transfer the active Synchro network (with UTDF demand) to SimTraffic.
        launch = synchro.launch_simtraffic()
        row["launch"] = launch
        _log("%s launch_simtraffic -> %s" % (sid, launch))
        if not launch.get("ok"):
            row["error"] = "launch_failed"
            return row
        time.sleep(2.0)

        # Step 3: attach to the SimTraffic main frame (TST7FrameWnd) that was just launched.
        attach_hwnd = sim.attach(timeout=30.0)
        row["attach_hwnd"] = attach_hwnd
        _log("%s simtraffic attach -> hwnd=%s" % (sid, attach_hwnd))

        # Open TfrmSimReportSetup.
        dlg, ctrls = sim.open_reports_dialog_robust(retries=3)
        if not dlg:
            row["error"] = "report_setup_dialog_not_opened"
            return row
        row["dlg_hwnd"] = dlg

        # PHASE-4 FIX: full-select all reporting intervals / intersections in the
        # setup modal (complements the IntSel=1 .sim patch at the config level).
        cfg_res = configure_simtraffic_report_setup_modal(int(dlg))
        row["report_setup_configure"] = cfg_res
        _log("%s configure_simtraffic_report_setup_modal -> %d actions" % (sid, len(cfg_res.get("actions", []))))

        # Check the desired report type + Multiple Runs.
        sim.configure_reports(int(dlg), ctrls, ["Queuing Information"], multiple_runs=True)

        # Record Now.
        rec_btn = sim._find_ctrl(ctrls, "Record Now")
        if not rec_btn:
            row["error"] = "record_now_not_found"
            return row
        win32_core.user32.PostMessageW(int(rec_btn["hwnd"]), win32_core.BM_CLICK, 0, 0)

        rm_res = sim.handle_record_multiple_runs_dialog(num_runs=3, start_run=1)
        row["record_mult"] = rm_res

        wait_res = sim.wait_recording_finished(timeout_sec=180.0)
        row["wait"] = wait_res
        if not wait_res.get("ok"):
            row["error"] = "recording_timeout"
            return row

        # Re-apply full selection on the freshly re-opened dialog before saving,
        # because wait_recording_finished re-opens TfrmSimReportSetup each poll.
        fresh_dlg = int(wait_res.get("dlg_hwnd", dlg))
        cfg_res2 = configure_simtraffic_report_setup_modal(fresh_dlg)
        row["report_setup_configure_before_save"] = cfg_res2

        save_res = sim.save_report_text(
            dlg_hwnd=fresh_dlg,
            save_btn=wait_res.get("save_btn", {"hwnd": 0}),
            out_txt_path=str(que),
            report_names=["Queuing Information"],
            multiple_runs=True,
        )
        row["save"] = save_res
        row["ok"] = bool(save_res.get("ok"))
        if que.exists():
            row["report_bytes"] = que.stat().st_size
    except Exception as exc:
        row["error"] = str(exc)
    finally:
        watcher.stop_flag = True
        watcher.join(timeout=3)
        v34.kill()
        time.sleep(1.0)
    return row


def merge_queue_into_metrics(audit: Dict[str, Any]) -> None:
    """Write the real queue metrics from the audit back into synchro_real_metrics.json."""
    if not METRICS.exists():
        _log("metrics json missing, skip merge")
        return
    data = json.loads(METRICS.read_text(encoding="utf-8"))
    runs = data.get("runs", [])
    qmap = {}
    for sc in audit.get("scenarios", []):
        qmap[sc.get("scenario")] = sc
    updated = 0
    for r in runs:
        sid = r.get("scenario_id")
        sc = qmap.get(sid)
        if not sc:
            continue
        m = r.setdefault("metrics", {})
        if sc.get("simtraffic_data_available"):
            m["max_queue_m"] = sc.get("max_queue_m")
            m["avg_queue_m"] = sc.get("avg_queue_m")
            m["q95_queue_m"] = sc.get("q95_queue_m")
            m["simtraffic_data_available"] = True
            r["data_completeness"] = "full"
            updated += 1
        else:
            m["simtraffic_data_available"] = False
            r["data_completeness"] = "simtraffic_queue_unavailable"
    data["queue_audit"] = {
        "total_reports": audit.get("total_reports"),
        "valid_queue_reports": audit.get("valid_queue_reports"),
        "all_8_passed": audit.get("all_8_passed"),
        "metrics_updated": updated,
    }
    METRICS.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    _log("metrics merged: %d scenarios updated with real queue data" % updated)


def main(limit: Optional[int] = None) -> int:
    REP_DIR.mkdir(parents=True, exist_ok=True)
    ART.parent.mkdir(parents=True, exist_ok=True)
    synchro = SynchroDriver(str(CFG_PATH), str(ATLAS_PATH), dry_run=False)
    sim = SimTrafficDriver(str(CFG_PATH), str(ATLAS_PATH), dry_run=False)

    sids = SCENARIOS[:limit] if limit else SCENARIOS
    runs: List[Dict[str, Any]] = []
    for sid in sids:
        _log("=== Stage A scenario: %s ===" % sid)
        t0 = time.time()
        row = run_one_scenario(synchro, sim, sid)
        row["elapsed_sec"] = round(time.time() - t0, 2)
        runs.append(row)
        _log("%s -> ok=%s bytes=%s (%.1fs)" % (
            sid, row.get("ok"), row.get("report_bytes"), row.get("elapsed_sec", 0.0)))
        # Persist incrementally so partial progress survives interruption.
        payload = {"phase": "phase4-stage-a", "runs": runs,
                   "ok_count": sum(1 for r in runs if r.get("ok")), "total": len(runs)}
        ART.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Audit all 8 queue reports (even if only a subset was re-run, the reports on disk are audited).
    audit = audit_simtraffic_batch_8(REP_DIR)
    payload = {"phase": "phase4-stage-a", "runs": runs,
               "ok_count": sum(1 for r in runs if r.get("ok")), "total": len(runs),
               "batch_audit": audit}
    ART.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    _log("Batch audit: %d/%d valid, all_8_passed=%s" % (
        audit.get("valid_queue_reports"), audit.get("total_reports"), audit.get("all_8_passed")))
    merge_queue_into_metrics(audit)

    return 0 if audit.get("all_8_passed") else 2


if __name__ == "__main__":
    lim = None
    if "--limit" in sys.argv:
        idx = sys.argv.index("--limit")
        if idx + 1 < len(sys.argv):
            lim = int(sys.argv[idx + 1])
    sys.exit(main(limit=lim))
