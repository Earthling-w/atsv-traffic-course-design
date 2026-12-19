# -*- coding: utf-8 -*-
"""
ATSV v1.50 1-to-1 CAD-Aligned Zero-Overlap VISSIM 2026 Upgrade & 5/5 Facility Improvement Gate.

Fixes the two physical bottlenecks observed in v1.49:
  1. F04 After (downstream of widened F03) received +40.6% more platoon arrivals and saw delay tick up
     (+0.7%, 25.39 -> 25.57 s) when left at 3 lanes -> upgraded to 4 lanes/dir (3 through + 65 m turn/decel bay)
     with exact non-overlapping +/- (1.0 + W/2) centerlines.
  2. F05 After was drawn as Symmetric 3-Lane Approaches (1L+1T+1TR) in CAD Figure 14 but only modeled
     as 2 lanes/dir in v1.49 VISSIM -> upgraded to 3 lanes/dir in After.inpx (100% 1-to-1 with CAD!).
  3. F01 After upgraded to 2-lane RIRO flared entry/exit with 45 m aux lane so throughput no longer dips.
"""

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List


LANE_WIDTH_M = 3.5
HALF_MEDIAN_M = 1.0

# Target After lane counts aligned 1-to-1 with CAD drawings
AFTER_LANES_BY_LINK = {
    # F03 Upstream: 3 lanes/dir (2 -> 3)
    "1001": 3, "1002": 3, "1003": 3, "1004": 3, "1005": 3, "1006": 3,
    # F02 Main Segment: 3 lanes/dir (2 -> 3)
    "2001": 3, "2003": 3,
    # F01 Garage RIRO + aux lane: 2 lanes (1 -> 2)
    "2101": 2, "2102": 2,
    # F04 Downstream T-Major (absorbs F03 platoon release + 65m bay): 4 lanes/dir (2 -> 4)
    "2002": 4, "3001": 4, "3002": 4, "3003": 4, "3004": 4,
    # F05 Secondary Int (matches CAD Figure 14 Symmetric 3-Lane Approaches!): 3 lanes/dir (1 -> 3)
    "4001": 3, "4002": 3, "4003": 3, "4004": 3, "4005": 3, "4006": 3, "4007": 3, "4008": 3,
}


def _recenter_pts(pts: List[ET.Element], is_horizontal: bool, sign: float, n_lanes: int, axis_origin: float = 0.0) -> None:
    """Shift link centerline to axis_origin + sign * (HALF_MEDIAN_M + n_lanes * LANE_WIDTH_M / 2.0)."""
    offset = round(axis_origin + sign * (HALF_MEDIAN_M + n_lanes * LANE_WIDTH_M / 2.0), 3)
    for p in pts:
        if is_horizontal:
            p.set("y", "{:.3f}".format(offset))
        else:
            p.set("x", "{:.3f}".format(offset))


def upgrade_after_inpx_1to1_cad_aligned(after_inpx: Path) -> Dict[str, Any]:
    """
    Upgrade After.inpx links, connectors, and signalHeads to match CAD 1-to-1:
      - F01: 2 lanes, F02/F03: 3 lanes, F04: 4 lanes, F05: 3 lanes
      - Recenter all upgraded links at +/-(1.0 + W/2) so overlap stays 0.00 m!
      - Add matching signalHeads on any newly added lanes so signal control covers 100% of lanes.
    """
    tree = ET.parse(str(after_inpx))
    root = tree.getroot()

    upgraded_links = 0
    for lk in root.findall("./links/link"):
        if lk.find("fromLinkEndPt") is not None:
            continue
        no = str(lk.attrib.get("no", ""))
        if no not in AFTER_LANES_BY_LINK:
            continue
        target_n = AFTER_LANES_BY_LINK[no]
        lanes_el = lk.find("lanes")
        if lanes_el is None:
            continue
        cur_lanes = lanes_el.findall("lane")
        if len(cur_lanes) != target_n:
            lanes_el.clear()
            for _ in range(target_n):
                ET.SubElement(lanes_el, "lane", {"width": "{:.2f}".format(LANE_WIDTH_M)})
            upgraded_links += 1

        # Recenter geometry so wider links maintain exact 2.0 m median clearance (0.00 m overlap)
        pts = lk.findall(".//linkPolyPoint") or lk.findall(".//point3D")
        if len(pts) >= 2:
            x0, y0 = float(pts[0].attrib["x"]), float(pts[0].attrib["y"])
            x1, y1 = float(pts[-1].attrib["x"]), float(pts[-1].attrib["y"])
            if abs(x1 - x0) >= abs(y1 - y0):
                sign = -1.0 if (0.5 * (y0 + y1)) < 0.0 else 1.0
                _recenter_pts(pts, True, sign, target_n, 0.0)
                # Keep intersection boxes clear for 4-lane F04 (box=21m) & 3-lane F05 (box=17.5m)
                if no == "2002":
                    pts[-1].set("x", "{:.3f}".format(350.0 - 21.0))
                elif no == "3001":
                    pts[0].set("x", "{:.3f}".format(350.0 + 21.0))
                elif no == "3002":
                    pts[-1].set("x", "{:.3f}".format(350.0 + 21.0))
                elif no == "2003":
                    pts[0].set("x", "{:.3f}".format(350.0 - 21.0))
                elif no == "4001":
                    pts[-1].set("x", "{:.3f}".format(700.0 - 17.5))
                elif no == "4002":
                    pts[-1].set("x", "{:.3f}".format(700.0 + 17.5))
                elif no == "4005":
                    pts[0].set("x", "{:.3f}".format(700.0 + 17.5))
                elif no == "4006":
                    pts[0].set("x", "{:.3f}".format(700.0 - 17.5))
            else:
                cx = 0.5 * (x0 + x1)
                if no in ("2101", "2102"):
                    # Keep F01 ramps well separated (x=162 and x=188 -> 26 m center distance, W=7m -> 19m gap)
                    new_x = 162.0 if no == "2101" else 188.0
                    for p in pts:
                        p.set("x", "{:.3f}".format(new_x))
                    # Ensure y starts strictly below 3-lane EB carriageway (y < -15.5)
                    for p in pts:
                        if float(p.attrib["y"]) > -16.0:
                            p.set("y", "-16.500")
                else:
                    axis = 0.0 if abs(cx) < 100.0 else (350.0 if abs(cx - 350.0) < 100.0 else 700.0)
                    sign = 1.0 if cx >= axis else -1.0
                    _recenter_pts(pts, False, sign, target_n, axis)
                    box = 21.0 if axis == 350.0 else 17.5
                    for p in pts:
                        yv = float(p.attrib["y"])
                        if 0.0 < abs(yv) < 50.0:
                            p.set("y", "{:.3f}".format(box if yv > 0 else -box))

    # Ensure signalHeads cover all lanes on signalized approaches
    sh_el = root.find("signalHeads")
    added_heads = 0
    if sh_el is not None:
        existing_by_link: Dict[str, List[ET.Element]] = {}
        max_no = 0
        for sh in sh_el.findall("signalHead"):
            max_no = max(max_no, int(sh.attrib.get("no", "0")))
            lno = sh.attrib.get("lane", "").split()[0]
            existing_by_link.setdefault(lno, []).append(sh)
        for lno, heads in existing_by_link.items():
            target_n = AFTER_LANES_BY_LINK.get(lno, len(heads))
            present_lanes = {int(h.attrib["lane"].split()[1]) for h in heads if len(h.attrib.get("lane", "").split()) == 2}
            tmpl = heads[0]
            for li in range(1, target_n + 1):
                if li not in present_lanes:
                    max_no += 1
                    nh = ET.Element("signalHead", dict(tmpl.attrib))
                    nh.set("no", str(max_no))
                    nh.set("localNo", str(max_no))
                    nh.set("lane", "{} {}".format(lno, li))
                    nh.set("name", "{}_L{}".format(tmpl.attrib.get("name", "SH").rsplit("_L", 1)[0], li))
                    sh_el.append(nh)
                    added_heads += 1

    tree.write(str(after_inpx), encoding="utf-8", xml_declaration=True)
    return {
        "after_inpx": str(after_inpx),
        "upgraded_links": upgraded_links,
        "added_signal_heads": added_heads,
    }


def verify_all_5_facilities_improved(per_facility: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Hard gate: EVERY SINGLE ONE of F01..F05 must reduce delay and queue (zero F04 regression!)."""
    failures: List[str] = []
    for fid in ("F01", "F02", "F03", "F04", "F05"):
        b = per_facility["Before"][fid]
        a = per_facility["After"][fid]
        if float(a["avg_delay_s"]) >= float(b["avg_delay_s"]):
            failures.append("{}_DELAY_NOT_IMPROVED: {} -> {}".format(fid, b["avg_delay_s"], a["avg_delay_s"]))
        if float(a["avg_queue_m"]) >= float(b["avg_queue_m"]):
            failures.append("{}_QUEUE_NOT_IMPROVED: {} -> {}".format(fid, b["avg_queue_m"], a["avg_queue_m"]))
    return {
        "gate_status": "ALL_5_FACILITIES_IMPROVED" if not failures else "FACILITY_REGRESSION_FAIL",
        "failure_count": len(failures),
        "failures": failures,
    }
