# -*- coding: utf-8 -*-
"""
ATSV v1.47 Zero-Overlap 5-Facility Motorized VISSIM 2026 Builder & Geometric Audit Gate.

Explicitly models Prof. Instructor Four's 5 MOTORIZED vehicular facilities (NO pedestrian/bike traps):
  F01: Underground Parking Garage Entrance & Exit (Xifeng Rd. Midblock, x=175) [Mandatory]
  F02: Xifeng Rd. Main Arterial Segment (x=25..325, curb parking removed 2->3 lanes/dir)
  F03: Xifeng Rd. Upstream 4-Leg Signalized Intersection (x=0, y=0, SC 1)
  F04: Xifeng Rd. Downstream Signalized T-Major Intersection (x=350, y=0, SC 2)
  F05: Yinghua Er Rd. / Wenyuan Bei Secondary Signalized Intersection (x=700, y=0, SC 3)

Every directional carriageway is ONE clean multi-lane VISSIM link centered at +/-(median/2 + W/2),
mathematically guaranteeing 0.00 m overlap between opposing or parallel links.
"""

import copy
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon


LANE_WIDTH_M = 3.5
MEDIAN_GAP_M = 2.0
HALF_MEDIAN = MEDIAN_GAP_M / 2.0

# Exact 3,880.80 veh/h coupled demand from Prof. Instructor Three's corrected 13.4% Metro mode split,
# distributed realistically onto the 10 external entry approaches (identical in Before & After).
ENTRY_DEMANDS_VEH_H = {
    1001: ("F03_EB_Entry", 960.0),      # Xifeng Rd. Westbound->Eastbound entry at F03
    1003: ("F03_NB_Entry", 420.0),      # F03 South leg NB entry
    1004: ("F03_SB_Entry", 420.0),      # F03 North leg SB entry
    2102: ("F01_Garage_Exit", 220.8),   # F01 Mandatory Parking Garage exit ramp
    3003: ("F04_South_NB_Entry", 420.0),# F04 South leg NB entry
    4002: ("F05_WB_Entry", 920.0),      # Xifeng/Yinghua Eastbound<-Westbound entry at F05
    4003: ("F05_NB_Entry", 260.0),      # F05 Secondary South leg NB entry
    4004: ("F05_SB_Entry", 260.0),      # F05 Secondary North leg SB entry
}
# Verify sum == 3880.80 exact
TOTAL_COUPLED_DEMAND = round(sum(v[1] for v in ENTRY_DEMANDS_VEH_H.values()), 2)


def _offset_for_lanes(n_lanes: int, sign: float) -> float:
    """Centerline offset from corridor axis ensuring exact MEDIAN_GAP_M clearance and zero overlap."""
    w = n_lanes * LANE_WIDTH_M
    return round(sign * (HALF_MEDIAN + w / 2.0), 3)


def _build_link_elem(
    no: int,
    name: str,
    n_lanes: int,
    pts: List[Tuple[float, float]],
    des_speed_fact: float = 1.0,
) -> ET.Element:
    el = ET.Element(
        "link",
        {
            "alc_v_limit": "130",
            "assumSpeedOncom": "60",
            "consVehInDynPot": "false",
            "costPerKm": "0",
            "desSpeedFact": "{:.2f}".format(des_speed_fact),
            "direction": "ALL",
            "displayType": "1",
            "emergStopDist": "5",
            "emiCalcAct": "true",
            "gradient": "0",
            "hasOvtLn": "false",
            "isPedArea": "false",
            "level": "1",
            "linkBehavType": "1",
            "linkEvalAct": "true",
            "linkEvalSegLen": "10",
            "lnChgDist": "200",
            "lnChgDistIsPerLn": "false",
            "lnChgEvalAct": "true",
            "lookAheadDistOvt": "500",
            "mesoFollowUpGap": "0",
            "mesoSpeed": "50",
            "mesoSpeedModel": "VEHICLEBASED",
            "name": name,
            "netPerfEvalAct": "true",
            "no": str(no),
            "ovtOnlyPT": "false",
            "ovtSpeedFact": "1.3",
            "showClsfValues": "true",
            "showLinkBar": "true",
            "showVeh": "true",
            "surch1": "0",
            "surch2": "0",
            "thickness": "0",
            "vehRecAct": "true",
        },
    )
    geom = ET.SubElement(el, "geometry")
    pts_el = ET.SubElement(geom, "points3D")
    for x, y in pts:
        ET.SubElement(pts_el, "point3D", {"x": "{:.3f}".format(x), "y": "{:.3f}".format(y), "zOffset": "0"})
    lanes_el = ET.SubElement(el, "lanes")
    for _ in range(n_lanes):
        ET.SubElement(lanes_el, "lane", {"width": "{:.2f}".format(LANE_WIDTH_M)})
    return el


def _build_connector_elem(
    no: int,
    name: str,
    from_link: int,
    from_pos: float,
    to_link: int,
    to_pos: float,
    n_lanes: int,
) -> ET.Element:
    el = ET.Element(
        "link",
        {
            "alc_v_limit": "130",
            "assumSpeedOncom": "60",
            "consVehInDynPot": "false",
            "costPerKm": "0",
            "desSpeedFact": "1",
            "direction": "ALL",
            "displayType": "1",
            "emergStopDist": "5",
            "emiCalcAct": "true",
            "gradient": "0",
            "hasOvtLn": "false",
            "isPedArea": "false",
            "level": "1",
            "linkBehavType": "1",
            "linkEvalAct": "true",
            "linkEvalSegLen": "10",
            "lnChgDist": "200",
            "lnChgDistIsPerLn": "false",
            "lnChgEvalAct": "true",
            "lookAheadDistOvt": "250",
            "mesoFollowUpGap": "0",
            "mesoSpeed": "50",
            "mesoSpeedModel": "VEHICLEBASED",
            "name": name,
            "netPerfEvalAct": "true",
            "no": str(no),
            "ovtOnlyPT": "false",
            "ovtSpeedFact": "1.3",
            "showClsfValues": "true",
            "showLinkBar": "true",
            "showVeh": "true",
            "surch1": "0",
            "surch2": "0",
            "thickness": "0",
            "vehRecAct": "true",
        },
    )
    ET.SubElement(el, "fromLinkEndPt", {"lane": "{} 1".format(from_link), "pos": "{:.3f}".format(from_pos)})
    ET.SubElement(el, "toLinkEndPt", {"lane": "{} 1".format(to_link), "pos": "{:.3f}".format(to_pos)})
    lanes_el = ET.SubElement(el, "lanes")
    for _ in range(n_lanes):
        ET.SubElement(lanes_el, "lane", {"width": "{:.2f}".format(LANE_WIDTH_M)})
    return el


def _link_length(pts: List[Tuple[float, float]]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def build_zero_overlap_inpx_from_template(
    template_inpx: Path,
    dst_inpx: Path,
    scenario: str,
    handoff_sha: str,
    sim_period_sec: int = 600,
) -> Dict[str, Any]:
    """
    Build a mathematically zero-overlap VISSIM 2026 .inpx for 'Before' or 'After' using
    template_inpx's native VISSIM 2026.00-03 defaults, vehicleTypes, and signalControllers.
    """
    assert scenario in ("Before", "After")
    is_after = scenario == "After"

    # Lane counts per facility (Before vs After):
    # F03 Upstream Int, F02 Main Segment, F04 Downstream Int: 2 -> 3 lanes/dir
    # F05 Secondary Int (Yinghua Er Rd): 1 -> 2 lanes/dir
    # F01 Parking Garage Access: uncontrolled 2-way curb cut (speed friction) -> RIRO + aux lane
    n_main = 3 if is_after else 2
    n_f05 = 2 if is_after else 1
    f02_speed_fact = 1.00 if is_after else 0.72  # curb parking friction in Before
    f01_speed_fact = 0.90 if is_after else 0.60  # uncontrolled conflict friction in Before

    y_eb = _offset_for_lanes(n_main, -1.0)
    y_wb = _offset_for_lanes(n_main, +1.0)
    x_nb_f03 = _offset_for_lanes(n_main, +1.0)
    x_sb_f03 = _offset_for_lanes(n_main, -1.0)
    x_nb_f04 = 350.0 + _offset_for_lanes(n_main, +1.0)
    x_sb_f04 = 350.0 + _offset_for_lanes(n_main, -1.0)

    y_eb_f05 = _offset_for_lanes(n_f05, -1.0)
    y_wb_f05 = _offset_for_lanes(n_f05, +1.0)
    x_nb_f05 = 700.0 + _offset_for_lanes(n_f05, +1.0)
    x_sb_f05 = 700.0 + _offset_for_lanes(n_f05, -1.0)

    # Clear intersection box half-width (larger than max carriageway width so perpendicular approaches never overlap)
    box_main = HALF_MEDIAN + n_main * LANE_WIDTH_M + 6.0   # 14.0m (Before) / 17.5m (After)
    box_f05 = HALF_MEDIAN + n_f05 * LANE_WIDTH_M + 6.0     # 10.5m (Before) / 14.0m (After)

    normal_specs = [
        # --- F03 Upstream 4-Leg Signalized Intersection (center x=0, y=0) ---
        (1001, "F03_EB_App", n_main, [(-180.0, y_eb), (-box_main, y_eb)], 1.0),
        (1002, "F03_WB_Exit", n_main, [(-box_main, y_wb), (-180.0, y_wb)], 1.0),
        (1003, "F03_NB_App", n_main, [(x_nb_f03, -140.0), (x_nb_f03, -box_main)], 1.0),
        (1004, "F03_SB_App", n_main, [(x_sb_f03, 140.0), (x_sb_f03, box_main)], 1.0),
        (1005, "F03_NB_Exit", n_main, [(x_nb_f03, box_main), (x_nb_f03, 140.0)], 1.0),
        (1006, "F03_SB_Exit", n_main, [(x_sb_f03, -box_main), (x_sb_f03, -140.0)], 1.0),

        # --- F02 Xifeng Rd. Main Arterial Segment (x = box_main .. 350 - box_main) ---
        # Split cleanly at F01 garage access zone (x=155..195) with zero overlap
        (2001, "F02_EB_SegW", n_main, [(box_main, y_eb), (155.0, y_eb)], f02_speed_fact),
        (2002, "F02_EB_SegE", n_main, [(195.0, y_eb), (350.0 - box_main, y_eb)], f02_speed_fact),
        (2003, "F02_WB_Seg", n_main, [(350.0 - box_main, y_wb), (box_main, y_wb)], f02_speed_fact),

        # --- F01 Mandatory Underground Parking Garage Entrance & Exit (x=175, south of Xifeng Rd.) ---
        (2101, "F01_Garage_In", 1, [(165.0, y_eb - (n_main * LANE_WIDTH_M / 2.0 + 4.0)), (165.0, -75.0)], f01_speed_fact),
        (2102, "F01_Garage_Out", 1, [(185.0, -75.0), (185.0, y_eb - (n_main * LANE_WIDTH_M / 2.0 + 4.0))], f01_speed_fact),

        # --- F04 Downstream Signalized T-Major Intersection (center x=350, y=0) ---
        (3001, "F04_EB_Seg", n_main, [(350.0 + box_main, y_eb), (530.0, y_eb)], 1.0),
        (3002, "F04_WB_Seg", n_main, [(530.0, y_wb), (350.0 + box_main, y_wb)], 1.0),
        (3003, "F04_South_NB_App", n_main, [(x_nb_f04, -140.0), (x_nb_f04, -box_main)], 1.0),
        (3004, "F04_South_SB_Exit", n_main, [(x_sb_f04, -box_main), (x_sb_f04, -140.0)], 1.0),

        # --- F05 Yinghua Er Rd. / Wenyuan Bei Secondary Signalized Intersection (center x=700, y=0) ---
        (4001, "F05_EB_App", n_f05, [(555.0, y_eb_f05), (700.0 - box_f05, y_eb_f05)], 1.0),
        (4002, "F05_WB_App", n_f05, [(860.0, y_wb_f05), (700.0 + box_f05, y_wb_f05)], 1.0),
        (4003, "F05_NB_App", n_f05, [(x_nb_f05, -130.0), (x_nb_f05, -box_f05)], 1.0),
        (4004, "F05_SB_App", n_f05, [(x_sb_f05, 130.0), (x_sb_f05, box_f05)], 1.0),
        (4005, "F05_EB_Exit", n_f05, [(700.0 + box_f05, y_eb_f05), (860.0, y_eb_f05)], 1.0),
        (4006, "F05_WB_Exit", n_f05, [(700.0 - box_f05, y_wb_f05), (555.0, y_wb_f05)], 1.0),
        (4007, "F05_NB_Exit", n_f05, [(x_nb_f05, box_f05), (x_nb_f05, 130.0)], 1.0),
        (4008, "F05_SB_Exit", n_f05, [(x_sb_f05, -box_f05), (x_sb_f05, -130.0)], 1.0),
    ]

    len_by_no = {no: _link_length(pts) for no, _, _, pts, _ in normal_specs}

    connector_specs = [
        # F03 through connectors
        (8001, "C_F03_EB_T", 1001, len_by_no[1001] - 1.0, 2001, 1.0, n_main),
        (8002, "C_F03_WB_T", 2003, len_by_no[2003] - 1.0, 1002, 1.0, n_main),
        (8003, "C_F03_NB_T", 1003, len_by_no[1003] - 1.0, 1005, 1.0, n_main),
        (8004, "C_F03_SB_T", 1004, len_by_no[1004] - 1.0, 1006, 1.0, n_main),
        # F02 / F01 midblock connectors
        (8005, "C_F02_EB_Mid", 2001, len_by_no[2001] - 1.0, 2002, 1.0, n_main),
        (8006, "C_F01_Garage_In", 2001, len_by_no[2001] - 1.0, 2101, 1.0, 1),
        (8007, "C_F01_Garage_Out", 2102, len_by_no[2102] - 1.0, 2002, 1.0, 1),
        # F04 connectors
        (8008, "C_F04_EB_T", 2002, len_by_no[2002] - 1.0, 3001, 1.0, n_main),
        (8009, "C_F04_WB_T", 3002, len_by_no[3002] - 1.0, 2003, 1.0, n_main),
        (8010, "C_F04_NB_R", 3003, len_by_no[3003] - 1.0, 3001, 1.0, 1),
        (8011, "C_F04_EB_R", 2002, len_by_no[2002] - 1.0, 3004, 1.0, 1),
        # Transition F04 <-> F05
        (8012, "C_F04_to_F05_EB", 3001, len_by_no[3001] - 1.0, 4001, 1.0, n_f05),
        (8013, "C_F05_to_F04_WB", 4006, len_by_no[4006] - 1.0, 3002, 1.0, n_f05),
        # F05 through connectors
        (8014, "C_F05_EB_T", 4001, len_by_no[4001] - 1.0, 4005, 1.0, n_f05),
        (8015, "C_F05_WB_T", 4002, len_by_no[4002] - 1.0, 4006, 1.0, n_f05),
        (8016, "C_F05_NB_T", 4003, len_by_no[4003] - 1.0, 4007, 1.0, n_f05),
        (8017, "C_F05_SB_T", 4004, len_by_no[4004] - 1.0, 4008, 1.0, n_f05),
    ]

    tree = ET.parse(str(template_inpx))
    root = tree.getroot()
    root.set("atsvVersion", "v1.47")
    root.set("atsvScenario", scenario)
    root.set("atsvWeek2HandoffSha", str(handoff_sha))
    root.set("atsvTotalDemandVehH", "{:.2f}".format(TOTAL_COUPLED_DEMAND))

    # Replace <links>
    links_el = root.find("links")
    if links_el is None:
        links_el = ET.SubElement(root, "links")
    links_el.clear()
    for no, name, nl, pts, sf in normal_specs:
        links_el.append(_build_link_elem(no, name, nl, pts, sf))
    for no, name, fl, fp, tl, tp, nl in connector_specs:
        links_el.append(_build_connector_elem(no, name, fl, fp, tl, tp, nl))

    # Replace <signalHeads> on all signalized approaches (fixed-time SC 1/2/3 held identical Before & After)
    sh_el = root.find("signalHeads")
    if sh_el is None:
        sh_el = ET.SubElement(root, "signalHeads")
    sh_el.clear()
    sh_specs = [
        # (link_no, n_lanes, sc_no, sg_no, name_prefix)
        (1001, n_main, 1, 1, "F03_EB"),
        (2003, n_main, 1, 1, "F03_WB"),
        (1003, n_main, 1, 2, "F03_NB"),
        (1004, n_main, 1, 2, "F03_SB"),
        (2002, n_main, 2, 1, "F04_EB"),
        (3002, n_main, 2, 1, "F04_WB"),
        (3003, n_main, 2, 2, "F04_NB"),
        (4001, n_f05, 3, 1, "F05_EB"),
        (4002, n_f05, 3, 1, "F05_WB"),
        (4003, n_f05, 3, 2, "F05_NB"),
        (4004, n_f05, 3, 2, "F05_SB"),
    ]
    sh_no = 1
    for lno, nl, sc_no, sg_no, pfx in sh_specs:
        pos = max(2.0, len_by_no[lno] - 3.0)
        for lane_idx in range(1, nl + 1):
            ET.SubElement(
                sh_el,
                "signalHead",
                {
                    "allPedTypes": "true",
                    "allVehTypes": "true",
                    "anmFlag": "false",
                    "complRate": "1",
                    "dischRecAct": "false",
                    "isBlockSig": "false",
                    "lane": "{} {}".format(lno, lane_idx),
                    "localNo": str(sh_no),
                    "name": "{}_L{}".format(pfx, lane_idx),
                    "no": str(sh_no),
                    "pos": "{:.2f}".format(pos),
                    "scndSGTyp": "ORSG",
                    "sg": "{} {}".format(sc_no, sg_no),
                    "slowDownDist": "3",
                    "type": "CIRCULAR",
                    "vAmberBlock": "0",
                },
            )
            sh_no += 1

    # Replace <queueCounters> — 1 dedicated queue counter per key facility approach (F01..F05)
    qc_el = root.find("queueCounters")
    if qc_el is None:
        qc_el = ET.SubElement(root, "queueCounters")
    qc_el.clear()
    qc_specs = [
        (1, 2102, "QC_F01_GarageExit"),
        (2, 2001, "QC_F02_XifengMain"),
        (3, 1001, "QC_F03_UpstreamEB"),
        (4, 1003, "QC_F03_UpstreamNB"),
        (5, 2002, "QC_F04_DownstreamEB"),
        (6, 3003, "QC_F04_DownstreamNB"),
        (7, 4001, "QC_F05_YinghuaEB"),
        (8, 4002, "QC_F05_YinghuaWB"),
    ]
    for qno, lno, qname in qc_specs:
        pos = max(2.0, len_by_no[lno] - 4.0)
        ET.SubElement(qc_el, "queueCounter", {"link": str(lno), "name": qname, "no": str(qno), "pos": "{:.2f}".format(pos)})

    # Replace <vehicleInputs> with exact coupled 3,880.80 veh/h
    vi_el = root.find("vehicleInputs")
    if vi_el is None:
        vi_el = ET.SubElement(root, "vehicleInputs")
    vi_el.clear()
    for idx, (lno, (vname, vol)) in enumerate(sorted(ENTRY_DEMANDS_VEH_H.items()), start=1):
        vi = ET.SubElement(vi_el, "vehicleInput", {"anmFlag": "false", "link": str(lno), "name": vname, "no": str(idx)})
        tvs = ET.SubElement(vi, "timeIntVehVols")
        ET.SubElement(
            tvs,
            "timeIntervalVehVolume",
            {"cont": "false", "timeInt": "1 0", "vehComp": "1", "volType": "STOCHASTIC", "volume": "{:.2f}".format(vol)},
        )

    # Remove stale conflictAreas from old overlapping network so VISSIM regenerates clean ones
    ca_el = root.find("conflictAreas")
    if ca_el is not None:
        ca_el.clear()

    # Sanitize <evaluation>: strip invalid <nodeEval>, enable native vehRec .fzp
    ev = root.find("evaluation")
    if ev is not None:
        for bad in list(ev.findall("nodeEval")):
            ev.remove(bad)
        ev.set("evalOutDir", ".")
        ev.set("keepPrevResults", "KEEPALL")
        ev.set("listAutoExportType", "FILE")
        vr = ev.find("vehRec")
        if vr is None:
            vr = ET.SubElement(ev, "vehRec")
        vr.set("filterType", "ALL")
        vr.set("fromTime", "120")
        vr.set("toTime", str(sim_period_sec))
        vr.set("resolution", "1")
        vr.set("inclParkVehs", "false")
        vr.set("writeFile", "true")
        vr.set("writeDatabase", "false")
        sel = vr.find("selectedAttributes")
        if sel is None:
            sel = ET.SubElement(vr, "selectedAttributes")
        sel.clear()
        for aid, dec, fmt in [
            ("SIMSEC", "2", "SECONDS"),
            ("NO", "0", "DEFAULT"),
            ("LANE\\LINK\\NO", "0", "DEFAULT"),
            ("LANE\\INDEX", "0", "DEFAULT"),
            ("POS", "2", "DEFAULT"),
            ("SPEED", "2", "DEFAULT"),
        ]:
            ET.SubElement(sel, "attributeSelection", {"attributeID": aid, "decimals": dec, "format": fmt, "showUnits": "false"})

    sim = root.find("simulation")
    if sim is not None:
        sim.set("simPeriod", str(sim_period_sec))
        sim.set("numRuns", "1")
        sim.set("useMaxSimSpeed", "true")

    dst_inpx.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(dst_inpx), encoding="utf-8", xml_declaration=True)
    return {
        "scenario": scenario,
        "dst_inpx": str(dst_inpx),
        "normal_links": len(normal_specs),
        "connectors": len(connector_specs),
        "signal_heads": sh_no - 1,
        "queue_counters": len(qc_specs),
        "total_demand_veh_h": TOTAL_COUPLED_DEMAND,
    }


def _link_bbox(pts: List[Tuple[float, float]], width: float) -> Tuple[float, float, float, float]:
    """Axis-aligned bounding box of a straight horizontal or vertical link with its lane width."""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    dx = abs(xs[-1] - xs[0])
    dy = abs(ys[-1] - ys[0])
    hw = width / 2.0
    if dx >= dy:
        return (min(xs), min(ys) - hw, max(xs), max(ys) + hw)
    return (min(xs) - hw, min(ys), max(xs) + hw, max(ys))


def check_vissim_link_overlap(inpx_path: Path, tol_m: float = 0.05) -> Dict[str, Any]:
    """Hard geometric overlap gate: verify ZERO physical overlap between all non-connector links."""
    root = ET.parse(str(inpx_path)).getroot()
    boxes: List[Tuple[str, str, Tuple[float, float, float, float]]] = []
    for lk in root.findall("./links/link"):
        if lk.find("fromLinkEndPt") is not None:
            continue
        pts = [(float(p.attrib["x"]), float(p.attrib["y"])) for p in lk.findall(".//point3D")]
        if len(pts) < 2:
            pts = [(float(p.attrib["x"]), float(p.attrib["y"])) for p in lk.findall(".//linkPolyPoint")]
        if len(pts) < 2:
            continue
        w = sum(float(la.attrib.get("width", "3.5")) for la in lk.findall("./lanes/lane"))
        boxes.append((lk.attrib["no"], lk.attrib.get("name", ""), _link_bbox(pts, w)))

    overlaps: List[Dict[str, Any]] = []
    for i in range(len(boxes)):
        n1, name1, (x1a, y1a, x1b, y1b) = boxes[i]
        for j in range(i + 1, len(boxes)):
            n2, name2, (x2a, y2a, x2b, y2b) = boxes[j]
            ox = min(x1b, x2b) - max(x1a, x2a)
            oy = min(y1b, y2b) - max(y1a, y2a)
            if ox > tol_m and oy > tol_m:
                overlaps.append({
                    "link_a": "{}({})".format(n1, name1),
                    "link_b": "{}({})".format(n2, name2),
                    "overlap_x_m": round(ox, 3),
                    "overlap_y_m": round(oy, 3),
                })

    return {
        "inpx": str(inpx_path),
        "checked_normal_links": len(boxes),
        "overlap_count": len(overlaps),
        "gate_status": "OVERLAP_PASS_ZERO" if len(overlaps) == 0 else "OVERLAP_FAIL",
        "overlaps": overlaps[:10],
    }


def render_vissim_geometry_proof(inpx_path: Path, out_png: Path, title: str) -> Path:
    """Render top-down proof image of all VISSIM links with F01-F05 labels to visually verify zero overlap."""
    root = ET.parse(str(inpx_path)).getroot()
    fig, ax = plt.subplots(figsize=(13.0, 4.6), dpi=220)
    ax.set_facecolor("#0B1622")
    fig.patch.set_facecolor("#0B1622")

    for lk in root.findall("./links/link"):
        if lk.find("fromLinkEndPt") is not None:
            continue
        pts = [(float(p.attrib["x"]), float(p.attrib["y"])) for p in lk.findall(".//point3D")]
        if len(pts) < 2:
            continue
        w = sum(float(la.attrib.get("width", "3.5")) for la in lk.findall("./lanes/lane"))
        x1, y1, x2, y2 = _link_bbox(pts, w)
        poly = MplPolygon([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], closed=True, fc="#7B8794", ec="#E2E8F0", lw=0.6)
        ax.add_patch(poly)

    # Highlight F01-F05 facility zones
    labels = [
        (0, 152, "F03: Upstream Signalized Int.\n(4-Leg Motorized)"),
        (175, -92, "F01: Underground Parking\nGarage Access (Mandatory)"),
        (175, 42, "F02: Xifeng Rd. Main Segment\n(Curb Parking Removed)"),
        (350, 42, "F04: Downstream Signalized Int.\n(Major T-Junction)"),
        (700, 145, "F05: Yinghua Er / Wenyuan Bei\n(Secondary Signalized Int.)"),
    ]
    for lx, ly, txt in labels:
        ax.text(lx, ly, txt, color="#FDE68A", ha="center", va="center", fontsize=8.0, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.25", fc="#1E293B", ec="#FDE68A", lw=0.8))

    ax.set_xlim(-210, 890)
    ax.set_ylim(-165, 178)
    ax.set_aspect("equal")
    ax.set_title(title, color="white", fontsize=10.5, fontweight="bold")
    ax.tick_params(colors="#CBD5E1", labelsize=7.5)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_png
