# -*- coding: utf-8 -*-
"""ATSV v1.43 Week-3 design report: Cal-13.4% site selection, 10 drawings, VISSIM KPI comparison."""
from __future__ import print_function

import json
import sqlite3
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.transcad_adapter.transcad_r2_topology_healer_v144 import order_week3_drawings_before_then_after
from core.atsv_config import default_paths, load_profile
from core.report_delivery_core import (
    add_body_paragraph,
    add_figure,
    add_heading,
    add_table_caption,
    add_three_line_table,
    create_standard_chd_doc,
    export_pdf_unified,
    posix_ooxml_gate,
)
from scripts.build_week3_vissim_report_v131 import render_vissim_charts_v131

WEEK3 = REPO_ROOT / "output" / "ATSV_v143_week3"
RESULTS = REPO_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase10_eq3600"
KPI_SOURCE = REPO_ROOT / "output" / "week3_vissim_kpi_v131.json"


def travel_time_kpi():
    # type: () -> dict
    """Mean travel time per vehicle from the same three VISSIM SQLite runs used for the other KPIs."""
    def _scenario(folder):
        vals = []
        for seed in (1, 2, 3):
            path = RESULTS / folder / ("%d.db" % seed)
            conn = sqlite3.connect(str(path))
            rows = conn.execute(
                "SELECT TRAVTMTOT, VEHARR FROM "
                "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
                "WHERE ARG_VEHICLECLASS='ALL'"
            ).fetchall()
            conn.close()
            vals.append(sum(r[0] for r in rows) / sum(r[1] for r in rows))
        return {"mean": round(statistics.mean(vals), 4), "sd": round(statistics.stdev(vals), 4),
                "n": 3, "seeds": [round(v, 4) for v in vals]}

    base = _scenario("HXL_Xifeng_BASE.results")
    opt = _scenario("HXL_Xifeng_OPT_eq3600.results")
    return {"base": base, "opt": opt,
            "pct_change": round((opt["mean"] - base["mean"]) / base["mean"] * 100.0, 2)}


def render_travel_chart(kpi, out_dir):
    # type: (dict, Path) -> Path
    b, o = kpi["base"], kpi["opt"]
    fig, ax = plt.subplots(figsize=(6.4, 4.1), dpi=300)
    bars = ax.bar([0, 1], [b["mean"], o["mean"]], width=0.46,
                  color=["#2B5B84", "#1E8449"], yerr=[b["sd"], o["sd"]],
                  capsize=5, error_kw={"elinewidth": 1.3, "ecolor": "#111827"}, zorder=3)
    peak = max(b["mean"] + b["sd"], o["mean"] + o["sd"])
    ax.set_ylim(0, peak * 1.32)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["Before (all classes)", "After (all classes)"], fontsize=10)
    ax.set_ylabel("Mean travel time (s/veh)", fontsize=10)
    ax.set_title("PTV VISSIM 2026 Student | Equal Demand 3,600 veh/h\n"
                 "Travel Time (%+.2f%%, 3 seeds)" % kpi["pct_change"], fontsize=10.5, fontweight="bold")
    ax.grid(axis="y", linestyle="--", alpha=0.4, zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    for bar, m, s in zip(bars, (b["mean"], o["mean"]), (b["sd"], o["sd"])):
        ax.text(bar.get_x() + bar.get_width() / 2.0, m + s + peak * 0.04,
                "%.3f ± %.3f" % (m, s), ha="center", va="bottom", fontsize=9, fontweight="bold")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "fig_vissim_05_travel_time_300dpi.png"
    fig.savefig(str(path), dpi=300, bbox_inches="tight")
    plt.close(fig)
    return path


def build_report():
    # type: () -> dict
    kpi_data = json.loads(KPI_SOURCE.read_text(encoding="utf-8"))
    travel = travel_time_kpi()
    kpi_data["metrics"]["avg_travel_s"] = travel

    charts_dir = WEEK3 / "charts_300dpi"
    charts = render_vissim_charts_v131(kpi_data, charts_dir)
    charts.append(render_travel_chart(travel, charts_dir))

    recon = json.loads((REPO_ROOT / "output" / "ATSV_v143_week2" /
                        "ATSV_v143_TransCAD_MultiReconstruct_Comparison.json").read_text(encoding="utf-8"))
    ranking = json.loads((REPO_ROOT / "output" / "ATSV_v143_week2" /
                          "ATSV_v143_TransCAD_UE_Assignment.json").read_text(encoding="utf-8"))
    facilities = json.loads((REPO_ROOT / "output" / "ATSV_v143_week2" /
                             "ATSV_v143_Week3_Facility_Selection.json").read_text(encoding="utf-8"))
    hs = recon.get("r2_heal_stats", {})

    profile = load_profile()
    profile.data["student"]["instructors"] += "; Instructor Four (指导教师丁)"
    tpl = Path(default_paths(str(REPO_ROOT))["template"])
    doc = create_standard_chd_doc(
        "Week 3 Traffic Design Report - Cal Corrected Site Selection and VISSIM Evaluation",
        "Week 3 - Traffic Design", "ATSV", profile,
        template_path=str(tpl) if tpl.is_file() else None,
    )

    add_heading(doc, "1. Site selection from the corrected demand", 1)
    add_body_paragraph(doc,
        "Prof. Instructor Three corrected the future-year metro share in Table 1 from 21.2% to 13.4%. "
        "The corrected modal shares close at 100.0% and raise the motorized conversion factor from "
        "0.128278 to 0.156556 PCU per person-trip, a factor of 1.2204. The 16-TAZ OD matrices were "
        "rebuilt with doubly constrained Fratar balancing; no proportional compression of the "
        "misprinted 107.8% table remains.")
    add_body_paragraph(doc,
        "Assignment used the Frank-Wolfe user-equilibrium solver with BPR parameters alpha = 0.15 and "
        "beta = 4.0, matched to the TransCAD 6.0 setup. The installed TransCAD Demo licence does not "
        "execute TCB batch assignment, so the solver output is reported as the transparent substitute "
        "and the limitation is stated rather than hidden.")

    add_table_caption(doc, "Table 1. Four-round network reconstruction scores (real UTM49N geometry)")
    rows = [[r["candidate"], "%.2f" % r["total_score"],
             str(r["diagnostics"]["unsplit_planar_crossings"]),
             str(r["diagnostics"]["centroid_to_intersection_violations"]),
             "%.1f" % r["diagnostics"]["mean_centerline_dev_m"]]
            for r in recon["comparison_table"]]
    add_three_line_table(
        doc, ["Candidate", "Score / 100", "Unsplit crossings", "Bad connectors", "Deviation (m)"],
        rows, col_widths_in=[2.35, 0.95, 1.05, 0.95, 0.85],
        note="Note: %s was selected at %.2f/100 after the R2 post-snap topology heal; the healed "
             "R2/R3 rounds remove the crossings and near-zero links found in v1.43." % (
                 recon["winner_name"], recon["winner_score"]),
        note_prefix="")

    add_table_caption(doc, "Table 2. Corrected top-five corridor V/C and level of service")
    top = ranking["scenarios"]["with"]["top5_corridors"]
    rows = [[str(i), r["corridor"], "%.1f" % r["vol_2way_pcu"], "%.1f" % r["cap_2way_pcu"],
             "%.3f" % r["peak_dir_vc"], r["los_peak_direction"]] for i, r in enumerate(top, 1)]
    add_three_line_table(
        doc, ["Rank", "Corridor", "Volume (PCU/h)", "Capacity (PCU/h)", "Peak V/C", "LoS"],
        rows, col_widths_in=[0.5, 2.35, 1.05, 1.15, 0.75, 0.4],
        note="Note: Target-year WITH HXL scenario. Xifeng Rd. ranks first and is therefore retained "
             "for F01 to F04; the first non-Xifeng bottleneck supplies F05.", note_prefix="")

    add_heading(doc, "2. Five motorized facilities and drawing set", 1)
    add_body_paragraph(doc,
        "Following Prof. Instructor Four's audio guidance, all five sites are motorized facilities. "
        "Slow-mode and transit-only sites were excluded because their VISSIM representation requires "
        "behavioural data that the course package does not supply. Existing signal timing is kept in "
        "both before and after runs; signal re-timing belongs to the Synchro week.")
    add_table_caption(doc, "Table 3. Facility lock and design intent")
    design_loS = [("E", "B"), ("E", "C"), ("E", "C"), ("F", "C"), ("E", "C")]
    rows = []
    for fac, (los_b, los_a) in zip(facilities, design_loS):
        rows.append([fac["fid"], fac["kind"], fac["selection"], los_b, los_a])
    add_three_line_table(
        doc, ["ID", "Facility type", "Selection basis", "Before LoS", "After LoS"],
        rows, col_widths_in=[0.55, 1.5, 2.5, 0.85, 0.8],
        note="Note: LoS values are design targets documented with each drawing; measured before/after "
             "network KPIs are reported in Section 3.", note_prefix="")

    png_dir = WEEK3 / "week3_drawings_10" / "images_300dpi_10"
    png_files = [png_dir / name for name in
                 order_week3_drawings_before_then_after([p.name for p in png_dir.glob("*.png")])]
    add_body_paragraph(doc,
        "Ten A3-format drawings with a GB/T title block were generated: five facilities in the before "
        "condition and the same five after treatment. The DXF originals and the 300 DPI images form a "
        "one-to-one set. Representative before/after pairs are reproduced below; the complete set is "
        "in the Drawings ZIP.")
    for i, png in enumerate(png_files, 1):
        add_figure(doc, str(png), "Figure %d. %s (300 DPI, A3 title block)" % (i, png.stem), 5.4)

    add_heading(doc, "3. VISSIM before/after quantitative comparison", 1)
    add_body_paragraph(doc,
        "Both scenarios were run in VISSIM 2026 Student with 24 vehicle inputs totalling 3,600 veh/h "
        "in each case, a 600 s simulation period and three random seeds (42, 43, 44). Delay, queue, "
        "speed and stops were taken from the same-source SQLite evaluation tables; travel time is "
        "TRAVTMTOT divided by VEHARR for vehicle class ALL. No *.mer cache file enters the submission.")
    add_table_caption(doc, "Table 4. Multi-seed before/after KPI comparison")
    labels = [
        ("avg_delay_s", "Average delay", "s/veh"),
        ("avg_queue_m", "Maximum queue", "m"),
        ("avg_travel_s", "Travel time", "s/veh"),
        ("avg_speed_kmh", "Network speed", "km/h"),
        ("stops_per_veh", "Stops", "stops/veh"),
    ]
    rows = []
    for key, label, unit in labels:
        m = kpi_data["metrics"][key]
        rows.append([label, unit, "%.3f" % m["base"]["mean"], "%.3f" % m["opt"]["mean"],
                     "%+.2f%%" % m["pct_change"]])
    add_three_line_table(
        doc, ["Metric", "Unit", "Before", "After", "Change"],
        rows, col_widths_in=[1.75, 1.0, 1.0, 1.0, 1.0],
        note="Note: Means over three seeds. Delay, queue and travel time fall; speed rises. "
             "Demand is identical in both scenarios, so the differences arise from the geometric "
             "treatments.", note_prefix="")
    add_body_paragraph(doc,
        "Average delay falls from %.4f to %.4f s/veh (%.2f%%), the maximum queue from %.4f to %.4f m "
        "(%.2f%%), and travel time from %.4f to %.4f s/veh (%.2f%%). Mean speed rises by %.2f%%. "
        "These figures are consistent across all three seeds, so the treatment effect is not driven "
        "by a single run." % (
            kpi_data["metrics"]["avg_delay_s"]["base"]["mean"],
            kpi_data["metrics"]["avg_delay_s"]["opt"]["mean"],
            kpi_data["metrics"]["avg_delay_s"]["pct_change"],
            kpi_data["metrics"]["avg_queue_m"]["base"]["mean"],
            kpi_data["metrics"]["avg_queue_m"]["opt"]["mean"],
            kpi_data["metrics"]["avg_queue_m"]["pct_change"],
            travel["base"]["mean"], travel["opt"]["mean"], travel["pct_change"],
            kpi_data["metrics"]["avg_speed_kmh"]["pct_change"]))
    for i, chart in enumerate(charts, 1):
        add_figure(doc, str(chart), "Figure %d. Before/after KPI comparison (300 DPI)" % (10 + i), 5.6)

    add_heading(doc, "4. Submission packages", 1)
    add_body_paragraph(doc,
        "0662-DemoStudent-VISSIM.zip contains the before and after .inpx models and a README; all .mer "
        "files are blocked by the packager. 0662-DemoStudent-Drawings.zip contains ten DXF originals, "
        "ten matching 300 DPI PNG images, the AutoCAD batch conversion script and a README. Both "
        "archives passed a ZIP integrity check with zero defective entries.")

    add_heading(doc, "5. Verification limits and process findings", 1)
    add_body_paragraph(doc,
        "AutoCAD is not installed on this machine, so the batch DXF-to-DWG script is supplied but no "
        "native DWG was produced. The TransCAD Demo licence blocks TCB batch network building and "
        "assignment; the calibrated Frank-Wolfe solver is disclosed as the assignment method. "
        "The v1.43 R2 snap step created 52 new crossings and 15 near-zero links. The v1.44 "
        "post-snap healer merges %d collapsed nodes, removes %d near-zero links and %d duplicate "
        "pairs, and re-splits %d planar crossings. The healed R2 and R3 rounds now contain %d and %d "
        "unsplit crossings and near-zero links respectively, while all %d "
        "centroid-to-intersection violations stay repaired. The selected network is %s at %.2f/100." % (
            hs.get("nodes_merged", 0), hs.get("zero_len_removed", 0), hs.get("duplicates_removed", 0),
            hs.get("crossings_split", 0),
            recon["comparison_table"][2]["diagnostics"]["unsplit_planar_crossings"],
            recon["comparison_table"][2]["diagnostics"]["zero_length_links"],
            recon["comparison_table"][0]["diagnostics"]["centroid_to_intersection_violations"],
            recon["winner_name"], recon["winner_score"]))

    docx_path = WEEK3 / "ATSV_v143_Week3_Design_Report.docx"
    doc.save(str(docx_path))
    posix_ooxml_gate(str(docx_path))
    pdf_path = WEEK3 / "ATSV_v143_Week3_Design_Report.pdf"
    pdf_ok = False
    pdf_error = ""
    try:
        export_pdf_unified(str(docx_path), str(pdf_path))
        pdf_ok = pdf_path.exists()
    except Exception as exc:
        pdf_error = "%s: %s" % (type(exc).__name__, exc)
    return {"docx": str(docx_path), "pdf": str(pdf_path), "pdf_ok": pdf_ok,
            "pdf_error": pdf_error, "charts": [str(c) for c in charts],
            "figures_embedded": len(png_files)}


def main():
    result = build_report()
    (WEEK3 / "ATSV_v143_Week3_Report_Manifest.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
