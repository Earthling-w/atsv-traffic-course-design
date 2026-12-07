# -*- coding: utf-8 -*-
"""Phase 8: extract real VISSIM 2026 result metrics from the fresh *.db files and
render a 300 DPI BASE-vs-OPT comparison figure.

Metrics are read straight from VISSIM's own SQLite result tables:
  LINKEVALSEGMENT_EvaluationTimeIntervalClass -> SUM(VEHDISTTOT/VEHTMTOT/DELAYTOT)
  QUEUECOUNTER_EvaluationTimeInterval        -> QLENMAX / QLEN
"""

import json
import sqlite3
import sys
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase8b"
ART = Path(__file__).resolve().parent.parent / "reports_v1_00_sim_real" / "artifacts"
FIG = Path(__file__).resolve().parent.parent / "reports_v1_00_sim_real" / "figures" / "fig_vissim_base_vs_opt_300dpi.png"

TAGS = (("BASE", "Base case"), ("OPT", "Optimized case"))


def read_run(db: Path) -> dict:
    con = sqlite3.connect(str(db))
    cur = con.cursor()
    dist, tmt, dly = cur.execute(
        "SELECT SUM(VEHDISTTOT), SUM(VEHTMTOT), SUM(DELAYTOT) "
        "FROM LINKEVALSEGMENT_EvaluationTimeIntervalClass").fetchone()
    qmax, qavg = cur.execute(
        "SELECT MAX(QLENMAX), AVG(QLEN) FROM QUEUECOUNTER_EvaluationTimeInterval").fetchone()
    nlink = cur.execute(
        "SELECT COUNT(DISTINCT OBJECT_ID) FROM LINKEVALSEGMENT_EvaluationTimeIntervalClass").fetchone()[0]
    sim = cur.execute("SELECT NO, TIMESTAMP, RANDSEED, SIMPERIOD, VISSIMVER FROM SIMULATIONRUN").fetchone()
    con.close()
    return {
        "db": str(db),
        "size_bytes": db.stat().st_size,
        "sum_distance_m": dist,
        "sum_travel_time_s": tmt,
        "sum_delay_veh_s": dly,
        "avg_speed_kmh": (dist / tmt * 3.6) if tmt else 0.0,
        "delay_per_km_veh_h": (dly / (dist / 1000.0) / 3600.0) if dist else 0.0,
        "max_queue_veh": qmax,
        "avg_queue_veh": qavg,
        "eval_link_lanes": nlink,
        "simulation_run": {"no": sim[0], "timestamp": sim[1], "rand_seed": sim[2],
                           "sim_period_s": sim[3], "vissim_version": sim[4]},
    }


def main() -> int:
    data = {}
    for tag, _label in TAGS:
        runs = []
        for i in (1, 2, 3):
            db = ROOT / ("HXL_Xifeng_%s.results" % tag) / ("%d.db" % i)
            if db.exists():
                runs.append(read_run(db))
        data[tag] = runs

    summary = {}
    for tag, label in TAGS:
        runs = data[tag]
        summary[tag] = {
            "label": label,
            "runs": len(runs),
            "avg_speed_kmh": mean(r["avg_speed_kmh"] for r in runs),
            "sum_delay_veh_s": mean(r["sum_delay_veh_s"] for r in runs),
            "delay_per_km_veh_h": mean(r["delay_per_km_veh_h"] for r in runs),
            "max_queue_veh": mean(r["max_queue_veh"] for r in runs),
            "avg_queue_veh": mean(r["avg_queue_veh"] for r in runs),
            "sum_travel_time_s": mean(r["sum_travel_time_s"] for r in runs),
            "per_run": runs,
        }

    b, o = summary["BASE"], summary["OPT"]
    delta = {
        "speed_gain_pct": (o["avg_speed_kmh"] / b["avg_speed_kmh"] - 1) * 100,
        "delay_reduction_pct": (1 - o["sum_delay_veh_s"] / b["sum_delay_veh_s"]) * 100,
        "delay_per_km_reduction_pct": (1 - o["delay_per_km_veh_h"] / b["delay_per_km_veh_h"]) * 100,
        "avg_queue_reduction_pct": (1 - o["avg_queue_veh"] / b["avg_queue_veh"]) * 100,
    }

    fig, axes = plt.subplots(1, 3, figsize=(13.2, 5.0), dpi=300)
    colors = {"BASE": "#7f7f7f", "OPT": "#1f4e79"}

    def panel(ax, key, title, unit, fmt):
        vals = [b[key], o[key]]
        runs_vals = [r[key] for r in data["BASE"]] + [r[key] for r in data["OPT"]]
        top = max(vals + runs_vals)
        bars = ax.bar(["BASE", "OPT"], vals, color=[colors["BASE"], colors["OPT"]], width=0.5)
        for idx, (bar, v, tag) in enumerate(zip(bars, vals, ("BASE", "OPT"))):
            ax.text(bar.get_x() + bar.get_width() / 2, top * 1.055, fmt.format(v),
                    ha="center", va="bottom", fontsize=11, fontweight="bold")
            jitter = [-0.075, 0.0, 0.075]
            for k, r in enumerate(data[tag]):
                ax.plot([bar.get_x() + bar.get_width() / 2 + jitter[k % 3]], [r[key]], "o",
                        color="#c00000", markersize=4.2, alpha=0.8, zorder=5)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.set_ylabel(unit, fontsize=9)
        ax.set_ylim(0, top * 1.18)
        ax.grid(axis="y", linestyle=":", alpha=0.45)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    panel(axes[0], "avg_speed_kmh", "(a) Network average speed", "km/h", "{:.1f}")
    panel(axes[1], "sum_delay_veh_s", "(b) Total vehicle delay per run", "veh·s", "{:,.0f}")
    panel(axes[2], "avg_queue_veh", "(c) Mean queue length (all counters)", "vehicles", "{:.2f}")

    fig.suptitle(
        "VISSIM 2026 Student — HXL Xifeng corridor, 600 s micro-simulation, 3 runs per case\n"
        "Average speed +%.1f%%   ·   total delay −%.1f%%   ·   mean queue −%.1f%%   "
        "(red dots = individual runs)" % (delta["speed_gain_pct"], delta["delay_reduction_pct"],
                                          delta["avg_queue_reduction_pct"]),
        fontsize=10.5, y=0.98)
    fig.tight_layout(rect=(0, 0, 1, 0.90))
    FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(FIG), dpi=300, facecolor="white")
    plt.close(fig)

    im = Image.open(str(FIG))
    out = {
        "source_dir": str(ROOT),
        "figure": str(FIG),
        "figure_px": list(im.size),
        "figure_dpi": im.info.get("dpi"),
        "summary": {k: {kk: vv for kk, vv in v.items() if kk != "per_run"} for k, v in summary.items()},
        "delta": delta,
        "runs": data,
    }
    ART.mkdir(parents=True, exist_ok=True)
    log = ART / "phase8_vissim_metrics.json"
    log.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"figure": str(FIG), "px": list(im.size), "dpi": im.info.get("dpi"),
                      "base_speed": round(b["avg_speed_kmh"], 3),
                      "opt_speed": round(o["avg_speed_kmh"], 3),
                      "base_delay": round(b["sum_delay_veh_s"], 1),
                      "opt_delay": round(o["sum_delay_veh_s"], 1),
                      "delta": {k: round(v, 2) for k, v in delta.items()},
                      "log": str(log)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
