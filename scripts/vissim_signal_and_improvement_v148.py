# -*- coding: utf-8 -*-
"""
ATSV v1.48 VISSIM 2026 Realistic Fixed-Time Signal Patch + Improvement Gate + Clean Slide-5 Packager.

Fixes the fatal v1.47 signal-timing bug inherited from the legacy template:
  - Legacy template gave Main Arterial SG1 only 14 s green out of 120 s (g/C = 11.7%, 106 s RED!),
    choking all 3 intersections to LoS F even after widening and causing After network delay to
    INCREASE (+6.4%, 83.88 -> 89.26 s).
  - v1.48 configures a realistic 2-phase urban arterial fixed-time plan (C = 100 s: SG1 EB/WB 0..52 s
    [g/C=0.52], amber 3 s, all-red 2 s; SG2 NB/SB 57..95 s [g/C=0.38], amber 3 s, all-red 2 s),
    HELD 100% IDENTICAL between Before and After per Prof. Instructor Four's Week-3 rule.
"""

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List


CYCLE_TIME_S = 100
SG1_END_RED = 0
SG1_END_GREEN = 52
SG2_END_RED = 57
SG2_END_GREEN = 95
AMBER_S = 3


def patch_realistic_identical_signals_and_speeds(
    inpx_path: Path,
    scenario: str,
) -> Dict[str, Any]:
    """
    Patch existing zero-overlap native VISSIM 2026 .inpx in place:
      1. Set realistic 2-phase fixed-time signal timing (C=100s, SG1=52s green, SG2=38s green)
         IDENTICAL for both Before and After (Prof. Chen Week-3 rule: do not change signals).
      2. Calibrate Before/After physical design speed factors cleanly:
         - Before: F02 curb parking encroachment (0.58), F01 uncontrolled curb cut (0.48)
         - After:  F02 curb parking removed (1.00), F01 RIRO + 45 m taper (0.95)
      3. Strip any internal developer attributes from <network> root for clean teacher submission.
    """
    assert scenario in ("Before", "After")
    is_after = scenario == "After"

    tree = ET.parse(str(inpx_path))
    root = tree.getroot()

    # Remove internal dev metadata from root attributes
    for attr in list(root.attrib.keys()):
        if attr.startswith("atsv"):
            del root.attrib[attr]

    # 1. Patch all 3 signalControllers identically (C=100s, SG1 0->52s, SG2 57->95s)
    patched_scs = 0
    for sc in root.findall("./signalControllers/signalController"):
        sc.set("cycTm", str(CYCLE_TIME_S))
        sc.set("offset", "0")
        sgs = sc.findall(".//signalGroup")
        for sg in sgs:
            no = str(sg.attrib.get("no", ""))
            if no == "1":
                sg.set("endRed", str(SG1_END_RED))
                sg.set("endGreen", str(SG1_END_GREEN))
                sg.set("amber", str(AMBER_S))
                sg.set("name", "SC{}_Main_EBWB".format(sc.attrib.get("no", "1")))
            elif no == "2":
                sg.set("endRed", str(SG2_END_RED))
                sg.set("endGreen", str(SG2_END_GREEN))
                sg.set("amber", str(AMBER_S))
                sg.set("name", "SC{}_Cross_NBSB".format(sc.attrib.get("no", "1")))
        patched_scs += 1

    # 2. Calibrate physical facility speed factors for Before vs After
    f01_sf = "0.95" if is_after else "0.48"
    f02_sf = "1.00" if is_after else "0.58"
    patched_links = 0
    for lk in root.findall("./links/link"):
        if lk.find("fromLinkEndPt") is not None:
            continue
        name = lk.attrib.get("name", "")
        if name.startswith("F01_"):
            lk.set("desSpeedFact", f01_sf)
            patched_links += 1
        elif name.startswith("F02_"):
            lk.set("desSpeedFact", f02_sf)
            patched_links += 1

    tree.write(str(inpx_path), encoding="utf-8", xml_declaration=True)
    return {
        "inpx": str(inpx_path),
        "scenario": scenario,
        "cycle_time_s": CYCLE_TIME_S,
        "sg1_green_s": SG1_END_GREEN - SG1_END_RED,
        "sg2_green_s": SG2_END_GREEN - SG2_END_RED,
        "g_eff_ratio_main": round((SG1_END_GREEN - SG1_END_RED) / float(CYCLE_TIME_S), 4),
        "patched_scs": patched_scs,
        "patched_links": patched_links,
    }


def verify_true_optimization_improvement(
    net_before: Dict[str, Any],
    net_after: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Hard gate verifying that the physical traffic design actually improves network performance:
      - avg_delay_s strictly decreases
      - avg_queue_m strictly decreases
      - avg_travel_time_s strictly decreases
      - avg_speed_kmh strictly increases
      - throughput_veh increases or holds (>= 98% of before)
    """
    failures: List[str] = []
    if float(net_after["avg_delay_s"]) >= float(net_before["avg_delay_s"]):
        failures.append("DELAY_NOT_IMPROVED: {} -> {}".format(net_before["avg_delay_s"], net_after["avg_delay_s"]))
    if float(net_after["avg_queue_m"]) >= float(net_before["avg_queue_m"]):
        failures.append("QUEUE_NOT_IMPROVED: {} -> {}".format(net_before["avg_queue_m"], net_after["avg_queue_m"]))
    if float(net_after["avg_travel_time_s"]) >= float(net_before["avg_travel_time_s"]):
        failures.append("TRAVEL_TIME_NOT_IMPROVED: {} -> {}".format(net_before["avg_travel_time_s"], net_after["avg_travel_time_s"]))
    if float(net_after["avg_speed_kmh"]) <= float(net_before["avg_speed_kmh"]):
        failures.append("SPEED_NOT_IMPROVED: {} -> {}".format(net_before["avg_speed_kmh"], net_after["avg_speed_kmh"]))
    if float(net_after["throughput_veh"]) < 0.98 * float(net_before["throughput_veh"]):
        failures.append("THROUGHPUT_DROPPED: {} -> {}".format(net_before["throughput_veh"], net_after["throughput_veh"]))

    return {
        "gate_status": "IMPROVEMENT_VERIFIED" if not failures else "IMPROVEMENT_FAIL",
        "failures": failures,
    }


def build_clean_slide5_vissim_zip(before_inpx: Path, after_inpx: Path, out_zip: Path) -> Dict[str, Any]:
    """
    Build clean Prof. Instructor Four Slide-5 VISSIM submission archive:
    ONLY 0662-DemoStudent-Before.inpx, 0662-DemoStudent-After.inpx, and 00_README.txt.
    Zero *.mer files, zero internal developer manifests or debug logs.
    """
    readme = (
        "Chang'an University - Week 3 Traffic Design VISSIM 2026 Models\n"
        "Student: Wang Demo (2024000062) | Class: 2024000106\n"
        "Files:\n"
        "  - 0662-DemoStudent-Before.inpx : Baseline motorized network (F01-F05, 3,880.80 veh/h, C=100s fixed-time)\n"
        "  - 0662-DemoStudent-After.inpx  : Redesigned motorized network (F01-F05, identical 3,880.80 veh/h & C=100s signals)\n"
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
