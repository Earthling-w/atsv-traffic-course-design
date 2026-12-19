# -*- coding: utf-8 -*-
"""
ATSV v1.50 Dynamic CAD Drawing <-> VISSIM KPI Synchronization (1-to-1 aligned descriptions).

Every drawing subtitle is generated at build time from the fresh ATSV_v150_Week3_KPI.json.
The lane-count wording of each subtitle is aligned 1-to-1 with CONSISTENT_CALLOUT_TEXTS
(scripts/cad_text_consistency_v150.py) and with the After.inpx lane configuration:
  F01 After 2 lanes, F02/F03 3 lanes, F04 4 lanes, F05 3 lanes.
"""

from typing import Any, Dict

from scripts.cad_kpi_sync_v149 import (  # noqa: F401  (re-export)
    format_nonbreaking_pct,
    verify_drawing_kpi_sync,
)


BASE_DRAWING_DESCRIPTIONS = {
    ("F01", "Before"): "Before: Uncontrolled 7.0 m Two-Way Curb Cut | Direct Left-In/Out Conflict",
    ("F01", "After"): "After: RIRO Channelization + 2-Lane Flared Aux Access (45 m Taper) + Raised Island R=12 m",
    ("F02", "Before"): "Before: 4-Lane Section (2 Effective Lanes/Dir) + 2.5 m On-Street Parking Encroaching Outer Lane",
    ("F02", "After"): "After: Curb Parking Removed -> Full 6-Lane Section (3x3.5 m/dir) + 2.0 m Median",
    ("F03", "Before"): "Before: 2-Lane Signalized Approaches with Shared L+T Spillback",
    ("F03", "After"): "After: 3-Lane Widened Approach + 60 m Left-Turn Bay (3.25 m) + Right Slip Island",
    ("F04", "Before"): "Before: 2-Lane Approach + 25 m Short Turn Pocket + Evening Peak Spillback Across Through Lanes",
    ("F04", "After"): "After: 4-Lane Widened Approach (3 Through + 65 m Left Bay & Right Decel Lane) + Refuge Island",
    ("F05", "Before"): "Before: 1-Lane Undivided Approach/Dir (7.0 m Total) Mixed L/T/R Bottleneck",
    ("F05", "After"): "After: Symmetric 3-Lane Channelized Approaches (1L+1T+1TR, 45 m Taper) + Crosswalks",
}


def build_synced_drawing_subtitles(per_facility_kpi: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """Build all 10 drawing subtitles dynamically using exact VISSIM simulated LoS & delay."""
    out: Dict[str, str] = {}
    for (fid, stage), base_desc in BASE_DRAWING_DESCRIPTIONS.items():
        kpi = per_facility_kpi[stage][fid]
        los = str(kpi["los"])
        delay_s = float(kpi["avg_delay_s"])
        key = "{}_{}".format(fid, stage)
        out[key] = "{} (Delay {:.1f} s, LoS {})".format(base_desc, delay_s, los)
    return out
