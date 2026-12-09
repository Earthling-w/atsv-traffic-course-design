#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Bidirectional Cross-Software Bridges (ArcGIS <-> TransCAD <-> Synchro <-> VISSIM)."""

from __future__ import annotations

import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Tuple

from ir.canonical_ir_v130 import LinkIR, NetworkIR, NodeIR, SignalPhaseIR, SignalPlanIR, TurningVolumeIR


MOVEMENT_ORDER = ["EBL", "EBT", "EBR", "WBL", "WBT", "WBR", "NBL", "NBT", "NBR", "SBL", "SBT", "SBR"]


def ir_to_geojson(ir: NetworkIR, out_path: Path) -> Dict[str, Any]:
    """Export ATSV-IR links and nodes to GeoJSON for ArcGIS/QGIS interoperability."""
    node_map = {n.node_id: n for n in ir.nodes}
    features: List[Dict[str, Any]] = []
    for n in ir.nodes:
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [n.utm_x, n.utm_y]},
                "properties": {"entity": "node", "node_id": n.node_id, "name": n.name, "control": n.control_type},
            }
        )
    for lk in ir.links:
        nf = node_map[lk.from_node]
        nt = node_map[lk.to_node]
        vc = round(lk.assigned_flow_pcu_h / lk.capacity_pcu_h, 4) if lk.capacity_pcu_h > 0 else 0.0
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": [[nf.utm_x, nf.utm_y], [nt.utm_x, nt.utm_y]]},
                "properties": {
                    "entity": "link",
                    "link_id": lk.link_id,
                    "name": lk.name,
                    "lanes": lk.lanes,
                    "capacity": lk.capacity_pcu_h,
                    "flow": lk.assigned_flow_pcu_h,
                    "vc_ratio": vc,
                },
            }
        )
    fc = {"type": "FeatureCollection", "crs_epsg": ir.crs_epsg, "features": features}
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(fc, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "feature_count": len(features), "out_path": str(out_path)}


def ir_to_utdf_5tables(ir: NetworkIR, out_dir: Path) -> Dict[str, Any]:
    """Compile ATSV-IR into Synchro 11 UTDF 5-table CSV set (LAYOUT/LANES/VOLUMES/TIMING/PHASING)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. LAYOUT.csv
    layout_path = out_dir / "LAYOUT.csv"
    with layout_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["INTID", "X", "Y", "NAME", "CONTROL"])
        for n in ir.nodes:
            lx, ly = ir.utm_to_local(n.utm_x, n.utm_y)
            w.writerow([n.node_id, lx, ly, n.name, n.control_type])

    # 2. LANES.csv
    lanes_path = out_dir / "LANES.csv"
    with lanes_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["INTID", "LINKID", "LANES", "LENGTH_M", "CAPACITY_PCU_H", "FFS_KMH"])
        for lk in ir.links:
            w.writerow([lk.to_node, lk.link_id, lk.lanes, lk.length_m, lk.capacity_pcu_h, lk.free_flow_speed_kmh])

    # 3. VOLUMES.csv
    volumes_path = out_dir / "VOLUMES.csv"
    with volumes_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["INTID"] + MOVEMENT_ORDER + ["PHF", "HV_PCT", "DATA_SOURCE"])
        for tv in ir.turning_volumes:
            row = [tv.int_id] + [round(float(tv.volumes.get(m, 0.0)), 2) for m in MOVEMENT_ORDER]
            row.extend([tv.phf, tv.heavy_vehicle_pct, tv.data_source])
            w.writerow(row)

    # 4. TIMING.csv & 5. PHASING.csv
    timing_path = out_dir / "TIMING.csv"
    phasing_path = out_dir / "PHASING.csv"
    with timing_path.open("w", encoding="utf-8", newline="") as tfh, phasing_path.open(
        "w", encoding="utf-8", newline=""
    ) as pfh:
        tw = csv.writer(tfh)
        pw = csv.writer(pfh)
        tw.writerow(["INTID", "CYCLE_S", "OFFSET_S", "PHASE_ID", "GREEN_S", "YELLOW_S", "ALL_RED_S"])
        pw.writerow(["INTID", "PHASE_ID", "RING", "BARRIER", "MOVEMENTS", "MIN_GREEN_S"])
        for sp in ir.signal_plans:
            for ph in sp.phases:
                tw.writerow([sp.int_id, sp.cycle_s, sp.offset_s, ph.phase_id, ph.green_s, ph.yellow_s, ph.all_red_s])
                pw.writerow([sp.int_id, ph.phase_id, ph.ring, ph.barrier, "+".join(ph.movements), ph.min_green_s])

    return {
        "ok": True,
        "tables": ["LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"],
        "out_dir": str(out_dir),
    }


def synchro_timing_to_vissim_inpx(signal_plans: List[SignalPlanIR], inpx_in: Path, inpx_out: Path) -> Dict[str, Any]:
    """Closed-loop Synchro -> VISSIM injector: sync optimal cycle/splits/offsets into .inpx XML."""
    tree = ET.parse(str(inpx_in))
    root = tree.getroot()
    sc_container = root.find("signalControllers")
    if sc_container is None:
        sc_container = ET.SubElement(root, "signalControllers")

    updated_count = 0
    for sp in signal_plans:
        sc_el = None
        for existing in sc_container.findall("signalController"):
            if str(existing.attrib.get("no")) == str(sp.int_id):
                sc_el = existing
                break
        if sc_el is None:
            sc_el = ET.SubElement(sc_container, "signalController", {"no": str(sp.int_id), "type": "FixedTime"})
        sc_el.set("cycTm", "{:.1f}".format(sp.cycle_s))
        sc_el.set("offset", "{:.1f}".format(sp.offset_s))
        sc_el.set("source", "ATSV_Synchro11_Sync_v130")

        sgs = sc_el.find("sgs")
        if sgs is None:
            sgs = ET.SubElement(sc_el, "sgs")
        else:
            for child in list(sgs):
                sgs.remove(child)

        cursor = 0.0
        for ph in sp.phases:
            if ph.ring == 1:
                ET.SubElement(
                    sgs,
                    "signalGroup",
                    {
                        "no": str(ph.phase_id),
                        "name": "_".join(ph.movements),
                        "greenStart": "{:.1f}".format(cursor),
                        "greenEnd": "{:.1f}".format(cursor + ph.green_s),
                        "amber": "{:.1f}".format(ph.yellow_s),
                        "allRed": "{:.1f}".format(ph.all_red_s),
                    },
                )
                cursor += ph.green_s + ph.yellow_s + ph.all_red_s
        updated_count += 1

    Path(inpx_out).parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(inpx_out), encoding="utf-8", xml_declaration=True)
    return {"ok": True, "controllers_synced": updated_count, "out_inpx": str(inpx_out)}


def transcad_flows_to_vissim_inputs(
    boundary_flows: Dict[str, float],
    inpx_in: Path,
    inpx_out: Path,
    target_total_demand: Optional[float] = None,
) -> Dict[str, Any]:
    """Inject TransCAD boundary link volumes into VISSIM <vehicleInputs> with optional equal-demand scaling."""
    raw_total = sum(float(v) for v in boundary_flows.values())
    if raw_total <= 0:
        raise ValueError("TransCAD boundary flows sum must be positive")
    scale = (float(target_total_demand) / raw_total) if target_total_demand else 1.0

    tree = ET.parse(str(inpx_in))
    root = tree.getroot()
    vi_container = root.find("vehicleInputs")
    if vi_container is None:
        vi_container = ET.SubElement(root, "vehicleInputs")
    else:
        for child in list(vi_container):
            vi_container.remove(child)

    injected_total = 0.0
    for idx, (link_no, flow_val) in enumerate(sorted(boundary_flows.items()), start=1):
        scaled = round(float(flow_val) * scale, 2)
        injected_total += scaled
        vi = ET.SubElement(vi_container, "vehicleInput", {"no": str(idx), "link": str(link_no)})
        ti_cont = ET.SubElement(vi, "timeIntVehVols")
        ET.SubElement(ti_cont, "timeIntervalVehVolume", {"timeInt": "1 0", "volume": "{:.2f}".format(scaled)})

    Path(inpx_out).parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(inpx_out), encoding="utf-8", xml_declaration=True)
    return {
        "ok": True,
        "input_count": len(boundary_flows),
        "scale_factor": round(scale, 6),
        "injected_total_veh_h": round(injected_total, 2),
        "out_inpx": str(inpx_out),
    }
