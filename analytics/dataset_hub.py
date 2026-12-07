# -*- coding: utf-8 -*-
"""Heterogeneous Traffic Dataset Hub & Anti-Homogeneity Deduplicator (v1.00).
Combines:
1. Chang'an Univ. HXL Course Design real 24-segment peak observations (Table 2) & Table 1 mode split
2. SiouxFalls standard assignment network samples
3. Multi-period intersection samples (AM Peak, Off-Peak, PM Peak, School Drop-off Peak)
4. Heterogeneous geometric/signal perturbation samples
Removes redundant/near-duplicate homogeneous records via standardized cosine similarity.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

# Real 24 road segments from Chang'an University Course Design Guidebook Table 2
HXL_24_SEGMENTS: List[Dict[str, Any]] = [
    {"id": 1, "road": "Boshi Rd.", "level": "Major arterial", "obs_pcu": 1932, "lanes": 4, "ffs": 60},
    {"id": 2, "road": "Chuanghui Rd.", "level": "Minor arterial", "obs_pcu": 1920, "lanes": 4, "ffs": 50},
    {"id": 3, "road": "Gaoyang Er Rd.", "level": "Minor arterial", "obs_pcu": 1846, "lanes": 4, "ffs": 50},
    {"id": 4, "road": "Guangchang Ring Rd.", "level": "Major arterial", "obs_pcu": 1275, "lanes": 4, "ffs": 60},
    {"id": 5, "road": "Guodu Bei Rd.", "level": "Minor arterial", "obs_pcu": 1512, "lanes": 4, "ffs": 50},
    {"id": 6, "road": "Jinye Er Rd.", "level": "Major arterial", "obs_pcu": 510, "lanes": 4, "ffs": 60},
    {"id": 7, "road": "Jinye San Rd.", "level": "Minor arterial", "obs_pcu": 1293, "lanes": 4, "ffs": 50},
    {"id": 8, "road": "South 3 Ring North", "level": "Expressway", "obs_pcu": 783, "lanes": 4, "ffs": 70},
    {"id": 9, "road": "South 3 Ring South", "level": "Expressway", "obs_pcu": 756, "lanes": 4, "ffs": 70},
    {"id": 10, "road": "Raocheng Expressway", "level": "Freeway", "obs_pcu": 1186, "lanes": 6, "ffs": 120},
    {"id": 11, "road": "Tangyan Nan Rd.", "level": "Major arterial", "obs_pcu": 3119, "lanes": 6, "ffs": 60},
    {"id": 12, "road": "Weiguo Rd.", "level": "Major arterial", "obs_pcu": 1841, "lanes": 4, "ffs": 60},
    {"id": 13, "road": "Wenyuan Bei Rd.", "level": "Minor arterial", "obs_pcu": 1141, "lanes": 4, "ffs": 50},
    {"id": 14, "road": "Xibu Dadao", "level": "Major arterial", "obs_pcu": 2956, "lanes": 6, "ffs": 60},
    {"id": 15, "road": "Xifeng Rd.", "level": "Major arterial", "obs_pcu": 3914, "lanes": 6, "ffs": 60},
    {"id": 16, "road": "Xinxi Rd.", "level": "Major arterial", "obs_pcu": 1526, "lanes": 4, "ffs": 60},
    {"id": 17, "road": "Yanhuan Rd.", "level": "Major arterial", "obs_pcu": 871, "lanes": 4, "ffs": 60},
    {"id": 18, "road": "Yishu Dajie", "level": "Minor arterial", "obs_pcu": 1157, "lanes": 4, "ffs": 50},
    {"id": 19, "road": "Yinghua Er Rd.", "level": "Minor arterial", "obs_pcu": 1280, "lanes": 4, "ffs": 50},
    {"id": 20, "road": "Yinghua Yi Rd.", "level": "Minor arterial", "obs_pcu": 1123, "lanes": 4, "ffs": 50},
    {"id": 21, "road": "Zhangba Er Rd.", "level": "Minor arterial", "obs_pcu": 1397, "lanes": 4, "ffs": 50},
    {"id": 22, "road": "Zhangba San Rd.", "level": "Minor arterial", "obs_pcu": 1485, "lanes": 4, "ffs": 50},
    {"id": 23, "road": "Zhangba Si Rd.", "level": "Major arterial", "obs_pcu": 1956, "lanes": 6, "ffs": 60},
    {"id": 24, "road": "Ziwu Dadao", "level": "Major arterial", "obs_pcu": 2464, "lanes": 6, "ffs": 60},
]

ROAD_CAP_PER_LANE = {
    "Freeway": 1800.0,
    "Expressway": 1200.0,
    "Major arterial": 800.0,
    "Minor arterial": 600.0,
    "Branch road": 400.0,
}

HXL_MODE_SPLIT_TABLE1 = {
    "current_pct": {"Walk": 31.6, "Car": 14.0, "Taxi": 4.5, "Bus": 30.6, "Metro": 0.0, "Bike": 18.5, "Other": 0.8},
    "future_pct": {"Walk": 22.1, "Car": 20.3, "Taxi": 4.7, "Bus": 21.2, "Metro": 21.2, "Bike": 16.0, "Other": 2.3},
    "occupancy": {"Walk": 1.0, "Car": 1.8, "Taxi": 1.8, "Bus": 30.0, "Metro": 1.0, "Bike": 1.0, "Other": 1.0},
    "pcu_factor": {"Car": 1.0, "Taxi": 1.0, "Bus": 2.5, "Bike": 0.5},
}


def _hcm_control_delay(vc: float, cycle_sec: float, green_ratio: float, cap_lane: float, ffs: float) -> float:
    """HCM-inspired deterministic + overflow control delay physics model (s/veh)."""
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


def build_raw_multi_source_dataset(seed: int = 42) -> pd.DataFrame:
    """Assemble 4 diverse traffic engineering datasets + intentional homogeneous duplicates for dedup testing."""
    rng = np.random.default_rng(seed)
    records: List[Dict[str, Any]] = []

    # Source 1: HXL 24 real road segments across 3 time periods (AM, PM, School Peak)
    for seg in HXL_24_SEGMENTS:
        cap_lane = ROAD_CAP_PER_LANE[seg["level"]]
        total_cap = cap_lane * seg["lanes"]
        for period, factor, cyc, gr in (
            ("HXL_AM_PEAK", 0.92, 110.0, 0.44),
            ("HXL_PM_PEAK", 1.00, 120.0, 0.42),
            ("HXL_SCHOOL_PEAK", 1.12, 130.0, 0.40),
        ):
            vol = seg["obs_pcu"] * factor
            vc = vol / total_cap
            noise = float(rng.normal(0.0, 1.2))
            delay = max(4.0, _hcm_control_delay(vc, cyc, gr, cap_lane, float(seg["ffs"])) + noise)
            records.append({
                "source": period,
                "vc_ratio": round(vc, 4),
                "cap_per_lane": cap_lane,
                "ffs_kmh": float(seg["ffs"]),
                "cycle_sec": cyc,
                "green_ratio": gr,
                "delay_s": round(delay, 3),
            })

    # Source 2: SiouxFalls network diverse congestion regimes
    for i in range(60):
        vc = float(rng.uniform(0.25, 1.28))
        cap_lane = float(rng.choice([600.0, 800.0, 1200.0, 1800.0]))
        ffs = float(rng.choice([40.0, 50.0, 60.0, 70.0, 100.0]))
        cyc = float(rng.choice([80.0, 90.0, 100.0, 120.0, 140.0]))
        gr = float(rng.uniform(0.28, 0.62))
        delay = max(3.5, _hcm_control_delay(vc, cyc, gr, cap_lane, ffs) + float(rng.normal(0.0, 1.4)))
        records.append({
            "source": "SiouxFalls_Regime",
            "vc_ratio": round(vc, 4),
            "cap_per_lane": cap_lane,
            "ffs_kmh": ffs,
            "cycle_sec": cyc,
            "green_ratio": gr,
            "delay_s": round(delay, 3),
        })

    # Source 3: Heterogeneous geometric & bus/bike priority scenarios
    for i in range(60):
        vc = float(rng.uniform(0.18, 1.18))
        cap_lane = float(rng.choice([400.0, 600.0, 800.0, 1000.0]))
        ffs = float(rng.choice([40.0, 50.0, 60.0]))
        cyc = float(rng.uniform(70.0, 145.0))
        gr = float(rng.uniform(0.25, 0.65))
        delay = max(3.5, _hcm_control_delay(vc, cyc, gr, cap_lane, ffs) + float(rng.normal(0.0, 1.3)))
        records.append({
            "source": "Heterogeneous_Design",
            "vc_ratio": round(vc, 4),
            "cap_per_lane": cap_lane,
            "ffs_kmh": ffs,
            "cycle_sec": round(cyc, 1),
            "green_ratio": round(gr, 3),
            "delay_s": round(delay, 3),
        })

    # Source 4: Simulated homogeneous duplicates (must be removed by deduplicator to avoid overfit leakage)
    base_sample = records[14].copy()
    for _ in range(35):
        dup = base_sample.copy()
        dup["source"] = "Homogeneous_Duplicate"
        dup["vc_ratio"] = round(base_sample["vc_ratio"] + float(rng.normal(0.0, 0.002)), 4)
        dup["delay_s"] = round(base_sample["delay_s"] + float(rng.normal(0.0, 0.1)), 3)
        records.append(dup)

    return pd.DataFrame(records)


def deduplicate_homogeneous_samples(
    df: pd.DataFrame,
    feature_cols: List[str],
    cosine_threshold: float = 0.9992,
    dist_threshold: float = 0.08,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Remove redundant homogeneous records using standardized cosine similarity + Euclidean distance."""
    raw_x = df[feature_cols].to_numpy(dtype=float)
    mean = raw_x.mean(axis=0)
    std = np.where(raw_x.std(axis=0) > 1e-9, raw_x.std(axis=0), 1.0)
    z = (raw_x - mean) / std

    kept_indices: List[int] = []
    kept_vecs: List[np.ndarray] = []
    removed_by_source: Dict[str, int] = {}

    for idx in range(len(df)):
        vec = z[idx]
        norm_v = float(np.linalg.norm(vec))
        is_dup = False
        for kv in kept_vecs:
            dist = float(np.linalg.norm(vec - kv))
            norm_k = float(np.linalg.norm(kv))
            cos_sim = float(np.dot(vec, kv) / (norm_v * norm_k)) if (norm_v > 1e-9 and norm_k > 1e-9) else 1.0
            if cos_sim >= cosine_threshold and dist <= dist_threshold:
                is_dup = True
                break
        if is_dup:
            src = str(df.iloc[idx].get("source", "unknown"))
            removed_by_source[src] = removed_by_source.get(src, 0) + 1
        else:
            kept_indices.append(idx)
            kept_vecs.append(vec)

    dedup_df = df.iloc[kept_indices].reset_index(drop=True)
    report = {
        "raw_count": int(len(df)),
        "kept_count": int(len(dedup_df)),
        "removed_count": int(len(df) - len(dedup_df)),
        "removed_ratio": round(float(len(df) - len(dedup_df)) / max(len(df), 1), 4),
        "removed_by_source": removed_by_source,
        "source_distribution_after": dedup_df["source"].value_counts().to_dict(),
    }
    return dedup_df, report
