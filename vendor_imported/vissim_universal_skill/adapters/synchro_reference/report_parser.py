# -*- coding: utf-8 -*-
"""
report_parser.py — Unified Parser for Synchro 11 & SimTraffic 11 Native Text Reports.

Supports:
  - Synchro 11 LVT (Lanes, Volumes, Timings) + HCM 2000 / HCM 2010 / HCM 6th merged reports
  - 3-Tier Approach Delay Fallback (P15 fix: HCM 6th Approach Delay -> LVT Approach Delay -> Control Delay)
  - Synchro 11 Arterial / Network Performance Summary reports
  - SimTraffic 11 Queuing and Blocking / Performance reports
"""
import re
from typing import Any, Dict, List, Optional


def _first_float(pattern: str, text: str, flags: int = re.IGNORECASE) -> Optional[float]:
    m = re.search(pattern, text, flags)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except Exception:
        return None


def _first_str(pattern: str, text: str, flags: int = re.IGNORECASE) -> Optional[str]:
    m = re.search(pattern, text, flags)
    return m.group(1).strip() if m else None


def parse_intersection_report(text: str, scenario_id: str = "") -> Dict[str, Any]:
    """Parse a merged LVT + HCM (2000/2010/6th) Synchro 11 text report."""
    cycle = _first_float(r"Cycle\s+Length[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    if cycle is None:
        cycle = _first_float(r"Actuated\s+Cycle\s+Length[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)

    delay = _first_float(r"HCM\s+(?:6th|2010|2000)?\s*(?:Signalized\s+)?Control\s+Delay[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    if delay is None:
        delay = _first_float(r"Intersection\s+Signal\s+Delay[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    if delay is None:
        delay = _first_float(r"Control\s+Delay\s*\(s\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)

    los = _first_str(r"HCM\s+(?:6th|2010|2000)?\s*(?:Signalized\s+)?LOS\s*[:\s]+([A-F])\b", text)
    if los is None:
        los = _first_str(r"Intersection\s+LOS\s*[:\s]+([A-F])\b", text)

    vc = _first_float(r"Volume\s+to\s+Capacity\s+ratio[^0-9]*([0-9]+\.[0-9]+)", text)
    if vc is None:
        vc = _first_float(r"ICU\s+([0-9]+(?:\.[0-9]+)?)%", text)
        if vc is not None:
            vc = round(vc / 100.0, 3)

    # 3-Tier Major (EB/WB) & Minor (NB/SB) Approach Delay extraction (P15 fix)
    eb_d = wb_d = nb_d = sb_d = None
    m_hcm6 = re.search(
        r"Approach\s+Delay,\s*s/veh\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)",
        text,
        re.IGNORECASE,
    )
    if m_hcm6:
        eb_d, wb_d, nb_d, sb_d = [float(m_hcm6.group(i)) for i in range(1, 5)]
    else:
        m_lvt = re.search(
            r"Approach\s+Delay\s*\(s\)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)",
            text,
            re.IGNORECASE,
        )
        if m_lvt:
            eb_d, wb_d, nb_d, sb_d = [float(m_lvt.group(i)) for i in range(1, 5)]

    major_delay = round((eb_d + wb_d) / 2.0, 2) if (eb_d is not None and wb_d is not None) else delay
    minor_delay = round((nb_d + sb_d) / 2.0, 2) if (nb_d is not None and sb_d is not None) else delay

    return {
        "scenario_id": scenario_id,
        "cycle_s": cycle,
        "control_delay_s": delay,
        "los": los or "N/A",
        "vc_ratio": vc,
        "major_delay_s": major_delay,
        "minor_delay_s": minor_delay,
    }


def parse_network_arterial_report(text: str, scenario_id: str = "") -> Dict[str, Any]:
    """Parse Synchro 11 Arterial / Network Performance Summary text report."""
    total_delay_hr = _first_float(r"Total\s+Delay\s*\(hr\)[^0-9]*([0-9,]+(?:\.[0-9]+)?)", text)
    if total_delay_hr is None:
        total_delay_hr = _first_float(r"Control\s+Delay\s*\(hr\)[^0-9]*([0-9,]+(?:\.[0-9]+)?)", text)
    total_stops = _first_float(r"Total\s+Stops[^0-9]*([0-9,]+(?:\.[0-9]+)?)", text)
    avg_speed = _first_float(r"Average\s+Speed\s*\((?:km/h|mph)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    if avg_speed is None:
        avg_speed = _first_float(r"Arterial\s+Speed[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    perf_index = _first_float(r"Performance\s+Index[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    queued_veh = _first_float(r"Queues\s+Over\s+Storage[^0-9]*([0-9]+(?:\.[0-9]+)?)", text) or 0.0
    stops_per_veh = _first_float(r"Stops\s*/\s*Veh[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    arterial_los = _first_str(r"Arterial\s+LOS\s*[:\s]+([A-F])\b", text)

    return {
        "scenario_id": scenario_id,
        "total_delay_hr": total_delay_hr,
        "total_stops": total_stops,
        "avg_speed": avg_speed,
        "performance_index": perf_index,
        "queues_over_storage": queued_veh,
        "stops_per_veh": stops_per_veh,
        "arterial_los": arterial_los or "N/A",
    }


def parse_simtraffic_queuing_report(text: str, scenario_id: str = "") -> Dict[str, Any]:
    """
    Parse SimTraffic 11 Queuing Information text report using Step 15 verified live field names:
      - Maximum Queue (m) / Max Queue (m)
      - 95th Queue (m)
      - Storage Bay Dist (m) / Storage Length (m)
      - Storage Blk Time (%) / Blocking Time (%)
      - Queuing Penalty (veh) & Network wide Queuing Penalty
    """
    max_q = _first_float(r"(?:Maximum|Max)\s+Queue\s*\((?:m|ft)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    q95 = _first_float(r"95th\s+Queue\s*\((?:m|ft)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    storage = _first_float(r"Storage\s+(?:Bay\s+Dist|Length)\s*\((?:m|ft)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    block_pct = _first_float(r"(?:Storage\s+Blk|Storage\s+Blocking|Blocking)\s+Time\s*\(%\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    q_penalty = _first_float(r"Queuing\s+Penalty\s*\(veh\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    net_q_penalty = _first_float(r"Network\s+wide\s+Queuing\s+Penalty[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    delay_s = _first_float(r"Delay\s*/\s*Veh\s*\(s\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)

    spillback = False
    if max_q is not None and storage is not None and storage > 0:
        spillback = max_q >= storage
    elif block_pct is not None and block_pct > 0.0:
        spillback = True

    return {
        "scenario_id": scenario_id,
        "method": "SimTraffic 11 Queuing Information",
        "max_queue": max_q,
        "queue_95th": q95,
        "storage_length": storage,
        "blocking_time_pct": block_pct if block_pct is not None else 0.0,
        "queuing_penalty_veh": q_penalty,
        "network_queuing_penalty": net_q_penalty,
        "delay_per_veh_s": delay_s,
        "spillback_detected": spillback,
    }


def parse_synchro_queue_spillback(text: str, scenario_id: str = "", storage_override_m: Optional[float] = None) -> Dict[str, Any]:
    """
    Parse Synchro 11 native LVT/HCM queue lengths (Queue Length 50th / 95th) and storage length
    for zero-human spillback evaluation (usable both independently and as SimTraffic fallback).
    """
    q50 = _first_float(r"Queue\s+Length\s+50th\s*\((?:m|ft)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    q95 = _first_float(r"Queue\s+Length\s+95th\s*\((?:m|ft)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    storage = storage_override_m if storage_override_m is not None else _first_float(
        r"(?:Turn\s+Bay|Storage)\s+Length\s*\((?:m|ft)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text
    )
    ratio = round(q95 / storage, 3) if (q95 is not None and storage not in (None, 0)) else None
    spillback = bool(ratio is not None and ratio > 1.0)
    if q50 is None and q95 is None:
        hcm_fb = parse_hcm_backofqueue(text, scenario_id=scenario_id, storage_override_m=storage_override_m)
        return {
            "scenario_id": scenario_id,
            "method": hcm_fb["method"],
            "queue_50th_m": hcm_fb["queue_50th_m"],
            "queue_95th_m": hcm_fb["queue_max_m"],
            "storage_length_m": hcm_fb["storage_length_m"],
            "q95_to_storage_ratio": hcm_fb["qmax_to_storage_ratio"],
            "spillback_detected": hcm_fb["spillback_detected"],
        }
    return {
        "scenario_id": scenario_id,
        "method": "Synchro LVT Native Queue",
        "queue_50th_m": q50,
        "queue_95th_m": q95,
        "storage_length_m": storage,
        "q95_to_storage_ratio": ratio,
        "spillback_detected": spillback,
    }


def parse_hcm_backofqueue(
    text: str,
    scenario_id: str = "",
    storage_override_m: Optional[float] = None,
    veh_len_m: float = 7.5,
) -> Dict[str, Any]:
    """
    Step 13 verified HCM 6th native queue fallback parser:
      - `%ile BackOfQ(50%), veh/ln` * 7.5 m -> Q50 (m)
      - `Q Serve(g_s) * Grp Sat Flow / 3600 * 7.5 m` -> Qmax (m)
    """
    boq50_veh = _first_float(r"%ile\s+BackOfQ\(50%\),\s*veh/ln[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    q_serve_s = _first_float(r"Q\s+Serve\(g_s\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)
    sat_flow = _first_float(r"Grp\s+Sat\s+Flow[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)

    q50_m = round(boq50_veh * veh_len_m, 2) if boq50_veh is not None else None
    qmax_m = round((q_serve_s * sat_flow / 3600.0) * veh_len_m, 2) if (q_serve_s is not None and sat_flow is not None) else None
    storage = storage_override_m
    if storage is None:
        storage = _first_float(r"(?:Turn\s+Bay|Storage)\s+Length\s*\((?:m|ft)\)[^0-9]*([0-9]+(?:\.[0-9]+)?)", text)

    ref_q = qmax_m if qmax_m is not None else q50_m
    ratio = round(ref_q / storage, 3) if (ref_q is not None and storage not in (None, 0)) else None
    return {
        "scenario_id": scenario_id,
        "method": "Synchro HCM 6th BackOfQ Fallback",
        "queue_50th_m": q50_m,
        "queue_max_m": qmax_m,
        "storage_length_m": storage,
        "qmax_to_storage_ratio": ratio,
        "spillback_detected": bool(ratio is not None and ratio > 1.0),
    }
