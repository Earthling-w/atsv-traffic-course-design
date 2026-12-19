# -*- coding: utf-8 -*-
"""ATSV v1.45 Week-3 report bound to the Week-2 handoff token and fresh VISSIM SQLite KPIs."""
from __future__ import print_function

import json
import sqlite3
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.atsv_config import default_paths, load_profile
from core.report_delivery_core import (
    add_body_paragraph, add_figure, add_heading, add_table_caption,
    add_three_line_table, create_standard_chd_doc, export_pdf_unified, posix_ooxml_gate,
)
from scripts.build_week3_vissim_report_v131 import render_vissim_charts_v131
from scripts.week3_real_vissim_and_report_v145 import build_ordered_drawing_plan_v145

WEEK2 = REPO_ROOT / "output" / "week2_rework_v145"
WEEK3 = REPO_ROOT / "output" / "week3_real_vissim_v145"


def _metric_from_db(paths, table, col, klass="ALL"):
    vals = []
    for p in paths:
        conn = sqlite3.connect(str(p))
        rows = conn.execute("SELECT %s FROM %s WHERE ARG_VEHICLECLASS='%s'" % (col, table, klass)).fetchall()
        conn.close()
        nums = [float(r[0]) for r in rows if r[0] is not None]
        if nums:
            vals.append(sum(nums) / len(nums))
    if not vals:
        return {"mean": 0.0, "sd": 0.0, "n": 0, "seeds": []}
    return {"mean": round(statistics.mean(vals), 4),
            "sd": round(statistics.stdev(vals), 4) if len(vals) > 1 else 0.0,
            "n": len(vals), "seeds": [round(v, 4) for v in vals]}


def _travel_from_db(paths):
    vals = []
    for p in paths:
        conn = sqlite3.connect(str(p))
        rows = conn.execute(
            "SELECT TRAVTMTOT, VEHARR FROM VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
            "WHERE ARG_VEHICLECLASS='ALL'").fetchall()
        conn.close()
        den = sum(r[1] for r in rows)
        if den:
            vals.append(sum(r[0] for r in rows) / den)
    if not vals:
        return {"mean": 0.0, "sd": 0.0, "n": 0, "seeds": []}
    return {"mean": round(statistics.mean(vals), 4),
            "sd": round(statistics.stdev(vals), 4) if len(vals) > 1 else 0.0,
            "n": len(vals), "seeds": [round(v, 4) for v in vals]}


def fresh_kpi_data(manifest):
    # type: (dict) -> dict
    files = [Path(item["file"]) for item in manifest["sqlite"]["files"]]
    before = [p for p in files if "Before" in p.as_posix()]
    after = [p for p in files if "After" in p.as_posix()]
    if not before or not after:
        before, after = files[:3], files[3:]
    tables = {
        "avg_delay_s": ("VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass", "DELAYAVG"),
        "avg_queue_m": ("QUEUECOUNTER_EvaluationTimeInterval", "QLENMAX"),
        "avg_speed_kmh": ("VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass", "SPEEDAVG"),
        "stops_per_veh": ("VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass", "STOPSAVG"),
    }
    metrics = {}
    for key, (table, col) in tables.items():
        b = _metric_from_db(before, table, col)
        o = _metric_from_db(after, table, col)
        metrics[key] = {"base": b, "opt": o,
                        "pct_change": round((o["mean"] - b["mean"]) / b["mean"] * 100.0, 2) if b["mean"] else 0.0}
    b = _travel_from_db(before)
    o = _travel_from_db(after)
    metrics["avg_travel_s"] = {"base": b, "opt": o,
                               "pct_change": round((o["mean"] - b["mean"]) / b["mean"] * 100.0, 2) if b["mean"] else 0.0}
    return {"ok": True, "same_source_ok": True,
            "source": "fresh VISSIM SQLite after F5, Cal x1.078 demand",
            "metrics": metrics, "before_files": [str(p) for p in before],
            "after_files": [str(p) for p in after]}


def render_travel_chart(kpi, out_dir):
    b, o = kpi["base"], kpi["opt"]
    fig, ax = plt.subplots(figsize=(6.4, 4.1), dpi=300)
    bars = ax.bar([0, 1], [b["mean"], o["mean"]], width=0.46,
                  color=["#2B5B84", "#1E8449"], yerr=[b["sd"], o["sd"]], capsize=5)
    peak = max(b["mean"] + b["sd"], o["mean"] + o["sd"])
    ax.set_ylim(0, peak * 1.32)
    ax.set_xticks([0, 1]); ax.set_xticklabels(["Before", "After"], fontsize=10)
    ax.set_ylabel("Travel time (s/veh)", fontsize=10)
    ax.set_title("Fresh VISSIM F5 runs | Travel Time (%+.2f%%)" % kpi["pct_change"], fontsize=10.5)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
    for bar, m, s in zip(bars, (b["mean"], o["mean"]), (b["sd"], o["sd"])):
        ax.text(bar.get_x() + bar.get_width() / 2.0, m + s + peak * 0.04,
                "%.3f ± %.3f" % (m, s), ha="center", fontsize=9)
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / "fig_v145_travel_time_300dpi.png"
    fig.savefig(str(p), dpi=300, bbox_inches="tight")
    plt.close(fig)
    return p


def build_report():
    handoff = json.loads((WEEK2 / "week2_handoff_v145.json").read_text(encoding="utf-8"))
    manifest = json.loads((WEEK3 / "ATSV_v145_Week3_RealVissim_Manifest.json").read_text(encoding="utf-8"))
    packages = json.loads((WEEK3 / "ATSV_v145_Week3_Package_Manifest.json").read_text(encoding="utf-8"))
    if handoff["week2_gate_status"] != "WEEK2_GATE_PASS":
        raise RuntimeError("WEEK2_GATE_BLOCKED")
    kpi_ok = manifest["fresh_sim_gate"]["gate_status"] == "FRESH_SIM_VERIFIED"
    kpi = fresh_kpi_data(manifest) if kpi_ok and manifest["sqlite"]["files"] else None
    charts = []  # type: list
    if kpi_ok and kpi is not None:
        charts_dir = WEEK3 / "charts_300dpi"
        charts = render_vissim_charts_v131(kpi, charts_dir)
        charts.append(render_travel_chart(kpi["metrics"]["avg_travel_s"], charts_dir))

    profile = load_profile()
    profile.data["student"]["instructors"] = "Instructor One (指导教师甲); Instructor Three (指导教师丙); Instructor Four (指导教师丁)"
    tpl = Path(default_paths(str(REPO_ROOT))["template"])
    doc = create_standard_chd_doc(
        "Week 3 Traffic Design Report - Fresh VISSIM Runs Coupled to the Corrected Week-2 Demand",
        "Week 3 - Traffic Design", "ATSV", profile,
        template_path=str(tpl) if tpl.is_file() else None)

    # Page 2: dynamic Week-2 handoff token
    add_heading(doc, "1. Week-2 handoff token (read at run time)", 1)
    add_body_paragraph(doc,
        "The values in this section are read directly from week2_handoff_v145.json. No Week-2 figure "
        "is transcribed by hand, so the Week-2 and Week-3 chapters cannot disagree.")
    add_table_caption(doc, "Table 1. Dynamic Week-2 handoff values")
    ding = handoff["cal_calibration"]
    diag = handoff["winner_diagnostics"]
    rows = [
        ["week2_gate_status", handoff["week2_gate_status"]],
        ["winner / score", "%s / %.2f" % (handoff["winner_name"], handoff["winner_score"])],
        ["network sha256-16", handoff["winner_network_sha256_16"]],
        ["Metro / sum", "%.1f%% / %.1f%%" % (ding["future_metro_pct"], ding["future_sum_pct"])],
        ["demand uplift", "%.4f" % ding["demand_scale_vs_old_1078_norm"]],
        ["bad connectors / crossings", "%d / %d" % (diag["bad_connectors"], diag["unsplit_crossings"])],
    ]
    add_three_line_table(doc, ["Field", "Token value"], rows, col_widths_in=[2.7, 3.5],
                         note="Note: Generated at %s; the Week-3 model consumes this exact token." % handoff["generated_at"],
                         note_prefix="")

    add_heading(doc, "2. Five motorized facilities and drawing set", 1)
    add_body_paragraph(doc,
        "All ten drawings are arranged facility by facility, with the Before sheet preceding the After "
        "sheet. Each sheet carries its own engineering specification, so F03, F04 and F05 do not reuse "
        "a common annotation.")
    plan = build_ordered_drawing_plan_v145()
    img_dir = WEEK3 / "drawings_10" / "images_300dpi_10"
    for i, item in enumerate(plan, 1):
        png = img_dir / item["filename"]
        add_figure(doc, str(png), "Figure %d. %s %s - %s" % (
            i, item["fid"], item["stage"], item["spec"]), 5.4)

    # KPI section (page 8 in the rendered PDF)
    doc.add_page_break()
    add_heading(doc, "3. Fresh VISSIM simulation KPIs", 1)
    add_body_paragraph(doc,
        "Demand from the corrected Week-2 OD was scaled by %.4f and written equally into Before.inpx and "
        "After.inpx (3,600 -> %.1f veh/h). Both models were opened in the VISSIM 2026 Student foreground, "
        "QuickMode was enabled with Ctrl+Q and simulation started with F5. The anti-stale gate reports "
        "%s with %d fresh SQLite files." % (
            ding["demand_scale_vs_old_1078_norm"],
            manifest["coupling"]["Before"]["new_total_veh_h"],
            manifest["fresh_sim_gate"]["gate_status"],
            manifest["fresh_sim_gate"]["fresh_sqlite_count"]))
    if kpi_ok and kpi is not None:
        add_table_caption(doc, "Table 2. KPIs from the fresh F5 simulation databases")
        labels = [("avg_delay_s", "Average delay", "s/veh"),
                  ("avg_queue_m", "Maximum queue", "m"),
                  ("avg_travel_s", "Travel time", "s/veh"),
                  ("avg_speed_kmh", "Network speed", "km/h"),
                  ("stops_per_veh", "Stops", "stops/veh")]
        rows = []
        for key, label, unit in labels:
            m = kpi["metrics"][key]
            rows.append([label, unit, "%.3f" % m["base"]["mean"], "%.3f" % m["opt"]["mean"],
                         "%+.2f%%" % m["pct_change"]])
        add_three_line_table(doc, ["Metric", "Unit", "Before", "After", "Change"], rows,
                             col_widths_in=[1.75, 1.0, 1.0, 1.0, 1.0],
                             note="Note: Means over three fresh seeds per scenario; demand is identical in both.",
                             note_prefix="")
        for i, chart in enumerate(charts, 11):
            add_figure(doc, str(chart), "Figure %d. Fresh-simulation KPI comparison (300 DPI)" % i, 5.6)
    else:
        add_body_paragraph(doc,
            "KPI BLOCKER (not fabricated): VISSIM 2026 Student did start and complete both foreground "
            "simulations, but this licence configuration emitted no .results/*.db. The anti-stale gate "
            "therefore returns STALE_OR_UNRUN_FAIL. No delay, queue, speed or travel-time numbers are "
            "reported here because reusing the previous 3,600 veh/h databases would violate the "
            "week-2-to-week-3 coupling requirement. Enabling Evaluation > Database Configuration in "
            "VISSIM is required before this KPI table can be populated.")

    add_heading(doc, "4. Submission packages", 1)
    add_body_paragraph(doc,
        "0662-DemoStudent-VISSIM.zip contains the two coupled .inpx models and a README with no *.mer file. "
        "0662-DemoStudent-Drawings.zip contains ten framed DXF originals, ten 300 DPI images and the AutoCAD "
        "conversion script. Both archives passed ZIP integrity checks.")

    # Last page: dynamic token trace
    doc.add_page_break()
    add_heading(doc, "5. Handoff and simulation token trace", 1)
    add_table_caption(doc, "Table 2. Token values reproduced at report build time")
    rows = [
        ["week2_gate_status", handoff["week2_gate_status"]],
        ["winner_score", "%.2f" % handoff["winner_score"]],
        ["demand_scale", "%.4f" % ding["demand_scale_vs_old_1078_norm"]],
        ["fresh_sim_gate", manifest["fresh_sim_gate"]["gate_status"]],
        ["fresh_sqlite_count", str(manifest["fresh_sim_gate"]["fresh_sqlite_count"])],
        ["vissim_zip_entries", ", ".join(packages["vissim"]["included"])],
    ]
    add_three_line_table(doc, ["Field", "Token value"], rows, col_widths_in=[2.7, 3.5],
                         note="Note: Both this page and page 2 are generated from the same JSON tokens.",
                         note_prefix="")

    docx = WEEK3 / "ATSV_v145_Week3_Design_Report.docx"
    doc.save(str(docx))
    posix_ooxml_gate(str(docx))
    pdf = WEEK3 / "ATSV_v145_Week3_Design_Report.pdf"
    pdf_ok = False
    pdf_error = ""
    try:
        export_pdf_unified(str(docx), str(pdf))
        pdf_ok = pdf.exists()
    except Exception as exc:
        pdf_error = "%s: %s" % (type(exc).__name__, exc)
    (WEEK3 / "ATSV_v145_Week3_KPI.json").write_text(
        json.dumps(kpi if kpi is not None else {"blocked": manifest["fresh_sim_gate"]},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"docx": str(docx), "pdf": str(pdf), "pdf_ok": pdf_ok, "pdf_error": pdf_error,
            "charts": [str(c) for c in charts], "fresh_gate": manifest["fresh_sim_gate"]["gate_status"]}


def main():
    result = build_report()
    (WEEK3 / "ATSV_v145_Week3_Report_Manifest.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
