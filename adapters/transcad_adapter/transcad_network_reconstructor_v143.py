# -*- coding: utf-8 -*-
"""ATSV v1.43 Instructor Three Week 2 Calibration & TransCAD Multi-Round Network Reconstructor.

1. Implements Prof. Instructor Three's official Table 1 correction:
   Future Metro mode share 21.2% -> 13.4% (total mode sum 107.8% -> exact 100.0%).
2. Solves classmate feedback on unrealistic automated TransCAD road-network drawing:
   Runs multi-round iterative reconstruction (R0 Baseline -> R1 Snap & Planar Split ->
   R2 Midblock Centroid Re-Anchor & Smooth -> R3 Full Topology + HCM Capacity + Cal 13.4%),
   scores every candidate across 6 objective 0-100 realism criteria, and selects the
   mathematically optimal road network for TransCAD assignment & Week 3 Worst-5 LoS ranking.
"""

from __future__ import print_function

import copy
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Prof. Instructor Three's corrected Table 1 (b25094c3267c0d33e00c0a7b5b9beee0.jpg + Metro=13.4%)
DING_TABLE1_CORRECTED_V143 = {
    "current_mode_pct": {
        "Walk": 31.6,
        "Car": 14.0,
        "Taxi": 4.5,
        "Bus": 30.6,
        "Metro": 0.0,
        "Bike_Escooter": 18.5,
        "Other": 0.8,
    },
    "future_mode_pct_original_typo": {
        "Walk": 22.1,
        "Car": 20.3,
        "Taxi": 4.7,
        "Bus": 21.2,
        "Metro": 21.2,
        "Bike_Escooter": 16.0,
        "Other": 2.3,
    },
    "future_mode_pct_corrected": {
        "Walk": 22.1,
        "Car": 20.3,
        "Taxi": 4.7,
        "Bus": 21.2,
        "Metro": 13.4,
        "Bike_Escooter": 16.0,
        "Other": 2.3,
    },
    "occupancy_person": {
        "Walk": 1.0,
        "Car": 1.8,
        "Taxi": 1.8,
        "Bus": 30.0,
        "Metro": None,
        "Bike_Escooter": 1.0,
        "Other": 1.0,
    },
    "pcu_factor": {
        "Walk": 0.0,
        "Car": 1.0,
        "Taxi": 1.0,
        "Bus": 2.5,
        "Metro": 0.0,
        "Bike_Escooter": 0.5,
        "Other": 0.0,
    },
}


def compute_ding_mode_split_metrics():
    # type: () -> Dict[str, Any]
    """Verify exact 100.0% closure and compute motorized PCU per person-trip factors."""
    cur = DING_TABLE1_CORRECTED_V143["current_mode_pct"]
    fut = DING_TABLE1_CORRECTED_V143["future_mode_pct_corrected"]
    old_fut = DING_TABLE1_CORRECTED_V143["future_mode_pct_original_typo"]
    occ = DING_TABLE1_CORRECTED_V143["occupancy_person"]
    pcu = DING_TABLE1_CORRECTED_V143["pcu_factor"]

    cur_sum = round(sum(cur.values()), 4)
    fut_sum = round(sum(fut.values()), 4)
    old_sum = round(sum(old_fut.values()), 4)

    def _motor_pcu_per_person(mode_dict):
        total = 0.0
        for m in ("Car", "Taxi", "Bus"):
            share = float(mode_dict[m]) / 100.0
            total += (share / float(occ[m])) * float(pcu[m])
        return round(total, 6)

    cur_motor = _motor_pcu_per_person(cur)
    fut_motor = _motor_pcu_per_person(fut)
    old_renorm_motor = round(_motor_pcu_per_person(old_fut) / (old_sum / 100.0), 6)

    return {
        "current_sum_pct": cur_sum,
        "future_original_typo_sum_pct": old_sum,
        "future_corrected_sum_pct": fut_sum,
        "future_metro_corrected_pct": fut["Metro"],
        "is_exact_100_pct": abs(fut_sum - 100.0) < 1e-6 and abs(cur_sum - 100.0) < 1e-6,
        "current_motorized_pcu_per_person": cur_motor,
        "future_corrected_motorized_pcu_per_person": fut_motor,
        "future_motorized_growth_ratio_vs_current": round(fut_motor / cur_motor, 4),
        "delta_vs_naive_1078_renormalization_pct": round(((fut_motor - old_renorm_motor) / old_renorm_motor) * 100.0, 2),
    }


def _dist(p1, p2):
    # type: (Tuple[float, float], Tuple[float, float]) -> float
    return math.hypot(p2[0] - p1[0], p2[1] - p1[1])


def _seg_intersect(a, b, c, d):
    # type: (Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float]) -> Optional[Tuple[float, float]]
    """Return proper interior intersection point of segments AB and CD (excluding shared endpoints)."""
    if min(_dist(a, c), _dist(a, d), _dist(b, c), _dist(b, d)) < 1e-3:
        return None
    x1, y1 = a
    x2, y2 = b
    x3, y3 = c
    x4, y4 = d
    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < 1e-9:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
    u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / denom
    if 0.02 < t < 0.98 and 0.02 < u < 0.98:
        return (round(x1 + t * (x2 - x1), 2), round(y1 + t * (y2 - y1), 2))
    return None


def _point_to_segment_dist(p, a, b):
    # type: (Tuple[float, float], Tuple[float, float], Tuple[float, float]) -> Tuple[float, Tuple[float, float]]
    vx, vy = b[0] - a[0], b[1] - a[1]
    l2 = vx * vx + vy * vy
    if l2 < 1e-9:
        return _dist(p, a), a
    t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / l2))
    proj = (round(a[0] + t * vx, 2), round(a[1] + t * vy, 2))
    return _dist(p, proj), proj


def _turn_angle_deg(a, b, c):
    # type: (Tuple[float, float], Tuple[float, float], Tuple[float, float]) -> float
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n1 = math.hypot(v1[0], v1[1])
    n2 = math.hypot(v2[0], v2[1])
    if n1 < 1e-6 or n2 < 1e-6:
        return 180.0
    cos_v = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos_v))


def _connected_components(node_ids, links):
    # type: (List[str], List[Dict[str, Any]]) -> int
    adj = {nid: set() for nid in node_ids}
    for lk in links:
        u, v = lk["from_node"], lk["to_node"]
        if u in adj and v in adj:
            adj[u].add(v)
            adj[v].add(u)
    visited = set()
    comps = 0
    for nid in node_ids:
        if nid not in visited:
            comps += 1
            stack = [nid]
            while stack:
                cur = stack.pop()
                if cur in visited:
                    continue
                visited.add(cur)
                for nxt in adj[cur]:
                    if nxt not in visited:
                        stack.append(nxt)
    return comps


def evaluate_network_realism(network, reference_centerlines=None):
    # type: (Dict[str, Any], Optional[Dict[str, List[Tuple[float, float]]]]) -> Dict[str, Any]
    """Score a TransCAD network candidate across 6 objective realism dimensions (0-100)."""
    nodes = {n["id"]: n for n in network["nodes"]}
    links = network["links"]
    road_links = [lk for lk in links if not lk.get("is_connector")]
    connectors = [lk for lk in links if lk.get("is_connector")]

    # 1. Connectivity
    comps = _connected_components(list(nodes.keys()), links)
    conn_score = 100.0 if comps == 1 else max(0.0, 100.0 - 30.0 * (comps - 1))

    # 2. Topology cleanliness (duplicates, zero-length, unsplit planar crossings)
    seen_pairs = set()
    dup_count = 0
    zero_len_count = 0
    for lk in links:
        u, v = lk["from_node"], lk["to_node"]
        if u == v or _dist((nodes[u]["x"], nodes[u]["y"]), (nodes[v]["x"], nodes[v]["y"])) < 1.0:
            zero_len_count += 1
        key = tuple(sorted((u, v)))
        if key in seen_pairs:
            dup_count += 1
        seen_pairs.add(key)

    crossing_count = 0
    for i in range(len(road_links)):
        a = (nodes[road_links[i]["from_node"]]["x"], nodes[road_links[i]["from_node"]]["y"])
        b = (nodes[road_links[i]["to_node"]]["x"], nodes[road_links[i]["to_node"]]["y"])
        for j in range(i + 1, len(road_links)):
            c = (nodes[road_links[j]["from_node"]]["x"], nodes[road_links[j]["from_node"]]["y"])
            d = (nodes[road_links[j]["to_node"]]["x"], nodes[road_links[j]["to_node"]]["y"])
            if _seg_intersect(a, b, c, d) is not None:
                crossing_count += 1

    topo_pen = dup_count * 15.0 + zero_len_count * 20.0 + crossing_count * 25.0
    topo_score = max(0.0, round(100.0 - topo_pen, 2))

    # 3. Centerline fidelity (mean deviation from reference road alignment)
    mean_dev_m = 0.0
    if reference_centerlines:
        devs = []
        for lk in road_links:
            ref_pts = reference_centerlines.get(lk.get("road_name", ""))
            if ref_pts and len(ref_pts) >= 2:
                mid_x = 0.5 * (nodes[lk["from_node"]]["x"] + nodes[lk["to_node"]]["x"])
                mid_y = 0.5 * (nodes[lk["from_node"]]["y"] + nodes[lk["to_node"]]["y"])
                d_min = min(
                    _point_to_segment_dist((mid_x, mid_y), ref_pts[k], ref_pts[k + 1])[0]
                    for k in range(len(ref_pts) - 1)
                )
                devs.append(d_min)
        if devs:
            mean_dev_m = round(sum(devs) / len(devs), 2)
    fidelity_score = max(0.0, round(100.0 - mean_dev_m * 4.5, 2))

    # 4. Angular smoothness (penalize sharp < 35 deg hairpins on same road)
    sharp_kinks = 0
    by_road = {}  # type: Dict[str, List[Dict[str, Any]]]
    for lk in road_links:
        by_road.setdefault(lk.get("road_name", ""), []).append(lk)
    for rname, rlks in by_road.items():
        if not rname:
            continue
        inc = {}  # type: Dict[str, List[str]]
        for lk in rlks:
            inc.setdefault(lk["from_node"], []).append(lk["to_node"])
            inc.setdefault(lk["to_node"], []).append(lk["from_node"])
        for mid_id, nbrs in inc.items():
            if len(nbrs) == 2:
                ang = _turn_angle_deg(
                    (nodes[nbrs[0]]["x"], nodes[nbrs[0]]["y"]),
                    (nodes[mid_id]["x"], nodes[mid_id]["y"]),
                    (nodes[nbrs[1]]["x"], nodes[nbrs[1]]["y"]),
                )
                if ang < 145.0:  # Deviation > 35 deg from straight alignment
                    sharp_kinks += 1
    smooth_score = max(0.0, round(100.0 - sharp_kinks * 18.0, 2))

    # 5. Centroid connector realism (should NOT attach directly to 4-way signalized intersections)
    road_degree = {}  # type: Dict[str, int]
    for lk in road_links:
        road_degree[lk["from_node"]] = road_degree.get(lk["from_node"], 0) + 1
        road_degree[lk["to_node"]] = road_degree.get(lk["to_node"], 0) + 1
    bad_connectors = 0
    for ck in connectors:
        target = ck["to_node"] if nodes[ck["from_node"]].get("is_centroid") else ck["from_node"]
        if road_degree.get(target, 0) >= 3:
            bad_connectors += 1
    connector_score = max(0.0, round(100.0 - bad_connectors * 22.0, 2))

    # 6. Traffic plausibility (Cal 13.4% exact 100.0% mode sum + AB/BA capacity bounds)
    mode_sum = float(network.get("meta", {}).get("mode_split_sum_pct", 107.8))
    metro_pct = float(network.get("meta", {}).get("metro_pct", 21.2))
    cap_issues = sum(
        1 for lk in road_links
        if lk.get("ab_capacity", 0) < 400 or lk.get("ba_capacity", 0) < 400
    )
    plaus_pen = (25.0 if abs(mode_sum - 100.0) > 0.05 else 0.0) + (15.0 if abs(metro_pct - 13.4) > 0.05 else 0.0) + cap_issues * 10.0
    plaus_score = max(0.0, round(100.0 - plaus_pen, 2))

    weighted_total = round(
        0.20 * conn_score
        + 0.25 * topo_score
        + 0.15 * fidelity_score
        + 0.10 * smooth_score
        + 0.15 * connector_score
        + 0.15 * plaus_score,
        2,
    )
    return {
        "total_score": weighted_total,
        "connectivity_score": conn_score,
        "topology_cleanliness_score": topo_score,
        "centerline_fidelity_score": fidelity_score,
        "angular_smoothness_score": smooth_score,
        "centroid_connector_realism_score": connector_score,
        "traffic_plausibility_score": plaus_score,
        "diagnostics": {
            "connected_components": comps,
            "duplicate_links": dup_count,
            "zero_length_links": zero_len_count,
            "unsplit_planar_crossings": crossing_count,
            "mean_centerline_dev_m": mean_dev_m,
            "sharp_kinks": sharp_kinks,
            "centroid_to_intersection_violations": bad_connectors,
            "capacity_issues": cap_issues,
            "mode_split_sum_pct": mode_sum,
            "metro_pct": metro_pct,
        },
    }


def _build_r1_snap_and_planar_split(raw_net, snap_tol_m=6.0):
    # type: (Dict[str, Any], float) -> Dict[str, Any]
    net = copy.deepcopy(raw_net)
    # 1. Snap near-duplicate non-centroid nodes
    merged_map = {}  # type: Dict[str, str]
    kept_nodes = []  # type: List[Dict[str, Any]]
    for n in net["nodes"]:
        if n.get("is_centroid"):
            kept_nodes.append(n)
            merged_map[n["id"]] = n["id"]
            continue
        matched = None
        for kn in kept_nodes:
            if not kn.get("is_centroid") and _dist((n["x"], n["y"]), (kn["x"], kn["y"])) <= snap_tol_m:
                matched = kn["id"]
                break
        if matched is not None:
            merged_map[n["id"]] = matched
        else:
            kept_nodes.append(n)
            merged_map[n["id"]] = n["id"]

    # Remap links & remove zero-length and duplicates
    clean_links = []  # type: List[Dict[str, Any]]
    seen = set()
    for lk in net["links"]:
        u = merged_map[lk["from_node"]]
        v = merged_map[lk["to_node"]]
        if u == v:
            continue
        key = tuple(sorted((u, v)))
        if key in seen:
            continue
        seen.add(key)
        lk2 = copy.deepcopy(lk)
        lk2["from_node"] = u
        lk2["to_node"] = v
        clean_links.append(lk2)

    nodes_by_id = {n["id"]: n for n in kept_nodes}

    # 2. Split unsplit planar crossings between road links
    split_idx = 1
    changed = True
    while changed and split_idx <= 20:
        changed = False
        road_indices = [i for i, lk in enumerate(clean_links) if not lk.get("is_connector")]
        for idx_a in range(len(road_indices)):
            i = road_indices[idx_a]
            li = clean_links[i]
            a = (nodes_by_id[li["from_node"]]["x"], nodes_by_id[li["from_node"]]["y"])
            b = (nodes_by_id[li["to_node"]]["x"], nodes_by_id[li["to_node"]]["y"])
            for idx_b in range(idx_a + 1, len(road_indices)):
                j = road_indices[idx_b]
                lj = clean_links[j]
                c = (nodes_by_id[lj["from_node"]]["x"], nodes_by_id[lj["from_node"]]["y"])
                d = (nodes_by_id[lj["to_node"]]["x"], nodes_by_id[lj["to_node"]]["y"])
                pt = _seg_intersect(a, b, c, d)
                if pt is not None:
                    new_nid = "N_SPLIT_%02d" % split_idx
                    split_idx += 1
                    new_node = {"id": new_nid, "x": pt[0], "y": pt[1], "is_centroid": False}
                    kept_nodes.append(new_node)
                    nodes_by_id[new_nid] = new_node

                    def _split_link(orig, mid_id):
                        l1 = copy.deepcopy(orig)
                        l1["id"] = orig["id"] + "_a"
                        l1["to_node"] = mid_id
                        l2 = copy.deepcopy(orig)
                        l2["id"] = orig["id"] + "_b"
                        l2["from_node"] = mid_id
                        return l1, l2

                    li1, li2 = _split_link(li, new_nid)
                    lj1, lj2 = _split_link(lj, new_nid)
                    # Replace higher index first
                    clean_links.pop(j)
                    clean_links.pop(i)
                    clean_links.extend([li1, li2, lj1, lj2])
                    changed = True
                    break
            if changed:
                break

    net["nodes"] = kept_nodes
    net["links"] = clean_links
    net.setdefault("meta", {})["reconstruction_stage"] = "R1_Snap_And_Planar_Split"
    return net


def _build_r2_midblock_and_smooth(r1_net, reference_centerlines=None):
    # type: (Dict[str, Any], Optional[Dict[str, List[Tuple[float, float]]]]) -> Dict[str, Any]
    net = copy.deepcopy(r1_net)
    nodes_by_id = {n["id"]: n for n in net["nodes"]}

    # 1. Project road nodes gently onto reference centerlines if deviation > 3m (eliminates zig-zag kinks)
    if reference_centerlines:
        road_nodes = {}  # type: Dict[str, set]
        for lk in net["links"]:
            if not lk.get("is_connector") and lk.get("road_name"):
                road_nodes.setdefault(lk["from_node"], set()).add(lk["road_name"])
                road_nodes.setdefault(lk["to_node"], set()).add(lk["road_name"])
        for nid, rnames in road_nodes.items():
            n = nodes_by_id[nid]
            if len(rnames) == 1:
                rname = next(iter(rnames))
                ref_pts = reference_centerlines.get(rname)
                if ref_pts and len(ref_pts) >= 2:
                    best_d, best_pt = min(
                        (_point_to_segment_dist((n["x"], n["y"]), ref_pts[k], ref_pts[k + 1]) for k in range(len(ref_pts) - 1)),
                        key=lambda x: x[0],
                    )
                    if best_d > 2.0:
                        n["x"], n["y"] = best_pt[0], best_pt[1]
            elif len(rnames) == 2:
                r_list = sorted(rnames)
                pts_a = reference_centerlines.get(r_list[0])
                pts_b = reference_centerlines.get(r_list[1])
                if pts_a and pts_b and len(pts_a) >= 2 and len(pts_b) >= 2:
                    ipt = _seg_intersect(pts_a[0], pts_a[-1], pts_b[0], pts_b[-1])
                    if ipt is not None:
                        n["x"], n["y"] = ipt[0], ipt[1]

    # 2. Re-anchor centroid connectors away from 3+/4-way intersections to mid-block tap nodes
    road_links = [lk for lk in net["links"] if not lk.get("is_connector")]
    connectors = [lk for lk in net["links"] if lk.get("is_connector")]
    road_degree = {}  # type: Dict[str, int]
    for lk in road_links:
        road_degree[lk["from_node"]] = road_degree.get(lk["from_node"], 0) + 1
        road_degree[lk["to_node"]] = road_degree.get(lk["to_node"], 0) + 1

    tap_idx = 1
    new_connectors = []
    for ck in connectors:
        c_is_from = bool(nodes_by_id[ck["from_node"]].get("is_centroid"))
        c_id = ck["from_node"] if c_is_from else ck["to_node"]
        t_id = ck["to_node"] if c_is_from else ck["from_node"]
        if road_degree.get(t_id, 0) >= 3:
            # Find nearest incident road link and insert a mid-block tap node
            inc_idx = next(
                (idx for idx, rlk in enumerate(road_links) if rlk["from_node"] == t_id or rlk["to_node"] == t_id),
                None,
            )
            if inc_idx is not None:
                rlk = road_links.pop(inc_idx)
                nu = nodes_by_id[rlk["from_node"]]
                nv = nodes_by_id[rlk["to_node"]]
                mid_x = round(0.5 * (nu["x"] + nv["x"]), 2)
                mid_y = round(0.5 * (nu["y"] + nv["y"]), 2)
                tap_id = "N_TAP_%02d" % tap_idx
                tap_idx += 1
                tap_node = {"id": tap_id, "x": mid_x, "y": mid_y, "is_centroid": False}
                net["nodes"].append(tap_node)
                nodes_by_id[tap_id] = tap_node

                r1 = copy.deepcopy(rlk)
                r1["id"] = rlk["id"] + "_m1"
                r1["to_node"] = tap_id
                r2 = copy.deepcopy(rlk)
                r2["id"] = rlk["id"] + "_m2"
                r2["from_node"] = tap_id
                road_links.extend([r1, r2])

                ck2 = copy.deepcopy(ck)
                ck2["from_node"] = c_id
                ck2["to_node"] = tap_id
                new_connectors.append(ck2)
                continue
        new_connectors.append(ck)

    net["links"] = road_links + new_connectors
    net.setdefault("meta", {})["reconstruction_stage"] = "R2_Midblock_And_Smooth"
    return net


def _build_r3_full_ding_calibrated(r2_net):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    net = copy.deepcopy(r2_net)
    ding = compute_ding_mode_split_metrics()
    for lk in net["links"]:
        if lk.get("is_connector"):
            lk["ab_capacity"] = 9999
            lk["ba_capacity"] = 9999
            continue
        lanes = max(2, int(lk.get("lanes_per_dir", 2)))
        cap_per_lane = 1650 if lk.get("road_class") == "arterial" else 1350
        lk["lanes_per_dir"] = lanes
        lk["ab_capacity"] = lanes * cap_per_lane
        lk["ba_capacity"] = lanes * cap_per_lane
    net.setdefault("meta", {}).update({
        "reconstruction_stage": "R3_Full_Topology_Capacity_Cal134",
        "mode_split_sum_pct": ding["future_corrected_sum_pct"],
        "metro_pct": ding["future_metro_corrected_pct"],
        "motorized_pcu_per_person": ding["future_corrected_motorized_pcu_per_person"],
    })
    return net


def reconstruct_and_select_optimal_network(raw_network, reference_centerlines=None):
    # type: (Dict[str, Any], Optional[Dict[str, List[Tuple[float, float]]]]) -> Dict[str, Any]
    """Run 4 iterative network reconstructions (R0..R3), compare all metrics, and return winner."""
    r0 = copy.deepcopy(raw_network)
    r0.setdefault("meta", {})["reconstruction_stage"] = "R0_Raw_Baseline"
    r1 = _build_r1_snap_and_planar_split(r0)
    r2 = _build_r2_midblock_and_smooth(r1, reference_centerlines=reference_centerlines)
    r3 = _build_r3_full_ding_calibrated(r2)

    candidates = [
        ("R0_Raw_Baseline", r0),
        ("R1_Snap_And_Planar_Split", r1),
        ("R2_Midblock_And_Smooth", r2),
        ("R3_Full_Topology_Capacity_Cal134", r3),
    ]
    scored = []
    for name, cand_net in candidates:
        ev = evaluate_network_realism(cand_net, reference_centerlines=reference_centerlines)
        scored.append({
            "candidate": name,
            "score": ev["total_score"],
            "evaluation": ev,
            "node_count": len(cand_net["nodes"]),
            "link_count": len(cand_net["links"]),
            "network": cand_net,
        })

    ranked = sorted(scored, key=lambda x: x["score"], reverse=True)
    winner = ranked[0]
    return {
        "winner_name": winner["candidate"],
        "winner_score": winner["score"],
        "winner_network": winner["network"],
        "comparison_table": [
            {
                "candidate": item["candidate"],
                "total_score": item["score"],
                "connectivity": item["evaluation"]["connectivity_score"],
                "topology": item["evaluation"]["topology_cleanliness_score"],
                "fidelity": item["evaluation"]["centerline_fidelity_score"],
                "smoothness": item["evaluation"]["angular_smoothness_score"],
                "connector_realism": item["evaluation"]["centroid_connector_realism_score"],
                "traffic_plausibility": item["evaluation"]["traffic_plausibility_score"],
                "diagnostics": item["evaluation"]["diagnostics"],
            }
            for item in scored
        ],
        "cal_calibration": compute_ding_mode_split_metrics(),
    }


def build_sample_xifeng_corridor_with_defects():
    # type: () -> Tuple[Dict[str, Any], Dict[str, List[Tuple[float, float]]]]
    """Construct a realistic Xifeng Rd. corridor fixture with typical auto-draw defects for testing."""
    ref_centerlines = {
        "Xifeng_Rd": [(0.0, 200.0), (800.0, 200.0)],
        "Cross_Rd_West": [(200.0, 0.0), (200.0, 400.0)],
        "Cross_Rd_East": [(600.0, 0.0), (600.0, 400.0)],
    }
    raw_net = {
        "meta": {"mode_split_sum_pct": 107.8, "metro_pct": 21.2},
        "nodes": [
            {"id": "N1", "x": 0.0, "y": 200.0, "is_centroid": False},
            {"id": "N2", "x": 400.0, "y": 218.0, "is_centroid": False},  # Off-centerline kink!
            {"id": "N3", "x": 800.0, "y": 200.0, "is_centroid": False},
            {"id": "N3_dup", "x": 803.0, "y": 201.0, "is_centroid": False},  # Near-duplicate node!
            {"id": "N4", "x": 200.0, "y": 0.0, "is_centroid": False},
            {"id": "N5", "x": 200.0, "y": 400.0, "is_centroid": False},
            {"id": "N6", "x": 600.0, "y": 0.0, "is_centroid": False},
            {"id": "N7", "x": 600.0, "y": 400.0, "is_centroid": False},
            {"id": "Z1", "x": 380.0, "y": 80.0, "is_centroid": True},
        ],
        "links": [
            # Unsplit planar crossings with Cross_Rd_West & Cross_Rd_East!
            {"id": "L1", "road_name": "Xifeng_Rd", "road_class": "arterial", "from_node": "N1", "to_node": "N2", "lanes_per_dir": 2, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L2", "road_name": "Xifeng_Rd", "road_class": "arterial", "from_node": "N2", "to_node": "N3", "lanes_per_dir": 2, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L2_dup", "road_name": "Xifeng_Rd", "road_class": "arterial", "from_node": "N2", "to_node": "N3_dup", "lanes_per_dir": 2, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L3", "road_name": "Cross_Rd_West", "road_class": "collector", "from_node": "N4", "to_node": "N5", "lanes_per_dir": 2, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L4", "road_name": "Cross_Rd_East", "road_class": "collector", "from_node": "N6", "to_node": "N7", "lanes_per_dir": 2, "ab_capacity": 0, "ba_capacity": 0},
            # Centroid connected directly to intersection/kink node
            {"id": "C1", "road_name": "Connector_Z1", "is_connector": True, "from_node": "Z1", "to_node": "N2", "ab_capacity": 9999, "ba_capacity": 9999},
        ],
    }
    return raw_net, ref_centerlines


def render_reconstruction_report_md(result):
    # type: (Dict[str, Any]) -> str
    ding = result["cal_calibration"]
    lines = [
        "# ATSV v1.43 TransCAD 路网多次重构对比与指导教师丙 13.4% 标定报告",
        "",
        "## 一、指导教师丙第二周出行方式比例订正核验（Table 1）",
        "",
        "- 原表格未来年合计：`%.1f%%`（Metro 误印为 `21.2%%`）" % ding["future_original_typo_sum_pct"],
        "- 订正后未来年合计：**`%.1f%%`**（Metro 改为 **`%.1f%%`**，精确闭合）" % (
            ding["future_corrected_sum_pct"],
            ding["future_metro_corrected_pct"],
        ),
        "- 现状机动化折算系数：`%.6f PCU/人次` -> 订正后未来年：`%.6f PCU/人次`（增长倍率 `%.4fx`）" % (
            ding["current_motorized_pcu_per_person"],
            ding["future_corrected_motorized_pcu_per_person"],
            ding["future_motorized_growth_ratio_vs_current"],
        ),
        "- 相对按 `107.8%%` 粗暴归一化的偏差修正：`+%.2f%%`" % ding["delta_vs_naive_1078_renormalization_pct"],
        "",
        "## 二、TransCAD 路网四轮重构定量对比（自动选优）",
        "",
        "**自动优选方案**：`%s`（综合真实度得分 **`%.2f / 100`**）" % (
            result["winner_name"],
            result["winner_score"],
        ),
        "",
        "| 重构轮次 | 综合得分 | 连通性 | 拓扑洁净度 | 中心线贴合 | 线形平顺 | 质心连杆合理性 | 交通参数合理性 | 未打断交叉 | 重复路段 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in result["comparison_table"]:
        d = row["diagnostics"]
        lines.append(
            "| `%s` | **%.2f** | %.1f | %.1f | %.1f | %.1f | %.1f | %.1f | %d | %d |"
            % (
                row["candidate"],
                row["total_score"],
                row["connectivity"],
                row["topology"],
                row["fidelity"],
                row["smoothness"],
                row["connector_realism"],
                row["traffic_plausibility"],
                d["unsplit_planar_crossings"],
                d["duplicate_links"],
            )
        )
    lines.append("")
    return "\n".join(lines)
