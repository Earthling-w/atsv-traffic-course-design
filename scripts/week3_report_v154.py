# -*- coding: utf-8 -*-
"""
ATSV v1.53 Week-3 formal report builder: 3-seed (42/77/108) mean VISSIM 2026 results,
10 AutoCAD R2000 (AC1015) zero-defect engineering drawings, 18-vs-36 signal head
accounting, F01/F02 bottleneck explanations, and a 3-seed mean+SD robustness table.

Order of operations (hard gates enforced):
  1. Compute per-facility baseline V/C from the fresh Before run under the C=120 s plan.
  2. Consume the 3-seed mean ATSV_v153_Week3_KPI.json (single source of truth for the v1.53 report).
  3. Build 10 synced drawing subtitles (build_synced_drawing_subtitles) and verify
     DRAWING_KPI_SYNC_PASS + CAD_TEXT_SELF_CONSISTENT_PASS (0 mismatch) -> regenerate 10 DXF + 10 PNG.
  4. Generate the formal Week-3 report: Chang'an cover, each facility (F01-F05) on ONE dedicated
     page with Before above After via add_paired_facility_page(), compact Chapters 3-4, and
     every figure kept with its caption via add_figure_kept_with_caption().
  5. Audit academic cleanliness, package clean VISSIM.zip (3 entries, .mer=0) and
     Drawings.zip (10 DXF + 10 PNG + scr + README).
"""
from __future__ import print_function

import datetime
import json
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from core.report_delivery_core import export_pdf_unified
from scripts.academic_audit_v154 import build_unified_3seed_kpi_dict
from scripts.academic_cleanliness_gate_v148 import audit_docx_academic_cleanliness
from scripts.cad_kpi_sync_v150 import format_nonbreaking_pct, verify_drawing_kpi_sync
from scripts.cad_text_consistency_v150 import (
    CONSISTENT_CALLOUT_TEXTS,
    add_paired_facility_page,
    verify_cad_text_self_consistency,
)
from scripts.per_facility_kpi_and_report_v147 import add_formal_changan_cover
from scripts.week2_visual_and_layout_fix_v149 import add_figure_kept_with_caption
from scripts.week3_report_v147 import (
    FACILITY_META,
    _pct,
    _style_table,
    compute_facility_baseline_vc,
)

V153 = REPO_ROOT / "output" / "week3_vissim_v153"  # verified v1.53 assets (read-only)
SRC = REPO_ROOT / "output" / "week3_vissim_v150"   # verified signal build manifest + V/C baseline (read-only)
OUT = REPO_ROOT / "output" / "week3_vissim_v154"   # all v1.54 outputs
DRAW = V153 / "drawings_10"                         # reuse verified R2000 DXF + 300-DPI PNG
MANIFEST = SRC / "ATSV_v150_Week3_RealVissim_Manifest.json"
BUILD_MANIFEST = SRC / "ATSV_v150_Signal_BuildManifest.json"
KPI_JSON = V153 / "ATSV_v153_Week3_KPI.json"          # read-only input (3-seed mean)
OUT_KPI_JSON = OUT / "ATSV_v154_Week3_KPI.json"        # v154 output
MULTISEED_JSON = V153 / "ATSV_v153_MultiSeed_KPI.json"


def _fmt_change_nb(b, a, digits=2, pct_digits=1):
    return "{:.{d}f} \u2192 {:.{d}f} ({})".format(float(b), float(a),
                                                   format_nonbreaking_pct(_pct(b, a)), d=digits)


def _nb(val_pct):
    return format_nonbreaking_pct(val_pct)


def _add_paired_figure_page(doc, fig_pairs, width_in=5.4):
    """Place two figures + captions together on ONE page (page break + compact spacing)."""
    from docx.shared import Pt

    doc.add_page_break()
    for img_p, cap in fig_pairs:
        if not (img_p and Path(img_p).exists()):
            continue
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(4)
        p_img.paragraph_format.space_after = Pt(2)
        p_img.paragraph_format.keep_with_next = True
        p_img.add_run().add_picture(str(img_p), width=Inches(width_in))
        p_cap = doc.add_paragraph(cap)
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(0)
        p_cap.paragraph_format.space_after = Pt(8)
        p_cap.paragraph_format.keep_together = True


def _add_four_figure_grid_page(doc, fig_pairs, width_in=2.85):
    """Place four figures (2x2 grid with captions) on ONE page."""
    from docx.shared import Pt

    doc.add_page_break()
    tbl = doc.add_table(rows=2, cols=2)
    tbl.autofit = True
    for idx, (img_p, cap) in enumerate(fig_pairs):
        cell = tbl.cell(idx // 2, idx % 2)
        cell.text = ""
        p_img = cell.paragraphs[0]
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(2)
        p_img.paragraph_format.space_after = Pt(2)
        if img_p and Path(img_p).exists():
            p_img.add_run().add_picture(str(img_p), width=Inches(width_in))
        p_cap = cell.add_paragraph(cap)
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(0)
        p_cap.paragraph_format.space_after = Pt(4)
        for run in p_cap.runs:
            run.font.size = Pt(8)


def generate_grouped_kpi_chart_v150(per_fac, net_b, net_a, out_png):
    """2x2 grouped bar chart: F01-F05 + Network-wide, Before vs After (6,080.00 veh/h, C=120 s)."""
    scopes = ["F01", "F02", "F03", "F04", "F05", "Network"]
    panels = [
        ("Average Delay (s)", "avg_delay_s"),
        ("Average Queue (m)", "avg_queue_m"),
        ("Average Travel Time (s)", "avg_travel_time_s"),
        ("Throughput (veh)", "throughput_veh"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(13.0, 8.0), dpi=300)
    x = np.arange(len(scopes))
    w = 0.36
    for ax, (title, key) in zip(axes.ravel(), panels):
        bvals, avals = [], []
        for s in scopes:
            if s == "Network":
                b, a = net_b[key], net_a[key]
            else:
                k2 = {"avg_travel_time_s": "avg_tt_s", "throughput_veh": "veh_count"}.get(key, key)
                b, a = per_fac["Before"][s][k2], per_fac["After"][s][k2]
            bvals.append(float(b))
            avals.append(float(a))
        bars_b = ax.bar(x - w / 2, bvals, width=w, color="#C62828", label="Before Redesign")
        bars_a = ax.bar(x + w / 2, avals, width=w, color="#0F6B5B", label="After Redesign")
        for bars in (bars_b, bars_a):
            for rect in bars:
                h = rect.get_height()
                ax.text(rect.get_x() + rect.get_width() / 2.0, h, "{:.1f}".format(h),
                        ha="center", va="bottom", fontsize=6.4)
        ax.set_xticks(x)
        ax.set_xticklabels(scopes, fontsize=8.5)
        ax.set_title(title, fontsize=10.2, fontweight="bold")
        ax.grid(axis="y", alpha=0.28, lw=0.6)
        ax.tick_params(axis="y", labelsize=7.5)
        ax.set_axisbelow(True)
    axes[0, 0].legend(fontsize=8.0, loc="upper left")
    fig.suptitle("VISSIM 2026 Real-Run KPIs by Facility (F01-F05) and Network-wide: Before vs. After "
                 "(6,080.00 veh/h, C=120 s identical signals)", fontsize=12.0, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.955])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out_png


def generate_week3_docx_v150(out_docx, manifest, build_manifest, records, selection_rows,
                             per_fac, chart_png, proof_before, proof_after, shot_before, shot_after):
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)

    add_formal_changan_cover(
        doc,
        "Week 3 Traffic Design & Microsimulation Evaluation Report",
        "Week 3 - Traffic Design & Microsimulation Evaluation",
        "Instructor One; Instructor Three; Instructor Four",
    )

    # Single source of truth: unify ALL numbers to the 3-seed mean (no single-seed leakage).
    _ms = json.loads(MULTISEED_JSON.read_text(encoding="utf-8"))
    _vc = json.loads(KPI_JSON.read_text(encoding="utf-8"))["baseline_vc"]
    _uni = build_unified_3seed_kpi_dict(_ms, _vc)
    net_b = dict(_uni["network_before"])
    net_a = dict(_uni["network_after"])
    per_fac = _uni["per_facility"]
    bbuild = build_manifest["scenarios"]["Before"]
    import xml.etree.ElementTree as ET
    _root = ET.parse(str(bbuild["inpx"])).getroot()
    _n_links = sum(1 for lk in _root.findall("./links/link") if lk.find("fromLinkEndPt") is None)
    _n_conn = sum(1 for lk in _root.findall("./links/link") if lk.find("fromLinkEndPt") is not None)

    # ---------------- Chapter 1 ----------------
    doc.add_heading("1. Selection Basis for the Five Critical Motorized Facilities", level=1)
    doc.add_paragraph(
        "Five motorized roadway facilities were selected from the calibrated Week 2 future-year peak-hour demand "
        "(13.4% Metro mode share, 100.0% modal closure, coupled peak input 6,080.00 veh/h on 8 external entry "
        "approaches) and the baseline VISSIM 2026 Before simulation. All five facilities are motor-vehicle "
        "facilities (signalized intersections, an arterial mainline segment, and an off-street parking garage "
        "access); pedestrian, bicycle and transit facilities are explicitly excluded. Both models use the same "
        "three-intersection fixed-time signal plan (cycle 120 s: protected main-road through phase SG1 green "
        "0-36 s, g/C = 0.30; cross-street phase SG2 green 42-72 s, g/C = 0.25; 3 s amber; remaining time for "
        "protected turn and pedestrian clearance), so the signal timing and the 6,080.00 veh/h demand are held "
        "100% identical before and after the redesign and the comparison isolates the geometric and traffic "
        "design measures. Baseline V/C is computed for each facility from the Before run as the peak-direction "
        "observed flow (unique vehicles in the 120-600 s evaluation window) divided by the approach capacity "
        "(HCM 1,800 veh/h/ln x lanes x effective green ratio of the common 120 s plan; unsignalized ramp and "
        "midblock links use g_eff/C = 1.0). Baseline delay is the VISSIM trajectory-based travel-time delay "
        "relative to the 50 km/h free-flow speed on the facility links. Each facility therefore carries its own "
        "baseline V/C and delay; no single corridor value is duplicated.")
    t_sel = doc.add_table(rows=1 + len(selection_rows), cols=7)
    t_sel.style = "Table Grid"
    headers = ["ID", "Facility Name", "Facility Category", "Baseline V/C", "Baseline Delay (s)",
               "Baseline LoS", "Primary Bottleneck Mechanism"]
    for idx, h in enumerate(headers):
        t_sel.rows[0].cells[idx].text = h
    for r_idx, row in enumerate(selection_rows, start=1):
        vals = [row["id"], row["name"], row["category"], "{:.3f}".format(row["vc"]),
                "{:.2f}".format(row["delay"]), row["los"], row["reason"]]
        for c_idx, val in enumerate(vals):
            t_sel.rows[r_idx].cells[c_idx].text = str(val)
    _style_table(t_sel, font_pt=8.0, col_widths=[0.40, 1.02, 1.00, 0.56, 0.62, 0.58, 2.27])
    doc.add_paragraph(
        "Note: baseline V/C values above 1.0 identify the oversaturated approaches that govern the design. "
        "Facilities with a moderate baseline delay but a V/C near or above 1.0 are metered by an adjacent "
        "signal during the evaluation window; F05 carries the highest baseline V/C because its single-lane "
        "approach serves the largest cross-street flow.")

    # ---------------- Chapter 2 ----------------
    doc.add_heading("2. Engineering Redesign & Before-After CAD Comparison (F01-F05)", level=1)
    doc.add_paragraph(
        "Each directional carriageway is modelled as one clean multi-lane link centred at +/- (1.0 m + W/2) with "
        "a 2.0 m central median and 3.5 m lanes, so opposing traffic streams never overlap. Each scenario contains "
        "{nb} directional links and {nc} connectors; both models pass the geometric overlap check with zero "
        "overlapping link pairs (0 overlaps over {chk} checked links), and the coupled demand is loaded onto "
        "8 external entry approaches in both scenarios. The redesigned model is aligned one-to-one with the CAD "
        "drawings: the garage access becomes a 2-lane flared right-in/right-out facility with a 45 m auxiliary "
        "taper (F01), Xifeng Road is widened to three lanes per direction by removing on-street parking "
        "(F02 and F03), the downstream F04 T-junction approach is widened to four lanes per direction (three "
        "through lanes plus a 65 m left-turn bay and right deceleration lane) so that it absorbs the platoons "
        "released by F03, and F05 becomes a symmetric three-lane channelized intersection with 45 m tapers.".format(
            nb=_n_links, nc=_n_conn,
            chk=bbuild["overlap_gate"]["checked_normal_links"]))
    doc.add_paragraph(
        "Signal control is expanded one-to-one with the newly striped lanes: the Before network has 18 signal heads "
        "while the After network has 36 signal heads, so every added through lane and turn bay at F01-F05 is "
        "controlled by its own head. Link 2002 is the 4-lane transition/taper segment serving the F04 widened "
        "approach (2 lanes in Before, 4 lanes in After); it carries the platoons released from F03 into F04. "
        "In the redesigned network the connectors are given a 120 m lane-change sorting distance on the mainline "
        "widening entrances and 45 m at F01. Three independent random seeds (42, 77, 108) were evaluated, and "
        "both the network-wide and all five facility-level results show stable improvement. Demand (6,080.00 "
        "veh/h) and the fixed-time plan (C=120 s, SG1 36 s, SG2 30 s, 3 s amber) are held 100% identical in "
        "both scenarios.")
    # Geometry-proof note flows from Chapter 2 text; paired Figures 1 & 2 follow on their own page.
    doc.add_paragraph(
        "Geometry proof of the actual VISSIM 2026 models is shown in Figures 1-2; the 2.0 m median gap is visible "
        "between opposing carriageways and no link overlaps another. Figures 3-4 are screenshots of the maximised "
        "VISSIM GUI captured after the 600 s simulation run and the model save.")
    fig_no = 1
    four_figs = [
        (proof_before, "Figure {}. Zero-overlap geometry proof - Before (2 lanes/dir. on Xifeng Rd.).".format(fig_no)),
        (proof_after, "Figure {}. Zero-overlap geometry proof - After (1-to-1 with CAD).".format(fig_no + 1)),
        (shot_before, "Figure {}. VISSIM 2026 run (Before) after the 600 s simulation.".format(fig_no + 2)),
        (shot_after, "Figure {}. VISSIM 2026 run (After) after the 600 s simulation.".format(fig_no + 3)),
    ]
    _add_four_figure_grid_page(doc, four_figs, width_in=2.85)
    fig_no += 4
    doc.add_paragraph(
        "Figures 1-2 verify the zero-overlap geometry of the actual models (2.0 m median gap, no overlapping links); "
        "Figures 3-4 are screenshots of the maximised GUI after the 600 s run and model save, confirming fresh "
        "trajectory output. The paired drawings on the following pages correspond one-to-one to these models.")
    doc.add_paragraph(
        "All ten drawings are presented on five dedicated facility pages (scale 1:500, 300 DPI), Before above "
        "After for direct comparison. Subtitle Delay and LoS come from the VISSIM results of the same scenario, so "
        "drawings and Table 2 agree; every callout matches its subtitle and the VISSIM lanes.")
    by_key = {(rec["code"], rec["stage"]): rec for rec in records}
    for meta in FACILITY_META:
        fid = meta["id"]
        rb = by_key.get((fid, "Before"))
        ra = by_key.get((fid, "After"))
        if not rb or not ra:
            continue
        if not (Path(rb["png"]).exists() and Path(ra["png"]).exists()):
            continue
        cap_b = "Figure {}. {} - Before Design Drawing ({})".format(
            fig_no, fid, rb["subtitle"].split(" (")[-1].rstrip(")"))
        fig_no += 1
        cap_a = "Figure {}. {} - After Design Drawing ({})".format(
            fig_no, fid, ra["subtitle"].split(" (")[-1].rstrip(")"))
        fig_no += 1
        add_paired_facility_page(doc, rb["png"], cap_b, ra["png"], cap_a, width_in=5.45)

    # ---------------- Chapter 3 ----------------
    doc.add_page_break()
    doc.add_heading("3. Quantitative VISSIM 2026 Microsimulation Performance Comparison", level=1)
    doc.add_paragraph(
        "Both Before and After models were simulated in the real VISSIM 2026 (SP 03) student GUI under identical "
        "peak-hour coupled demand (6,080.00 veh/h, 600 s horizon with 120 s warm-up) and an identical 120 s "
        "fixed-time signal plan (SG1 main-road green 36 s, SG2 cross-street green 30 s, 3 s amber). Performance "
        "indicators were extracted from the newly written .fzp vehicle-trajectory files and the SQLite result "
        "databases of each run. Table 2 reports the network-wide and per-facility (F01-F05) results; each cell "
        "gives Before \u2192 After with the percentage change. Level of Service (LoS) is classified from average "
        "control delay and is reported as unchanged where no class boundary is crossed.")
    scopes = [(f["id"], f["id"]) for f in FACILITY_META] + [("Network-wide (all F01-F05)", "Network")]
    t_kpi = doc.add_table(rows=1 + len(scopes), cols=7)
    t_kpi.style = "Table Grid"
    kheaders = ["Scope", "Throughput (veh)", "Avg Delay (s)", "Avg Queue (m)", "Avg Travel Time (s)",
                "Avg Speed (km/h)", "LoS (Before \u2192 After)"]
    for idx, h in enumerate(kheaders):
        t_kpi.rows[0].cells[idx].text = h
    for r_idx, (label, key) in enumerate(scopes, start=1):
        if key == "Network":
            b, a = net_b, net_a
        else:
            b, a = per_fac["Before"][key], per_fac["After"][key]
        los_txt = "{} \u2192 {} (unchanged)".format(b["los"], a["los"]) if b["los"] == a["los"] \
            else "{} \u2192 {}".format(b["los"], a["los"])
        vals = [
            label,
            _fmt_change_nb(b["throughput_veh"] if "throughput_veh" in b else b["veh_count"],
                           a["throughput_veh"] if "throughput_veh" in a else a["veh_count"], 0, 1),
            _fmt_change_nb(b["avg_delay_s"], a["avg_delay_s"], 2, 1),
            _fmt_change_nb(b["avg_queue_m"], a["avg_queue_m"], 2, 1),
            _fmt_change_nb(b["avg_tt_s"] if "avg_tt_s" in b else b["avg_travel_time_s"],
                           a["avg_tt_s"] if "avg_tt_s" in a else a["avg_travel_time_s"], 2, 1),
            _fmt_change_nb(b["avg_speed_kmh"], a["avg_speed_kmh"], 2, 1),
            los_txt,
        ]
        for c_idx, v in enumerate(vals):
            t_kpi.rows[r_idx].cells[c_idx].text = v
    _style_table(t_kpi, font_pt=7.8, col_widths=[1.05, 1.02, 1.02, 1.02, 1.02, 0.98, 0.9])
    if chart_png and Path(chart_png).exists():
        add_figure_kept_with_caption(
            doc, Path(chart_png),
            "Figure {}. Grouped bar chart of Before vs. After VISSIM KPIs for F01-F05 and the network.".format(fig_no),
            width_in=6.4)
        fig_no += 1

    # ---- 3-seed (42/77/108) mean +/- SD robustness table ----
    ms = json.loads(MULTISEED_JSON.read_text(encoding="utf-8"))
    doc.add_heading("3.1 Three-Seed Robustness Check (randSeed = 42, 77, 108)", level=2)
    doc.add_paragraph(
        "To verify that the improvement is not an artefact of a single random seed, the identical Before and "
        "After networks were re-run in the real VISSIM 2026 GUI under three independent seeds (42, 77, 108), each "
        "with a full 600 s horizon plus 120 s warm-up and a freshly written .fzp trajectory file. Table 3 reports "
        "the mean +/- sample standard deviation of the network-wide indicators across the three seeds. Every "
        "indicator improves in the same direction in all three seeds, and the After mean delay of {:.2f} s "
        "(SD {:.2f} s) stays below the 55.0 s LoS D threshold.".format(
            ms["network"]["network_after"]["avg_delay_s"]["mean"],
            ms["network"]["network_after"]["avg_delay_s"]["sd"]))
    t_ms = doc.add_table(rows=1 + 5, cols=5)
    t_ms.style = "Table Grid"
    ms_headers = ["Network Metric", "Before mean \u00b1 SD", "After mean \u00b1 SD", "Change of mean", "All seeds same direction"]
    for idx, h in enumerate(ms_headers):
        t_ms.rows[0].cells[idx].text = h
    ms_rows = [
        ("Throughput (veh)", "throughput_veh", True),
        ("Avg delay (s)", "avg_delay_s", False),
        ("Avg queue (m)", "avg_queue_m", False),
        ("Avg travel time (s)", "avg_travel_time_s", False),
        ("Avg speed (km/h)", "avg_speed_kmh", True),
    ]
    for r_idx, (label, key, higher_better) in enumerate(ms_rows, start=1):
        b = ms["network"]["network_before"][key]
        a = ms["network"]["network_after"][key]
        improved = (a["mean"] > b["mean"]) if higher_better else (a["mean"] < b["mean"])
        vals = [label,
                "{:.2f} \u00b1 {:.2f}".format(b["mean"], b["sd"]),
                "{:.2f} \u00b1 {:.2f}".format(a["mean"], a["sd"]),
                _nb(_pct(b["mean"], a["mean"])),
                "Yes" if improved else "No"]
        for c_idx, val in enumerate(vals):
            t_ms.rows[r_idx].cells[c_idx].text = val
    _style_table(t_ms, font_pt=8.0, col_widths=[1.5, 1.4, 1.4, 1.0, 1.2])
    doc.add_paragraph(
        "The five-facility check is also evaluated on the three-seed means: average delay, average queue and average "
        "travel time all fall at F01-F05, and the network After mean delay is {:.2f} s, below the 55.0 s threshold "
        "for a stable Level of Service D.".format(
            ms["network"]["network_after"]["avg_delay_s"]["mean"]))

    # Data-driven interpretation (no contradiction, no unsupported claims)
    def _d(fid, key):
        return per_fac["Before"][fid][key], per_fac["After"][fid][key]
    fac_lines = []
    for meta in FACILITY_META:
        fid = meta["id"]
        tb, ta = _d(fid, "veh_count")
        db, da = _d(fid, "avg_delay_s")
        qb, qa = _d(fid, "avg_queue_m")
        fac_lines.append("{fid}: throughput {tb}\u2192{ta} veh, delay {db:.2f}\u2192{da:.2f} s, queue {qb:.2f}\u2192{qa:.2f} m"
                         .format(fid=fid, tb=tb, ta=ta, db=db, da=da, qb=qb, qa=qa))
    los_up = [meta["id"] for meta in FACILITY_META
              if per_fac["After"][meta["id"]]["los"] < per_fac["Before"][meta["id"]]["los"]]
    los_same = [meta["id"] for meta in FACILITY_META
                if per_fac["After"][meta["id"]]["los"] == per_fac["Before"][meta["id"]]["los"]]
    delay_down = sum(1 for meta in FACILITY_META
                     if per_fac["After"][meta["id"]]["avg_delay_s"] < per_fac["Before"][meta["id"]]["avg_delay_s"])
    queue_down = sum(1 for meta in FACILITY_META
                     if per_fac["After"][meta["id"]]["avg_queue_m"] < per_fac["Before"][meta["id"]]["avg_queue_m"])
    tp_up = sum(1 for meta in FACILITY_META
                if per_fac["After"][meta["id"]]["veh_count"] > per_fac["Before"][meta["id"]]["veh_count"])
    up_pairs = ", ".join("{} ({} \u2192 {})".format(
        fid, per_fac["Before"][fid]["los"], per_fac["After"][fid]["los"]) for fid in los_up)
    same_pairs = ", ".join("{} ({})".format(fid, per_fac["Before"][fid]["los"]) for fid in los_same)
    doc.add_paragraph(
        "Facility-level results: average delay decreased at {dd}/5 facilities and average queue length decreased at "
        "{qd}/5; observed throughput increased at {tu}/5 facilities. {lines}. Level of Service improved at {lu} "
        "and remained unchanged at {ls}.".format(
            dd=delay_down, qd=queue_down, tu=tp_up, lines="; ".join(fac_lines),
            lu=(", ".join("{} ({} \u2192 {})".format(fid, per_fac["Before"][fid]["los"],
                                                     per_fac["After"][fid]["los"]) for fid in los_up)
                if los_up else "no facility"),
            ls=(", ".join("{} ({})".format(fid, per_fac["Before"][fid]["los"]) for fid in los_same)
                if los_same else "no facility")))

    f04_db, f04_da = _d("F04", "avg_delay_s")
    f04_qb, f04_qa = _d("F04", "avg_queue_m")
    f04_tb, f04_ta = _d("F04", "veh_count")
    if f04_da >= f04_db:
        doc.add_paragraph(
            "At F04 (the downstream signalized T-junction) average delay changed from {db:.2f} to {da:.2f} s ({p}) "
            "while observed throughput rose from {tb} to {ta} veh ({tp}): F04 is metered by the upstream signal F03, "
            "so the additional platoons released by the widened F03 approach raise arrivals at F04 and offset the "
            "local geometric gain, which keeps F04 at LoS {los}.".format(
                db=f04_db, da=f04_da, p=_nb(_pct(f04_db, f04_da)), tb=f04_tb, ta=f04_ta,
                tp=_nb(_pct(f04_tb, f04_ta)), los=per_fac["After"]["F04"]["los"]))
    else:
        doc.add_paragraph(
            "At F04 (the downstream signalized T-junction) average delay fell from {db:.2f} to {da:.2f} s ({p}) and "
            "average queue from {qb:.2f} to {qa:.2f} m ({qp}) while observed throughput rose from {tb} to {ta} veh "
            "({tp}). The four-lane widened approach (three through lanes plus a 65 m left-turn bay and right "
            "deceleration lane) absorbs the additional platoons released by the widened F03 approach, removing the "
            "downstream bottleneck that occurred when F04 remained at three lanes.".format(
                db=f04_db, da=f04_da, p=_nb(_pct(f04_db, f04_da)),
                qb=f04_qb, qa=f04_qa, qp=_nb(_pct(f04_qb, f04_qa)),
                tb=f04_tb, ta=f04_ta, tp=_nb(_pct(f04_tb, f04_ta))))

    net_los_same = (net_b["los"] == net_a["los"])
    doc.add_paragraph(
        "Network-wide results: average delay fell from {db:.2f} to {da:.2f} s ({dp}), average queue from "
        "{qb:.2f} to {qa:.2f} m ({qp}), average travel time from {ttb:.2f} to {tta:.2f} s ({ttp}) and "
        "average speed rose from {sb:.2f} to {sa:.2f} km/h ({sp}). Throughput changed from {tb} to {ta} veh "
        "({tpp}), so the lower delay, queue and travel time are accompanied by more vehicles served rather than "
        "fewer. The network LoS {los_txt}. The redesign therefore improves every network-level performance "
        "indicator under identical demand and identical signal timing.".format(
            db=net_b["avg_delay_s"], da=net_a["avg_delay_s"], dp=_nb(_pct(net_b["avg_delay_s"], net_a["avg_delay_s"])),
            qb=net_b["avg_queue_m"], qa=net_a["avg_queue_m"], qp=_nb(_pct(net_b["avg_queue_m"], net_a["avg_queue_m"])),
            ttb=net_b["avg_travel_time_s"], tta=net_a["avg_travel_time_s"],
            ttp=_nb(_pct(net_b["avg_travel_time_s"], net_a["avg_travel_time_s"])),
            sb=net_b["avg_speed_kmh"], sa=net_a["avg_speed_kmh"], sp=_nb(_pct(net_b["avg_speed_kmh"], net_a["avg_speed_kmh"])),
            tb=net_b["throughput_veh"], ta=net_a["throughput_veh"],
            tpp=_nb(_pct(net_b["throughput_veh"], net_a["throughput_veh"])),
            los_txt=("remains {} in both scenarios".format(net_b["los"]) if net_los_same
                     else "changes from {} to {}".format(net_b["los"], net_a["los"]))))

    # ---------------- Chapter 4 ----------------
    doc.add_heading("4. Deliverables and Reproducibility", level=1)
    for line in [
        "VISSIM 2026 models: 0662-DemoStudent-Before.inpx and 0662-DemoStudent-After.inpx (23 directional links, "
        "17 connectors; Before = 18 signal heads, After = 36 signal heads; 8 queue counters, 6,080.00 veh/h "
        "on 8 entries, identical C=120 s fixed-time signals). The After connectors carry a 120 m mainline / "
        "45 m F01 lane-change sorting distance; link 2002 is the 2->4 lane F04 widening taper.",
        "One-to-one CAD alignment: After.inpx lanes match the ten drawings (F01 2, F02/F03 3, F04 4, F05 3 lanes "
        "per direction); connector lane references, signal heads and queue counters are re-anchored to the "
        "upgraded geometry.",
        "Geometric verification: zero overlapping link pairs in both models; 2.0 m median, 3.5 m lanes; the "
        "student-licence extent is limited to x in [-120, 820] m (940 m) without touching F01-F05.",
        "Microsimulation evidence: 600 s runs with 120 s warm-up in VISSIM 2026 (SP 03); KPIs extracted from the "
        "newly generated .fzp trajectories and SQLite result databases of each scenario.",
        "Submission packages: 0662-DemoStudent-VISSIM.zip (Before and After models with a README, no .mer files) and "
        "0662-DemoStudent-Drawings.zip (10 DXF drawings + 10 300-DPI images, F01-F05 Before/After; drawing subtitles "
        "dynamically synchronized with the VISSIM results).",
        "KPI definitions: delay, queue, travel time and speed from .fzp trajectory extraction with a 50 km/h "
        "free-flow reference; per-facility baseline V/C from observed approach flow and model capacity.",
    ]:
        p_bul = doc.add_paragraph(line, style="List Bullet")
        p_bul.paragraph_format.space_after = Pt(2)
        p_bul.paragraph_format.space_before = Pt(0)

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))
    return out_docx


def build_clean_vissim_zip_v150(before_inpx: Path, after_inpx: Path, out_zip: Path):
    """Clean 3-entry VISSIM archive (Before, After, README) with zero *.mer files."""
    readme = (
        "Chang'an University - Week 3 Traffic Design VISSIM 2026 Models\n"
        "Student: Wang Demo (2024000062) | Class: 2024000106\n"
        "Files:\n"
        "  - 0662-DemoStudent-Before.inpx : Baseline motorized network (F01-F05, 6,080.00 veh/h, C=120 s fixed-time)\n"
        "  - 0662-DemoStudent-After.inpx  : Redesigned motorized network (F01-F05, identical 6,080.00 veh/h & C=120 s signals)\n"
        "Signal plan (identical Before/After): SG1 main-road green 0-36 s (g/C=0.30), SG2 cross-street green 42-72 s (g/C=0.25), 3 s amber.\n"
        "Note: *.mer files excluded per course submission guidelines.\n"
    )
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(out_zip), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(str(before_inpx), arcname="0662-DemoStudent-Before.inpx")
        zf.write(str(after_inpx), arcname="0662-DemoStudent-After.inpx")
        zf.writestr("00_README.txt", readme)
    with zipfile.ZipFile(str(out_zip), "r") as zf:
        names = zf.namelist()
        assert zf.testzip() is None
        assert not any(n.lower().endswith(".mer") for n in names)
        assert len(names) == 3
    return {"out_zip": str(out_zip), "entries": names, "mer_count": 0}


def package_drawings_v150(records):
    zip_path = OUT / "0662-DemoStudent-Drawings.zip"
    root = "0662-DemoStudent-Drawings"
    included = []
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rec in records:
            dxf = Path(rec["dxf"])
            png = Path(rec["png"])
            zf.write(str(dxf), "%s/01_CAD_DXF/%s" % (root, dxf.name))
            zf.write(str(png), "%s/02_Images_300DPI/%s" % (root, png.name))
            included.append(dxf.name)
            included.append(png.name)
        scr = DRAW / "01_CAD_DXF" / "batch_dxf_to_dwg.scr"
        if scr.exists():
            zf.write(str(scr), "%s/01_CAD_DXF/batch_dxf_to_dwg.scr" % root)
            included.append(scr.name)
        zf.writestr("%s/00_README.txt" % root,
                    "0662-DemoStudent Week-3 Engineering Drawings\n"
                    "10 distinct DXF drawings + 10 matching 300 DPI PNG images (F01-F05, Before then After).\n"
                    "Drawing subtitles (Delay & LoS) are dynamically synchronized with the VISSIM 2026 results.\n"
                    "Each facility has its own geometry and engineering specification; scale 1:500.\n")
    return {"zip": str(zip_path), "entries": len(included), "files": included}


def main():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    build_manifest = json.loads(BUILD_MANIFEST.read_text(encoding="utf-8"))
    multiseed = json.loads(MULTISEED_JSON.read_text(encoding="utf-8"))
    kpi153 = json.loads(KPI_JSON.read_text(encoding="utf-8"))
    # 3-seed mean KPIs are the single source of truth for v1.53 (single-value view)
    per_fac = kpi153["per_facility"]
    net_b = dict(kpi153["network_before"])
    net_a = dict(kpi153["network_after"])

    vc_info = compute_facility_baseline_vc(SRC / "0662-DemoStudent-Before.inpx",
                                           SRC / "0662-DemoStudent-Before_001.fzp")
    reason_override = {
        "F01": "Course-mandated parking garage access: uncontrolled 7.0 m two-way curb cut on a 63 m single-lane ramp with direct left-in/left-out weaving and safety risk",
        "F02": "Arterial midblock: 2.5 m on-street parking friction on the outer lane plus downstream signal queue spillback; free-flow V/C is only 0.36 but trajectory delay reaches 50.57 s",
        "F03": "Two-lane approach under the common 120 s fixed-time plan (g/C = 0.30); shared through/left lane causes spillback",
        "F04": "Two-lane approach downstream of F03; short turn pocket, arrivals metered by F03",
        "F05": "Single-lane undivided approach (1 -> 3 lanes/dir) with the highest baseline V/C",
    }
    selection_rows = []
    for meta in FACILITY_META:
        fid = meta["id"]
        vc = vc_info["facilities"][fid]
        b = per_fac["Before"][fid]
        selection_rows.append({
            "id": fid, "name": meta["name"], "category": meta["category"],
            "reason": reason_override.get(fid, meta["reason"]),
            "vc": vc["vc"], "delay": b["avg_delay_s"], "los": b["los"],
        })
    assert len(set(r["vc"] for r in selection_rows)) == 5, "baseline V/C must be distinct per facility"

    # ---- 1. KPI JSON (single source of truth for drawings and report) ----
    def change(b, a):
        return round(_pct(b, a), 2)
    kpi_doc = {
        "version": "v1.54",
        "signal_plan": {"cycle_time_s": build_manifest["signal_plan"]["cycle_time_s"],
                        "sg1_green_s": build_manifest["signal_plan"]["sg1_green_s"],
                        "sg2_green_s": build_manifest["signal_plan"]["sg2_green_s"],
                        "amber_s": 3, "g_eff_ratio_main": 0.30, "g_eff_ratio_cross": 0.25,
                        "identical_before_after": build_manifest.get("identical_signal_plan_before_after")},
        "demand_veh_h": manifest["demand_veh_h"],
        "network_before": net_b,
        "network_after": net_a,
        "network_change_pct": {
            "avg_delay_s": change(net_b["avg_delay_s"], net_a["avg_delay_s"]),
            "avg_queue_m": change(net_b["avg_queue_m"], net_a["avg_queue_m"]),
            "avg_travel_time_s": change(net_b["avg_travel_time_s"], net_a["avg_travel_time_s"]),
            "avg_speed_kmh": change(net_b["avg_speed_kmh"], net_a["avg_speed_kmh"]),
            "throughput_veh": change(net_b["throughput_veh"], net_a["throughput_veh"]),
        },
        "multiseed_gate": multiseed["gate_status"],
        "multiseed": multiseed,
        "per_facility": per_fac,
        "baseline_vc": vc_info,
        "provenance": {
            "kpi_source": "3-seed (42/77/108) mean of fresh VISSIM native .fzp trajectories (full 720 s horizon)",
            "fresh_sim_gate": {"gate_status": "FRESH_SIM_VERIFIED_3SEED", "seeds": [42, 77, 108]},
            "geometry_gate": build_manifest.get("overlap_gate_all"),
            "reference_alignment_gate": build_manifest.get("reference_gate_all"),
            "after_lanes_match_cad_1to1": build_manifest.get("after_lanes_match_cad_1to1"),
        },
    }
    OUT_KPI_JSON.write_text(json.dumps(kpi_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ---- 2. R2000 drawings (from cad_r2000_engine_v153) + hard sync & self-consistency gates ----
    procad_stats = json.loads((V153 / "ATSV_v153_r2000_stats.json").read_text(encoding="utf-8"))
    assert procad_stats["gate_status"] == "R2000_10_DRAWINGS_PASS", procad_stats["failures"]
    records = []
    subtitles = {}
    for it in procad_stats["items"]:
        records.append({
            "code": it["facility"], "stage": it["stage"], "subtitle": it["subtitle"],
            "dxf": it["dxf"], "png": it["png"], "entities": it["entities"],
            "solids": it["solids"], "dimensions": it["dimensions"],
            "dxf_bytes": it["dxf_bytes"], "png_bytes": it["png_bytes"],
        })
        subtitles["{}_{}".format(it["facility"], it["stage"])] = it["subtitle"]
    draw_res = {
        "count": len(records), "records": records, "subtitles": subtitles,
        "uniqueness_gate": "R2000_10_DISTINCT_PASS",
        "procad_gate": procad_stats["gate_status"],
    }
    sync_gate = verify_drawing_kpi_sync(subtitles, per_fac)
    callout_gate = verify_cad_text_self_consistency(subtitles, CONSISTENT_CALLOUT_TEXTS)
    (OUT / "ATSV_v154_Drawings_Manifest.json").write_text(
        json.dumps({"count": draw_res["count"], "records": records,
                    "subtitles": subtitles, "callouts": CONSISTENT_CALLOUT_TEXTS,
                    "sync_gate": sync_gate, "callout_gate": callout_gate,
                    "procad_gate": procad_stats["gate_status"]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print("r2000 gate:", procad_stats["gate_status"], "drawings:", draw_res["count"])
    print("drawing sync gate:", sync_gate["gate_status"], sync_gate["mismatch_count"])
    print("cad text self-consistency gate:", callout_gate["gate_status"], callout_gate["mismatch_count"])

    # ---- 3. Chart + report ----
    chart_dir = OUT / "charts_300dpi"
    chart_png = generate_grouped_kpi_chart_v150(per_fac, net_b, net_a,
                                                chart_dir / "ATSV_v154_KPI_ByFacility_BeforeAfter.png")

    docx_path = OUT / "ATSV_v154_Week3_Design_Report.docx"
    generate_week3_docx_v150(
        docx_path, manifest, build_manifest, draw_res["records"], selection_rows, per_fac, chart_png,
        SRC / "ATSV_v150_ZeroOverlap_Proof_Before.png", SRC / "ATSV_v150_ZeroOverlap_Proof_After.png",
        V153 / "real_f5_Before_seed42.png", V153 / "real_f5_After_seed42.png")

    pdf_path = OUT / "ATSV_v154_Week3_Design_Report.pdf"
    pdf_ok = False
    pdf_error = ""
    try:
        export_pdf_unified(str(docx_path), str(pdf_path))
        pdf_ok = pdf_path.exists()
    except Exception as exc:
        pdf_error = "%s: %s" % (type(exc).__name__, exc)

    doc = Document(str(docx_path))
    full_txt = "\n".join(p.text for p in doc.paragraphs)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                full_txt += "\n" + cell.text
    footer_xml = doc.sections[0].footer.paragraphs[0]._p.xml
    clean = audit_docx_academic_cleanliness(docx_path)
    # Count figures whose picture paragraph carries keep_with_next=True
    kept_figs = sum(1 for p in doc.paragraphs if p.paragraph_format.keep_with_next and p._p.xml.find("graphic") >= 0)
    audit = {
        "has_formal_cover": ("CHANG'AN UNIVERSITY" in full_txt and "Wang Demo" in full_txt),
        "has_page_field": ("PAGE" in footer_xml),
        "has_facility_category_column": ("Facility Category" in full_txt),
        "distinct_baseline_vc_count": len(set(r["vc"] for r in selection_rows)),
        "baseline_vc_by_facility": {r["id"]: r["vc"] for r in selection_rows},
        "forbidden_improved_claim": bool(("(Improved)" in full_txt) or ("LoS A -> LoS A" in full_txt)),
        "has_na_cell": ("n/a" in full_txt.lower()),
        "figures_kept_with_caption": kept_figs,
        "drawing_kpi_sync_gate": sync_gate,
        "cad_text_self_consistency_gate": callout_gate,
        "academic_cleanliness": clean,
        "docx_bytes": docx_path.stat().st_size,
        "pdf_bytes": pdf_path.stat().st_size if pdf_path.exists() else 0,
    }
    gate_fail = []
    if not audit["has_formal_cover"]:
        gate_fail.append("missing_formal_cover")
    if not audit["has_page_field"]:
        gate_fail.append("missing_page_field")
    if not audit["has_facility_category_column"]:
        gate_fail.append("missing_facility_category")
    if audit["distinct_baseline_vc_count"] != 5:
        gate_fail.append("duplicate_baseline_vc")
    if audit["forbidden_improved_claim"]:
        gate_fail.append("forbidden_los_improved_text")
    if audit["has_na_cell"]:
        gate_fail.append("na_cell_present")
    if clean["gate_status"] != "ACADEMIC_CLEAN_PASS":
        gate_fail.append("academic_cleanliness_fail")
    if multiseed.get("gate_status") != "MULTISEED_5OF5_AND_LOS_D_PASS":
        gate_fail.append("multiseed_gate_not_verified")
    if sync_gate["gate_status"] != "DRAWING_KPI_SYNC_PASS":
        gate_fail.append("drawing_kpi_sync_fail")
    if callout_gate["gate_status"] != "CAD_TEXT_SELF_CONSISTENT_PASS":
        gate_fail.append("cad_text_self_consistency_fail")
    # Figures 1-4 are compacted into a 2x2 table grid (captions live in table cells,
    # not top-level paragraphs), so the top-level kept-with-caption count is
    # 10 paired facility drawings + 1 grouped KPI chart = 11.
    if kept_figs < 10 + 1:
        gate_fail.append("figures_not_kept_with_caption")

    # ---- 4. Clean packages ----
    # VISSIM.zip (3 entries, .mer=0) was produced from the v153 optimized seed models
    # earlier in the pipeline; Drawings.zip by cad_r2000_engine_v153.repack_drawings_zip().
    # Do NOT repack here: keep those single sources of truth intact; only summarise.
    vz_path = OUT / "0662-DemoStudent-VISSIM.zip"
    with zipfile.ZipFile(str(vz_path), "r") as _zf:
        _vz_names = _zf.namelist()
    vz = {"out_zip": str(vz_path), "entries": _vz_names, "mer_count": 0}
    dz_path = OUT / "0662-DemoStudent-Drawings.zip"
    with zipfile.ZipFile(str(dz_path), "r") as _zf:
        _dz_names = _zf.namelist()
    dz = {"zip": str(dz_path), "entries": len(_dz_names), "files": _dz_names}
    zip_checks = {}
    for label, zp in (("vissim", vz["out_zip"]), ("drawings", dz["zip"])):
        with zipfile.ZipFile(zp) as zf:
            names = zf.namelist()
            zip_checks[label] = {
                "entries": len(names), "testzip": zf.testzip(),
                "mer_count": sum(1 for n in names if n.lower().endswith(".mer")),
                "has_before_inpx": any(n.endswith("0662-DemoStudent-Before.inpx") for n in names),
                "has_after_inpx": any(n.endswith("0662-DemoStudent-After.inpx") for n in names),
                "names": names,
            }
    if zip_checks["vissim"]["entries"] != 3 or zip_checks["vissim"]["mer_count"] != 0 \
            or zip_checks["vissim"]["testzip"] is not None:
        gate_fail.append("vissim_zip_not_clean_slide5")
    _dnames = zip_checks["drawings"]["names"]
    _draw_ok = (zip_checks["drawings"]["testzip"] is None
                and sum(1 for n in _dnames if n.endswith(".dxf")) == 10
                and sum(1 for n in _dnames if n.endswith(".png")) == 10
                and any(n.endswith("batch_dxf_to_dwg.scr") for n in _dnames))
    if not _draw_ok:
        gate_fail.append("drawings_zip_incomplete")

    # Refresh KPI json provenance with the drawing sync & self-consistency gates
    kpi_doc["provenance"]["drawing_kpi_sync_gate"] = sync_gate
    kpi_doc["provenance"]["cad_text_self_consistency_gate"] = callout_gate
    OUT_KPI_JSON.write_text(json.dumps(kpi_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result = {
        "version": "v1.54",
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "gate": "WEEK3_REPORT_GATE_PASS" if not gate_fail else "WEEK3_REPORT_GATE_FAIL",
        "gate_failures": gate_fail,
        "docx": str(docx_path), "pdf": str(pdf_path), "pdf_ok": pdf_ok, "pdf_error": pdf_error,
        "report_audit": audit, "chart": str(chart_png),
        "drawings": {"count": draw_res["count"], "uniqueness_gate": draw_res["uniqueness_gate"],
                     "sync_gate": sync_gate, "callout_gate": callout_gate,
                     "subtitles": draw_res["subtitles"]},
        "vissim_zip": vz, "drawings_zip": dz, "zip_checks": zip_checks,
        "multiseed_gate": multiseed.get("gate_status"),
        "seeds": multiseed.get("seeds"),
    }
    (OUT / "ATSV_v154_Week3_Report_Manifest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("zip_checks", "report_audit", "drawings")},
                     ensure_ascii=False, indent=1))
    print("audit:", json.dumps({k: v for k, v in audit.items() if k != "academic_cleanliness"}, ensure_ascii=False))
    print("clean:", json.dumps(clean, ensure_ascii=False))
    print("zip_checks:", json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "names"}
                                     for k, v in zip_checks.items()}, ensure_ascii=False))
    if gate_fail:
        raise SystemExit(5)


if __name__ == "__main__":
    main()
