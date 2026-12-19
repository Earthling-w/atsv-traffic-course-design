# -*- coding: utf-8 -*-
"""
ATSV v1.49 Week-3 real-VISSIM driver:
  build : copy the v1.48 zero-overlap native models into output/week3_vissim_v149/,
          apply calibrate_peak_saturation_inpx() (identical C=120 s signals: SG1 0..36 s,
          SG2 42..72 s, amber 3 s; identical 6,080.0 veh/h peak demand on 8 entries),
          prove OVERLAP_PASS_ZERO and redraw geometry proofs.
  run   : launch Vissim260.exe maximised, QuickMode (Ctrl+Q) + F5 (600 s) + Ctrl+S,
          prove FRESH_SIM_VERIFIED, extract network and F01-F05 KPIs and enforce
          verify_true_optimization_improvement() -> IMPROVEMENT_VERIFIED.
"""

import datetime
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.vissim_zero_overlap_builder_v147 import check_vissim_link_overlap  # noqa: E402
from scripts.vissim_native_schema_v147 import render_native_geometry_proof  # noqa: E402
from scripts.vissim_peak_saturation_v149 import (  # noqa: E402
    CYCLE_TIME_S,
    SG1_END_GREEN,
    SG1_END_RED,
    SG2_END_GREEN,
    SG2_END_RED,
    TOTAL_PEAK_DEMAND_VEH_H,
    calibrate_peak_saturation_inpx,
)
from scripts.vissim_signal_and_improvement_v148 import verify_true_optimization_improvement  # noqa: E402
from scripts.per_facility_kpi_and_report_v147 import extract_per_facility_fzp_kpis  # noqa: E402
from scripts.vissim_xml_and_kpi_v146 import verify_fresh_vissim_output  # noqa: E402
from scripts.week3_zero_overlap_v147 import VISSIM_EXE, launch_real_vissim_f5_v147  # noqa: E402

SRC_DIR = REPO_ROOT / "output" / "week3_vissim_v148"
OUT = REPO_ROOT / "output" / "week3_vissim_v149"
BUILD_MANIFEST = OUT / "ATSV_v149_Signal_BuildManifest.json"
RUN_MANIFEST = OUT / "ATSV_v149_Week3_RealVissim_Manifest.json"


def _signal_snapshot(inpx: Path):
    root = ET.parse(str(inpx)).getroot()
    out = {}
    for sc in root.findall("./signalControllers/signalController"):
        sgs = {}
        for sg in sc.findall(".//signalGroup"):
            no = sg.get("no")
            if no in ("1", "2"):
                sgs[no] = {
                    "name": sg.get("name"),
                    "endRed": sg.get("endRed"),
                    "endGreen": sg.get("endGreen"),
                    "amber": sg.get("amber"),
                }
        out[sc.get("no")] = {"name": sc.get("name"), "cycTm": sc.get("cycTm"), "offset": sc.get("offset"),
                             "sgs": sgs}
    speeds = {}
    for lk in root.findall("./links/link"):
        nm = lk.get("name", "")
        if nm.startswith(("F01_", "F02_")):
            speeds[lk.get("no")] = {"name": nm, "desSpeedFact": lk.get("desSpeedFact")}
    inputs = {}
    for vi in root.findall("./vehicleInputs/vehicleInput"):
        vols = [tv.get("volume") for tv in vi.findall(".//timeIntervalVehVolume")]
        inputs[vi.get("link")] = {"name": vi.get("name"), "volumes": vols}
    dev_attrs = sorted(k for k in root.attrib if k.lower().startswith("atsv"))
    return {"controllers": out, "speeds": speeds, "inputs": inputs, "dev_root_attrs": dev_attrs}


def build_models():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"version": "v1.49", "demand_veh_h": TOTAL_PEAK_DEMAND_VEH_H,
                "signal_plan": {"cycle_time_s": CYCLE_TIME_S, "sg1_green_s": SG1_END_GREEN - SG1_END_RED,
                                "sg2_green_s": SG2_END_GREEN - SG2_END_RED, "amber_s": 3},
                "scenarios": {}}
    snaps = {}
    for scen in ("Before", "After"):
        src = SRC_DIR / ("0662-DemoStudent-%s.inpx" % scen)
        dst = OUT / ("0662-DemoStudent-%s.inpx" % scen)
        shutil.copy2(str(src), str(dst))
        patch = calibrate_peak_saturation_inpx(dst, scen)
        gate = check_vissim_link_overlap(dst)
        proof = OUT / ("ATSV_v149_ZeroOverlap_Proof_%s.png" % scen)
        render_native_geometry_proof(
            dst, proof,
            "VISSIM 2026 Zero-Overlap Link Geometry - %s (6,080.00 veh/h, C=120 s identical signals)" % scen,
            scenario=scen)
        snaps[scen] = _signal_snapshot(dst)
        manifest["scenarios"][scen] = {
            "src_inpx": str(src), "inpx": str(dst), "patch": patch, "overlap_gate": gate,
            "proof_png": str(proof), "signal_snapshot": snaps[scen],
        }
        print(scen, "overlap:", gate["gate_status"], "scs:", patch["patched_scs"],
              "inputs:", patch["updated_inputs"], "demand:", patch["total_peak_demand_veh_h"],
              "cyc:", patch["cycle_time_s"], "sg1:", patch["sg1_green_s"], "sg2:", patch["sg2_green_s"])
    sig_b = snaps["Before"]["controllers"]
    sig_a = snaps["After"]["controllers"]
    manifest["identical_signal_plan_before_after"] = (sig_b == sig_a)
    manifest["all_signals_realistic"] = all(
        sc["cycTm"] == "120" and sc["sgs"]["1"]["endGreen"] == "36" and sc["sgs"]["1"]["endRed"] == "0"
        and sc["sgs"]["2"]["endGreen"] == "72" and sc["sgs"]["2"]["endRed"] == "42"
        and sc["sgs"]["1"]["amber"] == "3" and sc["sgs"]["2"]["amber"] == "3"
        for scen in ("Before", "After") for sc in snaps[scen]["controllers"].values())
    manifest["identical_demand_before_after"] = all(
        snaps["Before"]["inputs"] == snaps["After"]["inputs"] for _ in (0,))
    manifest["demand_total_check"] = round(sum(
        float(v["volumes"][0]) for v in snaps["Before"]["inputs"].values()), 2)
    manifest["overlap_gate_all"] = (
        "OVERLAP_PASS_ZERO"
        if all(manifest["scenarios"][s]["overlap_gate"]["gate_status"] == "OVERLAP_PASS_ZERO"
               for s in ("Before", "After")) else "OVERLAP_FAIL")
    manifest["dev_root_attrs_cleared"] = all(not snaps[s]["dev_root_attrs"] for s in ("Before", "After"))
    manifest["generated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    BUILD_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("identical_signal_plan_before_after", "all_signals_realistic",
                                                "identical_demand_before_after", "demand_total_check",
                                                "overlap_gate_all", "dev_root_attrs_cleared")}, indent=1))
    if manifest["overlap_gate_all"] != "OVERLAP_PASS_ZERO" or not manifest["identical_signal_plan_before_after"]:
        raise SystemExit(3)
    if not manifest["all_signals_realistic"] or abs(manifest["demand_total_check"] - TOTAL_PEAK_DEMAND_VEH_H) > 0.01:
        raise SystemExit(3)
    return manifest


def run_scenarios(only=None):
    build = json.loads(BUILD_MANIFEST.read_text(encoding="utf-8"))
    manifest = {}
    if RUN_MANIFEST.exists():
        try:
            manifest = json.loads(RUN_MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    manifest.setdefault("runs", {})
    manifest.setdefault("gates", {})
    manifest["version"] = "v1.49"
    manifest["build"] = build
    manifest["demand_veh_h"] = TOTAL_PEAK_DEMAND_VEH_H

    for scen in ("Before", "After"):
        if only and scen not in only:
            continue
        inpx = OUT / ("0662-DemoStudent-%s.inpx" % scen)
        shot = OUT / ("real_f5_%s.png" % scen)
        stem = "0662-DemoStudent-%s" % scen
        for old in list(OUT.glob(stem + "_*.fzp")) + list(OUT.glob(stem + "_*.err")) + \
                list(OUT.glob(stem + "*.inp0")) + list(OUT.glob(stem + "*.layx")):
            try:
                old.unlink()
            except OSError:
                pass
        rdir = OUT / (stem + ".results")
        if rdir.exists():
            shutil.rmtree(str(rdir), ignore_errors=True)
        res = launch_real_vissim_f5_v147(VISSIM_EXE, inpx, shot)
        res["post_run_overlap_gate"] = check_vissim_link_overlap(inpx)
        res["post_run_signal_snapshot"] = _signal_snapshot(inpx)
        manifest["runs"][scen] = res
        for fp in res.get("fzp_paths", []):
            p = Path(fp)
            if p.parent != OUT and p.exists():
                target = OUT / p.name
                if not target.exists() or target.stat().st_mtime < p.stat().st_mtime:
                    target.write_bytes(p.read_bytes())
        gate = verify_fresh_vissim_output(OUT, stem, float(res["launch_epoch"]), TOTAL_PEAK_DEMAND_VEH_H)
        manifest["gates"][scen] = gate
        print(scen, "run:", {k: res.get(k) for k in ("pid", "load_wait_s", "quickmode_sent", "f5_sent",
                                                       "ctrl_s_sent", "screenshot_captured", "f5_retries", "error")})
        print(scen, "gate:", gate.get("gate_status"), {k: (gate.get("kpis") or {}).get(k) for k in
              ("throughput_veh", "avg_delay_s", "avg_queue_m", "avg_travel_time_s", "avg_speed_kmh", "los")})

    gates = manifest["gates"]
    all_ok = all(gates.get(s, {}).get("gate_status") == "FRESH_SIM_VERIFIED" for s in ("Before", "After"))
    manifest["fresh_sim_gate"] = {
        "gate_status": "FRESH_SIM_VERIFIED" if all_ok else "STALE_OR_UNRUN_FAIL",
        "scenarios": {k: v.get("gate_status") for k, v in gates.items()},
    }
    per_fac = {}
    for scen in ("Before", "After"):
        g = gates.get(scen) or {}
        kpis = g.get("kpis") or {}
        fzp = kpis.get("source_file")
        if g.get("gate_status") == "FRESH_SIM_VERIFIED" and fzp and Path(fzp).exists():
            per_fac[scen] = extract_per_facility_fzp_kpis(Path(fzp))
        else:
            per_fac[scen] = None
    manifest["per_facility_kpis"] = per_fac

    if all_ok:
        net_b = dict(gates["Before"]["kpis"])
        net_a = dict(gates["After"]["kpis"])
        manifest["improvement_gate"] = verify_true_optimization_improvement(net_b, net_a)
        manifest["improvement_gate"]["net_before"] = {k: net_b.get(k) for k in (
            "throughput_veh", "avg_delay_s", "avg_queue_m", "avg_travel_time_s", "avg_speed_kmh", "los")}
        manifest["improvement_gate"]["net_after"] = {k: net_a.get(k) for k in (
            "throughput_veh", "avg_delay_s", "avg_queue_m", "avg_travel_time_s", "avg_speed_kmh", "los")}
        if per_fac.get("Before") and per_fac.get("After"):
            manifest["improvement_gate"]["facility_checks"] = {
                fid: {
                    "throughput_up": per_fac["After"][fid]["veh_count"] > per_fac["Before"][fid]["veh_count"],
                    "delay_down": per_fac["After"][fid]["avg_delay_s"] < per_fac["Before"][fid]["avg_delay_s"],
                    "queue_down": per_fac["After"][fid]["avg_queue_m"] < per_fac["Before"][fid]["avg_queue_m"],
                    "los_before": per_fac["Before"][fid]["los"],
                    "los_after": per_fac["After"][fid]["los"],
                } for fid in ("F01", "F02", "F03", "F04", "F05")}
    else:
        manifest["improvement_gate"] = {"gate_status": "NOT_EVALUATED", "failures": ["FRESH_SIM_GATE_FAIL"]}
    manifest["generated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    RUN_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest["improvement_gate"], indent=1, ensure_ascii=False))
    if not all_ok:
        raise SystemExit(2)
    if manifest["improvement_gate"]["gate_status"] != "IMPROVEMENT_VERIFIED":
        raise SystemExit(4)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "build":
        build_models()
    elif cmd == "run":
        run_scenarios(only=sys.argv[2:] or None)
    else:
        build_models()
        run_scenarios()
