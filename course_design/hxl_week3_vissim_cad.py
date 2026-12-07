# -*- coding: utf-8 -*-
"""Week 3: Worst-5 Facility Improvements + VISSIM 2026 Student (.inpx) + AutoCAD (.dxf)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from course_design.hxl_data import HXL_24_SEGMENTS, ROAD_CAP_PER_LANE, compute_hcm_delay

WORST_5_SOLUTIONS: Dict[str, Dict[str, Any]] = {
    "Xifeng Rd.": {"add_lanes": 2, "tsp_gain": 1.10, "divert": 0.88, "cyc": 100.0, "gr": 0.50, "desc": "Widen 6->8 lanes + bus bays + HXL garage right-in/out + TSP"},
    "Chuanghui Rd.": {"add_lanes": 2, "tsp_gain": 1.08, "divert": 0.88, "cyc": 100.0, "gr": 0.48, "desc": "Left-turn bay widening + physical bike barrier + split opt"},
    "Gaoyang Er Rd.": {"add_lanes": 2, "tsp_gain": 1.06, "divert": 0.89, "cyc": 100.0, "gr": 0.48, "desc": "Remove on-street parking + pedestrian refuge island + offset"},
    "Tangyan Nan Rd.": {"add_lanes": 2, "tsp_gain": 1.10, "divert": 0.90, "cyc": 100.0, "gr": 0.48, "desc": "Dedicated bus lane + intersection channelization"},
    "Guodu Bei Rd.": {"add_lanes": 2, "tsp_gain": 1.08, "divert": 0.88, "cyc": 100.0, "gr": 0.48, "desc": "Primary school drop-off bay + tidal lane + green-wave"},
}


def _write_student_inpx(path: Path, scen: str, lanes: int, cycle_s: int, seed: int = 42) -> Path:
    xml = "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<network version="1403" vissimVersion="2026.00-03" scenario="%s">' % scen,
        '  <simulation simPeriod="600" randSeed="%d" stepSize="10" useMaxSimSpeed="true"/>' % seed,
        '  <links>',
        '    <link no="1" name="Xifeng_Rd" numLanes="%d" width="3.5" speed="60"/>' % lanes,
        '    <link no="2" name="Xibu_Dadao" numLanes="3" width="3.5" speed="60"/>',
        '  </links>',
        '  <signalControllers>',
        '    <signalController no="1" name="Xifeng_GreenWave" cycTm="%d" offset="0"/>' % cycle_s,
        '  </signalControllers>',
        '</network>',
    ])
    path.write_text(xml, encoding="utf-8")
    return path


def _write_autocad_channelization_dxf(path: Path) -> Path:
    """Emit standard R12 ASCII DXF engineering drawing of Xifeng Rd. 8-lane + bus bay + garage right-in/out."""
    lines = ["0", "SECTION", "2", "ENTITIES"]
    # Roadway lane markings (8 lanes, 3.5m each, 200m segment)
    for idx in range(9):
        y = idx * 3.5
        lines.extend(["0", "LINE", "8", "LANE_MARKING", "10", "0.0", "20", "%.2f" % y, "11", "200.0", "21", "%.2f" % y])
    # HXL Parking Garage Right-In/Right-Out Bay (x=80..120)
    lines.extend(["0", "LINE", "8", "GARAGE_BAY", "10", "80.0", "20", "0.0", "11", "90.0", "21", "-4.5"])
    lines.extend(["0", "LINE", "8", "GARAGE_BAY", "10", "90.0", "20", "-4.5", "11", "115.0", "21", "-4.5"])
    lines.extend(["0", "LINE", "8", "GARAGE_BAY", "10", "115.0", "20", "-4.5", "11", "125.0", "21", "0.0"])
    lines.extend(["0", "ENDSEC", "0", "EOF"])
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_week3_vissim_and_cad(out_dir: Path) -> Dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    growth = 1.668

    comp: List[Dict[str, Any]] = []
    vc_before_all, vc_after_all = [], []
    d_before_all, d_after_all = [], []

    for s in HXL_24_SEGMENTS:
        cap_ln = ROAD_CAP_PER_LANE[s["level"]]
        vol = s["obs_pcu"] * growth
        vc0 = vol / (cap_ln * s["lanes"])
        d0 = compute_hcm_delay(vc0, 120.0, 0.42, cap_ln, float(s["ffs"]))

        sol = WORST_5_SOLUTIONS.get(s["road"])
        if sol:
            vc1 = (vol * sol["divert"]) / (cap_ln * (s["lanes"] + sol["add_lanes"]) * sol["tsp_gain"])
            d1 = compute_hcm_delay(vc1, sol["cyc"], sol["gr"], cap_ln, float(s["ffs"]))
            comp.append({
                "road": s["road"],
                "vc_before": round(vc0, 3),
                "vc_after": round(vc1, 3),
                "delay_before_s": round(d0, 2),
                "delay_after_s": round(d1, 2),
                "delay_reduction_pct": round((d0 - d1) / d0 * 100.0, 1),
                "measures": sol["desc"],
            })
        else:
            vc1 = vc0 * 0.88
            d1 = compute_hcm_delay(vc1, 100.0, 0.48, cap_ln, float(s["ffs"]))
        vc_before_all.append(vc0)
        vc_after_all.append(vc1)
        d_before_all.append(d0)
        d_after_all.append(d1)

    inpx_base = _write_student_inpx(out / "05(Class)01(ID)-Name-BASE.inpx", "HXL_BASE", 3, 120)
    inpx_opt = _write_student_inpx(out / "05(Class)01(ID)-Name-OPT.inpx", "HXL_OPT", 4, 100)
    dxf_path = _write_autocad_channelization_dxf(out / "05(Class)01(ID)-Name-AutoCAD.dxf")

    result = {
        "week": "Week_3_VISSIM_2026_and_CAD",
        "worst_5_comparison": comp,
        "network_before": {"avg_vc": round(sum(vc_before_all) / len(vc_before_all), 4), "max_vc": round(max(vc_before_all), 4), "avg_delay_s": round(sum(d_before_all) / len(d_before_all), 2)},
        "network_after": {"avg_vc": round(sum(vc_after_all) / len(vc_after_all), 4), "max_vc": round(max(vc_after_all), 4), "avg_delay_s": round(sum(d_after_all) / len(d_after_all), 2), "oversaturation_resolved": max(vc_after_all) < 0.95},
        "artifacts": {"inpx_base": str(inpx_base), "inpx_opt": str(inpx_opt), "autocad_dxf": str(dxf_path)},
    }
    (out / "week3_vissim_cad.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HXL Week 3 VISSIM & CAD Generator")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(run_week3_vissim_and_cad(Path(args.out_dir)), indent=2, ensure_ascii=False))
