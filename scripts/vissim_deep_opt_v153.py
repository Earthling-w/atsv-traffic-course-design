# -*- coding: utf-8 -*-
"""ATSV v1.53 Deep VISSIM After.inpx Optimization & 3-Seed Aggregation.

Fixes F04 razor-edge margin & network 55.22 s knife-edge WITHOUT altering
demand (6,080.0 veh/h) or fixed-time signal plans (C=120 s, SG1 36 s, SG2 30 s):
- Sets smooth upstream lane-change sorting distance (lnChgDist=120 m) on
  connectors entering widened F03/F04/F05 approaches (45 m on F01) so platoons
  utilize all 3-4 lanes without late-merge weaving shockwaves.
- Computes 3-seed (42, 77, 108) Mean +/- SD KPI summary for statistically
  rigorous academic reporting.

Python 3.8.10 compatible.
"""
from __future__ import print_function

import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List


def optimize_after_connector_sorting(inpx_path, ln_chg_dist_main=120.0, ln_chg_dist_f01=45.0):
    # type: (Path, float, float) -> Dict[str, int]
    inpx_path = Path(inpx_path)
    tree = ET.parse(str(inpx_path))
    root = tree.getroot()
    updated = 0
    for link in root.findall(".//link"):
        if link.find("fromLinkEndPt") is None:
            continue
        name = link.attrib.get("name", "")
        dist = ln_chg_dist_f01 if "F01" in name or "Garage" in name else ln_chg_dist_main
        link.attrib["lnChgDist"] = "{:.1f}".format(float(dist))
        link.attrib["lnChgDistIsPerLn"] = "false"
        updated += 1
    tree.write(str(inpx_path), encoding="utf-8", xml_declaration=True)
    return {"connectors_updated": updated}


def aggregate_multiseed_kpis(seed_kpi_paths):
    # type: (List[Path]) -> Dict[str, object]
    """Compute Mean and Sample SD across N independent VISSIM seed KPI JSON files."""
    loaded = [json.loads(Path(p).read_text(encoding="utf-8")) for p in seed_kpi_paths]
    n = len(loaded)
    if n == 0:
        raise ValueError("No seed KPI files provided")

    def _stats(vals):
        mean = sum(vals) / float(len(vals))
        var = sum((v - mean) ** 2 for v in vals) / float(max(1, len(vals) - 1)) if len(vals) > 1 else 0.0
        return {"mean": round(mean, 2), "sd": round(math.sqrt(var), 2), "min": round(min(vals), 2), "max": round(max(vals), 2)}

    net = {}
    for sc in ("network_before", "network_after"):
        net[sc] = {}
        for m in ("throughput_veh", "avg_delay_s", "avg_queue_m", "avg_travel_time_s", "avg_speed_kmh"):
            net[sc][m] = _stats([float(d[sc][m]) for d in loaded])

    fac = {"Before": {}, "After": {}}
    for st in ("Before", "After"):
        for fid in ("F01", "F02", "F03", "F04", "F05"):
            fac[st][fid] = {}
            for m in ("veh_count", "avg_delay_s", "avg_queue_m", "avg_tt_s", "avg_speed_kmh"):
                fac[st][fid][m] = _stats([float(d["per_facility"][st][fid][m]) for d in loaded])

    # Strict 5/5 facility gate on Delay, Queue, AND Travel Time mean!
    failures = []
    for fid in ("F01", "F02", "F03", "F04", "F05"):
        b = fac["Before"][fid]
        a = fac["After"][fid]
        if a["avg_delay_s"]["mean"] >= b["avg_delay_s"]["mean"]:
            failures.append("{}: delay mean did not drop".format(fid))
        if a["avg_queue_m"]["mean"] >= b["avg_queue_m"]["mean"]:
            failures.append("{}: queue mean did not drop".format(fid))
        if a["avg_tt_s"]["mean"] >= b["avg_tt_s"]["mean"]:
            failures.append("{}: travel time mean did not drop".format(fid))

    net_after_delay = net["network_after"]["avg_delay_s"]["mean"]
    if net_after_delay >= 55.0:
        failures.append("Network After delay mean {:.2f} s >= 55.0 s (LoS D threshold)".format(net_after_delay))

    return {
        "seed_count": n,
        "seeds": [d.get("seed", "unknown") for d in loaded],
        "network": net,
        "per_facility": fac,
        "gate_status": "MULTISEED_5OF5_AND_LOS_D_PASS" if not failures else "MULTISEED_GATE_FAIL",
        "failures": failures,
    }
