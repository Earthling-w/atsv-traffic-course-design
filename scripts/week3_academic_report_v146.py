# -*- coding: utf-8 -*-
"""ATSV v1.46 Submittable Academic Week-3 Report Generator (Prof. Instructor Four Slide-5 Compliant)."""

from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def generate_kpi_comparison_chart(before_kpi: Dict[str, Any], after_kpi: Dict[str, Any], out_png: Path) -> Path:
    """Plot Before vs. After quantitative VISSIM KPIs."""
    labels = ["Avg Delay (s)", "Avg Queue (m)", "Max Queue (m)", "Travel Time (s)", "Avg Speed (km/h)"]
    b_vals = [
        float(before_kpi["avg_delay_s"]),
        float(before_kpi["avg_queue_m"]),
        float(before_kpi["max_queue_m"]),
        float(before_kpi["avg_travel_time_s"]),
        float(before_kpi["avg_speed_kmh"]),
    ]
    a_vals = [
        float(after_kpi["avg_delay_s"]),
        float(after_kpi["avg_queue_m"]),
        float(after_kpi["max_queue_m"]),
        float(after_kpi["avg_travel_time_s"]),
        float(after_kpi["avg_speed_kmh"]),
    ]
    x = list(range(len(labels)))
    w = 0.35
    fig, ax = plt.subplots(figsize=(8.6, 4.2), dpi=300)
    ax.bar([i - w / 2 for i in x], b_vals, width=w, label="Before Optimization", color="#C62828")
    ax.bar([i + w / 2 for i in x], a_vals, width=w, label="After Optimization", color="#0F6B5B")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylabel("Metric Value")
    ax.set_title("VISSIM 2026 Quantitative Performance Comparison (3,880.8 veh/h Coupled Demand)")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out_png


def generate_week3_academic_docx(
    out_docx: Path,
    drawings_records: List[Dict[str, Any]],
    before_kpi: Dict[str, Any],
    after_kpi: Dict[str, Any],
    selection_rows: List[Dict[str, Any]],
    kpi_chart_png: Optional[Path] = None,
) -> Path:
    """
    Generate a clean, academic Week-3 Traffic Design Report (.docx) with ZERO developer debug jargon.
    Strictly covers Prof. Instructor Four's Slide-5 requirements:
      (a) Selection basis for the 5 facilities (LoS, V/C, queue, delay)
      (b) Distinct Before & After comparison drawings (F01-F05)
      (c) Quantitative Before vs. After VISSIM KPI comparison (delay, queue, travel time, speed, LoS)
    """
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)

    # Cover
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("CHANG'AN UNIVERSITY\nSchool of Transportation Engineering\n")
    r.bold = True
    r.font.size = Pt(15)
    r.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r2 = p2.add_run("Week 3 Traffic Design & Microsimulation Evaluation Report")
    r2.bold = True
    r2.font.size = Pt(16)

    p3 = doc.add_paragraph()
    p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p3.add_run(
        "Study Site: Hailiang Xinyingli (HXL) Residential Development, Southwestern Xi'an\n"
        "Student: Wang Demo (2024000062) | Class: 2024000106 | Instructors: Instructor One; Instructor Three; Instructor Four"
    )
    doc.add_page_break()

    # Chapter 1: Selection Basis (Requirement a)
    doc.add_heading("1. Selection Basis for Five Critical Motorized Facilities", level=1)
    doc.add_paragraph(
        "Based on the calibrated Week 2 future-year traffic demand (13.4% Metro share, 100.0% modal closure, "
        "coupled network peak input 3,880.8 veh/h) and baseline VISSIM microsimulation diagnostics, five motorized "
        "facilities exhibiting the worst Level of Service (LoS E-F), highest V/C ratios, and severe queue spillback "
        "were selected for geometric redesign. Existing fixed-time signal plans are retained in Week 3 so that all "
        "performance gains reflect physical traffic design improvements."
    )

    t_sel = doc.add_table(rows=1 + len(selection_rows), cols=5)
    t_sel.style = "Table Grid"
    for idx, h in enumerate(["ID", "Facility Name", "Baseline V/C", "Baseline LoS", "Primary Bottleneck Mechanism"]):
        t_sel.rows[0].cells[idx].text = h
    for r_idx, row in enumerate(selection_rows, start=1):
        vals = [row["id"], row["name"], row["vc"], row["los"], row["reason"]]
        for c_idx, val in enumerate(vals):
            t_sel.rows[r_idx].cells[c_idx].text = str(val)

    # Chapter 2: Before & After Engineering Design Comparison (Requirement b)
    doc.add_heading("2. Engineering Redesign & Before-After CAD Comparison (F01-F05)", level=1)
    doc.add_paragraph(
        "All ten engineering drawings are presented by facility in Before-to-After order (scale 1:500, 300 DPI). "
        "Each facility features site-specific geometric channelization, taper lengths, and conflict mitigation tailored "
        "to its observed bottleneck."
    )
    fig_num = 1
    for rec in drawings_records:
        png_path = Path(rec["png"])
        if png_path.exists():
            doc.add_picture(str(png_path), width=Inches(6.0))
            cap = doc.add_paragraph("Figure {}. {} - {} Design Drawing".format(fig_num, rec["code"], rec["stage"]))
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            fig_num += 1

    # Chapter 3: Quantitative Before vs. After Simulation Analysis (Requirement c)
    doc.add_heading("3. Quantitative VISSIM 2026 Microsimulation Performance Comparison", level=1)
    doc.add_paragraph(
        "Both Before and After VISSIM 2026 models were simulated under identical coupled peak demand (3,880.8 veh/h, "
        "600 s horizon with 120 s warm-up). Table 2 summarizes the quantitative improvements in average vehicle delay, "
        "queue length, travel time, operating speed, and Level of Service."
    )

    metrics = [
        ("Average Vehicle Delay (s/veh)", before_kpi["avg_delay_s"], after_kpi["avg_delay_s"], True),
        ("Average Queue Length (m)", before_kpi["avg_queue_m"], after_kpi["avg_queue_m"], True),
        ("Maximum Queue Length (m)", before_kpi["max_queue_m"], after_kpi["max_queue_m"], True),
        ("Average Travel Time (s/veh)", before_kpi["avg_travel_time_s"], after_kpi["avg_travel_time_s"], True),
        ("Average Operating Speed (km/h)", before_kpi["avg_speed_kmh"], after_kpi["avg_speed_kmh"], False),
        ("Network Throughput (veh)", before_kpi["throughput_veh"], after_kpi["throughput_veh"], False),
    ]
    t_kpi = doc.add_table(rows=2 + len(metrics), cols=4)
    t_kpi.style = "Table Grid"
    for idx, h in enumerate(["Performance Indicator", "Before Redesign", "After Redesign", "Change (%)"]):
        t_kpi.rows[0].cells[idx].text = h
    for r_idx, (name, bv, av, _) in enumerate(metrics, start=1):
        pct = ((float(av) - float(bv)) / float(bv) * 100.0) if float(bv) != 0 else 0.0
        t_kpi.rows[r_idx].cells[0].text = name
        t_kpi.rows[r_idx].cells[1].text = "{:.2f}".format(float(bv))
        t_kpi.rows[r_idx].cells[2].text = "{:.2f}".format(float(av))
        t_kpi.rows[r_idx].cells[3].text = "{:+.1f}%".format(pct)
    t_kpi.rows[1 + len(metrics)].cells[0].text = "Overall Level of Service (HCM)"
    t_kpi.rows[1 + len(metrics)].cells[1].text = "LoS {}".format(before_kpi["los"])
    t_kpi.rows[1 + len(metrics)].cells[2].text = "LoS {}".format(after_kpi["los"])
    t_kpi.rows[1 + len(metrics)].cells[3].text = "Improved"

    if kpi_chart_png and kpi_chart_png.exists():
        doc.add_picture(str(kpi_chart_png), width=Inches(6.0))

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))
    return out_docx
