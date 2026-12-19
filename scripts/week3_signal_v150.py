# -*- coding: utf-8 -*-
"""
ATSV v1.50 Week-3 real-VISSIM driver (1-to-1 CAD aligned, 5/5 facility improvement gate):
  build : copy v1.49 Before/After native models into output/week3_vissim_v150/,
          call upgrade_after_inpx_1to1_cad_aligned() on After.inpx (F01 2 lanes, F04 4 lanes,
          F05 3 lanes, F02/F03 3 lanes, C=120 s & 6,080.00 veh/h identical), then
          re-anchor every connector lane reference / polyline, signal head and queue counter
          to the upgraded geometry so the model loads cleanly in VISSIM 2026.
  run   : launch Vissim260.exe maximised, QuickMode (Ctrl+Q) + F5 (600 s) + Ctrl+S,
          prove FRESH_SIM_VERIFIED, extract network and F01-F05 KPIs, enforce
          IMPROVEMENT_VERIFIED (network) AND ALL_5_FACILITIES_IMPROVED (5/5 facilities).
"""

import datetime
import json
import math
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Tuple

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
)
from scripts.vissim_signal_and_improvement_v148 import verify_true_optimization_improvement  # noqa: E402
from scripts.vissim_1to1_cad_aligned_v150 import (  # noqa: E402
    AFTER_LANES_BY_LINK,
    upgrade_after_inpx_1to1_cad_aligned,
    verify_all_5_facilities_improved,
)
from scripts.per_facility_kpi_and_report_v147 import extract_per_facility_fzp_kpis  # noqa: E402
from scripts.vissim_xml_and_kpi_v146 import verify_fresh_vissim_output  # noqa: E402
from scripts.week3_zero_overlap_v147 import VISSIM_EXE, launch_real_vissim_f5_v147  # noqa: E402

SRC_DIR = REPO_ROOT / "output" / "week3_vissim_v149"
OUT = REPO_ROOT / "output" / "week3_vissim_v150"
BUILD_MANIFEST = OUT / "ATSV_v150_Signal_BuildManifest.json"
RUN_MANIFEST = OUT / "ATSV_v150_Week3_RealVissim_Manifest.json"


# ---------------------------------------------------------------------------
# geometry helpers
# ---------------------------------------------------------------------------
def _link_pts(lk: ET.Element) -> List[Tuple[float, float]]:
    pts = lk.findall(".//linkPolyPoint")
    if not pts:
        pts = lk.findall(".//point3D")
    return [(float(p.attrib["x"]), float(p.attrib["y"])) for p in pts]


def _polyline_length(pts: List[Tuple[float, float]]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _point_at(pts: List[Tuple[float, float]], pos: float) -> Tuple[float, float]:
    if pos <= 0.0:
        return pts[0]
    rem = pos
    for i in range(len(pts) - 1):
        seg = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if seg <= 1e-9:
            continue
        if rem <= seg + 1e-9:
            t = max(0.0, min(1.0, rem / seg))
            return (pts[i][0] + t * (pts[i + 1][0] - pts[i][0]), pts[i][1] + t * (pts[i + 1][1] - pts[i][1]))
        rem -= seg
    return pts[-1]


def _normal_link_snapshot(root: ET.Element) -> Dict[str, Dict[str, Any]]:
    snap = {}
    for lk in root.findall("./links/link"):
        if lk.find("fromLinkEndPt") is not None:
            continue
        pts = _link_pts(lk)
        snap[lk.attrib["no"]] = {
            "name": lk.attrib.get("name", ""),
            "pts": pts,
            "length": _polyline_length(pts),
            "n_lanes": len(lk.findall("./lanes/lane")),
        }
    return snap


def _map_pos(old_pos: float, old_len: float, new_len: float) -> float:
    """Keep the reference at the same offset from the link end (connectors / stop lines / counters)."""
    offset = old_len - old_pos
    if abs(offset) <= 1e-6:
        return new_len
    if offset < 0.0:
        return max(0.0, min(new_len, old_pos))
    return max(0.0, min(new_len, new_len - offset))


def _connector_lane_groups(n_from: int, n_to: int) -> List[Tuple[List[int], List[int]]]:
    """VISSIM connector lane groups: one connector lane per lane of the narrower side, 1-to-1.

    VISSIM 2026 enforces that every connector lane has exactly one from-lane and one to-lane and
    that connector lanes never share a from-lane or a to-lane.  When the two links differ in lane
    count the connector therefore carries min(n_from, n_to) lanes; the surplus lane on the wider
    link terminates / starts as a standard VISSIM lane drop / lane addition via in-link lane changes.
    """
    m = min(n_from, n_to)
    return [([i], [i]) for i in range(1, m + 1)]


def align_references_after_upgrade(after_inpx: Path, old_snapshot: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Re-anchor connectors, signal heads and queue counters to the upgraded 1-to-1 link geometry."""
    tree = ET.parse(str(after_inpx))
    root = tree.getroot()
    new_snap = _normal_link_snapshot(root)

    def mapped_pos(link_no: str, old_pos: float) -> float:
        return _map_pos(old_pos, old_snapshot[link_no]["length"], new_snap[link_no]["length"])

    # ---- 1. connectors: positions, lane references, 3-point centerline polyline ----
    conn_fixed = 0
    conn_lane_rows = 0
    for lk in root.findall("./links/link"):
        fl_el = lk.find("fromLinkEndPt")
        if fl_el is None:
            continue
        tl_el = lk.find("toLinkEndPt")
        fno, tno = fl_el.attrib["link"], tl_el.attrib["link"]
        f_new_pos = mapped_pos(fno, float(fl_el.attrib["pos"]))
        t_new_pos = mapped_pos(tno, float(tl_el.attrib["pos"]))
        fl_el.set("pos", "{:.3f}".format(f_new_pos))
        tl_el.set("pos", "{:.3f}".format(t_new_pos))

        n_f = new_snap[fno]["n_lanes"]
        n_t = new_snap[tno]["n_lanes"]
        groups = _connector_lane_groups(n_f, n_t)
        lanes_el = lk.find("lanes")
        lanes_el.clear()
        for f_lanes, t_lanes in groups:
            lane_el = ET.SubElement(lanes_el, "lane", {"markingType": "1"})
            fls = ET.SubElement(lane_el, "fromLanes")
            for fi in f_lanes:
                ET.SubElement(fls, "objectRef", {"key": "{} {}".format(fno, fi)})
            tls = ET.SubElement(lane_el, "toLanes")
            for ti in t_lanes:
                ET.SubElement(tls, "objectRef", {"key": "{} {}".format(tno, ti)})
            conn_lane_rows += 1

        # connector ribbon spans the full width of both links -> centerline joins link centerlines
        a = _point_at(new_snap[fno]["pts"], f_new_pos)
        b = _point_at(new_snap[tno]["pts"], t_new_pos)
        mid = (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))
        geom = lk.find("geometry")
        if geom is not None:
            lk.remove(geom)
        new_geom = ET.Element("geometry")
        pp = ET.SubElement(new_geom, "linkPolyPts")
        for x, y in (a, mid, b):
            ET.SubElement(pp, "linkPolyPoint", {
                "radiusEffect": "BRAKE", "radiusSrc": "CALCULATED",
                "x": "{:.3f}".format(x), "y": "{:.3f}".format(y), "zOffset": "0",
            })
        # rebuild native child order: fromLinkEndPt, geometry, lanes, toLinkEndPt (no duplicates)
        for child in list(lk):
            lk.remove(child)
        lk.append(fl_el)
        lk.append(new_geom)
        lk.append(lanes_el)
        lk.append(tl_el)
        conn_fixed += 1

    # ---- 2. signal heads: keep same offset from the link end ----
    sh_fixed = 0
    for sh in root.findall("./signalHeads/signalHead"):
        parts = sh.attrib.get("lane", "").split()
        if len(parts) != 2:
            continue
        lno = parts[0]
        if lno not in new_snap:
            continue
        old_len = old_snapshot[lno]["length"]
        new_pos = mapped_pos(lno, float(sh.attrib.get("pos", "0")))
        sh.set("pos", "{:.3f}".format(new_pos))
        sh_fixed += 1

    # ---- 3. queue counters ----
    qc_fixed = 0
    for qc in root.findall("./queueCounters/queueCounter"):
        lno = qc.attrib.get("link", "")
        if lno not in new_snap:
            continue
        qc.set("pos", "{:.3f}".format(mapped_pos(lno, float(qc.attrib.get("pos", "0")))))
        qc_fixed += 1

    tree.write(str(after_inpx), encoding="utf-8", xml_declaration=True)
    return {
        "connectors_reanchored": conn_fixed,
        "connector_lane_rows": conn_lane_rows,
        "signal_heads_repositioned": sh_fixed,
        "queue_counters_repositioned": qc_fixed,
    }


def validate_references(inpx: Path) -> Dict[str, Any]:
    """Hard structural validation: every lane ref / pos must be inside its upgraded link."""
    root = ET.parse(str(inpx)).getroot()
    snap = _normal_link_snapshot(root)
    errors: List[str] = []
    for lk in root.findall("./links/link"):
        fl_el = lk.find("fromLinkEndPt")
        if fl_el is None:
            continue
        for tag, el in (("from", fl_el), ("to", lk.find("toLinkEndPt"))):
            lno = el.attrib["link"]
            pos = float(el.attrib["pos"])
            if lno not in snap:
                errors.append("connector {} {} link {} missing".format(lk.attrib.get("no"), tag, lno))
            elif pos < -1e-6 or pos > snap[lno]["length"] + 1e-6:
                errors.append("connector {} {} pos {:.3f} > len {:.3f} on {}".format(
                    lk.attrib.get("no"), tag, pos, snap[lno]["length"], lno))
        for o in lk.findall("./lanes/lane/fromLanes/objectRef"):
            lno, lni = o.attrib["key"].split()
            if lno not in snap or not (1 <= int(lni) <= snap[lno]["n_lanes"]):
                errors.append("connector {} bad fromLanes ref {}".format(lk.attrib.get("no"), o.attrib["key"]))
        for o in lk.findall("./lanes/lane/toLanes/objectRef"):
            lno, lni = o.attrib["key"].split()
            if lno not in snap or not (1 <= int(lni) <= snap[lno]["n_lanes"]):
                errors.append("connector {} bad toLanes ref {}".format(lk.attrib.get("no"), o.attrib["key"]))
    for sh in root.findall("./signalHeads/signalHead"):
        lno, lni = sh.attrib["lane"].split()
        pos = float(sh.attrib["pos"])
        if lno not in snap or not (1 <= int(lni) <= snap[lno]["n_lanes"]):
            errors.append("signalHead {} bad lane {}".format(sh.attrib.get("no"), sh.attrib["lane"]))
        elif pos < -1e-6 or pos > snap[lno]["length"] + 1e-6:
            errors.append("signalHead {} pos {:.3f} > len {:.3f}".format(sh.attrib.get("no"), pos, snap[lno]["length"]))
    for qc in root.findall("./queueCounters/queueCounter"):
        lno = qc.attrib["link"]
        pos = float(qc.attrib["pos"])
        if lno not in snap or pos < -1e-6 or pos > snap[lno]["length"] + 1e-6:
            errors.append("queueCounter {} bad link/pos {} {:.3f}".format(qc.attrib.get("no"), lno, pos))
    return {
        "gate_status": "REFERENCE_ALIGNMENT_PASS" if not errors else "REFERENCE_ALIGNMENT_FAIL",
        "error_count": len(errors),
        "errors": errors[:12],
    }


def _network_snapshot(inpx: Path) -> Dict[str, Any]:
    root = ET.parse(str(inpx)).getroot()
    lanes = {}
    geometry = {}
    for lk in root.findall("./links/link"):
        if lk.find("fromLinkEndPt") is not None:
            continue
        lno = lk.get("no")
        lanes[lno] = {"name": lk.get("name"), "n_lanes": len(lk.findall("./lanes/lane"))}
        geometry[lno] = [[round(x, 3), round(y, 3)] for x, y in _link_pts(lk)]
    sigs = {}
    for sc in root.findall("./signalControllers/signalController"):
        sgs = {}
        for sg in sc.findall(".//signalGroup"):
            if sg.get("no") in ("1", "2"):
                sgs[sg.get("no")] = {"name": sg.get("name"), "endRed": sg.get("endRed"),
                                     "endGreen": sg.get("endGreen"), "amber": sg.get("amber")}
        sigs[sc.get("no")] = {"name": sc.get("name"), "cycTm": sc.get("cycTm"), "offset": sc.get("offset"), "sgs": sgs}
    inputs = {}
    for vi in root.findall("./vehicleInputs/vehicleInput"):
        inputs[vi.get("link")] = {"name": vi.get("name"),
                                  "volumes": [tv.get("volume") for tv in vi.findall(".//timeIntervalVehVolume")]}
    return {"lanes": lanes, "geometry": geometry, "controllers": sigs, "inputs": inputs,
            "signal_heads": len(root.findall("./signalHeads/signalHead")),
            "connectors": sum(1 for lk in root.findall("./links/link") if lk.find("fromLinkEndPt") is not None)}


def build_models():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "version": "v1.50", "demand_veh_h": TOTAL_PEAK_DEMAND_VEH_H,
        "signal_plan": {"cycle_time_s": CYCLE_TIME_S, "sg1_green_s": SG1_END_GREEN - SG1_END_RED,
                        "sg2_green_s": SG2_END_GREEN - SG2_END_RED, "amber_s": 3},
        "scenarios": {},
    }
    snaps = {}
    for scen in ("Before", "After"):
        src = SRC_DIR / ("0662-DemoStudent-%s.inpx" % scen)
        dst = OUT / ("0662-DemoStudent-%s.inpx" % scen)
        shutil.copy2(str(src), str(dst))
        old_root = ET.parse(str(dst)).getroot()
        old_snap = _normal_link_snapshot(old_root)
        upgrade = None
        reanchor = None
        if scen == "After":
            upgrade = upgrade_after_inpx_1to1_cad_aligned(dst)
            reanchor = align_references_after_upgrade(dst, old_snap)
        ref_gate = validate_references(dst)
        gate = check_vissim_link_overlap(dst)
        proof = OUT / ("ATSV_v150_ZeroOverlap_Proof_%s.png" % scen)
        title = ("VISSIM 2026 Zero-Overlap Link Geometry - %s (6,080.00 veh/h, C=120 s; "
                 "After 1:1 CAD lanes: F01 2, F02/F03 3, F04 4, F05 3)" % scen) if scen == "After" else \
                ("VISSIM 2026 Zero-Overlap Link Geometry - %s (6,080.00 veh/h, C=120 s; baseline lanes)" % scen)
        render_native_geometry_proof(dst, proof, title, scenario=scen)
        snaps[scen] = _network_snapshot(dst)
        manifest["scenarios"][scen] = {
            "src_inpx": str(src), "inpx": str(dst), "upgrade": upgrade, "reanchor": reanchor,
            "reference_alignment_gate": ref_gate, "overlap_gate": gate, "proof_png": str(proof),
            "lanes": snaps[scen]["lanes"], "geometry": snaps[scen]["geometry"],
            "signal_heads": snaps[scen]["signal_heads"], "connectors": snaps[scen]["connectors"],
            "controllers": snaps[scen]["controllers"], "inputs": snaps[scen]["inputs"],
        }
        print(scen, "overlap:", gate["gate_status"], "refs:", ref_gate["gate_status"],
              "links:", len(snaps[scen]["lanes"]), "conn:", snaps[scen]["connectors"],
              "sh:", snaps[scen]["signal_heads"], "upgrade:", upgrade, "reanchor:", reanchor)
        if ref_gate["gate_status"] != "REFERENCE_ALIGNMENT_PASS":
            print(ref_gate["errors"])

    # After lane counts must equal the 1-to-1 CAD table exactly
    lane_match = all(snaps["After"]["lanes"][k]["n_lanes"] == v for k, v in AFTER_LANES_BY_LINK.items())
    manifest["after_lanes_match_cad_1to1"] = lane_match
    manifest["after_lane_counts"] = {k: snaps["After"]["lanes"][k]["n_lanes"] for k in sorted(AFTER_LANES_BY_LINK)}
    manifest["before_lane_counts"] = {k: snaps["Before"]["lanes"][k]["n_lanes"] for k in sorted(AFTER_LANES_BY_LINK)}
    manifest["identical_signal_plan_before_after"] = (snaps["Before"]["controllers"] == snaps["After"]["controllers"])
    manifest["all_signals_realistic"] = all(
        sc["cycTm"] == "120" and sc["sgs"]["1"]["endGreen"] == "36" and sc["sgs"]["1"]["endRed"] == "0"
        and sc["sgs"]["2"]["endGreen"] == "72" and sc["sgs"]["2"]["endRed"] == "42"
        and sc["sgs"]["1"]["amber"] == "3" and sc["sgs"]["2"]["amber"] == "3"
        for scen in ("Before", "After") for sc in snaps[scen]["controllers"].values())
    manifest["identical_demand_before_after"] = (snaps["Before"]["inputs"] == snaps["After"]["inputs"])
    manifest["demand_total_check"] = round(sum(float(v["volumes"][0]) for v in snaps["Before"]["inputs"].values()), 2)
    manifest["overlap_gate_all"] = (
        "OVERLAP_PASS_ZERO"
        if all(manifest["scenarios"][s]["overlap_gate"]["gate_status"] == "OVERLAP_PASS_ZERO"
               for s in ("Before", "After")) else "OVERLAP_FAIL")
    manifest["reference_gate_all"] = (
        "REFERENCE_ALIGNMENT_PASS"
        if all(manifest["scenarios"][s]["reference_alignment_gate"]["gate_status"] == "REFERENCE_ALIGNMENT_PASS"
               for s in ("Before", "After")) else "REFERENCE_ALIGNMENT_FAIL")
    manifest["generated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    BUILD_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in (
        "after_lanes_match_cad_1to1", "identical_signal_plan_before_after", "all_signals_realistic",
        "identical_demand_before_after", "demand_total_check", "overlap_gate_all", "reference_gate_all")}, indent=1))
    if manifest["overlap_gate_all"] != "OVERLAP_PASS_ZERO" or not lane_match:
        raise SystemExit(3)
    if manifest["reference_gate_all"] != "REFERENCE_ALIGNMENT_PASS":
        raise SystemExit(3)
    if not manifest["identical_signal_plan_before_after"] or not manifest["all_signals_realistic"]:
        raise SystemExit(3)
    if not manifest["identical_demand_before_after"] or abs(manifest["demand_total_check"] - TOTAL_PEAK_DEMAND_VEH_H) > 0.01:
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
    manifest["version"] = "v1.50"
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
        res["post_run_reference_gate"] = validate_references(inpx)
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
                    "delay_before_s": per_fac["Before"][fid]["avg_delay_s"],
                    "delay_after_s": per_fac["After"][fid]["avg_delay_s"],
                    "queue_before_m": per_fac["Before"][fid]["avg_queue_m"],
                    "queue_after_m": per_fac["After"][fid]["avg_queue_m"],
                    "los_before": per_fac["Before"][fid]["los"],
                    "los_after": per_fac["After"][fid]["los"],
                } for fid in ("F01", "F02", "F03", "F04", "F05")}
            manifest["all5_gate"] = verify_all_5_facilities_improved(per_fac)
        else:
            manifest["all5_gate"] = {"gate_status": "NOT_EVALUATED", "failure_count": 5,
                                     "failures": ["PER_FACILITY_KPI_MISSING"]}
    else:
        manifest["improvement_gate"] = {"gate_status": "NOT_EVALUATED", "failures": ["FRESH_SIM_GATE_FAIL"]}
        manifest["all5_gate"] = {"gate_status": "NOT_EVALUATED", "failure_count": 5,
                                 "failures": ["FRESH_SIM_GATE_FAIL"]}
    manifest["generated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    RUN_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("improvement_gate:", json.dumps(manifest["improvement_gate"], indent=1, ensure_ascii=False))
    print("all5_gate:", json.dumps(manifest["all5_gate"], indent=1, ensure_ascii=False))
    if not all_ok:
        raise SystemExit(2)
    if manifest["improvement_gate"]["gate_status"] != "IMPROVEMENT_VERIFIED":
        raise SystemExit(4)
    if manifest["all5_gate"]["gate_status"] != "ALL_5_FACILITIES_IMPROVED":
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
