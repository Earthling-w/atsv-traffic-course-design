# -*- coding: utf-8 -*-
"""
metrics_evaluator.py — Verified Traffic Engineering Evaluation Calculators.

Implements:
  - OCTA Corridor Synchronization Performance Index (CSPI) + Tier 1-5
  - Synchro Performance Index (PI) = (D*1 + St*10 + Q*100) / 3600
  - Purdue Coordination Diagram (PCD) metrics (POG, Platoon Ratio Rp, HCM Arrival Type 1-6)
  - Webster Optimal Cycle Length reference
  - Multi-Scenario Before/After Improvement & Composite Ranking
"""
from typing import Any, Dict, List


def compute_octa_cspi(speed_mph: float, greens_per_red: float, stops_per_mile: float) -> Dict[str, Any]:
    """
    OCTA CSPI scoring:
      - Speed (mph): 15 -> 8 pts ... 34 -> 36 pts (piecewise linear clamp)
      - Greens per Red (NOT green_time/red_time): 1.0 -> 8 pts ... 5.0 -> 40 pts
      - Stops per Mile: 2.3 -> 17 pts ... 0.7 -> 33 pts (lower is better)
      - Tiers: Tier 1 (>80), Tier 2 (70-80), Tier 3 (60-70), Tier 4 (50-60), Tier 5 (<50)
    """
    def _lerp(val: float, x0: float, y0: float, x1: float, y1: float) -> float:
        if x1 == x0:
            return y0
        t = (val - x0) / (x1 - x0)
        t = max(0.0, min(1.0, t))
        return y0 + t * (y1 - y0)

    spd_pts = round(_lerp(speed_mph, 15.0, 8.0, 34.0, 36.0), 2)
    gpr_pts = round(_lerp(greens_per_red, 1.0, 8.0, 5.0, 40.0), 2)
    stp_pts = round(_lerp(stops_per_mile, 2.3, 17.0, 0.7, 33.0), 2)
    total = round(spd_pts + gpr_pts + stp_pts, 2)

    if total > 80.0:
        tier = "Tier 1"
    elif total >= 70.0:
        tier = "Tier 2"
    elif total >= 60.0:
        tier = "Tier 3"
    elif total >= 50.0:
        tier = "Tier 4"
    else:
        tier = "Tier 5"

    return {
        "speed_pts": spd_pts,
        "greens_per_red_pts": gpr_pts,
        "stops_per_mile_pts": stp_pts,
        "cspi_score": total,
        "tier": tier,
    }


def compute_synchro_pi(total_delay_sec: float, total_stops: float, queue_penalty_count: float = 0.0) -> float:
    """Synchro Performance Index: PI = (D * 1 + St * 10 + Q * 100) / 3600."""
    return round((float(total_delay_sec) * 1.0 + float(total_stops) * 10.0 + float(queue_penalty_count) * 100.0) / 3600.0, 3)


def compute_pcd_metrics(percent_on_green: float, green_ratio_g_over_c: float) -> Dict[str, Any]:
    """Compute Platoon Ratio (Rp = POG / (g/C)) and HCM Arrival Type (1-6)."""
    gc = max(0.05, min(0.95, float(green_ratio_g_over_c)))
    pog = max(0.0, min(1.0, float(percent_on_green)))
    rp = round(pog / gc, 3)
    if rp <= 0.50:
        at = 1
    elif rp <= 0.85:
        at = 2
    elif rp <= 1.15:
        at = 3
    elif rp <= 1.50:
        at = 4
    elif rp <= 2.00:
        at = 5
    else:
        at = 6
    return {"pog": pog, "g_over_c": gc, "platoon_ratio_rp": rp, "arrival_type": at}


def compute_webster_cycle(total_lost_time_s: float, sum_critical_flow_ratio_y: float) -> float:
    """Classic Webster optimal cycle length C0 = (1.5 * L + 5) / (1 - Y)."""
    y = min(0.92, max(0.05, float(sum_critical_flow_ratio_y)))
    return round((1.5 * float(total_lost_time_s) + 5.0) / (1.0 - y), 1)


def rank_scenarios(records: List[Dict[str, Any]], primary_metric: str = "control_delay_s", lower_is_better: bool = True) -> List[Dict[str, Any]]:
    """Rank scenarios by primary_metric and compute relative % change against the first (baseline) record."""
    if not records:
        return []
    base_val = records[0].get(primary_metric)
    enriched = []
    for rec in records:
        item = dict(rec)
        val = item.get(primary_metric)
        if base_val not in (None, 0) and val is not None:
            item["delta_vs_baseline_pct"] = round((float(val) - float(base_val)) / float(base_val) * 100.0, 2)
        else:
            item["delta_vs_baseline_pct"] = None
        enriched.append(item)

    valid = [r for r in enriched if r.get(primary_metric) is not None]
    invalid = [r for r in enriched if r.get(primary_metric) is None]
    valid.sort(key=lambda r: float(r[primary_metric]), reverse=(not lower_is_better))
    for idx, r in enumerate(valid, start=1):
        r["rank"] = idx
    for r in invalid:
        r["rank"] = None
    return valid + invalid


def compute_analytical_corridor_metrics(
    intersection_delays_s: List[float],
    spacings_m: List[float],
    free_flow_speed_kph: float = 50.0,
    corridor_volume_vph: float = 800.0,
    stops_per_int_ratio: float = 0.45,
) -> Dict[str, Any]:
    """
    Transparent Analytical Corridor Fallback (Step 14 Plan C):
    Aggregates individual Synchro HCM intersection delays + corridor geometry when SimTraffic Arterial Report
    is unavailable. Explicitly tagged `method='Analytical HCM Aggregation (Fallback)'`.
    """
    total_len_m = float(sum(spacings_m))
    total_len_km = max(0.1, total_len_m / 1000.0)
    total_len_mi = total_len_km * 0.621371
    free_tt_s = (total_len_km / max(10.0, float(free_flow_speed_kph))) * 3600.0
    sum_delay_s = float(sum(intersection_delays_s))
    total_tt_s = free_tt_s + sum_delay_s
    avg_speed_kph = round((total_len_km / (total_tt_s / 3600.0)), 2)
    avg_speed_mph = round(avg_speed_kph * 0.621371, 2)

    n_ints = max(1, len(intersection_delays_s))
    total_stops_per_veh = round(n_ints * float(stops_per_int_ratio), 2)
    stops_per_mile = round(total_stops_per_veh / max(0.1, total_len_mi), 2)
    greens_per_red = round(max(0.5, (n_ints - total_stops_per_veh) / max(0.25, total_stops_per_veh)), 2)

    cspi = compute_octa_cspi(avg_speed_mph, greens_per_red, stops_per_mile)
    total_delay_veh_s = sum_delay_s * float(corridor_volume_vph)
    total_stops_veh = total_stops_per_veh * float(corridor_volume_vph)
    pi = compute_synchro_pi(total_delay_veh_s, total_stops_veh, queue_penalty_count=0.0)

    return {
        "method": "Analytical HCM Aggregation (Fallback)",
        "corridor_length_m": total_len_m,
        "sum_control_delay_s": round(sum_delay_s, 2),
        "avg_speed_kph": avg_speed_kph,
        "avg_speed_mph": avg_speed_mph,
        "stops_per_mile": stops_per_mile,
        "greens_per_red": greens_per_red,
        "octa_cspi": cspi["cspi_score"],
        "octa_tier": cspi["tier"],
        "synchro_pi": pi,
    }
