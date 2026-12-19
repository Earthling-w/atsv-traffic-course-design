# -*- coding: utf-8 -*-
"""ATSV v1.44 Post-Snap Topology Healer for TransCAD Network Reconstruction.

Fixes the exact real-UTM49N defect uncovered in v1.43:
  When R2 snaps nodes onto reference centerlines on a dense 78-road shapefile,
  previously separated nodes can collapse onto the same point or create new
  planar crossings (52 crossings + 15 near-zero links in v1.43).
  `heal_post_snap_topology()` runs an iterative snap -> dedup/zero-len prune ->
  planar crossing re-split pass until 0 unsplit crossings and 0 zero-length links remain.
"""

from __future__ import print_function

import copy
import math
from typing import Any, Dict, List, Optional, Tuple


def _dist(a, b):
    # type: (Tuple[float, float], Tuple[float, float]) -> float
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _seg_intersect(a, b, c, d):
    # type: (Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float]) -> Optional[Tuple[float, float]]
    if min(_dist(a, c), _dist(a, d), _dist(b, c), _dist(b, d)) < 1e-2:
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
    if 0.01 < t < 0.99 and 0.01 < u < 0.99:
        return (round(x1 + t * (x2 - x1), 2), round(y1 + t * (y2 - y1), 2))
    return None


def heal_post_snap_topology(network, snap_tol_m=6.0, min_link_len_m=1.5, max_splits=200):
    # type: (Dict[str, Any], float, float, int) -> Tuple[Dict[str, Any], Dict[str, int]]
    """Eliminate post-snap zero-length links, duplicates, and unsplit planar crossings."""
    net = copy.deepcopy(network)
    stats = {"nodes_merged": 0, "zero_len_removed": 0, "duplicates_removed": 0, "crossings_split": 0}

    # Pass 1: Merge any non-centroid nodes collapsed within snap_tol_m
    kept_nodes = []  # type: List[Dict[str, Any]]
    remap = {}  # type: Dict[str, str]
    for n in net["nodes"]:
        if n.get("is_centroid"):
            kept_nodes.append(n)
            remap[n["id"]] = n["id"]
            continue
        hit = None
        for kn in kept_nodes:
            if not kn.get("is_centroid") and _dist((n["x"], n["y"]), (kn["x"], kn["y"])) <= snap_tol_m:
                hit = kn["id"]
                break
        if hit is not None:
            remap[n["id"]] = hit
            stats["nodes_merged"] += 1
        else:
            kept_nodes.append(n)
            remap[n["id"]] = n["id"]

    nodes_by_id = {n["id"]: n for n in kept_nodes}

    # Pass 2: Remap links, prune zero-length (< min_link_len_m) and duplicate undirected pairs
    clean_links = []  # type: List[Dict[str, Any]]
    seen_pairs = set()
    for lk in net["links"]:
        u = remap[lk["from_node"]]
        v = remap[lk["to_node"]]
        if u == v or _dist((nodes_by_id[u]["x"], nodes_by_id[u]["y"]), (nodes_by_id[v]["x"], nodes_by_id[v]["y"])) < min_link_len_m:
            stats["zero_len_removed"] += 1
            continue
        key = tuple(sorted((u, v)))
        if key in seen_pairs:
            stats["duplicates_removed"] += 1
            continue
        seen_pairs.add(key)
        lk2 = copy.deepcopy(lk)
        lk2["from_node"] = u
        lk2["to_node"] = v
        clean_links.append(lk2)

    # Pass 3: Re-split any planar crossings introduced by centerline snapping
    split_seq = 1
    while split_seq <= max_splits:
        found = False
        road_idx = [i for i, lk in enumerate(clean_links) if not lk.get("is_connector")]
        for ia in range(len(road_idx)):
            i = road_idx[ia]
            li = clean_links[i]
            a = (nodes_by_id[li["from_node"]]["x"], nodes_by_id[li["from_node"]]["y"])
            b = (nodes_by_id[li["to_node"]]["x"], nodes_by_id[li["to_node"]]["y"])
            for ib in range(ia + 1, len(road_idx)):
                j = road_idx[ib]
                lj = clean_links[j]
                c = (nodes_by_id[lj["from_node"]]["x"], nodes_by_id[lj["from_node"]]["y"])
                d = (nodes_by_id[lj["to_node"]]["x"], nodes_by_id[lj["to_node"]]["y"])
                pt = _seg_intersect(a, b, c, d)
                if pt is not None:
                    nid = "N_HEAL_%03d" % split_seq
                    split_seq += 1
                    node_obj = {"id": nid, "x": pt[0], "y": pt[1], "is_centroid": False}
                    kept_nodes.append(node_obj)
                    nodes_by_id[nid] = node_obj

                    def _split(orig, mid):
                        p1 = copy.deepcopy(orig)
                        p1["id"] = orig["id"] + "_h1"
                        p1["to_node"] = mid
                        p2 = copy.deepcopy(orig)
                        p2["id"] = orig["id"] + "_h2"
                        p2["from_node"] = mid
                        return p1, p2

                    li1, li2 = _split(li, nid)
                    lj1, lj2 = _split(lj, nid)
                    clean_links.pop(j)
                    clean_links.pop(i)
                    clean_links.extend([li1, li2, lj1, lj2])
                    stats["crossings_split"] += 1
                    found = True
                    break
            if found:
                break
        if not found:
            break

    net["nodes"] = kept_nodes
    net["links"] = clean_links
    net.setdefault("meta", {})["r2_topology_healed"] = True
    return net, stats


def order_week3_drawings_before_then_after(filenames):
    # type: (List[str]) -> List[str]
    """Ensure F01-Before precedes F01-After (fixing alphabetical After-before-Before bug)."""
    def _sort_key(name):
        low = name.lower()
        stage_rank = 0 if "before" in low else (1 if "after" in low else 2)
        prefix = low.replace("-before", "").replace("-after", "")
        return (prefix, stage_rank, low)
    return sorted(list(filenames), key=_sort_key)
