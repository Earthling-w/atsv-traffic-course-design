# -*- coding: utf-8 -*-
"""ATSV v1.55 3-stage precision pipeline: paired ablation, 300-DPI charts,
R2000 drawings synced to S2, and clean submission packages.

Stages (matched seeds 42/77/108):
  S0 = Baseline geometry + C=120 s fixed-time signals (v1.53 Before, read-only)
  S1 = Geometry redesign only + C=120 s signals (v1.53 After, read-only)
  S2 = S1 geometry + Webster C=80 s split + two-way green wave 0/40/0 s (v1.55 real GUI runs)

Python 3.8.10 compatible.
"""
from __future__ import print_function

import datetime
import json
import math
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.precision_ablation_v155 import (
    compute_3stage_ablation,
    extract_fzp_time_series_60s,
    los_from_delay,
    render_3stage_kpi_chart,
    render_greenwave_and_timeseries_chart,
)
from scripts.cad_r2000_engine_v153 import generate_all_10_r2000_drawings, repack_drawings_zip
from scripts.independent_audit_v152 import audit_drawings_zip

V153 = REPO_ROOT / "output" / "week3_vissim_v153"
OUT = REPO_ROOT / "output" / "week3_vissim_v155"
SEEDS = (42, 77, 108)
FAC_IDS = ("F01", "F02", "F03", "F04", "F05")
METRICS = ("veh_count", "avg_delay_s", "avg_queue_m", "avg_tt_s", "avg_speed_kmh")
SIGNAL_SPEC = {
    "cycle_s": 80,
    "sg1_green_s": 44,          # main road 0..44 s (g/C = 0.550)
    "sg2_start_s": 49,          # cross street 49..75 s (g/C = 0.325), 3 s amber + 2 s all-red
    "sg2_green_s": 26,
    "amber_s": 3,
    "offsets_s": {"1": 0, "2": 40, "3": 0},
    "green_wave_speed_kmh": 42.0,
    "corridor_bandwidth_s": 24.0,
}


def _sumstats(vals: List[float]) -> Dict[str, float]:
    n = len(vals)
    mean = sum(vals) / float(n)
    if n > 1:
        sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / float(n - 1))
    else:
        sd = 0.0
    return {"mean": round(mean, 4), "sd": round(sd, 4), "min": round(min(vals), 4), "max": round(max(vals), 4)}


def _net_map(net: Dict[str, Any]) -> Dict[str, float]:
    return {
        "veh_count": float(net["throughput_veh"]),
        "avg_delay_s": float(net["avg_delay_s"]),
        "avg_queue_m": float(net["avg_queue_m"]),
        "avg_tt_s": float(net["avg_travel_time_s"]),
        "avg_speed_kmh": float(net["avg_speed_kmh"]),
    }


def _fac_map(fac: Dict[str, Any]) -> Dict[str, float]:
    return {m: float(fac[m]) for m in METRICS}


def load_stage_seeds() -> Dict[str, Dict[int, Dict[str, Any]]]:
    stages = {"S0": {}, "S1": {}, "S2": {}}
    for s in SEEDS:
        d153 = json.loads((V153 / "vissim_multiseed" / ("seed_%d" % s) /
                           ("ATSV_v153_seed%d_KPI.json" % s)).read_text(encoding="utf-8"))
        stages["S0"][s] = {
            "network": _net_map(d153["network_before"]),
            "per_facility": {f: _fac_map(d153["per_facility"]["Before"][f]) for f in FAC_IDS},
        }
        stages["S1"][s] = {
            "network": _net_map(d153["network_after"]),
            "per_facility": {f: _fac_map(d153["per_facility"]["After"][f]) for f in FAC_IDS},
        }
        d155 = json.loads((OUT / "vissim_multiseed" / ("seed_%d" % s) /
                           ("ATSV_v155_S2_seed%d_KPI.json" % s)).read_text(encoding="utf-8"))
        stages["S2"][s] = {
            "network": _net_map(d155["network_after"]),
            "per_facility": {f: _fac_map(d155["per_facility"]["After"][f]) for f in FAC_IDS},
        }
    return stages


def stage_summary(stage_seeds: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
    """3-seed mean/SD/min/max summary compatible with v1.53 MultiSeed KPI shape."""
    out_net = {}
    for m in METRICS:
        out_net[m] = _sumstats([stage_seeds[s]["network"][m] for s in SEEDS])
    per = {}
    for f in FAC_IDS:
        per[f] = {m: _sumstats([stage_seeds[s]["per_facility"][f][m] for s in SEEDS]) for m in METRICS}
        per[f]["los"] = los_from_delay(per[f]["avg_delay_s"]["mean"])
    return {"network": out_net, "per_facility": per}


def build_clean_vissim_zip_v155(before_inpx: Path, after_inpx: Path, out_zip: Path) -> Dict[str, Any]:
    """Clean 3-entry VISSIM package: S0 Before + S2 After + README, zero *.mer files."""
    readme = (
        "Chang'an University - Week 3 Traffic Design VISSIM 2026 Models\n"
        "Student: Wang Demo (2024000062) | Class: 2024000106\n"
        "Files:\n"
        "  - 0662-DemoStudent-Before.inpx : Baseline motorized network S0 (F01-F05, 6,080.00 veh/h, C=120 s fixed-time)\n"
        "  - 0662-DemoStudent-After.inpx  : Optimized motorized network S2 (identical 6,080.00 veh/h geometry S1;\n"
        "                                  C=80 s Webster split: SG1 0-44 s g/C=0.550, SG2 49-75 s g/C=0.325, 3 s amber,\n"
        "                                  two-way green-wave offsets 0/40/0 s along F03-F04-F05 at 350 m spacing)\n"
        "Note: *.mer files excluded per course submission guidelines.\n"
    )
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(out_zip), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(str(before_inpx), arcname="0662-DemoStudent-Before.inpx")
        zf.write(str(after_inpx), arcname="0662-DemoStudent-After.inpx")
        zf.writestr("00_README.txt", readme)
    with zipfile.ZipFile(str(out_zip), "r") as zf:
        names = zf.namelist()
        assert zf.testzip() is None
        assert not any(n.lower().endswith(".mer") for n in names)
        assert len(names) == 3
    return {"out_zip": str(out_zip), "entries": names, "mer_count": 0}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    stages = load_stage_seeds()
    ablation = compute_3stage_ablation(stages["S0"], stages["S1"], stages["S2"])
    if ablation["gate_status"] != "V155_3STAGE_OPT_PASS":
        raise SystemExit("3-stage ablation gate failed: %s" % ablation["gate_status"])
    (OUT / "ATSV_v155_3Stage_Ablation.json").write_text(
        json.dumps(ablation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summaries = {k: stage_summary(stages[k]) for k in ("S0", "S1", "S2")}
    multiseed = {
        "version": "v1.55",
        "seeds": list(SEEDS),
        "stages": {
            "S0": {"label": "Baseline geometry + C=120 s signals", **summaries["S0"]},
            "S1": {"label": "Geometry redesign only + C=120 s signals", **summaries["S1"]},
            "S2": {"label": "Geometry + Webster C=80 s split + two-way green wave", **summaries["S2"]},
        },
        "gate_status": ablation["gate_status"],
    }
    (OUT / "ATSV_v155_MultiSeed_KPI.json").write_text(
        json.dumps(multiseed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Single-source KPI JSON for the CAD engine (Before = S0, After = S2) + report
    def _kpi_fac(stage_key: str) -> Dict[str, Any]:
        out = {}
        for f in FAC_IDS:
            row = summaries[stage_key]["per_facility"][f]
            out[f] = {
                "veh_count": int(round(row["veh_count"]["mean"])),
                "veh_count_mean": round(row["veh_count"]["mean"], 2),
                "avg_delay_s": round(row["avg_delay_s"]["mean"], 2),
                "avg_queue_m": round(row["avg_queue_m"]["mean"], 2),
                "avg_tt_s": round(row["avg_tt_s"]["mean"], 2),
                "avg_speed_kmh": round(row["avg_speed_kmh"]["mean"], 2),
                "los": row["los"],
            }
        return out

    def _kpi_net(stage_key: str) -> Dict[str, Any]:
        r = summaries[stage_key]["network"]
        return {
            "throughput_veh": int(round(r["veh_count"]["mean"])),
            "throughput_mean": round(r["veh_count"]["mean"], 2),
            "avg_delay_s": round(r["avg_delay_s"]["mean"], 2),
            "avg_queue_m": round(r["avg_queue_m"]["mean"], 2),
            "avg_travel_time_s": round(r["avg_tt_s"]["mean"], 2),
            "avg_speed_kmh": round(r["avg_speed_kmh"]["mean"], 2),
            "los": los_from_delay(r["avg_delay_s"]["mean"]),
        }

    kpi_doc = {
        "version": "v1.55",
        "signal_plan": SIGNAL_SPEC,
        "demand_veh_h": 6080.0,
        "network_before": _kpi_net("S0"),
        "network_after": _kpi_net("S2"),
        "per_facility": {"Before": _kpi_fac("S0"), "After": _kpi_fac("S2")},
        "three_stage_summary": summaries,
        "ablation_gate": ablation["gate_status"],
        "provenance": {
            "kpi_source": "3-seed (42/77/108) matched-seed real VISSIM 2026 .fzp trajectories",
            "S0_S1_source": "v1.53 real GUI runs (read-only reuse)",
            "S2_source": "v1.55 real GUI runs of C=80 s green-wave model",
        },
    }
    kpi_path = OUT / "ATSV_v155_Week3_KPI.json"
    kpi_path.write_text(json.dumps(kpi_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("ablation:", ablation["gate_status"], "net delay S0/S1/S2:",
          ablation["network"]["avg_delay_s"]["s0_mean"],
          ablation["network"]["avg_delay_s"]["s1_mean"],
          ablation["network"]["avg_delay_s"]["s2_mean"])

    # ---- 300-DPI charts ----
    chart_dir = OUT / "charts_300dpi"
    chart1 = render_3stage_kpi_chart(ablation, chart_dir / "ATSV_v155_3Stage_KPI_ErrorBars.png")
    ts_s0 = extract_fzp_time_series_60s(V153 / "vissim_multiseed" / "seed_42" / "0662-DemoStudent-Before_001.fzp")
    ts_s1 = extract_fzp_time_series_60s(V153 / "vissim_multiseed" / "seed_42" / "0662-DemoStudent-After_001.fzp")
    ts_s2 = extract_fzp_time_series_60s(OUT / "vissim_multiseed" / "seed_42" / "0662-DemoStudent-After_001.fzp")
    (OUT / "ATSV_v155_TimeSeries_60s.json").write_text(
        json.dumps({"S0": ts_s0, "S1": ts_s1, "S2": ts_s2}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    chart2 = render_greenwave_and_timeseries_chart(ts_s0, ts_s1, ts_s2, chart_dir / "ATSV_v155_GreenWave_And_TimeSeries.png")
    print("charts:", chart1.name, chart2.name)

    # ---- 10 R2000 CAD drawings (After subtitles = S2 3-seed means) ----
    draw_root = OUT / "drawings_10"
    if draw_root.exists():
        shutil.rmtree(str(draw_root))
    stats = generate_all_10_r2000_drawings(draw_root, kpi_path)
    (OUT / "ATSV_v155_r2000_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    draw_zip = OUT / "0662-DemoStudent-Drawings.zip"
    n_entries = repack_drawings_zip(draw_root, draw_zip)
    daudit = audit_drawings_zip(draw_zip)
    (OUT / "ATSV_v155_drawings_audit.json").write_text(
        json.dumps(daudit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not daudit.get("dxf_pass") or daudit.get("total_dxf_issues") != 0:
        raise SystemExit("DXF audit failed: %s" % daudit.get("total_dxf_issues"))
    print("drawings:", stats["gate_status"], "zip entries:", n_entries, "dxf issues:", daudit["total_dxf_issues"])

    # ---- Clean VISSIM package (S0 Before + S2 After) ----
    vz = build_clean_vissim_zip_v155(OUT / "0662-DemoStudent-Before.inpx",
                                     OUT / "0662-DemoStudent-After.inpx",
                                     OUT / "0662-DemoStudent-VISSIM.zip")
    print("vissim zip:", vz["entries"])


if __name__ == "__main__":
    main()
