# -*- coding: utf-8 -*-
"""Phase 10: extract equal-demand VISSIM metrics and redraw the 300 DPI Figure 4.2."""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase10_eq3600"
ART = ROOT / "reports_v1_00_sim_real" / "artifacts"
FIG = ROOT / "reports_v1_00_sim_real" / "figures" / "fig_vissim_base_vs_opt_300dpi.png"
ARCHIVE = FIG.parent / "archive_phase9" / "fig_vissim_base_vs_opt_300dpi_phase9.png"
OUT = ART / "phase10_equal_demand_metrics.json"
sys.path.insert(0, str(ROOT))

from vissim_eq_demand import vissim_equal_demand_aligner as eq  # noqa: E402
from PIL import Image  # noqa: E402


def main() -> int:
    base_dbs = sorted((WORK / "HXL_Xifeng_BASE.results").glob("*.db"))
    opt_dbs = sorted((WORK / "HXL_Xifeng_OPT_eq3600.results").glob("*.db"))
    if len(base_dbs) != 3 or len(opt_dbs) != 3:
        raise SystemExit("expected 3 + 3 .db, found %d + %d" % (len(base_dbs), len(opt_dbs)))

    metrics = eq.extract_equal_demand_vissim_db_metrics(base_dbs, opt_dbs)
    run_log = json.loads((ART / "phase10_equal_demand_runs.json").read_text(encoding="utf-8"))
    errs = [e for m in run_log["models"] for e in m["outputs"].get("err", [])]
    metrics["run_log"] = {
        "ok_count": run_log["ok_count"],
        "total": run_log["total"],
        "error_files": [e["path"] for e in errs],
        "elapsed_s": run_log["elapsed_s"],
    }
    metrics["dbs"] = {"base": [str(p) for p in base_dbs], "opt": [str(p) for p in opt_dbs]}

    if not metrics["physical_gate_passed"]:
        raise SystemExit("physical acceptance gate failed")
    if errs:
        raise SystemExit("VISSIM produced .err files: %s" % errs)
    if metrics["link_network_max_rel_diff"] >= 0.005:
        raise SystemExit("link/network cross-check exceeds 0.5%%: %s"
                         % metrics["link_network_max_rel_diff"])

    if FIG.exists() and not ARCHIVE.exists():
        ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(str(FIG), str(ARCHIVE))
    eq.render_equal_demand_vissim_chart(metrics, FIG, dpi=300)
    with Image.open(str(FIG)) as im:
        metrics["figure"] = {
            "path": str(FIG),
            "px": list(im.size),
            "dpi": [round(float(v), 2) for v in im.info.get("dpi", (0, 0))],
            "archived_previous": str(ARCHIVE) if ARCHIVE.exists() else None,
        }

    ART.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    s = metrics["summary"]
    print(json.dumps({
        "passed": True,
        "metrics_log": str(OUT),
        "figure": metrics["figure"],
        "node_level_available": metrics["node_level_available"],
        "link_network_max_rel_diff": metrics["link_network_max_rel_diff"],
        "speed_kmh": s["avg_speed_kmh"],
        "total_delay_veh_s": s["total_delay_veh_s"],
        "delay_per_km_veh_s": s["delay_per_km_veh_s"],
        "avg_queue_m": s["avg_queue_m"],
        "node_delay_s": s["node_avg_veh_delay_s"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
