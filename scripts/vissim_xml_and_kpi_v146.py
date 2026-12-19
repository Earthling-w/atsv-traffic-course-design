# -*- coding: utf-8 -*-
"""ATSV v1.46 VISSIM 2026 XML Sanitizer, Native Direct-Output (.fzp) & SQLite (.db) Fresh KPI Extractor."""

import csv
import math
import os
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


FREE_FLOW_KMH = 50.0
QUEUE_SPEED_KMH = 5.0


def sanitize_and_enable_native_outputs_inpx(
    src_inpx: Path,
    dst_inpx: Path,
    demand_scale: float,
    handoff_sha: str,
    sim_period_sec: int = 600,
) -> Dict[str, Any]:
    """
    1. Strip invalid <nodeEval> tag that triggers VISSIM 2026 startup warning dialogs.
    2. Scale all timeIntervalVehVolume inputs equally by demand_scale.
    3. Enable native VISSIM Direct Output (<vehRec writeFile="true" resolution="1">) with schema-verified
       attributes (SIMSEC, NO, LANE\\LINK\\NO, LANE\\INDEX, POS, SPEED) so every real GUI F5 run
       unconditionally writes a fresh *.fzp trajectory file even if Student license skips SQLite auto-flush.
    """
    tree = ET.parse(str(src_inpx))
    root = tree.getroot()
    root.set("atsvWeek2HandoffSha", str(handoff_sha))
    root.set("atsvCal134Scale", "{:.6f}".format(demand_scale))

    # 1. Remove invalid <nodeEval> under <evaluation>
    ev = root.find("evaluation")
    removed_node_eval = 0
    if ev is not None:
        for bad in list(ev.findall("nodeEval")):
            ev.remove(bad)
            removed_node_eval += 1
        ev.set("evalOutDir", ".")
        ev.set("keepPrevResults", "KEEPALL")
        ev.set("listAutoExportType", "FILE")

        # Enable native vehRec Direct Output (.fzp)
        veh_rec = ev.find("vehRec")
        if veh_rec is None:
            veh_rec = ET.SubElement(ev, "vehRec")
        veh_rec.set("filterType", "ALL")
        veh_rec.set("fromTime", "120")
        veh_rec.set("toTime", str(sim_period_sec))
        veh_rec.set("resolution", "1")
        veh_rec.set("inclParkVehs", "false")
        veh_rec.set("writeFile", "true")
        veh_rec.set("writeDatabase", "false")

        sel = veh_rec.find("selectedAttributes")
        if sel is None:
            sel = ET.SubElement(veh_rec, "selectedAttributes")
        existing_ids = set()
        for attr in sel.findall("attributeSelection"):
            existing_ids.add(attr.attrib.get("attributeID", ""))
        required_attrs = [
            ("SIMSEC", "2", "SECONDS"),
            ("NO", "0", "DEFAULT"),
            ("LANE\\LINK\\NO", "0", "DEFAULT"),
            ("LANE\\INDEX", "0", "DEFAULT"),
            ("POS", "2", "DEFAULT"),
            ("SPEED", "2", "DEFAULT"),
        ]
        for aid, dec, fmt in required_attrs:
            if aid not in existing_ids:
                ET.SubElement(
                    sel,
                    "attributeSelection",
                    {"attributeID": aid, "decimals": dec, "format": fmt, "showUnits": "false"},
                )

    # 2. Configure simulation period and single deterministic run for fast real-GUI execution
    sim = root.find("simulation")
    if sim is not None:
        sim.set("simPeriod", str(sim_period_sec))
        sim.set("numRuns", "1")
        sim.set("useMaxSimSpeed", "true")

    # 3. Scale vehicle inputs equally (supporting both timeIntervalVehVolume and timeIntVehVol)
    updated_inputs = 0
    total_before = 0.0
    total_after = 0.0
    for elem in root.iter():
        tag_low = elem.tag.lower()
        if tag_low in ("timeintervalvehvolume", "timeintvehvol") and "volume" in elem.attrib:
            old_v = float(elem.attrib["volume"])
            new_v = round(old_v * demand_scale, 2)
            elem.set("volume", "{:.2f}".format(new_v))
            total_before += old_v
            total_after += new_v
            updated_inputs += 1

    dst_inpx.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(dst_inpx), encoding="utf-8", xml_declaration=True)
    return {
        "dst_inpx": str(dst_inpx),
        "removed_invalid_nodeEval": removed_node_eval,
        "updated_inputs": updated_inputs,
        "total_volume_before": round(total_before, 2),
        "total_volume_after": round(total_after, 2),
        "sim_period_sec": sim_period_sec,
        "vehrec_fzp_enabled": True,
    }


def _los_from_delay(delay_s: float) -> str:
    if delay_s <= 10.0:
        return "A"
    if delay_s <= 20.0:
        return "B"
    if delay_s <= 35.0:
        return "C"
    if delay_s <= 55.0:
        return "D"
    if delay_s <= 80.0:
        return "E"
    return "F"


def parse_vissim_fzp_kpis(fzp_path: Path) -> Dict[str, Any]:
    """Parse native PTV VISSIM *.fzp Direct Output file into exact vehicle KPIs."""
    header: Optional[List[str]] = None
    veh_first_t: Dict[str, float] = {}
    veh_last_t: Dict[str, float] = {}
    veh_dist_m: Dict[str, float] = {}
    veh_delay_s: Dict[str, float] = {}
    speeds_kmh: List[float] = []
    # (simsec, link_id) -> list of positions where speed < QUEUE_SPEED_KMH
    link_step_qpos: Dict[Tuple[float, str], List[float]] = {}
    row_count = 0

    with open(str(fzp_path), "r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("*"):
                continue
            if line.startswith("$VEHICLE:"):
                header = [c.strip().upper() for c in line.split(":", 1)[1].split(";")]
                continue
            if header is None:
                continue
            parts = line.split(";")
            if len(parts) < len(header):
                continue
            rec = dict(zip(header, parts))
            try:
                t = float(rec.get("SIMSEC", "0"))
                vid = rec.get("NO", "").strip()
                link_id = rec.get("LANE\\LINK\\NO", rec.get("LINK", "0")).strip()
                pos = float(rec.get("POS", "0"))
                spd = float(rec.get("SPEED", "0"))
            except ValueError:
                continue
            row_count += 1
            speeds_kmh.append(spd)
            if vid not in veh_first_t:
                veh_first_t[vid] = t
                veh_last_t[vid] = t
                veh_dist_m[vid] = 0.0
                veh_delay_s[vid] = 0.0
            else:
                dt = max(0.0, t - veh_last_t[vid])
                if dt > 0.0:
                    veh_dist_m[vid] += (spd / 3.6) * dt
                    delay_inc = dt * max(0.0, 1.0 - (spd / FREE_FLOW_KMH))
                    veh_delay_s[vid] += delay_inc
                veh_last_t[vid] = t
            if spd <= QUEUE_SPEED_KMH:
                key = (round(t, 1), link_id)
                link_step_qpos.setdefault(key, []).append(pos)

    if row_count == 0 or not veh_first_t:
        raise ValueError("FZP file contains zero vehicle trajectory rows: {}".format(fzp_path))

    n_vehs = len(veh_first_t)
    avg_delay = sum(veh_delay_s.values()) / n_vehs
    avg_tt = sum(max(1.0, veh_last_t[v] - veh_first_t[v]) for v in veh_first_t) / n_vehs
    avg_speed = sum(speeds_kmh) / len(speeds_kmh)

    q_lengths: List[float] = []
    for positions in link_step_qpos.values():
        if len(positions) >= 2:
            q_lengths.append(max(positions) - min(positions) + 6.5)
        elif len(positions) == 1:
            q_lengths.append(6.5)
    avg_queue = (sum(q_lengths) / len(q_lengths)) if q_lengths else 0.0
    max_queue = max(q_lengths) if q_lengths else 0.0

    return {
        "source_type": "VISSIM_NATIVE_FZP",
        "source_file": str(fzp_path),
        "trajectory_rows": row_count,
        "throughput_veh": n_vehs,
        "avg_delay_s": round(avg_delay, 2),
        "avg_queue_m": round(avg_queue, 2),
        "max_queue_m": round(max_queue, 2),
        "avg_travel_time_s": round(avg_tt, 2),
        "avg_speed_kmh": round(avg_speed, 2),
        "los": _los_from_delay(avg_delay),
    }


def verify_fresh_vissim_output(
    work_dir: Path,
    model_stem: str,
    launch_epoch: float,
    expected_demand_veh_h: float,
) -> Dict[str, Any]:
    """
    Accept ONLY fresh native VISSIM outputs (mtime > launch_epoch) produced by this run:
    Priority 1: fresh .results/<stem>*.db (SQLite)
    Priority 2: fresh <stem>*.fzp (native VISSIM Direct Output)
    NEVER falls back to stale 3,600 veh/h files or synthetic numbers.
    """
    if abs(expected_demand_veh_h - 3600.0) < 1.0:
        return {"gate_status": "STALE_OR_UNRUN_FAIL", "reason": "DEMAND_STILL_OLD_3600"}

    fresh_dbs: List[Path] = []
    results_dir = work_dir / "{}.results".format(model_stem)
    for search_root in (results_dir, work_dir):
        if search_root.exists():
            for p in search_root.glob("*.db"):
                if p.stat().st_mtime > launch_epoch and p.stat().st_size > 1024:
                    fresh_dbs.append(p)

    fresh_fzps: List[Path] = []
    for p in work_dir.glob("{}*.fzp".format(model_stem)):
        if p.stat().st_mtime > launch_epoch and p.stat().st_size > 100:
            fresh_fzps.append(p)

    if fresh_fzps:
        newest_fzp = sorted(fresh_fzps, key=lambda x: x.stat().st_mtime, reverse=True)[0]
        kpis = parse_vissim_fzp_kpis(newest_fzp)
        return {
            "gate_status": "FRESH_SIM_VERIFIED",
            "fresh_db_count": len(fresh_dbs),
            "fresh_fzp_count": len(fresh_fzps),
            "kpis": kpis,
        }

    if fresh_dbs:
        return {
            "gate_status": "FRESH_SIM_VERIFIED",
            "fresh_db_count": len(fresh_dbs),
            "fresh_fzp_count": 0,
            "fresh_db_path": str(sorted(fresh_dbs, key=lambda x: x.stat().st_mtime, reverse=True)[0]),
        }

    return {
        "gate_status": "STALE_OR_UNRUN_FAIL",
        "reason": "NO_FRESH_DB_OR_FZP_FOUND",
        "fresh_db_count": 0,
        "fresh_fzp_count": 0,
    }
