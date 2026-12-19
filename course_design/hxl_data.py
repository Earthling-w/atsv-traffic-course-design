# -*- coding: utf-8 -*-
"""Chang'an University Hailiang Xinyingli (HXL) Course Design Reference Data (v1.00)."""
from __future__ import annotations

import math
from typing import Any, Dict, List

HXL_24_SEGMENTS: List[Dict[str, Any]] = [
    {"id": 1, "road": "Boshi Rd.", "level": "Major arterial", "obs_pcu": 1932, "lanes": 4, "ffs": 60, "len_km": 2.4},
    {"id": 2, "road": "Chuanghui Rd.", "level": "Minor arterial", "obs_pcu": 1920, "lanes": 4, "ffs": 50, "len_km": 2.1},
    {"id": 3, "road": "Gaoyang Er Rd.", "level": "Minor arterial", "obs_pcu": 1846, "lanes": 4, "ffs": 50, "len_km": 1.9},
    {"id": 4, "road": "Guangchang Ring Rd.", "level": "Major arterial", "obs_pcu": 1275, "lanes": 4, "ffs": 60, "len_km": 1.6},
    {"id": 5, "road": "Guodu Bei Rd.", "level": "Minor arterial", "obs_pcu": 1512, "lanes": 4, "ffs": 50, "len_km": 2.3},
    {"id": 6, "road": "Jinye Er Rd.", "level": "Major arterial", "obs_pcu": 510, "lanes": 4, "ffs": 60, "len_km": 3.2},
    {"id": 7, "road": "Jinye San Rd.", "level": "Minor arterial", "obs_pcu": 1293, "lanes": 4, "ffs": 50, "len_km": 3.0},
    {"id": 8, "road": "South 3 Ring North", "level": "Expressway", "obs_pcu": 783, "lanes": 4, "ffs": 70, "len_km": 4.5},
    {"id": 9, "road": "South 3 Ring South", "level": "Expressway", "obs_pcu": 756, "lanes": 4, "ffs": 70, "len_km": 4.5},
    {"id": 10, "road": "Raocheng Expressway", "level": "Freeway", "obs_pcu": 1186, "lanes": 6, "ffs": 120, "len_km": 5.2},
    {"id": 11, "road": "Tangyan Nan Rd.", "level": "Major arterial", "obs_pcu": 3119, "lanes": 6, "ffs": 60, "len_km": 3.6},
    {"id": 12, "road": "Weiguo Rd.", "level": "Major arterial", "obs_pcu": 1841, "lanes": 4, "ffs": 60, "len_km": 2.8},
    {"id": 13, "road": "Wenyuan Bei Rd.", "level": "Minor arterial", "obs_pcu": 1141, "lanes": 4, "ffs": 50, "len_km": 2.2},
    {"id": 14, "road": "Xibu Dadao", "level": "Major arterial", "obs_pcu": 2956, "lanes": 6, "ffs": 60, "len_km": 4.8},
    {"id": 15, "road": "Xifeng Rd.", "level": "Major arterial", "obs_pcu": 3914, "lanes": 6, "ffs": 60, "len_km": 5.1},
    {"id": 16, "road": "Xinxi Rd.", "level": "Major arterial", "obs_pcu": 1526, "lanes": 4, "ffs": 60, "len_km": 2.0},
    {"id": 17, "road": "Yanhuan Rd.", "level": "Major arterial", "obs_pcu": 871, "lanes": 4, "ffs": 60, "len_km": 2.5},
    {"id": 18, "road": "Yishu Dajie", "level": "Minor arterial", "obs_pcu": 1157, "lanes": 4, "ffs": 50, "len_km": 1.8},
    {"id": 19, "road": "Yinghua Er Rd.", "level": "Minor arterial", "obs_pcu": 1280, "lanes": 4, "ffs": 50, "len_km": 2.1},
    {"id": 20, "road": "Yinghua Yi Rd.", "level": "Minor arterial", "obs_pcu": 1123, "lanes": 4, "ffs": 50, "len_km": 2.0},
    {"id": 21, "road": "Zhangba Er Rd.", "level": "Minor arterial", "obs_pcu": 1397, "lanes": 4, "ffs": 50, "len_km": 3.1},
    {"id": 22, "road": "Zhangba San Rd.", "level": "Minor arterial", "obs_pcu": 1485, "lanes": 4, "ffs": 50, "len_km": 3.0},
    {"id": 23, "road": "Zhangba Si Rd.", "level": "Major arterial", "obs_pcu": 1956, "lanes": 6, "ffs": 60, "len_km": 3.8},
    {"id": 24, "road": "Ziwu Dadao", "level": "Major arterial", "obs_pcu": 2464, "lanes": 6, "ffs": 60, "len_km": 4.9},
]

ROAD_CAP_PER_LANE: Dict[str, float] = {
    "Freeway": 1800.0,
    "Expressway": 1200.0,
    "Major arterial": 800.0,
    "Minor arterial": 600.0,
    "Branch road": 400.0,
}

HXL_MODE_SPLIT_TABLE1: Dict[str, Any] = {
    "current_pct": {"Walk": 31.6, "Car": 14.0, "Taxi": 4.5, "Bus": 30.6, "Metro": 0.0, "Bike": 18.5, "Other": 0.8},
    # Instructor Three Week-2 official correction (v1.43): Metro 21.2 -> 13.4, future sum = 100.0.
    "future_pct": {"Walk": 22.1, "Car": 20.3, "Taxi": 4.7, "Bus": 21.2, "Metro": 13.4, "Bike": 16.0, "Other": 2.3},
    "occupancy": {"Walk": 1.0, "Car": 1.8, "Taxi": 1.8, "Bus": 30.0, "Metro": 1.0, "Bike": 1.0, "Other": 1.0},
    "pcu_factor": {"Car": 1.0, "Taxi": 1.0, "Bus": 2.5, "Bike": 0.5},
}


def compute_hcm_delay(vc: float, cycle_sec: float, green_ratio: float, cap_lane: float, ffs: float) -> float:
    vc_c = max(0.05, min(vc, 1.45))
    c = max(40.0, cycle_sec)
    g_c = max(0.18, min(green_ratio, 0.72))
    x = min(vc_c, 0.999)
    d1 = 0.5 * c * ((1.0 - g_c) ** 2) / max(1.0 - x * g_c, 0.05)
    cap_eff = max(cap_lane * g_c, 150.0)
    t_hr = 0.25
    term = (vc_c - 1.0) + math.sqrt(max((vc_c - 1.0) ** 2 + (8.0 * 0.5 * vc_c) / (cap_eff * t_hr), 1e-9))
    d2 = 900.0 * t_hr * term
    speed_pen = 6.0 * max(0.0, (70.0 - ffs) / 30.0) * (vc_c ** 2)
    return max(3.5, d1 + d2 + speed_pen)
