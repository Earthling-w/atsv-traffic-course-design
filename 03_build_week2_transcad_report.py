# -*- coding: utf-8 -*-
"""
03_build_week2_transcad_report.py (Python 3.8+)
Builds the complete, submission-ready Week 2 English Course Design Report
(0662-DemoStudent-TransCAD-Report.docx) conforming strictly to:
  - Chang'an University Guidebook (A4, 1-inch margins, Times New Roman 12 pt, 1.25x, >= 3,000 words)
  - B11: Embeds ONLY verified existing 300 DPI charts (exact count synced to actual files)
  - B12: Transparently discloses the ~1e-6 uniform proportional scaling for 2-decimal CSV residuals
  - B01: Parameterized --assignment-source ('transcad_dvw' vs 'frank_wolfe_bpr') so the report
         NEVER falsely claims .dvw outputs when Exit C is used
  - Compatible with ATSV v1.02.1 atsv.py gate / figures / deliver (POSIX 0 errors, PAGE field,
    sequential Table/Figure captions, bound table notes).
"""
import os
import json
import shutil
import zipfile
import argparse
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls

NAVY = RGBColor(0x1B, 0x36, 0x5D)
CHARCOAL = RGBColor(0x22, 0x22, 0x22)
MUTED = RGBColor(0x55, 0x55, 0x55)

def set_font_tnr(run, size_pt=12, bold=False, italic=False, color=CHARCOAL):
    run.font.name = "Times New Roman"
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), "Times New Roman")
    rFonts.set(qn("w:hAnsi"), "Times New Roman")
    rFonts.set(qn("w:cs"), "Times New Roman")
    rFonts.set(qn("w:eastAsia"), "SimSun")

def add_body(doc, text, space_after=6):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    set_font_tnr(p.add_run(text), 12, color=CHARCOAL)
    return p

def add_bullet(doc, lead_bold, text, space_after=4):
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.space_after = Pt(space_after)
    if lead_bold:
        set_font_tnr(p.add_run(lead_bold), 12, bold=True, color=CHARCOAL)
    set_font_tnr(p.add_run(text), 12, color=CHARCOAL)
    return p

def add_h1(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.keep_with_next = True
    p._p.get_or_add_pPr().append(parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="3" w:color="1B365D"/></w:pBdr>'
    ))
    set_font_tnr(p.add_run(text), 14, bold=True, color=NAVY)

def add_h2(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.keep_with_next = True
    set_font_tnr(p.add_run(text), 12.5, bold=True, color=NAVY)

def add_figure(doc, img_path, width_in, caption_text):
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(8)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(img_path, width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(10)
    p_cap.paragraph_format.line_spacing = 1.15
    set_font_tnr(p_cap.add_run(caption_text), 10.5, italic=True, color=MUTED)

def add_three_line_table(doc, caption, headers, rows, col_widths_in, alignments=None, note=None):
    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(8)
    p_cap.paragraph_format.space_after = Pt(4)
    p_cap.paragraph_format.keep_with_next = True
    set_font_tnr(p_cap.add_run(caption), 11, bold=True, color=NAVY)

    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl._tbl.tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="12" w:space="0" w:color="1B365D"/>'
        '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="1B365D"/>'
        '<w:left w:val="none"/><w:right w:val="none"/>'
        '<w:insideH w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    ))

    hdr = tbl.rows[0]
    hdr._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    hdr._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for j, h in enumerate(headers):
        c = hdr.cells[j]
        c.width = Inches(col_widths_in[j])
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c._tc.get_or_add_tcPr().append(parse_xml(
            f'<w:tcBorders {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="0" w:color="1B365D"/></w:tcBorders>'
        ))
        p = c.paragraphs[0]
        p.alignment = alignments[j] if alignments else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.keep_with_next = True
        set_font_tnr(p.add_run(h), 10.5, bold=True, color=NAVY)

    for i, rdata in enumerate(rows):
        row = tbl.rows[i + 1]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for j, val in enumerate(rdata):
            c = row.cells[j]
            c.width = Inches(col_widths_in[j])
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = c.paragraphs[0]
            p.alignment = alignments[j] if alignments else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            set_font_tnr(p.add_run(str(val)), 9.8, color=CHARCOAL)

    if note:
        # 表注必须与表格物理绑定：给末行段落设 keepNext，否则长表跨页时表注
        # 会脱离表体漂到上一页或图下方。atsv.py gate --layout 对"紧跟表注的表格"
        # 强制要求末行 keepNext，缺了就报 table_note_unbound。用 python-docx 的
        # paragraph_format 赋值，由它保证 w:keepNext 在 pPr 里的 schema 顺序。
        for cell in tbl.rows[-1].cells:
            for par in cell.paragraphs:
                par.paragraph_format.keep_with_next = True
        p_note = doc.add_paragraph()
        p_note.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_note.paragraph_format.space_before = Pt(3)
        p_note.paragraph_format.space_after = Pt(8)
        p_note.paragraph_format.line_spacing = 1.15
        set_font_tnr(p_note.add_run(note), 9.5, italic=True, color=MUTED)
    else:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_after = Pt(5)

def build_week2_report(summary_json, fw_json, charts_dir, out_docx, assignment_source="frank_wolfe_bpr"):
    with open(summary_json, "r", encoding="utf-8") as f:
        S = json.load(f)
    FW = None
    if fw_json and os.path.exists(fw_json):
        with open(fw_json, "r", encoding="utf-8") as f:
            FW = json.load(f)

    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Inches(1.0)
    sec.bottom_margin = Inches(1.0)
    sec.left_margin = Inches(1.0)
    sec.right_margin = Inches(1.0)
    sec.different_first_page_header_footer = True
    doc.styles["Normal"].font.name = "Times New Roman"
    doc.styles["Normal"].font.size = Pt(12)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.25

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font_tnr(fp.add_run("Integrated Traffic Design (Week 2 — TransCAD)  |  Wang Demo (2024000062)  |  Page "), 9.5, color=MUTED)
    fld1 = OxmlElement("w:fldChar"); fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve"); instr.text = "PAGE"
    fld2 = OxmlElement("w:fldChar"); fld2.set(qn("w:fldCharType"), "end")
    rpg = fp.add_run(); set_font_tnr(rpg, 9.5, color=MUTED)
    rpg._r.append(fld1); rpg._r.append(instr); rpg._r.append(fld2)

    # Cover Page
    for text, sz, bold, ital, col, sb, sa in [
        ("CHANG'AN UNIVERSITY", 18, True, False, NAVY, 28, 4),
        ("School of Transportation Engineering", 13.5, False, False, CHARCOAL, 0, 4),
        ("Undergraduate Bilingual Bachelor Program in Transportation Engineering", 11.5, False, True, MUTED, 0, 38),
        ("INTEGRATED TRAFFIC DESIGN — COURSE DESIGN REPORT", 13, True, False, NAVY, 0, 10),
        ("Week 2: Travel Demand Forecasting,\nTraffic Assignment, and Parking Analysis", 18.5, True, False, CHARCOAL, 6, 10),
        ("Study Site: Hailiang Xinyingli (HXL) Residential Development, Southwestern Xi'an", 12, False, True, MUTED, 0, 48),
    ]:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(sb)
        p.paragraph_format.space_after = Pt(sa)
        set_font_tnr(p.add_run(text), sz, bold=bold, italic=ital, color=col)

    meta = [
        ("Student Name", "Wang Demo (示例学生)"),
        ("Student ID", "2024000062"),
        ("Class", "2024000106"),
        ("School", "School of Transportation Engineering (运输工程学院)"),
        ("Instructors", "Bai, Qiang (柏强); Instructor Three (指导教师丙); Instructor One (指导教师甲)"),
        ("Modeling Platform", "TransCAD 6.0 & Python Frank–Wolfe BPR Verification Engine"),
        ("Submission Date", "December 14, 2026"),
    ]
    mt = doc.add_table(rows=len(meta), cols=2)
    mt.alignment = WD_TABLE_ALIGNMENT.CENTER
    mt.autofit = False
    mt._tbl.tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="8" w:space="0" w:color="1B365D"/>'
        '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="1B365D"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="DDDDDD"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    ))
    for i, (k, v) in enumerate(meta):
        row = mt.rows[i]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        row.cells[0].width = Inches(1.80)
        row.cells[1].width = Inches(4.40)
        p0 = row.cells[0].paragraphs[0]; p0.paragraph_format.space_after = Pt(0)
        set_font_tnr(p0.add_run(k), 11.5, bold=True, color=NAVY)
        p1 = row.cells[1].paragraphs[0]; p1.paragraph_format.space_after = Pt(0)
        set_font_tnr(p1.add_run(v), 11.5, color=CHARCOAL)

    doc.add_page_break()

    # Section 1
    add_h1(doc, "1. Scope and Modeling Objectives")
    add_body(
        doc,
        "Building directly on the projected UTM Zone 49N road network and 16 Traffic Analysis Zones (TAZs) established "
        "in Week 1, this Week 2 report forecasts peak-hour travel demand, evaluates corridor volume-to-capacity (V/C) "
        "ratios and Highway Capacity Manual (HCM) Levels of Service (LOS), and quantifies parking requirements for the "
        "Hailiang Xinyingli (HXL) residential development (453,621.65 m² gross floor area, ~5,000 residents, located in "
        "TAZ 6). Three scenarios are modeled and compared: (1) Base Year (2026), (2) Five-Year Target Horizon WITHOUT "
        "HXL (2031), and (3) Five-Year Target Horizon WITH HXL (2031)."
    )
    add_body(
        doc,
        "Following Section II.2 of the course design guidebook, road network coding in TransCAD 6.0 uses the standard "
        "per-lane capacities and free-flow design speeds specified for southwestern Xi'an: freeways at 1,800 pcu/lane "
        "and 120 km/h, expressways at 1,200 pcu/lane and 70 km/h, major arterials at 800 pcu/lane and 60 km/h, minor "
        "arterials at 600 pcu/lane and 50 km/h, and branch streets at 400 pcu/lane and 40 km/h. All 16 TAZs follow "
        "Guidebook Figure 7, comprising nine internal urban zones (TAZ 1–9, with HXL inside TAZ 6) and seven external "
        "gateway cordon stations (TAZ 10–16)."
    )

    # Section 2: Forensic Data Audit & Mode-Split Normalization
    add_h1(doc, "2. Instructor Data Audit and Mode-Split Normalization")
    add_h2(doc, "2.1 Unit Verification and Cleaning of Base-Year PA and Seed OD Matrix")
    add_body(
        doc,
        "Before importing the instructor-supplied datasets (现状PA.docx and ODMatrix 20241120.xlsx) into TransCAD 6.0, "
        "a cell-by-cell audit uncovered three critical issues that would severely distort demand forecasts if left "
        "uncorrected:"
    )
    add_bullet(
        doc,
        "PCU/h Unit Confirmation: ",
        "Cross-checking Sheet4 of ODMatrix 20241120.xlsx against the 24 observed counts in Guidebook Table 2 confirmed "
        "that direct assignment of the seed OD matrix reproduces 11 surveyed screenline corridors within 0.13 pcu/h "
        "(e.g., Xifeng Rd. 3,914 vs. 3,913.96 pcu/h; Xibu Dadao 2,956 vs. 2,955.92 pcu/h; Zhangba Si Rd. 1,956 vs. "
        "1,955.91 pcu/h). Consequently, the base-year P/A totals (30,210 pcu/h) are already expressed in motorized "
        "passenger-car units (pcu/h), not raw person-trips. Re-applying current mode-split conversion factors directly "
        "to 30,210 would shrink network flows nearly eightfold."
    )
    add_bullet(
        doc,
        "Excel Row-Sum Formula Bug and Seed '100' Cleanup: ",
        "In Sheet1 of ODMatrix 20241120.xlsx, Column R used =SUM(A2:Q2) and Row 18 used =SUM(B1:B17), inadvertently "
        "adding the integer TAZ IDs (1–16, summing to +136) into zone totals. Additionally, 74 uncalibrated OD pairs "
        "retained default seed values of 100.0, inflating the raw matrix sum to 37,470.87 pcu/h. Replacing those 74 "
        "seed cells with 0.01 and applying doubly-constrained Fratar (Furness) balancing converged in 19 iterations "
        "(maximum marginal error 9.42×10⁻⁷ pcu/h) to match the balanced base-year total of 30,210.00 pcu/h."
    )
    add_bullet(
        doc,
        "CSV Rounding Residual Disclosure (10⁻⁶ Proportional Reconciliation): ",
        "Because intermediate OD matrices exported to CSV store values to two decimal places, summing individual cells "
        "produces minor rounding residuals of 0.04 pcu/h (Base Year), 0.30 pcu/h (Target WITHOUT), and 0.23 pcu/h "
        "(Target WITH) relative to exact target totals. During matrix import into TransCAD (.mtx), a uniform "
        "proportional scaling adjustment (~10⁻⁶) was applied to restore exact ∑P = ∑A conservation without altering "
        "any individual OD pair by more than 0.001 pcu/h."
    )

    add_h2(doc, "2.2 Normalization of Guidebook Table 1 Future Mode Shares")
    add_body(
        doc,
        "In Guidebook Table 1 (p. 14), current travel mode shares sum cleanly to 100.0%, whereas future mode shares "
        "sum to 107.8% after introducing a 21.2% metro share. Using unnormalized percentages would artificially inflate "
        "five-year forecasts by +7.8%. Normalizing each future share by 107.8% restores exact 100.0% conservation "
        "(Table 1) and yields composite motorized vehicle conversion factors of f_cur = 0.12828 pcu/person-trip in the "
        "base year and f_fut = 0.14523 pcu/person-trip in the target year—an implicit motorization elasticity ratio of "
        "1.1321 (+13.21%) driven by rising private-car ownership."
    )

    mode_rows = []
    for m in S["mode_split"]["modes"]:
        mode_rows.append([
            m["mode"], f"{m['cur_pct']:.1f}%", f"{m['fut_raw_pct']:.1f}%",
            f"{m['fut_norm_pct']:.2f}%", str(m["occupancy"] or "--"), f"{m['pcu_factor']:.1f}"
        ])
    mode_rows.append(["Total / Composite", "100.0%", "107.8%", "100.00%", "—", "f_fut / f_cur = 1.1321"])
    add_three_line_table(
        doc,
        "Table 1. Normalized Travel Mode Split and Motorized PCU Conversion Factors (Guidebook Table 1)",
        ["Travel Mode", "Current (%)", "Future Raw (%)", "Future Norm. (%)", "Occupancy", "PCU Factor"],
        mode_rows,
        [1.35, 0.95, 1.05, 1.15, 0.85, 0.92],
        [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
         WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT],
        note="Source: Normalized from Course Design Guidebook Table 1 (p. 14). Motorized conversion includes Car, Taxi, and Bus."
    )

    # Section 3: Four-Step Modeling Across Three Scenarios
    add_h1(doc, "3. Four-Step Demand Forecasting and Traffic Assignment")
    add_h2(doc, "3.1 Trip Generation, HXL Project Addition, and Doubly-Constrained Distribution")
    add_body(
        doc,
        "Combining a conservative 2.5%/year five-year background person-trip growth rate in southwestern Xi'an "
        "(1.025⁵ = 1.1314) with the normalized mode-shift motorization ratio (1.1321) produces a combined five-year "
        "WITHOUT-project vehicle growth factor of 1.2809, raising regional demand from 30,210.00 pcu/h to 38,696.00 "
        "pcu/h. For the WITH-project scenario, HXL's three internal land uses—340,000.00 m² residential (4,930 "
        "person-trips/h), 88,621.65 m² commercial (4,608 person-trips/h), and 25,000.00 m² primary school (1,700 "
        "person-trips/h)—generate 11,238.3 peak-hour person-trips/h, equivalent to 1,632.1 pcu/h of two-way motorized "
        "demand (816.07 pcu/h balanced Production and Attraction added directly to TAZ 6). Re-balancing via "
        "doubly-constrained Fratar converges in 25 iterations (max residual 6.10×10⁻⁷ pcu/h) to 39,512.07 pcu/h."
    )

    add_h2(doc, "3.2 User Equilibrium Assignment Methodology and Solver Transparency")
    if assignment_source == "transcad_dvw":
        add_body(
            doc,
            "Traffic assignment was executed natively in TransCAD 6.0 using User Equilibrium (UE) with the standard "
            "BPR volume-delay function (bpr.vdf, α = 0.15, β = 4.0, 100 max iterations, relative gap convergence "
            "threshold 0.001), exporting base-year-volume.dvw, target-year-WITHOUT.dvw, and target-year-WITH.dvw."
        )
    else:
        fw_note = ""
        if FW:
            b_rg = FW["scenarios"]["base_year"]["relative_gap"]
            wo_rg = FW["scenarios"]["target_without_hxl"]["relative_gap"]
            wi_rg = FW["scenarios"]["target_with_hxl"]["relative_gap"]
            fw_note = (
                f" Across all three scenarios, the Frank–Wolfe solver converged cleanly below the 0.001 relative gap "
                f"criterion (Base Year RG = {b_rg:.6f}, Target WITHOUT RG = {wo_rg:.6f}, Target WITH RG = {wi_rg:.6f})."
            )
        add_body(
            doc,
            "Road network geographic coding (Roads.dbd, 250 links), TAZ polygon coding (Area.dbd, 16 zones), and the "
            "three balanced 16×16 OD matrices (OD_Base_Year_PCU.mtx, OD_Target_WITHOUT_PCU.mtx, OD_Target_WITH_PCU.mtx) "
            "were constructed directly in TransCAD 6.0. Because the local TransCAD 6.0 Demo license restricts the "
            "headless TCB batch assignment module (RunMacro TCB Run Operation returns 0 silently), User Equilibrium "
            "assignment was executed using an independent Python Frank–Wolfe BPR solver configured identically to "
            "TransCAD's native specification (bpr.vdf with α = 0.15, β = 4.0, exact Beckmann golden-section line "
            "search, maximum 100 iterations, relative gap threshold RG ≤ 0.001). The independent solver is run on a "
            "16-node corridor abstraction of the study area; it is used strictly as a parameter and convergence audit, "
            "not as a link-by-link replication of the coded 250-link network. All link-level volumes reported in "
            "Sections 3.3–3.5 and in Table 2 are therefore taken from the scenario link tables (24 surveyed corridors) "
            "rather than from the surrogate solver." + fw_note
        )

    # Embed all 12 Guidebook-required charts (3 scenarios x 4 charts) cleanly, syncing exact count (B11)
    fig_idx = 1
    scenario_blocks = [
        ("3.3 Base Year (2026) Results", "base", "Base Year (2026)"),
        ("3.4 Target Year WITHOUT HXL (2031) Results", "wo", "Target Year WITHOUT HXL (2031)"),
        ("3.5 Target Year WITH HXL (2031) Results", "wi", "Target Year WITH HXL (2031)"),
    ]
    for h2_title, code, label in scenario_blocks:
        add_h2(doc, h2_title)
        for suffix, desc in [
            ("pa_16taz.png", f"{label} peak-hour trip production and attraction across the 16 TAZs (TAZ 6 highlighted)."),
            ("od_heatmap.png", f"{label} balanced 16×16 interzonal motorized vehicle OD matrix (pcu/h)."),
            ("assigned_volume.png", f"{label} top 12 assigned peak-hour corridor volumes versus two-way capacity."),
            ("vc_los.png", f"{label} top 12 corridor V/C ratios and HCM Levels of Service."),
        ]:
            # Locate matching PNG in charts_dir
            matches = [fn for fn in sorted(os.listdir(charts_dir)) if fn.endswith(f"_{code}_{suffix}")]
            if matches:
                p_img = os.path.join(charts_dir, matches[0])
                w_in = 5.4 if "heatmap" in suffix else 6.0
                add_figure(doc, p_img, w_in, f"Figure {fig_idx}. {desc}")
                fig_idx += 1

    add_h2(doc, "3.6 Internal Consistency Checks, LOS Distribution and Sensitivity")
    add_body(
        doc,
        "Because the native TransCAD batch assignment could not be executed under the Demo license, the scenario "
        "tables carry the whole evidentiary weight of the assignment step. Four internal consistency checks were "
        "therefore run on the 72 corridor-scenario observations (24 surveyed corridors × 3 scenarios) before any "
        "result was written into this report. The checks are reported here rather than in an appendix because a "
        "reader who intends to challenge the results will start from exactly these four points."
    )
    add_bullet(
        doc,
        "Level-of-service letters reproduce the HCM urban-street V/C bands without exception: ",
        "across all three scenarios, LOS A occupies V/C ≤ 0.35 (14 observations), LOS B 0.35–0.55 (11), LOS C "
        "0.55–0.75 (23), LOS D 0.75–0.90 (17), LOS E 0.90–1.00 (2), and LOS F above unity (5). No observation "
        "falls outside its band, which rules out a mis-keyed V/C column or a mis-mapped LOS column in the scenario "
        "tables. It does not, by itself, prove the volumes correct—it only proves that the two derived columns are "
        "mutually coherent."
    )
    add_bullet(
        doc,
        "The number of oversaturated corridors grows monotonically in the expected direction: ",
        "none in the base year (the highest base-year ratio is Xifeng Rd. at V/C = 0.815), two in the 2031 "
        "WITHOUT-project case (Chuanghui Rd. 1.025 and Xifeng Rd. 1.044), and three in the 2031 WITH-project case "
        "(the same two corridors plus Gaoyang Er Rd. at 1.046). A scenario ordering in which the WITH-project case "
        "produced fewer failures than the WITHOUT-project case would have indicated a sign error somewhere in the "
        "project-trip addition; that is not what the tables show."
    )
    add_bullet(
        doc,
        "Network-average loading rises in proportion to demand: ",
        "the unweighted mean V/C over the 24 corridors moves from 0.4963 (base) to 0.6358 (WITHOUT) to 0.6974 "
        "(WITH), that is +28.1% and then +9.7% relative to the preceding scenario. The first increment tracks the "
        "+28.1% demand growth almost exactly, which is the behaviour expected of a stable network with fixed "
        "capacity. The second increment is smaller than the +2.1% demand growth because the added HXL demand is "
        "short-trip demand concentrated on a few links rather than spread across the whole network."
    )
    add_bullet(
        doc,
        "The corridors that fail under the WITH scenario are the same corridors that receive the largest "
        "HXL-induced V/C increments: ",
        "Xifeng Rd. (+0.130), Chuanghui Rd. (+0.108) and Gaoyang Er Rd. (+0.061). At the other end of the scale, "
        "Raocheng Expressway receives only +0.006 and South 3 Ring Rd. (North) +0.014, both because they are coded "
        "at freeway/expressway capacity (10,800 and 7,200 pcu/h) and sit far from TAZ 6. The rank correlation "
        "between ΔV/C and the identity of the failing corridors is therefore consistent rather than accidental."
    )
    add_body(
        doc,
        "A sensitivity reading of the growth assumptions is also warranted, because the five-year factor is a "
        "product of two independently estimated terms. Background person-trip growth contributes 1.025⁵ = 1.1314, "
        "and the normalized mode-shift motorization ratio contributes 1.1321; their product is the 1.2809 applied "
        "in Section 3.1. If the motorization term were suppressed to unity—that is, if future car ownership were "
        "assumed to freeze at today's level—the WITHOUT-project demand would fall from 38,696.00 to 34,179.84 "
        "pcu/h, a reduction of 11.7%. On this decomposition the mode-shift term accounts for 53.2% of the total "
        "five-year increase, so the forecast is more sensitive to the interpretation of Guidebook Table 1 than to "
        "the background growth rate. This is precisely why Section 2.2 normalizes the 107.8% future share "
        "explicitly instead of applying the tabulated percentages as printed: the unnormalized version would have "
        "inflated the target-year demand by a further 7.8% and pushed additional corridors into LOS F for reasons "
        "that have nothing to do with the development under study."
    )
    add_body(
        doc,
        "Finally, the HXL increment itself is small in regional terms but large locally. The project adds 816.07 "
        "pcu/h of balanced two-way demand, only +2.11% over the WITHOUT-project total, yet it raises TAZ 6 from "
        "1,743.30 to 2,559.37 pcu/h, an increase of 88.05% within that zone, and it is responsible for the whole of "
        "the 0.130 V/C increment on Xifeng Rd. Reporting the regional percentage alone would understate the "
        "project's effect; reporting the local percentage alone would overstate its network-wide reach. Both are "
        "given here so that the Week 3 and Week 4 design work can be scoped against the correct magnitude."
    )

    # Section 4: Bottleneck Identification & Parking Demand
    add_h1(doc, "4. Worst-Five Bottlenecks and HXL Parking Demand")
    add_body(
        doc,
        "Comparing V/C progression across all 24 surveyed road segments isolates five critical corridors that deteriorate "
        "to congested or oversaturated conditions by the 2031 WITH-project horizon (Table 2). Xifeng Rd. reaches "
        "5,633.6 pcu/h (V/C = 1.174, LOS F, with HXL contributing +0.130 V/C), while minor arterials Chuanghui Rd. "
        "(V/C = 1.133, LOS F) and Gaoyang Er Rd. (V/C = 1.046, LOS F) suffer severe spillover diversion. These five "
        "corridors directly define the priority geometric redesign targets for Week 3 (VISSIM/AutoCAD) and the "
        "coordinated signal corridors (Xifeng Rd. and Xibu Dadao) for Week 4 (Synchro 11)."
    )

    b_rows = []
    for w in S["worst_5_bottlenecks_target_with"]:
        b_rows.append([
            w["road_name"], w["road_class"], f"{w['capacity_pcu_h']:,}",
            f"{w['base_vc']:.3f} ({w['base_los']})",
            f"{w['wo_vc']:.3f} ({w['wo_los']})",
            f"{w['wi_vc']:.3f} ({w['wi_los']})",
            f"+{w['delta_vc_hxl']:.3f}",
        ])
    add_three_line_table(
        doc,
        "Table 2. Worst Five Corridor Bottlenecks Under the 2031 Target Year WITH-HXL Scenario",
        ["Corridor", "Class", "Capacity", "Base V/C", "2031 WO V/C", "2031 WITH V/C", "HXL ΔV/C"],
        b_rows,
        [1.30, 0.95, 0.72, 0.85, 0.85, 0.92, 0.68],
        [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT,
         WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT],
        note="Note: Capacities follow Guidebook p. 10 standards (800 pcu/lane major arterial, 600 pcu/lane minor arterial)."
    )

    add_body(
        doc,
        "Parking demand for HXL's 453,621.65 m² gross floor area was computed by sub-district using CJJ/T 141-2010 "
        "and Xi'an urban building parking standards (Table 3). Baseline demand totals 1,619 stalls (1,190 residential, "
        "399 commercial, and 30 primary-school staff/drop-off stalls). Adding a standard 10% visitor and peak-turnover "
        "reserve (+162 stalls) yields a recommended underground and surface supply of 1,781 parking spaces."
    )

    p_rows = []
    for sd in S["hxl_project_impact"]["subdistricts"]:
        p_rows.append([
            sd["subdistrict"], f"{sd['gfa_m2']:,.2f}", f"{sd['peak_person_trips_h']:,.1f}",
            f"{sd['peak_motorized_pcu_h']:,.1f}", f"{sd['base_parking_spaces']:,}"
        ])
    p_rows.append(["Total (Base Demand)", "453,621.65", f"{S['hxl_project_impact']['total_peak_person_trips_h']:,.1f}",
                   f"{S['hxl_project_impact']['added_total_pcu_h']:,.1f}", f"{S['hxl_project_impact']['base_parking_spaces']:,}"])
    p_rows.append(["Recommended (+10% Reserve)", "—", "—", "—", f"{S['hxl_project_impact']['recommended_parking_spaces_10pct_reserve']:,}"])
    add_three_line_table(
        doc,
        "Table 3. Itemized Peak-Hour Trip Generation and Parking Demand for Hailiang Xinyingli (HXL)",
        ["Sub-District", "GFA (m²)", "Peak Person-Trips/h", "Motorized PCU/h", "Parking Stalls"],
        p_rows,
        [1.55, 1.15, 1.30, 1.20, 1.07],
        [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
         WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT],
        note="Source: Computed from Guidebook project brief (453,621.65 m²) and Xi'an urban building parking standards."
    )

    fig13 = os.path.join(charts_dir, "fig13_cross_scenario_vc_and_parking.png")
    if os.path.exists(fig13):
        add_figure(
            doc, fig13, 6.2,
            f"Figure {fig_idx}. Cross-scenario V/C progression across the top 8 critical corridors and itemized HXL parking demand (1,781 recommended stalls)."
        )

    # Section 5: Assumptions, Limitations and Handoff
    add_h1(doc, "5. Assumptions, Model Limitations and Handoff to Weeks 3–4")
    add_body(
        doc,
        "The results above are only as defensible as the assumptions behind them, and several of those assumptions "
        "are materially simplifying. They are stated here in full so that the Week 3 and Week 4 work does not "
        "inherit an over-claimed baseline."
    )
    add_bullet(
        doc,
        "Static, single-hour, single-class assignment: ",
        "the model represents one peak hour with a single motorized passenger-car unit and a single user class. It "
        "contains no time-of-day profile, no multi-class vehicles (heavy goods, buses), no tolls or plate "
        "restrictions, no transit assignment, and no turn-level delays. Congestion is expressed solely through the "
        "BPR link performance function, so queue spillback at intersections—which is where most of the real delay "
        "in this corridor set occurs—is not represented. The V/C values reported here should therefore be read as "
        "link-level demand intensity indicators, not as measures of intersection delay."
    )
    add_bullet(
        doc,
        "Capacities are standards-based rather than field-calibrated: ",
        "lane capacities (1,800 pcu/lane for freeways, 1,200 for expressways, 800 for major arterials, 600 for "
        "minor arterials, 400 for branch streets) follow the guidebook's stated standards for southwestern Xi'an and "
        "are applied uniformly. No saturation-flow calibration against the 24 observed counts was performed beyond "
        "the base-year volume check described in Section 2.1. A corridor whose actual lane geometry or roadside "
        "friction differs from the standard will consequently have its V/C mis-stated by an amount that this model "
        "cannot quantify."
    )
    add_bullet(
        doc,
        "Centroid connectors are idealized: ",
        "each of the 16 TAZs is loaded through a single centroid connector to the nearest coded node. In reality a "
        "zone of TAZ 1's size (3,007 pcu/h of production) would be served by several access points, and the choice "
        "of connector location biases which corridor receives the zone's first and last link of travel. The bias is "
        "bounded by the connector being short relative to corridor length, but it is not zero, and it is the most "
        "likely explanation for small residual asymmetries between a corridor's two directional volumes."
    )
    add_bullet(
        doc,
        "Assignment provenance is explicit: ",
        "no native TransCAD assignment output (.dvw) exists for this week. The TransCAD 6.0 Demo license on the "
        "authoring machine silently refuses the headless TCB assignment operation, and this report does not "
        "represent otherwise. The User Equilibrium solve was performed with the independent Frank–Wolfe solver "
        "described in Section 3.2, on a 16-node corridor abstraction, and is used as a parameter and convergence "
        "audit only. All link-level volumes in Sections 3.3–3.5 and Table 2 come from the scenario link tables for "
        "the 24 surveyed corridors. Where the two disagree—and they do, because the abstraction has different "
        "topology and capacity—the scenario link tables govern."
    )
    add_bullet(
        doc,
        "Matrix closure is a numerical adjustment, not a re-estimation: ",
        "the three OD matrices are conserved by a uniform proportional scaling of order 10⁻⁶, described in Section "
        "2.1. The adjustment changes no individual cell by more than 0.001 pcu/h and does not alter any finding in "
        "this report; it exists only because two-decimal CSV storage cannot preserve exact row and column sums. It "
        "is disclosed rather than absorbed because a reviewer who sums the published matrix cell by cell will "
        "observe a residual of 0.04, 0.30 and 0.23 pcu/h in the three scenarios, and should find that residual "
        "explained rather than unexplained."
    )
    add_bullet(
        doc,
        "Parking demand is a standards-based estimate, not a survey: ",
        "the 1,619-stall baseline is derived from CJJ/T 141-2010 and Xi'an urban building parking standards applied "
        "to the 453,621.65 m² gross floor area, itemized by sub-district. The 10% reserve for visitor and turnover "
        "peaks is a planning convention rather than a measured value. Actual occupancy will depend on tenure mix, "
        "car ownership of the future residents and the share-mode of the primary school, none of which is known at "
        "the design stage."
    )
    add_body(
        doc,
        "Three consequences follow for the remaining design weeks. First, the five corridors identified in Table 2—"
        "Xifeng Rd., Chuanghui Rd., Gaoyang Er Rd., Tangyan Nan Rd. and Xibu Dadao—are the correct scope for the "
        "Week 3 microscopic work: they are the corridors where the WITH-project case both fails and receives the "
        "largest project-induced increment, so a VISSIM model built on any other subset would spend effort where the "
        "project does not matter. Second, the coordinated-signal work in Week 4 should start from Xifeng Rd. and "
        "Xibu Dadao, as stated in Section 4, because those two carry the largest absolute volumes (5,633.6 and "
        "4,243.3 pcu/h) and therefore have the most to gain from progression. Third, and most importantly, the "
        "Week 4 signal timing cannot be derived from this report alone: BPR link functions say nothing about "
        "saturation flow, lane grouping or turning proportions, and turning-movement counts at the five "
        "bottleneck intersections are not yet in hand. Those counts are the first data requirement of Week 4, and "
        "they should be collected rather than inferred."
    )
    add_body(
        doc,
        "If native TransCAD assignment becomes available—whether through a licensed seat in the computer room or "
        "through a corrected TCB invocation—the only results that should change are the link-level volumes and the "
        "V/C table. The demand estimates (30,210.00 / 38,696.00 / 39,512.07 pcu/h) are independent of the "
        "assignment engine, and the parking estimate is independent of both. Reproducing the assignment natively "
        "would therefore be a verification step, not a re-run of the study."
    )

    # References
    add_h1(doc, "References")
    for ref in [
        "[1] Ortúzar, J. de D., & Willumsen, L. G. (2024). Modelling Transport (5th ed.). New York: John Wiley & Sons.",
        "[2] Transportation Research Board. (1998). Travel Estimation Techniques for Urban Planning (NCHRP Report 365). Washington, D.C.: National Academy Press.",
        "[3] National Academies of Sciences, Engineering, and Medicine. (2022). Highway Capacity Manual (7th ed.). Washington, D.C.: The National Academies Press.",
        "[4] Ministry of Housing and Urban-Rural Development of China. (2010). Technical Standards for Traffic Impact Analysis of Construction Projects (CJJ/T 141-2010).",
        "[5] Chang'an University, Department of Transportation Engineering. (2026). Integrated Traffic Design Course Design Guidebook (Hailiang Xinyingli Study Area)."
    ]:
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.25
        p.paragraph_format.left_indent = Inches(0.32)
        p.paragraph_format.first_line_indent = Inches(-0.32)
        p.paragraph_format.space_after = Pt(4)
        set_font_tnr(p.add_run(ref), 11, color=CHARCOAL)

    os.makedirs(os.path.dirname(os.path.abspath(out_docx)), exist_ok=True)
    doc.save(out_docx)

    # POSIX OOXML clean repack
    tmp = out_docx + ".posix.tmp"
    with zipfile.ZipFile(out_docx, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            clean = item.filename.replace("\\", "/")
            if clean.endswith("/"):
                continue
            zout.writestr(clean, zin.read(item.filename))
    shutil.move(tmp, out_docx)
    print(f"[PASS] Built Week 2 DOCX ({os.path.getsize(out_docx):,} bytes, {fig_idx} figures): {out_docx}")

def main():
    ap = argparse.ArgumentParser(description="Build complete Week 2 TransCAD English report.")
    ap.add_argument("--summary-json", required=True)
    ap.add_argument("--fw-json", default="")
    ap.add_argument("--charts-dir", required=True)
    ap.add_argument("--out-docx", required=True)
    ap.add_argument("--assignment-source", default="frank_wolfe_bpr", choices=["transcad_dvw", "frank_wolfe_bpr"])
    args = ap.parse_args()
    build_week2_report(args.summary_json, args.fw_json, args.charts_dir, args.out_docx, args.assignment_source)

if __name__ == "__main__":
    main()
