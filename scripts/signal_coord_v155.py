# -*- coding: utf-8 -*-
"""ATSV v1.55 Webster Signal Split & Two-Way Arterial Green-Wave Coordinator.

Patches an existing zero-overlap VISSIM 2026 (FIXEDTIMESIMPLE) After .inpx to
produce the S2 (Geometry + Signal Coordination) model while keeping demand
(6,080.00 veh/h) and 1-to-1 CAD lane geometry 100% identical to S1.
"""
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Any, Tuple

CYCLE_S = 80
SG1_END_RED = 0
SG1_END_GREEN = 44   # g1 = 44 s, g1/C = 0.550 (+3 s amber + 2 s all-red -> 49 s)
SG2_END_RED = 49
SG2_END_GREEN = 75   # g2 = 26 s, g2/C = 0.325 (+3 s amber + 2 s all-red -> 80 s)
AMBER_S = 3

# Uniform 350 m intersection spacing (F03 x=0, F04 x=350, F05 x=700):
# Half-cycle alternating offset (0, 40, 0) yields symmetric EB + WB green waves.
GREEN_WAVE_OFFSETS = {
    "1": 0,    # SC 1: F03 Upstream 4-Leg (x=0 m)
    "2": 40,   # SC 2: F04 Downstream T-Major (x=350 m)
    "3": 0,    # SC 3: F05 Yinghua Er / Wenyuan Bei (x=700 m)
}


def compute_green_wave_bandwidth(
    cycle_s: float = 80.0,
    g_main_s: float = 44.0,
    offsets: Tuple[float, float, float] = (0.0, 40.0, 0.0),
    spacings_m: Tuple[float, float] = (350.0, 350.0),
    speed_kmh: float = 42.0,
) -> Dict[str, Any]:
    """Compute exact EB and WB continuous through-corridor green-wave bandwidth (s)."""
    v_ms = speed_kmh / 3.6
    t12 = spacings_m[0] / v_ms
    t23 = spacings_m[1] / v_ms

    def _dir_bw(off_a: float, off_b: float, off_c: float, tab: float, tbc: float) -> float:
        # Sample 0.1 s grid across one full cycle for exact periodic interval intersection
        step = 0.1
        n = int(round(cycle_s / step))
        ok_both = 0
        ok_ab = 0
        for i in range(n):
            t0 = i * step
            in_a = ((t0 - off_a) % cycle_s) < g_main_s
            in_b = ((t0 + tab - off_b) % cycle_s) < g_main_s
            in_c = ((t0 + tab + tbc - off_c) % cycle_s) < g_main_s
            if in_a and in_b:
                ok_ab += 1
                if in_c:
                    ok_both += 1
        return round(ok_both * step, 1), round(ok_ab * step, 1)

    eb_full, eb_12 = _dir_bw(offsets[0], offsets[1], offsets[2], t12, t23)
    wb_full, wb_32 = _dir_bw(offsets[2], offsets[1], offsets[0], t23, t12)
    return {
        "cycle_s": cycle_s,
        "g_main_s": g_main_s,
        "speed_kmh": speed_kmh,
        "travel_time_350m_s": round(t12, 2),
        "offsets_s": list(offsets),
        "eb_corridor_bw_s": eb_full,
        "wb_corridor_bw_s": wb_full,
        "eb_f03_f04_bw_s": eb_12,
        "wb_f05_f04_bw_s": wb_32,
        "symmetric_two_way": abs(eb_full - wb_full) <= 0.2 and eb_full >= 15.0,
    }


def build_s2_coordinated_inpx(s1_after_inpx: Path, s2_out_inpx: Path) -> Dict[str, Any]:
    """Create S2 (Geometry + Webster Split + Two-Way Green-Wave) .inpx from S1 After .inpx."""
    s1_after_inpx = Path(s1_after_inpx)
    s2_out_inpx = Path(s2_out_inpx)
    s2_out_inpx.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(s1_after_inpx), str(s2_out_inpx))

    tree = ET.parse(str(s2_out_inpx))
    root = tree.getroot()

    # Strip any internal developer attributes on <network>
    for attr in list(root.attrib.keys()):
        if attr.startswith("atsv"):
            del root.attrib[attr]

    patched_scs = []
    clamped_unused_sgs = 0
    for sc in root.findall("./signalControllers/signalController"):
        sc_no = str(sc.attrib.get("no", "1"))
        off = GREEN_WAVE_OFFSETS.get(sc_no, 0)
        sc.set("cycTm", str(CYCLE_S))
        sc.set("offset", str(off))

        for sg in sc.findall(".//signalGroup"):
            sg_no = str(sg.attrib.get("no", ""))
            if sg_no == "1":
                sg.set("endRed", str(SG1_END_RED))
                sg.set("endGreen", str(SG1_END_GREEN))
                sg.set("amber", str(AMBER_S))
            elif sg_no == "2":
                sg.set("endRed", str(SG2_END_RED))
                sg.set("endGreen", str(SG2_END_GREEN))
                sg.set("amber", str(AMBER_S))
            else:
                # Mirror unused SGs cleanly inside [0, CYCLE_S] so VISSIM 2026 raises 0 warnings
                odd = int(sg_no) % 2 == 1 if sg_no.isdigit() else True
                if odd:
                    sg.set("endRed", str(SG1_END_RED))
                    sg.set("endGreen", str(SG1_END_GREEN))
                else:
                    sg.set("endRed", str(SG2_END_RED))
                    sg.set("endGreen", str(SG2_END_GREEN))
                sg.set("amber", str(AMBER_S))
                clamped_unused_sgs += 1

        patched_scs.append({"sc_no": sc_no, "cycTm": CYCLE_S, "offset": off})

    n_heads = len(root.findall("./signalHeads/signalHead"))
    tree.write(str(s2_out_inpx), encoding="utf-8", xml_declaration=True)

    return {
        "source_s1_inpx": str(s1_after_inpx),
        "output_s2_inpx": str(s2_out_inpx),
        "cycle_s": CYCLE_S,
        "sg1_green_s": SG1_END_GREEN - SG1_END_RED,
        "sg2_green_s": SG2_END_GREEN - SG2_END_RED,
        "g1_over_c": round((SG1_END_GREEN - SG1_END_RED) / float(CYCLE_S), 4),
        "g2_over_c": round((SG2_END_GREEN - SG2_END_RED) / float(CYCLE_S), 4),
        "patched_scs": patched_scs,
        "clamped_unused_sgs": clamped_unused_sgs,
        "signal_heads_preserved": n_heads,
        "green_wave": compute_green_wave_bandwidth(CYCLE_S, SG1_END_GREEN - SG1_END_RED),
    }
