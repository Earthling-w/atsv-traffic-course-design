# -*- coding: utf-8 -*-
"""v1.00-sim-real: HXL native report export with mature driver primitives."""
from __future__ import annotations

import os
import json
import re
import subprocess
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
SYN_STUDIO = LEGACY_ROOT / "Synchro" / "synchro11_universal_studio"
SYN_SCRIPTS = LEGACY_ROOT / "Synchro" / "scripts"
for p in (str(SYN_STUDIO), str(SYN_SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import v34_syn_and_sim as v34  # noqa: E402
from src.core import win32_core  # noqa: E402
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from src.drivers.simtraffic_driver import SimTrafficDriver  # noqa: E402
from src.analytics import report_parser  # noqa: E402

CFG_PATH = SYN_STUDIO / "config" / "default_platform_config.json"
ATLAS_PATH = SYN_STUDIO / "config" / "ui_atlas_normalized.json"
CFG = json.loads(CFG_PATH.read_text(encoding="utf-8"))
EXE = CFG["synchro_exe"]
SYN_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro"
REP_DIR = SYN_DIR / "reports" / "hxl_real"
ART = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts" / "synchro_reports_run.json"


def _first(pattern: str, text: str) -> Optional[str]:
    m = re.search(pattern, text, re.IGNORECASE)
    return m.group(1).strip() if m else None


def open_syn(syn: Path) -> bool:
    v34.kill(); time.sleep(1.0)
    subprocess.Popen([EXE], close_fds=True)
    deadline = time.time() + 35
    hwnd = 0
    while time.time() < deadline:
        splash = win32_core.find_windows(class_substr="TfrmSplash", visible_only=True)
        wins = win32_core.find_windows(class_substr="TfrmSynchroMain", visible_only=True)
        if wins and not splash:
            hwnd = int(max(wins, key=lambda w: (w["rect"][2]-w["rect"][0])*(w["rect"][3]-w["rect"][1]))["hwnd"])
            break
        time.sleep(0.6)
    if not hwnd:
        return False
    win32_core.focus_window(hwnd, dock_mode="left_half")
    time.sleep(1.0)
    if not v34.activate(hwnd):
        return False
    win32_core.send_hotkey(win32_core.VK_CONTROL, ord("O"), settle=0.9)
    dlg = 0
    deadline = time.time() + 12
    while time.time() < deadline:
        wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
        if wins:
            dlg = int(wins[0]["hwnd"]); break
        time.sleep(0.3)
    if not dlg:
        return False
    win32_core.set_file_dialog_path(dlg, str(syn), confirm=True)
    time.sleep(2.0)
    # Verified by desktop screenshot: opening a .syn can raise a #32770 "Confirm / Save changes?" modal.
    # Discard the incidental change so the Reports ribbon is no longer blocked.
    for _ in range(4):
        confir = [w for w in win32_core.find_windows(class_substr="#32770", visible_only=True)
                  if "confirm" in str(w.get("title", "")).lower() or "更改" in str(w.get("title", ""))]
        if not confir:
            break
        ch = int(confir[0]["hwnd"])
        btns = win32_core.find_child_controls(ch, class_hints=["Button", "TButton"],
                                              text_hints=["No", "否", "Cancel"], visible_only=True)
        if btns:
            win32_core.click(*btns[0]["center"], settle=0.5)
        else:
            win32_core.close_window(ch)
        time.sleep(0.5)
    win32_core.close_stray_save_dialogs()
    return v34.activate(hwnd)


def dismiss_confirm() -> int:
    n = 0
    for _ in range(4):
        confir = [w for w in win32_core.find_windows(class_substr="#32770", visible_only=True)
                  if "confirm" in str(w.get("title", "")).lower() or "更改" in str(w.get("title", ""))]
        if not confir:
            break
        ch = int(confir[0]["hwnd"])
        btns = win32_core.find_child_controls(ch, class_hints=["Button", "TButton"],
                                              text_hints=["No", "否", "Cancel"], visible_only=True)
        if btns:
            win32_core.click(*btns[0]["center"], settle=0.5)
        else:
            win32_core.close_window(ch)
        time.sleep(0.5)
        n += 1
    return n


def export_single(drv: SynchroDriver, action_key: str, out_path: Path) -> Dict[str, Any]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    drv.ensure_launched()
    drv._click_ribbon_action(action_key)
    time.sleep(0.5)
    dismiss_confirm()
    setup = 0
    deadline = time.time() + 10
    while time.time() < deadline:
        wins = win32_core.find_windows(class_substr="TfrmReportSetup", visible_only=True)
        if wins:
            setup = int(wins[0]["hwnd"]); break
        time.sleep(0.3)
    if not setup:
        return {"ok": False, "error": "TfrmReportSetup not present for %s" % action_key}
    drv.locator.click_target(setup, "TfrmReportSetup", "Save_Text", settle=0.45)
    save_dlg = 0
    deadline = time.time() + 10
    while time.time() < deadline:
        wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
        if wins:
            save_dlg = int(wins[0]["hwnd"]); break
        time.sleep(0.3)
    if not save_dlg:
        return {"ok": False, "error": "Save Text #32770 missing for %s" % action_key}
    win32_core.set_file_dialog_path(save_dlg, str(out_path), confirm=True)
    deadline = time.time() + 25
    while time.time() < deadline:
        if out_path.exists() and out_path.stat().st_size > 20:
            break
        time.sleep(0.3)
    for cls in ("SIM_ReportPreview", "TfrmReportSetup"):
        for w in win32_core.find_windows(class_substr=cls):
            win32_core.close_window(int(w["hwnd"]))
    return {"ok": out_path.exists() and out_path.stat().st_size > 20,
            "report": action_key, "path": str(out_path),
            "bytes": out_path.stat().st_size if out_path.exists() else 0}


def export_hcm(drv: SynchroDriver, merged: Path) -> Dict[str, Any]:
    base = merged.with_suffix("")
    lvt = Path(str(base) + "__lvt.txt")
    hcm = Path(str(base) + "__hcm.txt")
    r1 = export_single(drv, "Report_Intersection", lvt)
    r2 = export_single(drv, "Report_HCM6th", hcm)
    if not (r1.get("ok") and r2.get("ok")):
        return {"ok": False, "lvt": r1, "hcm": r2}
    merged.write_text(lvt.read_text(encoding="utf-8", errors="replace").strip() + "\r\n\r\n" +
                      hcm.read_text(encoding="utf-8", errors="replace").strip() + "\r\n", encoding="utf-8")
    return {"ok": True, "merged": str(merged), "lvt_bytes": lvt.stat().st_size, "hcm_bytes": hcm.stat().st_size}


def record_simtraffic_click(sim: SimTrafficDriver, syn: Path, out: Path) -> Dict[str, Any]:
    if out.exists() and out.stat().st_size >= 400:
        return {"ok": True, "skipped_existing": True}
    out.parent.mkdir(parents=True, exist_ok=True)
    launched = sim.launch_directly(str(syn), clean_stale=True)
    dlg, ctrls = sim.open_reports_dialog_robust(retries=3)
    if not dlg:
        return {"ok": False, "error": "report dialog missing", "launch": launched}
    sim.configure_reports(dlg, ctrls, ["Queuing Information"], multiple_runs=True)
    rec = sim._find_ctrl(ctrls, "Record Now")
    if not rec:
        return {"ok": False, "error": "Record Now missing"}
    win32_core.user32.PostMessageW(int(rec["hwnd"]), win32_core.BM_CLICK, 0, 0)
    rm = sim.handle_record_multiple_runs_dialog(num_runs=3, start_run=1)
    wait = sim.wait_recording_finished(timeout_sec=90.0)
    if not wait.get("ok"):
        return {"ok": False, "error": "recording timeout", "record_mult": rm, "wait": wait}
    save_btn = wait.get("save_btn") or {"hwnd": 0, "center": (859, 500)}
    dlg_hwnd = int(wait.get("dlg_hwnd", dlg))
    try:
        win32_core.user32.SetForegroundWindow(dlg_hwnd)
    except Exception:
        pass
    time.sleep(0.4)
    win32_core.user32.SendMessageW(int(save_btn["hwnd"]), win32_core.BM_CLICK, 0, 0)
    time.sleep(0.3)
    win32_core.click(int(save_btn["center"][0]), int(save_btn["center"][1]), settle=0.8)
    # Verified on this machine: Save Text first opens a non-#32770 "Select Runs" dialog.
    deadline_sel = time.time() + 8
    while time.time() < deadline_sel:
        sel = win32_core.find_windows(class_substr="TfrmSelectRuns", visible_only=True)
        if sel:
            sh = int(sel[0]["hwnd"])
            btns = win32_core.find_child_controls(sh, class_hints=["TcxButton", "Button"], text_hints=["Ok", "OK", "确定"], visible_only=True)
            if btns:
                cx, cy = btns[0]["center"]
                win32_core.click(int(cx), int(cy), settle=0.7)
            break
        time.sleep(0.3)
    dlg2 = 0
    deadline = time.time() + 10
    while time.time() < deadline:
        wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
        if wins:
            dlg2 = int(wins[0]["hwnd"]); break
        time.sleep(0.3)
    if not dlg2:
        return {"ok": False, "error": "Save Text dialog missing after physical click", "wait": wait}
    win32_core.set_file_dialog_path(dlg2, str(out), confirm=True)
    deadline = time.time() + 20
    while time.time() < deadline:
        if out.exists() and out.stat().st_size >= 400:
            break
        time.sleep(0.3)
    return {"ok": out.exists() and out.stat().st_size >= 400,
            "bytes": out.stat().st_size if out.exists() else 0, "record_mult": rm, "wait": wait}


def parse_metrics(sid: str, hcm: Path, sim: Path) -> Dict[str, Any]:
    htxt = hcm.read_text(encoding="utf-8", errors="replace") if hcm.exists() else ""
    stxt = sim.read_text(encoding="utf-8", errors="replace") if sim.exists() else ""
    rec = report_parser.parse_intersection_report(htxt, scenario_id=sid)
    qrec = report_parser.parse_simtraffic_queuing_report(stxt, scenario_id=sid)
    cycle = rec.get("cycle_s") or _first(r"Cycle Length:\s*([0-9]+(?:\.[0-9]+)?)", htxt)
    delay = rec.get("control_delay_s") or _first(r"(?:Maximum )?Control Delay[^0-9]*([0-9]+(?:\.[0-9]+)?)", htxt)
    vc = rec.get("vc_ratio") or _first(r"Maximum v/c Ratio:\s*([0-9]+(?:\.[0-9]+)?)", htxt) or _first(r"\bv/c Ratio\s+[^\n]*?([0-9]+\.[0-9]+)", htxt)
    los = rec.get("los")
    if not los or los == "N/A":
        los = _first(r"Intersection LOS:\s*([A-F])", htxt) or _first(r"HCM 6th LOS\s+([A-F])", htxt)
    q = qrec.get("max_queue") or _first(r"Maximum Queue \(m\)\s+[^\n]*?([0-9]+(?:\.[0-9]+)?)", stxt)
    return {"scenario_id": sid,
            "cycle_s": float(cycle) if cycle else None,
            "control_delay_s": float(delay) if delay else None,
            "vc_ratio": float(vc) if vc else None,
            "los": los,
            "max_queue_m": float(q) if q else None,
            "source_hcm": str(hcm), "source_sim": str(sim)}


def main() -> int:
    REP_DIR.mkdir(parents=True, exist_ok=True)
    ART.parent.mkdir(parents=True, exist_ok=True)
    only = sys.argv[1] if len(sys.argv) > 1 else None
    syns = sorted(SYN_DIR.glob("*.syn"))
    if only:
        syns = [p for p in syns if only in p.name]
    rows: List[Dict[str, Any]] = []
    for syn in syns:
        sid = syn.stem
        hcm = REP_DIR / ("%s__HCM6.txt" % sid)
        que = REP_DIR / ("%s__SIMTRAFFIC.txt" % sid)
        row: Dict[str, Any] = {"scenario_id": sid, "syn": str(syn), "ok": False}
        try:
            opened = open_syn(syn)
            row["open_syn"] = opened
            drv = SynchroDriver(str(CFG_PATH), str(ATLAS_PATH))
            dismiss_confirm()
            row["hcm_export"] = export_hcm(drv, hcm)
            v34.kill(); time.sleep(1.0)
            sim = SimTrafficDriver(str(CFG_PATH), str(ATLAS_PATH), dry_run=False)
            watcher = v34.MemoWatcher(); watcher.start()
            try:
                row["simtraffic"] = record_simtraffic_click(sim, syn, que)
            finally:
                watcher.stop_flag = True; watcher.join(timeout=3)
            v34.kill(); time.sleep(1.0)
            row["metrics"] = parse_metrics(sid, hcm, que)
            row["ok"] = all(row["metrics"].get(k) is not None for k in
                            ("cycle_s", "control_delay_s", "vc_ratio", "los", "max_queue_m"))
        except Exception as exc:
            row["error"] = str(exc)
            v34.kill()
        rows.append(row)
        payload = {"phase": "v1.00-sim-real", "runs": rows,
                   "ok_count": sum(1 for r in rows if r["ok"]), "total": len(rows)}
        ART.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok_count": sum(1 for r in rows if r["ok"]), "total": len(rows)}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
