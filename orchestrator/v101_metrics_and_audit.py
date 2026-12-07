# -*- coding: utf-8 -*-
"""Aggregate v1.01 link/network and native node-movement metrics into one audit record."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_v1_01"
ART = ROOT / "reports_v1_00_sim_real" / "artifacts" / "v101"
sys.path.insert(0, str(ROOT))

from vissim_eq_demand import vissim_equal_demand_aligner as eq  # noqa: E402
from vissim_v101 import vissim_node_polygon_builder as nodes  # noqa: E402
from vissim_qa import vissim2026_inpx_permanent_sanitizer as san  # noqa: E402


def main() -> int:
    runs = json.loads((ART / "v101_clean_focus_runs.json").read_text(encoding="utf-8"))
    by_name = {Path(m["model"]).stem: m for m in runs["models"]}
    base_dbs = [Path(x["path"]) for x in by_name["HXL_Xifeng_BASE"]["outputs"]["db"]]
    opt_dbs = [Path(x["path"]) for x in by_name["HXL_Xifeng_OPT_eq3600"]["outputs"]["db"]]
    if len(base_dbs) != 3 or len(opt_dbs) != 3:
        raise SystemExit("expected 3+3 fresh .db, found %d+%d" % (len(base_dbs), len(opt_dbs)))

    link = eq.extract_equal_demand_vissim_db_metrics(base_dbs, opt_dbs)
    b_node = nodes.extract_vissim_node_movement_metrics(base_dbs)
    o_node = nodes.extract_vissim_node_movement_metrics(opt_dbs)

    def _safe_pct(b, o):
        if b in (None, 0) or o is None:
            return None
        return round((o / b - 1.0) * 100.0, 2)

    node_cmp = {
        "base_avg_veh_delay_s": b_node["mean_node_veh_delay_s"],
        "opt_avg_veh_delay_s": o_node["mean_node_veh_delay_s"],
        "delay_change_pct": _safe_pct(b_node["mean_node_veh_delay_s"],
                                      o_node["mean_node_veh_delay_s"]),
        "base_qlen_m": b_node["mean_node_qlen_m"],
        "opt_qlen_m": o_node["mean_node_qlen_m"],
        "queue_change_pct": _safe_pct(b_node["mean_node_qlen_m"], o_node["mean_node_qlen_m"]),
        "base_rows": b_node["total_movement_rows"],
        "opt_rows": o_node["total_movement_rows"],
        "base_los": b_node["los_by_mean_delay"],
        "opt_los": o_node["los_by_mean_delay"],
        "base_movement_vehicles": b_node["mean_movement_vehicles"],
        "opt_movement_vehicles": o_node["mean_movement_vehicles"],
    }
    models = {}
    for tag, name in (("base", "HXL_Xifeng_BASE.inpx"),
                      ("opt", "HXL_Xifeng_OPT_eq3600.inpx")):
        inpx = WORK / name
        text, _enc = eq.read_inpx_bytes(inpx)
        vols = eq.extract_vehicle_input_volumes(text)
        audit = san.audit_inpx_repairs(inpx)
        models[tag] = {
            "inpx": str(inpx),
            "vehicle_inputs": len(vols),
            "total_veh_h": round(sum(sum(v) for v in vols.values()), 6),
            "node_objects": len(__import__("re").findall(r"<node\b", text)),
            "useForEval_nodes": text.count('useForEval="true"'),
            "nodeEval_present": audit["nodeEval_present"],
            "connectors_with_lane_aliasing": audit["connectors_with_lane_aliasing"],
            "nodeResults_collectData": audit["nodeResults_collectData"],
            "writeDatabase_true_count": audit["writeDatabase_true_count"],
            "wellformed": san.validate_inpx_wellformed(inpx)[0],
        }

    payload = {
        "version": "v1.01",
        "equal_demand": models["base"]["total_veh_h"] == models["opt"]["total_veh_h"] == 3600.0,
        "models": models,
        "link_network_max_rel_diff": link["link_network_max_rel_diff"],
        "node_rows_gate_passed": node_cmp["base_rows"] > 0 and node_cmp["opt_rows"] > 0,
        "physical_gate_passed": link["physical_gate_passed"],
        "node_comparison": node_cmp,
        "node_runs": {"base": b_node, "opt": o_node},
        "link_summary": link["summary"],
        "dbs": {"base": [str(p) for p in base_dbs], "opt": [str(p) for p in opt_dbs]},
    }
    ART.mkdir(parents=True, exist_ok=True)
    out = ART / "v101_node_metrics.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "passed": payload["equal_demand"] and payload["node_rows_gate_passed"]
                  and payload["physical_gate_passed"]
                  and payload["link_network_max_rel_diff"] < 0.005,
        "node_comparison": node_cmp,
        "link_network_max_rel_diff": payload["link_network_max_rel_diff"],
        "log": str(out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
