# -*- coding: utf-8 -*-
"""Phase 9: recompute the VISSIM 2026 BASE-vs-OPT metrics with vehicle-class de-duplication
and redraw the 300 DPI comparison figure with the verified queue-length unit (metres).

Two corrections relative to the Phase 8 extraction are applied here:

1. `LINKEVALSEGMENT_EvaluationTimeIntervalClass` stores one identical row set per vehicle
   class (`ALL`, `10`, `20`, `60`); classes 20/60 are all-zero but class 10 repeats class ALL,
   so an unfiltered SUM() doubled every total (delay 4,067 -> 2,033 veh-s). All aggregates are
   therefore filtered on `ARG_VEHICLECLASS='ALL'` and cross-checked against
   `VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass`.
2. `QLEN` / `QLENMAX` are queue LENGTHS in `unitLenShort` = METERS, not vehicle counts, so the
   panel (c) axis and the JSON keys now carry `_m` instead of `_veh`.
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
FIG_DIR = Path(__file__).resolve().parent.parent / "reports_v1_00_sim_real" / "figures"
FIG = FIG_DIR / "fig_vissim_base_vs_opt_300dpi.png"
FIG_ARCHIVE = FIG_DIR / "archive_phase8" / "fig_vissim_base_vs_opt_300dpi_phase8.png"

TAGS = (("BASE", "Base case"), ("OPT", "Optimized case"))


def read_run(db: Path) -> dict:
    con = sqlite3.connect(str(db))
    cur = con.cursor()
    dist, tmt, dly = cur.execute(
        "SELECT SUM(VEHDISTTOT), SUM(VEHTMTOT), SUM(DELAYTOT) "
        "FROM LINKEVALSEGMENT_EvaluationTimeIntervalClass WHERE ARG_VEHICLECLASS='ALL'"
    ).fetchone()
    nseg = cur.execute(
        "SELECT COUNT(DISTINCT OBJECT_ID) FROM LINKEVALSEGMENT_EvaluationTimeIntervalClass"
        " WHERE ARG_VEHICLECLASS='ALL'").fetchone()[0]
    qlen_mean, qlen_max, qstops_mean, qrows = cur.execute(
        "SELECT AVG(QLEN), MAX(QLENMAX), AVG(QSTOPS), COUNT(*) "
        "FROM QUEUECOUNTER_EvaluationTimeInterval").fetchone()
    qcounters = cur.execute(
        "SELECT COUNT(DISTINCT OBJECT_ID) FROM QUEUECOUNTER_EvaluationTimeInterval").fetchone()[0]
    net = cur.execute(
        "SELECT DELAYTOT, DISTTOT, TRAVTMTOT, SPEEDAVG, DELAYAVG, STOPSAVG, VEHARR, VEHACT "
        "FROM VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
        "WHERE ARG_VEHICLECLASS='ALL'").fetchone()
    seed = cur.execute("SELECT RANDSEED FROM SIMULATIONRUN").fetchone()[0]
    ver = cur.execute("SELECT VISSIMVER FROM SIMULATIONRUN").fetchone()[0]
    con.close()

    return {
        "db": str(db),
        "size_bytes": db.stat().st_size,
        "rand_seed": seed,
        "vissim_version": ver,
        "eval_link_segments": nseg,
        "sum_distance_m": dist,
        "sum_travel_time_s": tmt,
        "sum_delay_veh_s": dly,
        "avg_speed_kmh": (dist / tmt * 3.6) if tmt else 0.0,
        "delay_per_km_veh_s": (dly / (dist / 1000.0)) if dist else 0.0,
        "qlen_mean_m": qlen_mean,
        "qlenmax_max_m": qlen_max,
        "qstops_mean": qstops_mean,
        "queue_counters": qcounters,
        "network_delay_veh_s": net[0],
        "network_speed_kmh": net[3],
        "vehicles_arrived": net[6],
        "vehicles_active_end": net[7],
        "mean_veh_delay_s": (net[0] / net[6]) if net[6] else 0.0,
    }


def aggregate(runs):
    return {
        "runs": len(runs),
        "avg_speed_kmh": mean(r["avg_speed_kmh"] for r in runs),
        "sum_delay_veh_s": mean(r["sum_delay_veh_s"] for r in runs),
        "delay_per_km_veh_s": mean(r["delay_per_km_veh_s"] for r in runs),
        "mean_veh_delay_s": (sum(r["network_delay_veh_s"] for r in runs)
                             / sum(r["vehicles_arrived"] for r in runs)),
        "qlen_mean_m": mean(r["qlen_mean_m"] for r in runs),
        "qlenmax_max_m": mean(r["qlenmax_max_m"] for r in runs),
        "qstops_mean": mean(r["qstops_mean"] for r in runs),
        "vehicles_arrived": mean(r["vehicles_arrived"] for r in runs),
        "sum_distance_m": mean(r["sum_distance_m"] for r in runs),
        "eval_link_segments": runs[0]["eval_link_segments"],
        "queue_counters": runs[0]["queue_counters"],
        "rand_seeds": [r["rand_seed"] for r in runs],
    }


def demand_totals(inpx: Path) -> dict:
    """Sum the vehicle-input volumes and count the network elements of one model."""
    import re
    text = inpx.read_text(encoding="utf-8-sig", errors="replace")
    vols = [float(v) for v in re.findall(
        r'<timeIntervalVehVolume\b[^>]*volume="([\d.]+)"', text)]
    return {
        "inpx": str(inpx),
        "vehicle_inputs": len(re.findall(r"<vehicleInput\b", text)),
        "total_veh_h": round(sum(vols), 1),
        "min_volume": min(vols) if vols else 0.0,
        "max_volume": max(vols) if vols else 0.0,
        "links": len(re.findall(r"<link\b", text)),
        "connectors": len(re.findall(r'<fromLanes>', text)),
        "signal_controllers": len(re.findall(r"<signalController\b", text)),
        "signal_heads": len(re.findall(r"<signalHead\b", text)),
        "queue_counters": len(re.findall(r"<queueCounter\b", text)),
    }


def pct(new: float, old: float, higher_is_better: bool = True) -> float:
    if not old:
        return 0.0
    raw = (new / old - 1.0) * 100.0
    return raw if higher_is_better else -raw


def draw_figure(summary, delta, data) -> None:
    if FIG.exists() and not FIG_ARCHIVE.exists():
        FIG_ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
        FIG_ARCHIVE.write_bytes(FIG.read_bytes())

    colors = {"BASE": "#7f7f7f", "OPT": "#1f4e79"}
    fig, axes = plt.subplots(1, 3, figsize=(10.2, 4.1), dpi=300)

    def panel(ax, key, title, unit, fmt):
        vals = [summary["BASE"][key], summary["OPT"][key]]
        scatter = [r[key] for r in data["BASE"]] + [r[key] for r in data["OPT"]]
        top = max(vals + scatter) * 1.32
        bars = ax.bar(["BASE", "OPT"], vals, color=[colors["BASE"], colors["OPT"]], width=0.52)
        for bar, v, tag in zip(bars, vals, ("BASE", "OPT")):
            ax.text(bar.get_x() + bar.get_width() / 2, top * 0.885, fmt.format(v),
                    ha="center", va="bottom", fontsize=13, fontweight="bold")
            jitter = [-0.08, 0.0, 0.08]
            for k, r in enumerate(data[tag]):
                ax.plot([bar.get_x() + bar.get_width() / 2 + jitter[k % 3]], [r[key]], "o",
                        color="#c00000", markersize=5.0, alpha=0.85, zorder=5)
        ax.set_title(title, fontsize=13, fontweight="bold")
        ax.set_ylabel(unit, fontsize=11)
        ax.tick_params(axis="both", labelsize=11)
        ax.set_ylim(0, top)
        ax.grid(axis="y", linestyle=":", alpha=0.45)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    panel(axes[0], "avg_speed_kmh", "(a) Network average speed", "km/h", "{:.1f}")
    panel(axes[1], "sum_delay_veh_s", "(b) Total vehicle delay per run", "veh$\\cdot$s", "{:,.0f}")
    panel(axes[2], "qlen_mean_m", "(c) Mean queue length (QLEN)", "queue length [m]", "{:.2f}")

    fig.tight_layout(rect=(0, 0, 1, 0.97))
    FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(FIG), dpi=300, facecolor="white")
    plt.close(fig)


def main() -> int:
    data = {}
    for tag, _label in TAGS:
        runs = []
        for i in (1, 2, 3):
            db = ROOT / ("HXL_Xifeng_%s.results" % tag) / ("%d.db" % i)
            if db.exists():
                runs.append(read_run(db))
        if not runs:
            raise SystemExit("no .db found for %s under %s" % (tag, ROOT))
        data[tag] = runs

    summary = {tag: aggregate(data[tag]) for tag, _ in TAGS}
    b, o = summary["BASE"], summary["OPT"]
    dem_base = demand_totals(ROOT / "HXL_Xifeng_BASE.inpx")
    dem_opt = demand_totals(ROOT / "HXL_Xifeng_OPT.inpx")
    delta = {
        "speed_gain_pct": pct(o["avg_speed_kmh"], b["avg_speed_kmh"], True),
        "delay_reduction_pct": pct(o["sum_delay_veh_s"], b["sum_delay_veh_s"], False),
        "delay_per_km_reduction_pct": pct(o["delay_per_km_veh_s"], b["delay_per_km_veh_s"], False),
        "mean_veh_delay_reduction_pct": pct(o["mean_veh_delay_s"], b["mean_veh_delay_s"], False),
        "qlen_reduction_pct": pct(o["qlen_mean_m"], b["qlen_mean_m"], False),
        "qlenmax_change_pct": pct(o["qlenmax_max_m"], b["qlenmax_max_m"], False),
        "qstops_reduction_pct": pct(o["qstops_mean"], b["qstops_mean"], False),
        "vehicles_arrived_change_pct": pct(o["vehicles_arrived"], b["vehicles_arrived"], True),
    }

    draw_figure(summary, delta, data)
    im = Image.open(str(FIG))
    payload = {
        "source_dir": str(ROOT),
        "figure": str(FIG),
        "figure_archive_phase8": str(FIG_ARCHIVE) if FIG_ARCHIVE.exists() else None,
        "figure_px": list(im.size),
        "figure_dpi": [round(float(v), 2) for v in im.info.get("dpi", (0, 0))],
        "aggregation": "ARG_VEHICLECLASS='ALL' (per-class duplicate rows excluded)",
        "queue_unit": "m",
        "summary": summary,
        "delta": delta,
        "demand": {
            "base_veh_h": dem_base["total_veh_h"],
            "opt_veh_h": dem_opt["total_veh_h"],
            "base_inputs": dem_base["vehicle_inputs"],
            "opt_inputs": dem_opt["vehicle_inputs"],
            "base_model": dem_base,
            "opt_model": dem_opt,
        },
        "runs": data,
    }
    ART.mkdir(parents=True, exist_ok=True)
    out = ART / "phase9_vissim_metrics.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in {
        "log": str(out), "figure": str(FIG), "figure_px": list(im.size),
        "base_speed": b["avg_speed_kmh"], "opt_speed": o["avg_speed_kmh"],
        "base_delay": b["sum_delay_veh_s"], "opt_delay": o["sum_delay_veh_s"],
        "base_qlen_m": b["qlen_mean_m"], "opt_qlen_m": o["qlen_mean_m"],
        "delta": delta,
    }.items()}, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
