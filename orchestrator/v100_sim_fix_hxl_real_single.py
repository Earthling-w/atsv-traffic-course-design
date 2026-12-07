# -*- coding: utf-8 -*-
"""v1.00-sim-fix: real HXL Synchro/SimTraffic run on persisted .syn via mature drivers."""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict

KIT_ROOT = Path(__file__).resolve().parent.parent
VENDOR = KIT_ROOT / "vendor_imported" / "synchro_studio"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from src.drivers.simtraffic_driver import SimTrafficDriver  # noqa: E402
from src.analytics import report_parser  # noqa: E402
from src.core import win32_core  # noqa: E402

CFG = str(VENDOR / "config" / "default_platform_config.json")
ATLAS = str(VENDOR / "config" / "ui_atlas_normalized.json")
SYN_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro"
REP = SYN_DIR / "reports" / "hxl_real"
OUT = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro_real_metrics.json"
ART = KIT_ROOT / "reports_v1_00_sim_fix" / "artifacts" / "synchro_real_run.json"


def main() -> int:
    REP.mkdir(parents=True, exist_ok=True)
    syns = sorted(SYN_DIR.glob("*.syn"))
    record: Dict[str, Any] = {
        "phase": "v1.00-sim-fix", "step": 2,
        "driver": "vendor_imported/synchro_studio/src/drivers",
        "syn_files": [str(p) for p in syns], "runs": [],
    }
    for syn in syns:
        sid = syn.stem
        t0 = time.time()
        row: Dict[str, Any] = {"scenario_id": sid, "syn": str(syn), "ok": False}
        try:
            drv = SynchroDriver(CFG, ATLAS)
            drv.ensure_launched()
            win32_core.send_hotkey(win32_core.VK_CONTROL, ord("O"), settle=0.8)
            dlg = 0
            deadline = time.time() + 10
            while time.time() < deadline:
                wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
                if wins:
                    dlg = int(wins[0]["hwnd"])
                    break
                time.sleep(0.25)
            row["open_dialog"] = bool(dlg)
            if dlg:
                win32_core.set_file_dialog_path(dlg, str(syn), confirm=True)
                time.sleep(2.0)
            row["optimize"] = drv.optimize("network")
            hcm = REP / ("%s__HCM6.txt" % sid)
            net = REP / ("%s__NETWORK.txt" % sid)
            row["hcm_export"] = drv.dual_native_export(str(hcm), hcm_version="HCM 6th")
            row["network_export"] = drv.export_entire_network_report(
                str(SYN_DIR / (sid + ".utdf.csv")), str(net), lock_cycle_sec=100 if sid.endswith("OPT") else 120)
            win32_core.kill_synchro_suite()
            time.sleep(2.0)
            sim = SimTrafficDriver(CFG, ATLAS)
            q = REP / ("%s__SIMTRAFFIC.txt" % sid)
            row["simtraffic"] = sim.record_and_export_reports(
                syn_path=str(syn), out_txt_path=str(q),
                report_names=["Queuing Information", "Arterial Report"],
                num_runs=3, timeout_sec=180.0)
            win32_core.kill_synchro_suite()
            parsed = {}
            if hcm.exists():
                parsed["synchro_hcm"] = report_parser.parse_intersection_report(
                    hcm.read_text(encoding="utf-8", errors="replace"), scenario_id=sid)
            if net.exists():
                parsed["synchro_network"] = report_parser.parse_network_arterial_report(
                    net.read_text(encoding="utf-8", errors="replace"), scenario_id=sid)
            if q.exists():
                parsed["simtraffic_queue"] = report_parser.parse_simtraffic_queuing_report(
                    q.read_text(encoding="utf-8", errors="replace"), scenario_id=sid)
            row["parsed"] = parsed
            row["ok"] = bool(parsed)
        except Exception as exc:
            row["error"] = str(exc)
            win32_core.kill_synchro_suite()
        row["elapsed_sec"] = round(time.time() - t0, 2)
        record["runs"].append(row)
        ART.parent.mkdir(parents=True, exist_ok=True)
        ART.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

    record["real_hxl_report_count"] = sum(1 for r in record["runs"] if r.get("ok"))
    record["conclusion"] = ("Only genuine HXL .syn scenarios with native reports are listed. "
                            "No archived experiment report is used." if record["real_hxl_report_count"] else
                            "No HXL native report was produced in this desktop session.")
    OUT.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"real_hxl_report_count": record["real_hxl_report_count"], "total_syn": len(syns)}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
