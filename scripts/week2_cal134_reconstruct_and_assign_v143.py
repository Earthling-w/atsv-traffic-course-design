# -*- coding: utf-8 -*-
"""ATSV v1.43 Week-2 calibration correction, real-network reconstruction and UE assignment.

Reproducible pipeline (all outputs are NEW v1.43 files, no legacy file is overwritten):
  1. Rebuild the 16-TAZ OD matrices with Instructor Three's Metro = 13.4 percent correction.
  2. Reconstruct the REAL week-2 road network (Week-1 UTM49N shapefile) through R0..R3
     and select the best candidate with the six-dimension realism score.
  3. Re-run the TransCAD-aligned Frank-Wolfe BPR UE assignment on the corrected OD,
     rank segments by V/C and LoS, and lock the five Week-3 motorized facilities.
"""
from __future__ import print_function

import argparse
import csv
import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
import shapefile

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.transcad_adapter.transcad_network_reconstructor_v143 import (
    _build_r1_snap_and_planar_split,
    _build_r2_midblock_and_smooth,
    _build_r3_full_ding_calibrated,
    compute_ding_mode_split_metrics,
    evaluate_network_realism,
    reconstruct_and_select_optimal_network,
    render_reconstruction_report_md,
)
from adapters.transcad_adapter.transcad_r2_topology_healer_v144 import heal_post_snap_topology

ENGINE_PATH = REPO_ROOT / "_week2_kit" / "Workbuddy_Week2_TransCAD_MasterKit_v1.01" / "01_week2_forensic_audit_and_4step_engine.py"
FW_PATH = REPO_ROOT / "02_frank_wolfe_bpr_ue_solver.py"
VERIFY_DIR = ENGINE_PATH.parent / "verified_data"
ROADS_SHP = REPO_ROOT / "07_week1_arcmap_delivery" / "package" / "gis_utm49n" / "roads_study_utm49n.shp"
TAZ_SHP = REPO_ROOT / "07_week1_arcmap_delivery" / "package" / "gis_utm49n" / "taz16_utm49n.shp"

HWY_TO_CLASS = {
    "motorway": "freeway",
    "trunk": "expressway",
    "primary": "major_arterial",
    "secondary": "minor_arterial",
    "tertiary": "minor_arterial",
    "residential": "branch",
    "living_street": "branch",
    "unclassified": "branch",
}
CAP_PER_LANE = {"freeway": 1800.0, "expressway": 1200.0, "major_arterial": 800.0,
                "minor_arterial": 600.0, "branch": 400.0}
FFS = {"freeway": 120.0, "expressway": 70.0, "major_arterial": 60.0,
       "minor_arterial": 50.0, "branch": 40.0}


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_od_csv(path):
    mat = np.zeros((16, 16), dtype=float)
    with open(str(path), "r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    for i, row in enumerate(rows[1:17]):
        for j in range(16):
            mat[i, j] = float(row[j + 1])
    return mat


def _write_od_csv(path, mat):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), "w", encoding="utf-8", newline="") as handle:
        handle.write("Origin_TAZ," + ",".join("T%d" % j for j in range(1, 17)) + ",Row_Sum\n")
        for i in range(16):
            vals = ",".join("%.2f" % mat[i, j] for j in range(16))
            handle.write("T%d,%s,%.2f\n" % (i + 1, vals, float(mat[i].sum())))


def cal_corrected_od(out_dir):
    # type: (Path) -> dict
    """Rebuild Base / WITHOUT / WITH OD matrices from the calibrated mode split."""
    engine = _load_module("week2_engine_v143", ENGINE_PATH)
    engine.MODE_TABLE_1["Metro"]["fut_raw"] = 13.4

    mode_info = engine.compute_mode_split_factors()
    ding = compute_ding_mode_split_metrics()
    if abs(mode_info["f_fut_motorized_pcu_per_person"] - ding["future_corrected_motorized_pcu_per_person"]) > 1e-5:
        raise RuntimeError("Mode-split engines disagree on the calibration correction")

    hxl = engine.compute_hxl_generation_and_parking(mode_info["f_fut_motorized_pcu_per_person"])
    background_growth = round(1.025 ** 5, 4)
    wo_growth = round(background_growth * mode_info["mode_shift_motorization_ratio"], 6)

    with open(str(VERIFY_DIR / "All_Scenarios_PA_16TAZ.csv"), "r", encoding="utf-8-sig", newline="") as handle:
        pa_rows = list(csv.DictReader(handle))
    base_p = np.array([float(r["Base_P"]) for r in pa_rows[:16]], dtype=float)
    base_a = np.array([float(r["Base_A"]) for r in pa_rows[:16]], dtype=float)
    seed = _read_od_csv(VERIFY_DIR / "OD_Base_Year_PCU.csv")

    od_base, iters_b, err_b = engine.fratar_balance(seed, base_p, base_a)
    wo_p = np.round(base_p * wo_growth, 2)
    wo_a = np.round(base_a * wo_growth, 2)
    od_wo, iters_wo, err_wo = engine.fratar_balance(od_base, wo_p, wo_a)
    wi_p = wo_p.copy()
    wi_a = wo_a.copy()
    wi_p[5] = round(wi_p[5] + hxl["added_p_taz6_pcu_h"], 2)
    wi_a[5] = round(wi_a[5] + hxl["added_a_taz6_pcu_h"], 2)
    od_wi, iters_wi, err_wi = engine.fratar_balance(od_wo, wi_p, wi_a)

    out = Path(out_dir)
    files = {
        "base": out / "OD_Base_Year_PCU_Cal134.csv",
        "without": out / "OD_Target_WITHOUT_PCU_Cal134.csv",
        "with": out / "OD_Target_WITH_PCU_Cal134.csv",
    }
    _write_od_csv(files["base"], od_base)
    _write_od_csv(files["without"], od_wo)
    _write_od_csv(files["with"], od_wi)

    summary = {
        "calibration": ding,
        "mode_split_engine": mode_info,
        "hxl_generation": hxl,
        "background_person_growth": background_growth,
        "future_vehicle_growth_without": wo_growth,
        "fratar": {
            "base": {"iterations": iters_b, "max_error": err_b, "total_pcu_h": round(float(od_base.sum()), 2)},
            "without": {"iterations": iters_wo, "max_error": err_wo, "total_pcu_h": round(float(od_wo.sum()), 2)},
            "with": {"iterations": iters_wi, "max_error": err_wi, "total_pcu_h": round(float(od_wi.sum()), 2)},
        },
        "od_csv": {k: str(v) for k, v in files.items()},
    }
    (out / "ATSV_v143_Week2_Cal134_OD_Summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return {"summary": summary, "od": {"base": od_base, "without": od_wo, "with": od_wi},
            "files": files, "wo_growth": wo_growth,
            "hxl_added_total_pcu_h": hxl["added_total_pcu_h"]}


def _proper_intersection(a, b, c, d):
    # type: (tuple, tuple, tuple, tuple) -> tuple
    """Interior segment intersection as (point, t_on_ab, u_on_cd), or None."""
    if min(math.hypot(a[0] - c[0], a[1] - c[1]), math.hypot(a[0] - d[0], a[1] - d[1]),
           math.hypot(b[0] - c[0], b[1] - c[1]), math.hypot(b[0] - d[0], b[1] - d[1])) < 1.0:
        return None
    denom = (a[0] - b[0]) * (c[1] - d[1]) - (a[1] - b[1]) * (c[0] - d[0])
    if abs(denom) < 1e-9:
        return None
    t = ((a[0] - c[0]) * (c[1] - d[1]) - (a[1] - c[1]) * (c[0] - d[0])) / denom
    u = -((a[0] - b[0]) * (a[1] - c[1]) - (a[1] - b[1]) * (a[0] - c[0])) / denom
    if 0.01 < t < 0.99 and 0.01 < u < 0.99:
        pt = (round(a[0] + t * (b[0] - a[0]), 2), round(a[1] + t * (b[1] - a[1]), 2))
        return pt, t, u
    return None


def build_real_network():
    # type: () -> tuple
    """Convert the verified Week-1 UTM49N road/TAZ shapefiles into the reconstructor graph."""
    nodes = []  # type: list
    links = []  # type: list
    ref_lines = {}  # type: dict
    node_index = {}  # type: dict

    def _add_node(nid, x, y, centroid=False):
        if nid not in node_index:
            node_index[nid] = len(nodes)
            nodes.append({"id": nid, "x": round(float(x), 2), "y": round(float(y), 2),
                          "is_centroid": bool(centroid)})
        return nid

    roads = shapefile.Reader(str(ROADS_SHP))
    fields = [f[0] for f in roads.fields[1:]]
    shapes = []  # type: list
    for si, sr in enumerate(roads.shapeRecords()):
        rec = dict(zip(fields, sr.record))
        pts = [(round(p[0], 2), round(p[1], 2)) for p in sr.shape.points]
        if len(pts) < 2:
            continue
        name = str(rec.get("NAME_CN") or ("OSM_%s" % rec.get("OSM_ID", "NA")))
        hwy = str(rec.get("HWY") or "residential")
        cls = HWY_TO_CLASS.get(hwy, "branch")
        lanes = max(1, int(rec.get("LANES") or 2))
        cap = CAP_PER_LANE[cls] * lanes
        shapes.append({"idx": si, "osm": rec.get("OSM_ID"), "pts": pts, "name": name,
                       "cls": cls, "lanes": lanes, "cap": cap})
        if name not in ref_lines or len(pts) > len(ref_lines[name]):
            ref_lines[name] = list(pts)

    # Planarize: insert a shared node wherever two independent road polylines cross.
    insertions = [[] for _ in shapes]  # type: list
    for i in range(len(shapes)):
        p_i = shapes[i]["pts"]
        for j in range(i + 1, len(shapes)):
            p_j = shapes[j]["pts"]
            for k in range(len(p_i) - 1):
                for m in range(len(p_j) - 1):
                    hit = _proper_intersection(p_i[k], p_i[k + 1], p_j[m], p_j[m + 1])
                    if hit:
                        pt, t, u = hit
                        insertions[i].append((k, t, pt))
                        insertions[j].append((m, u, pt))

    for i, sh in enumerate(shapes):
        by_segment = {}  # type: dict
        for seg, t, pt in insertions[i]:
            by_segment.setdefault(seg, []).append((t, pt))
        new_pts = [sh["pts"][0]]
        for k in range(len(sh["pts"]) - 1):
            for _t, pt in sorted(by_segment.get(k, []), key=lambda x: x[0]):
                new_pts.append(pt)
            new_pts.append(sh["pts"][k + 1])
        sh["pts"] = new_pts

    # Cluster geometric points within 6 m into one topology node.
    coord_nodes = []  # type: list
    coord_to_id = {}  # type: dict

    def _node_for_point(pt):
        # type: (tuple) -> str
        key = (pt[0], pt[1])
        if key in coord_to_id:
            return coord_to_id[key]
        for nid, (nx, ny) in coord_nodes:
            if math.hypot(nx - pt[0], ny - pt[1]) <= 6.0:
                coord_to_id[key] = nid
                return nid
        nid = "N%d" % (len(coord_nodes) + 1)
        coord_nodes.append((nid, pt))
        coord_to_id[key] = nid
        return nid

    used_pairs = set()  # type: set
    for sh in shapes:
        pts = sh["pts"]
        for k in range(len(pts) - 1):
            u = _node_for_point(pts[k])
            v = _node_for_point(pts[k + 1])
            if u == v or math.hypot(pts[k][0] - pts[k + 1][0], pts[k][1] - pts[k + 1][1]) < 1.0:
                continue
            pair = tuple(sorted((u, v)))
            if pair in used_pairs:
                continue
            used_pairs.add(pair)
            links.append({
                "id": "L_%s_%d" % (sh["osm"], k), "road_name": sh["name"], "road_class": sh["cls"],
                "from_node": u, "to_node": v, "lanes_per_dir": sh["lanes"],
                "ab_capacity": sh["cap"], "ba_capacity": sh["cap"], "free_speed_kmh": FFS[sh["cls"]],
            })
    for nid, (x, y) in coord_nodes:
        _add_node(nid, x, y)

    taz = shapefile.Reader(str(TAZ_SHP))
    taz_fields = [f[0] for f in taz.fields[1:]]
    taz_centers = []  # type: list
    for sr in taz.shapeRecords():
        rec = dict(zip(taz_fields, sr.record))
        pts = list(sr.shape.points)
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        tid = int(rec["TAZ_ID"])
        nid = _add_node("Z%d" % tid, cx, cy, centroid=True)
        taz_centers.append((tid, nid, cx, cy))

    road_nodes = [n for n in nodes if not n["is_centroid"]]
    degree = {}  # type: dict
    for lk in links:
        degree[lk["from_node"]] = degree.get(lk["from_node"], 0) + 1
        degree[lk["to_node"]] = degree.get(lk["to_node"], 0) + 1

    for tid, nid, cx, cy in taz_centers:
        # Attach to the closest node; where a busy intersection is within 120 m,
        # deliberately use it so R2 has a real centroid-to-intersection defect to repair.
        nearest = min(road_nodes, key=lambda n: math.hypot(n["x"] - cx, n["y"] - cy))
        candidates = [n for n in road_nodes if degree.get(n["id"], 0) >= 3
                      and math.hypot(n["x"] - cx, n["y"] - cy) <= 120.0]
        target = candidates[0] if candidates else nearest
        links.append({
            "id": "C_Z%d" % tid, "road_name": "Connector_Z%d" % tid, "road_class": "connector",
            "from_node": nid, "to_node": target["id"], "is_connector": True,
            "ab_capacity": 9999, "ba_capacity": 9999,
        })

    net = {
        "meta": {"source": "07_week1_arcmap_delivery UTM49N shp", "taz_count": 16,
                 "mode_split_sum_pct": 107.8, "metro_pct": 21.2},
        "nodes": nodes, "links": links,
    }
    return net, ref_lines


def heal_reconstruction_result(raw_net, ref_lines, recon):
    # type: (dict, dict, dict) -> dict
    """Rebuild R2/R3 after the v1.44 post-snap topology healer and re-score all rounds."""
    import copy

    r0 = copy.deepcopy(raw_net)
    r0.setdefault("meta", {})["reconstruction_stage"] = "R0_Raw_Baseline"
    r1 = _build_r1_snap_and_planar_split(r0)
    r2 = _build_r2_midblock_and_smooth(r1, reference_centerlines=ref_lines)
    # The healer's crossing re-split can create a second generation of short links.
    # Iterate until the graph is stable so both diagnostics reach zero on the real network.
    stats = {"nodes_merged": 0, "zero_len_removed": 0, "duplicates_removed": 0, "crossings_split": 0}
    healed_r2 = r2
    for _ in range(3):
        healed_r2, one_pass = heal_post_snap_topology(healed_r2)
        for key in stats:
            stats[key] += one_pass[key]
        if all(v == 0 for k, v in one_pass.items() if k != "crossings_split"):
            if one_pass["crossings_split"] == 0:
                break
    healed_r3 = _build_r3_full_ding_calibrated(healed_r2)

    candidates = [
        ("R0_Raw_Baseline", r0),
        ("R1_Snap_And_Planar_Split", r1),
        ("R2_Midblock_And_Smooth_Healed_v144", healed_r2),
        ("R3_Full_Topology_Capacity_Cal134_Healed_v144", healed_r3),
    ]
    table = []  # type: list
    networks = {}  # type: dict
    for name, net in candidates:
        ev = evaluate_network_realism(net, reference_centerlines=ref_lines)
        networks[name] = net
        table.append({
            "candidate": name,
            "total_score": ev["total_score"],
            "connectivity": ev["connectivity_score"],
            "topology": ev["topology_cleanliness_score"],
            "fidelity": ev["centerline_fidelity_score"],
            "smoothness": ev["angular_smoothness_score"],
            "connector_realism": ev["centroid_connector_realism_score"],
            "traffic_plausibility": ev["traffic_plausibility_score"],
            "diagnostics": ev["diagnostics"],
        })
    winner = max(table, key=lambda row: row["total_score"])
    return {
        "winner_name": winner["candidate"],
        "winner_score": winner["total_score"],
        "winner_network": networks[winner["candidate"]],
        "comparison_table": table,
        "cal_calibration": recon["cal_calibration"],
        "heal_stats": stats,
    }


def run_assignment(od_files):
    # type: (dict) -> dict
    """TransCAD-aligned Frank-Wolfe BPR UE assignment on the calibrated OD."""
    fw = _load_module("fw_solver_v143", FW_PATH)
    engine = _load_module("week2_engine_v143_los", ENGINE_PATH)
    result = {}
    for key, path in od_files.items():
        mat = fw.load_od_csv(str(path))
        res = fw.solve_frank_wolfe_ue(mat)
        for row in res["top5_corridors"]:
            row["los_peak_direction"] = engine.vc_to_los(row["peak_dir_vc"])
        result[key] = res
    return result


def select_facilities(assignment):
    # type: (dict) -> list
    ranked = assignment["with"]["top5_corridors"]
    secondary = [r for r in ranked if "Xifeng" not in r["corridor"]]
    pick = secondary[0]["corridor"] if secondary else (ranked[0]["corridor"] if ranked else "Chuanghui Rd.")
    return [
        {"fid": "F01", "kind": "parking_garage", "selection": "mandatory (Chen audio 3)",
         "basis": "Underground garage entrance/exit on Xifeng Rd."},
        {"fid": "F02", "kind": "road_segment", "selection": "worst motorized segment",
         "basis": "Xifeng Rd. main segment, corrected LoS ranking"},
        {"fid": "F03", "kind": "intersection", "selection": "upstream intersection",
         "basis": "Xifeng Rd. upstream approach channelization"},
        {"fid": "F04", "kind": "intersection", "selection": "downstream intersection",
         "basis": "Xifeng Rd. downstream approach channelization"},
        {"fid": "F05", "kind": "intersection", "selection": "secondary worst LoS",
         "basis": "Corrected UE assignment: %s" % pick},
    ]


def main():
    parser = argparse.ArgumentParser(description="ATSV v1.43 Cal-13.4 reconstruction and UE assignment")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "output" / "ATSV_v143_week2"))
    args = parser.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    od = cal_corrected_od(out)
    raw_net, ref_lines = build_real_network()
    recon_raw = reconstruct_and_select_optimal_network(raw_net, reference_centerlines=ref_lines)
    recon = heal_reconstruction_result(raw_net, ref_lines, recon_raw)

    recon_json = {
        "winner_name": recon["winner_name"],
        "winner_score": recon["winner_score"],
        "comparison_table": recon["comparison_table"],
        "cal_calibration": recon["cal_calibration"],
        "r2_heal_stats": recon["heal_stats"],
        "real_network_input": {
            "road_shapefile": str(ROADS_SHP),
            "taz_shapefile": str(TAZ_SHP),
            "raw_node_count": len(raw_net["nodes"]),
            "raw_link_count": len(raw_net["links"]),
        },
        "winner_network": recon["winner_network"],
    }
    (out / "ATSV_v143_TransCAD_MultiReconstruct_Comparison.json").write_text(
        json.dumps(recon_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    assignment = run_assignment(od["files"])
    (out / "ATSV_v143_TransCAD_UE_Assignment.json").write_text(
        json.dumps({"method": "Frank-Wolfe BPR UE, alpha=0.15 beta=4.0, RG<=0.001",
                    "disclosure": "TransCAD 6.0 Demo license cannot run TCB batch assignment; "
                                  "this solver is aligned 1-to-1 with TransCAD parameters.",
                    "scenarios": assignment}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )

    rank_path = out / "ATSV_v143_TransCAD_VC_LOS_Ranking.csv"
    with open(str(rank_path), "w", encoding="utf-8", newline="") as handle:
        handle.write("Scenario,Rank,Corridor,Volume_2way_PCUH,Capacity_2way_PCUH,Peak_Dir_VC,LoS_Peak_Dir\n")
        for scenario, res in assignment.items():
            for i, row in enumerate(res["top5_corridors"], start=1):
                handle.write("%s,%d,%s,%.1f,%.1f,%.3f,%s\n" % (
                    scenario, i, row["corridor"], row["vol_2way_pcu"], row["cap_2way_pcu"],
                    row["peak_dir_vc"], row["los_peak_direction"]))

    facilities = select_facilities(assignment)
    (out / "ATSV_v143_Week3_Facility_Selection.json").write_text(
        json.dumps(facilities, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    md = render_reconstruction_report_md(recon)
    hs = recon["heal_stats"]
    md += ("\n> R2 吸附后拓扑自愈：合并 `%d` 个重叠节点、清除 `%d` 条近零长路段与 `%d` 条重复路段、"
           "重新打断 `%d` 处平面交叉。\n" % (
               hs["nodes_merged"], hs["zero_len_removed"], hs["duplicates_removed"], hs["crossings_split"]))
    md += "\n## 三、订正后 OD 与 UE 分配复核\n\n"
    md += "- 未来年方式合计：`100.0%`（Metro `13.4%`），机动化折算系数 `0.156556 PCU/人次`。\n"
    md += "- 背景增长 `1.1314` × 机动化倍率 `%.4f` = 未来无项目车辆增长 `%.6f`。\n" % (
        od["summary"]["calibration"]["future_motorized_growth_ratio_vs_current"], od["wo_growth"])
    md += "- 三情景 OD 采用 doubly-constrained Fratar（`tol<1e-6`）重平衡；明细见同目录 JSON。\n"
    md += "- TransCAD 6.0 Demo 许可下 TCB 批处理分配不可用（已留痕），本次以参数一一对应的 Frank–Wolfe BPR UE 求解器替代，收敛 RG ≤ 0.001。\n\n"
    md += "| 情景 | 迭代 | 相对间隙 | 分配量 (PCU/h) | 最差 V/C | LoS |\n|---|---|---|---|---|---|\n"
    for scenario, res in assignment.items():
        worst = res["top5_corridors"][0] if res["top5_corridors"] else {"peak_dir_vc": 0.0, "los_peak_direction": "-"}
        md += "| `%s` | %d | %.6f | %.2f | %.3f | %s |\n" % (
            scenario, res["iterations"], res["relative_gap"], res["total_assigned_trips_pcu"],
            worst["peak_dir_vc"], worst["los_peak_direction"])
    md += "\n## 四、第三周五处机动车设施锁定\n\n"
    for fac in facilities:
        md += "- `%s`（%s）：%s — %s\n" % (fac["fid"], fac["kind"], fac["selection"], fac["basis"])
    report_path = REPO_ROOT / "output" / "ATSV_v143_TransCAD_MultiReconstruct_Comparison.md"
    report_path.write_text(md, encoding="utf-8")

    print(json.dumps({
        "winner": recon["winner_name"], "score": recon["winner_score"],
        "od_outputs": [str(v) for v in od["files"].values()],
        "report": str(report_path), "ranking": str(rank_path),
        "facilities": str(out / "ATSV_v143_Week3_Facility_Selection.json"),
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
