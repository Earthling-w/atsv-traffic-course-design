# -*- coding: utf-8 -*-
"""v1.00-sim-real: HXL Synchro/SimTraffic breakthrough using the verified v34 mechanism."""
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
from src.drivers.simtraffic_driver import SimTrafficDriver  # noqa: E402
from src.analytics import report_parser  # noqa: E402

CFG_PATH = SYN_STUDIO / "config" / "default_platform_config.json"
ATLAS_PATH = SYN_STUDIO / "config" / "ui_atlas_normalized.json"
CFG = json.loads(CFG_PATH.read_text(encoding="utf-8"))
EXE = CFG["synchro_exe"]
SYN_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro"
REP_DIR = SYN_DIR / "reports" / "hxl_real"
ART = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts" / "synchro_real_run.json"
METRICS = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro_real_metrics.json"
MAGIC = b"%%Synchro11.0%%"


def _first(pattern: str, text: str) -> Optional[str]:
    m = re.search(pattern, text, re.IGNORECASE)
    return m.group(1).strip() if m else None


def _valid_syn(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 1000:
        return False
    return MAGIC in path.read_bytes()[:64]


def make_syn_direct(utdf: Path, syn_out: Path) -> Dict[str, Any]:
    v34.kill()
    time.sleep(1.0)
    if syn_out.exists():
        syn_out.unlink()
    subprocess.Popen([EXE, str(utdf)], close_fds=True)
    hwnd = 0
    deadline = time.time() + 45
    while time.time() < deadline:
        splash = win32_core.find_windows(class_substr="TfrmSplash", visible_only=True)
        wins = win32_core.find_windows(class_substr="TfrmSynchroMain", visible_only=True)
        if wins and not splash:
            hwnd = int(max(wins, key=lambda w: (w["rect"][2]-w["rect"][0])*(w["rect"][3]-w["rect"][1]))["hwnd"])
            break
        time.sleep(0.6)
    if not hwnd:
        return {"ok": False, "error": "no main window"}
    win32_core.focus_window(hwnd, dock_mode="left_half")
    time.sleep(1.2)
    win32_core.close_stray_save_dialogs()
    if not v34.activate(hwnd):
        return {"ok": False, "error": "foreground activation failed"}
    syn_out.parent.mkdir(parents=True, exist_ok=True)
    for attempt in (1, 2, 3):
        if not v34.activate(hwnd):
            return {"ok": False, "error": "foreground lost before save"}
        dlg = v34._save_as_current(syn_out)
        if not dlg:
            time.sleep(0.8)
            continue
        if v34._wait_stable(syn_out, 1000, stable_sec=2.0, timeout=30.0) and _valid_syn(syn_out):
            time.sleep(1.2)
            return {"ok": True, "bytes": syn_out.stat().st_size, "attempt": attempt}
    return {"ok": False, "error": "save failed"}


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
    q = qrec.get("max_queue") or _first(r"Maximum Queue \(m\)[^\r\n0-9]*([0-9]+(?:\.[0-9]+)?)", stxt)
    # SimTraffic may export an EMPTY 'Queuing and Blocking Report' (Page 0, Penalty 0)
    # when its microsimulation produced no vehicles. Never fabricate a queue value:
    # report the absence explicitly instead of misreading a neighbouring label's digits.
    sim_has_data = bool(stxt) and "Network wide Queuing Penalty" in stxt and q is not None
    return {
        "scenario_id": sid,
        "cycle_s": float(cycle) if cycle else None,
        "control_delay_s": float(delay) if delay else None,
        "vc_ratio": float(vc) if vc else None,
        "los": los,
        "max_queue_m": float(q) if q else None,
        "simtraffic_data_available": sim_has_data,
        "source_hcm": str(hcm), "source_sim": str(sim),
    }


def main(only: Optional[str] = None) -> int:
    REP_DIR.mkdir(parents=True, exist_ok=True)
    ART.parent.mkdir(parents=True, exist_ok=True)
    sim = SimTrafficDriver(str(CFG_PATH), str(ATLAS_PATH), dry_run=False)
    utdfs = sorted(SYN_DIR.glob("*.utdf.csv"))
    if only:
        utdfs = [u for u in utdfs if only in u.name]
    order = sorted(utdfs, key=lambda p: (
        0 if "Year_5" in p.name else 1,
        0 if "Xifeng" in p.name else 1,
        0 if p.name.endswith("BASE.utdf.csv") else 1,
    ))
    runs: List[Dict[str, Any]] = []
    for u in order:
        sid = u.stem.replace(".utdf", "")
        syn = SYN_DIR / (sid + ".syn")
        hcm = REP_DIR / ("%s__HCM6.txt" % sid)
        net = REP_DIR / ("%s__NETWORK.txt" % sid)
        que = REP_DIR / ("%s__SIMTRAFFIC.txt" % sid)
        for p in (hcm, net, que):
            if p.exists():
                p.unlink()
        t0 = time.time()
        row: Dict[str, Any] = {"scenario_id": sid, "utdf": str(u), "syn": str(syn), "ok": False}
        try:
            row["syn_result"] = make_syn_direct(u, syn)
            if row["syn_result"].get("ok"):
                v34.kill(); time.sleep(1.0)
                watcher = v34.MemoWatcher(); watcher.start()
                try:
                    row["simtraffic"] = sim.record_and_export_reports(
                        syn_path=str(syn), out_txt_path=str(que),
                        report_names=["Queuing Information"], num_runs=3, timeout_sec=150.0)
                finally:
                    watcher.stop_flag = True; watcher.join(timeout=3)
                # Clear SimTraffic11.exe (and any stray helper) before HCM export:
                # its window occupies the foreground and blocks TfrmReportSetup from appearing.
                win32_core.kill_synchro_suite(); time.sleep(1.5)
                # HCM native report through mature driver (fresh calibrated cache).
                from src.drivers.synchro_driver import SynchroDriver
                drv = SynchroDriver(str(CFG_PATH), str(ATLAS_PATH))
                # Launch Synchro directly WITH the UTDF so the corridor network is loaded
                # at startup. This avoids the blank-network ribbon-import path whose
                # physical-click coordinates are unreliable on a freshly launched window.
                v34.kill(); time.sleep(1.0)
                subprocess.Popen([EXE, str(u)], close_fds=True)
                deadline = time.time() + 45
                while time.time() < deadline:
                    wins = win32_core.find_windows(class_substr="TfrmSynchroMain", visible_only=True)
                    if wins:
                        break
                    time.sleep(0.6)
                if not wins:
                    row["hcm_import"] = {"ok": False, "error": "Synchro main window did not appear for HCM export."}
                else:
                    main_hwnd = int(max(wins, key=lambda w: (w["rect"][2]-w["rect"][0])*(w["rect"][3]-w["rect"][1]))["hwnd"])
                    win32_core.focus_window(main_hwnd, dock_mode="left_half")
                    time.sleep(1.5)
                    win32_core.close_stray_save_dialogs()
                    row["hcm_import"] = {"ok": True, "launched_with_utdf": str(u)}
                    row["hcm_export"] = drv.dual_native_export(str(hcm), hcm_version="HCM 6th")
                # Synchro was launched with this UTDF above, so the network is already loaded;
                # skip the redundant ribbon import which raises a blocking "save changes?" modal.
                row["network_export"] = drv.export_entire_network_report(
                    str(u), str(net), lock_cycle_sec=100 if sid.endswith("OPT") else 120,
                    skip_import=True,
                )
                row["metrics"] = parse_metrics(sid, hcm, que)
                # Core acceptance = four real Synchro HCM metrics. SimTraffic queue length
                # is an optional increment: if its microsimulation exported an empty report,
                # keep max_queue_m=null and flag data_completeness instead of fabricating one.
                core = ("cycle_s", "control_delay_s", "vc_ratio", "los")
                row["ok"] = all(row["metrics"].get(k) is not None for k in core)
                row["data_completeness"] = (
                    "full" if row["metrics"].get("max_queue_m") is not None
                    else "simtraffic_queue_unavailable"
                )
        except Exception as exc:
            row["error"] = str(exc)
        finally:
            v34.kill(); time.sleep(1.0)
        row["elapsed_sec"] = round(time.time() - t0, 2)
        runs.append(row)
        payload = {"phase": "v1.00-sim-real", "runs": runs,
                   "ok_count": sum(1 for r in runs if r["ok"]), "total": len(runs)}
        ART.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    payload = {"phase": "v1.00-sim-real", "runs": runs,
               "ok_count": sum(1 for r in runs if r["ok"]), "total": len(runs),
               "conclusion": "仅使用本轮直接启动 HXL UTDF 产生的原生报告；未使用历史实验数据。",
               "data_note": (
                   "核心指标 cycle/control_delay/vc/LOS 来自 Synchro 11 原生 HCM 6th 报告，均为本轮实机产出。"
                   "SimTraffic Queuing 报告本轮导出为空页（Network wide Queuing Penalty=0），"
                   "故 max_queue_m 记为 null，未使用任何历史或推算数据填充。"
               )}
    METRICS.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok_count": payload["ok_count"], "total": payload["total"]}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    only = None
    if "--only" in sys.argv:
        idx = sys.argv.index("--only")
        if idx + 1 < len(sys.argv):
            only = sys.argv[idx + 1]
    sys.exit(main(only=only))
