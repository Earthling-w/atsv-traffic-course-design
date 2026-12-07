# -*- coding: utf-8 -*-
"""v1.00-sim Step 1: Synchro 11 / SimTraffic real-machine corridor runs."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
VENDOR = KIT_ROOT / "vendor_imported" / "synchro_studio"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from src.utdf.utdf_studio import generate_arterial_corridor, write_utdf_crlf  # noqa: E402
from src.drivers.synchro_driver import SynchroDriver  # noqa: E402
from src.drivers.simtraffic_driver import SimTrafficDriver  # noqa: E402
from src.analytics import report_parser  # noqa: E402
from src.core import win32_core  # noqa: E402

CONFIG = str(VENDOR / "config" / "default_platform_config.json")
ATLAS = str(VENDOR / "config" / "ui_atlas_normalized.json")
PROJECT = KIT_ROOT / "projects" / "hxl_course_design_v1_00"
SYN_DIR = PROJECT / "synchro"
REPORT_DIR = SYN_DIR / "reports"
STATUS_PATH = KIT_ROOT / "reports_v1_00_sim" / "artifacts" / "step1_status.json"
METRICS_PATH = PROJECT / "synchro_real_metrics.json"

CORRIDORS = {
    "Xifeng_Rd": {"name": "Xifeng Rd.", "volume": 6526.6, "spacings": [350.0, 450.0, 400.0]},
    "Xibu_Dadao": {"name": "Xibu Dadao", "volume": 4929.2, "spacings": [400.0, 500.0, 350.0]},
}
TIMEPOINTS = {"Current_with_HXL": 0.85, "Year_5_with_HXL": 1.0}
SCHEMES = {"BASE": 120, "OPT": 100}


def _volumes(total: float) -> Dict[str, int]:
    return {
        "EBL": int(total * 0.09), "EBT": int(total * 0.34), "EBR": int(total * 0.07),
        "WBL": int(total * 0.09), "WBT": int(total * 0.34), "WBR": int(total * 0.07),
        "NBL": int(total * 0.02), "NBT": int(total * 0.03), "NBR": int(total * 0.01),
        "SBL": int(total * 0.02), "SBT": int(total * 0.03), "SBR": int(total * 0.01),
    }


def _augment_utdf(path: Path, corridor: str, timepoint: str, scheme: str, cycle: int) -> Path:
    """Add Synchro-friendly [Layout] and [Phases] sections while preserving strict BOM+CRLF."""
    raw = path.read_bytes()
    body = (raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw).decode("utf-8")
    body = body.replace("[Timing]\r\nTiming Plan Data", "[Phases]\r\nPhasing Data")
    body = body.replace("[Timing]\nTiming Plan Data", "[Phases]\nPhasing Data")
    layout = (
        "[Layout]\r\n"
        "Corridor Layout Settings\r\n"
        "RECORDNAME,DATA\r\n"
        "ScenarioName,%s_%s_%s\r\n"
        "Corridor,%s\r\n"
        "CycleLength,%d\r\n"
        "\r\n" % (corridor, timepoint, scheme, CORRIDORS[corridor]["name"], cycle)
    )
    # Place [Layout] immediately before [Nodes] so original section order stays valid.
    if "[Nodes]\r\n" in body:
        body = body.replace("[Nodes]\r\n", layout + "[Nodes]\r\n", 1)
    else:
        body = body.replace("[Nodes]\n", layout.replace("\r\n", "\n") + "[Nodes]\n", 1)

    # Promote the [Lanes] Volume records into a dedicated [Volume] section required by v1.00-sim.
    lines = body.splitlines()
    volume_rows = [ln for ln in lines if ln.startswith("Volume,")]
    if volume_rows:
        vol_section = ["[Volume]", "Volume Data",
                       "RECORDNAME,INTID,EBL,EBT,EBR,WBL,WBT,WBR,NBL,NBT,NBR,SBL,SBT,SBR"] + volume_rows + [""]
        out: List[str] = []
        inserted = False
        for ln in lines:
            if not inserted and ln.strip() == "[Timeplans]":
                out.extend(vol_section)
                inserted = True
            out.append(ln)
        if not inserted:
            out.extend(vol_section)
        body = "\r\n".join(out)
    write_utdf_crlf(str(path), body.splitlines())
    return path


def generate_utdfs() -> Dict[str, str]:
    SYN_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out: Dict[str, str] = {}
    for ckey, cfg in CORRIDORS.items():
        for tkey, scale in TIMEPOINTS.items():
            for skey, cycle in SCHEMES.items():
                sid = "%s__%s__%s" % (ckey, tkey, skey)
                path = SYN_DIR / ("%s.utdf.csv" % sid)
                offsets = [0, 25, 50, 75] if skey == "OPT" else [0, 0, 0, 0]
                generate_arterial_corridor(
                    output_path=str(path),
                    spacings_m=cfg["spacings"],
                    base_overrides={
                        "cycle": cycle,
                        "control_type": 0,
                        "volumes": _volumes(cfg["volume"] * scale),
                        "max_green": ({k: int(v * cycle / 100.0) for k, v in {
                            "D1": 15, "D2": 35, "D3": 12, "D4": 22,
                            "D5": 15, "D6": 35, "D7": 12, "D8": 22}.items()}),
                    },
                    per_node_overrides=[{"offset": o} for o in offsets],
                    network_name=sid,
                )
                _augment_utdf(path, ckey, tkey, skey, cycle)
                out[sid] = str(path)
    return out


def _terminate_synchro() -> None:
    try:
        from src.core.desktop_guard import terminate_whitelisted_process
        terminate_whitelisted_process("synchro11.exe")
    except Exception:
        pass


def _parse_scenario(sid: str, hcm_txt: Path, network_txt: Path, queue_txt: Path) -> Dict[str, Any]:
    hcm = hcm_txt.read_text(encoding="utf-8", errors="replace") if hcm_txt.exists() else ""
    net = network_txt.read_text(encoding="utf-8", errors="replace") if network_txt.exists() else ""
    q = queue_txt.read_text(encoding="utf-8", errors="replace") if queue_txt.exists() else ""
    return {
        "scenario_id": sid,
        "synchro_hcm": report_parser.parse_intersection_report(hcm, scenario_id=sid),
        "synchro_network": report_parser.parse_network_arterial_report(net, scenario_id=sid),
        "simtraffic_queue": report_parser.parse_simtraffic_queuing_report(q, scenario_id=sid),
    }


def run_synchro(utdfs: Dict[str, str]) -> Dict[str, Any]:
    syn_driver = SynchroDriver(CONFIG, ATLAS)
    sim_driver = SimTrafficDriver(CONFIG, ATLAS)
    statuses: List[Dict[str, Any]] = []
    parsed: Dict[str, Any] = {}
    for sid, utdf in sorted(utdfs.items()):
        t0 = time.time()
        rec: Dict[str, Any] = {"scenario_id": sid, "utdf": utdf, "ok": False}
        try:
            syn_path = SYN_DIR / ("%s.syn" % sid)
            cycle = SCHEMES[sid.split("__")[2]]
            conv = syn_driver.utdf_to_syn(utdf, str(syn_path), lock_cycle_sec=cycle)
            rec["utdf_to_syn"] = conv
            if conv.get("ok"):
                rec["optimize"] = syn_driver.optimize("splits")
                rec["optimize_offsets"] = syn_driver.optimize("offsets")
                hcm = REPORT_DIR / ("%s__hcm.txt" % sid)
                net = REPORT_DIR / ("%s__network.txt" % sid)
                rec["hcm_export"] = syn_driver.dual_native_export(str(hcm), hcm_version="HCM 6th")
                rec["network_export"] = syn_driver.export_entire_network_report(utdf, str(net), lock_cycle_sec=cycle)
            _terminate_synchro()
            if syn_path.exists() and syn_path.stat().st_size > 100:
                q = REPORT_DIR / ("%s__simtraffic.txt" % sid)
                rec["simtraffic"] = sim_driver.record_and_export_reports(
                    syn_path=str(syn_path),
                    out_txt_path=str(q),
                    report_names=["Queuing Information", "Arterial Report"],
                    num_runs=3,
                    timeout_sec=180.0,
                )
            _terminate_synchro()
            parsed[sid] = _parse_scenario(sid, REPORT_DIR / ("%s__hcm.txt" % sid),
                                          REPORT_DIR / ("%s__network.txt" % sid),
                                          REPORT_DIR / ("%s__simtraffic.txt" % sid))
            rec["ok"] = bool(rec.get("simtraffic", {}).get("ok") and hcm.exists() and net.exists())
        except Exception as exc:
            rec["error"] = str(exc)
            _terminate_synchro()
        rec["elapsed_sec"] = round(time.time() - t0, 2)
        statuses.append(rec)
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATUS_PATH.write_text(json.dumps(statuses, indent=2, ensure_ascii=False), encoding="utf-8")
    result = {"phase": "v1.00-sim", "step": 1, "statuses": statuses, "metrics": parsed,
              "ok_count": sum(1 for s in statuses if s["ok"]), "total": len(statuses)}
    METRICS_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.00-sim Synchro/SimTraffic runner")
    ap.add_argument("--generate-only", action="store_true")
    ap.add_argument("--run-only", action="store_true")
    args = ap.parse_args()
    utdfs = {} if args.run_only else generate_utdfs()
    if args.run_only:
        utdfs = {p.stem.replace(".utdf", ""): str(p) for p in sorted(SYN_DIR.glob("*.utdf.csv"))}
        utdfs = {k: v for k, v in utdfs.items() if "__" in k}
    res = {"generated_utdf": utdfs} if args.generate_only else run_synchro(utdfs)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
