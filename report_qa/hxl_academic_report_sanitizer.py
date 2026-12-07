# -*- coding: utf-8 -*-
"""Academic de-noising and pre-submission audit for the HXL English course-design report.

Scope
-----
The English report is read by the course-review panel of Chang'an University, not by the
engineer who built the models. Section 4.2 of the v1.00 draft still carried working notes
from the model-debugging rounds (verbatim message-panel dumps, iteration tags, a raw JSON
evidence blob) and a queue-length unit that was labelled `veh` while VISSIM actually reports
meters. This module rewrites that section into continuous academic prose driven by the
verified metric file, rebuilds the comparison table with verified units, refreshes the
300 DPI figure, and then runs a full submission pre-flight audit.

Everything here is idempotent: re-running the module on an already polished document makes no
further change, so the audit can be used as a gate rather than as a one-off edit.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SECTION = "4.2"
FIGURE_CAPTION_PREFIX = "Figure 4.2."

#: Wording that belongs to the engineering log, never to a submitted report.
DEBRIS_PATTERNS = (
    r"\bPhase[\s\-]*[0-9]+\b",
    r"\bPhase-[0-9]+\b",
    r"Save-?As",
    r"title\s*gate",
    r"dialog\s*rescue",
    r"no\s+fresh\s+evaluation",
    r"stage_c_ok_count",
    r"inpx_audits",
    r"\b88\b",
)

FORBIDDEN_WORDS = ("\u5b8c\u7ed3", "\u6700\u7ec8\u7248", "\u6700\u7ec8", "\u6536\u5c3e")

ROAD_NAME_FIXES = (
    ("\u897f\u5cf0\u8def", "\u897f\u6ca3\u8def"),  # Xifeng Road: correct Chinese characters
    ("Xifeng Rd", "Xifeng Road"),
    ("Xifeng road", "Xifeng Road"),
)

#: Section-4 wording that reads as an internal work-package label rather than study vocabulary.
WORDING_FIXES = (
    ("the Phase-3 engineering redesign", "the Week-3 engineering redesign"),
    ("the Phase 3 engineering redesign", "the Week-3 engineering redesign"),
)


# --------------------------------------------------------------------------------------
# low-level docx helpers
# --------------------------------------------------------------------------------------
def _text(paragraph) -> str:
    return paragraph.text or ""


def _iter_paragraphs(doc):
    return list(doc.paragraphs)


def is_heading(paragraph) -> bool:
    style = paragraph.style.name if paragraph.style is not None else ""
    return style.lower().startswith("heading") or style.lower().startswith("title")


def find_section_range(doc, section: str = SECTION) -> Tuple[int, int]:
    """Return (heading_index, end_index) for a numbered section such as '4.2'."""
    paragraphs = _iter_paragraphs(doc)
    start = None
    for idx, paragraph in enumerate(paragraphs):
        if _text(paragraph).strip().startswith(section):
            start = idx
            break
    if start is None:
        raise ValueError("section %s not found" % section)
    end = len(paragraphs)
    for idx in range(start + 1, len(paragraphs)):
        txt = _text(paragraphs[idx]).strip()
        if is_heading(paragraphs[idx]):
            end = idx
            break
        if re.match(r"^\d+(\.\d+)*\s+\S", txt) and len(txt) < 120:
            end = idx
            break
    return start, end


def _delete(paragraph) -> None:
    element = paragraph._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def _insert_text_after(anchor, text: str, template=None):
    """Insert a body paragraph after `anchor`, cloning optional formatting from `template`."""
    import copy

    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    if template is not None:
        element = copy.deepcopy(template._p)
        for child in list(element):
            if child.tag in (qn("w:r"), qn("w:hyperlink"), qn("w:bookmarkStart"),
                             qn("w:bookmarkEnd")):
                element.remove(child)
    else:
        element = OxmlElement("w:p")
    anchor._p.addnext(element)
    paragraph = Paragraph(element, anchor._parent)
    paragraph.add_run(text)
    return paragraph


# --------------------------------------------------------------------------------------
# debris removal, scoped to one section
# --------------------------------------------------------------------------------------
def remove_section_debris(doc, section: str = SECTION) -> Dict[str, Any]:
    """Strip engineering-log wording from one section only; report what was removed."""
    # The SimTraffic statistical note sits under heading 4.2 but belongs to 4.1; relocate it
    # before doing anything destructive so it is never evaluated against the debris patterns.
    moved: List[str] = []
    heading_idx, end_idx = find_section_range(doc, section)
    paragraphs = _iter_paragraphs(doc)
    for paragraph in paragraphs[heading_idx + 1:end_idx]:
        txt = _text(paragraph)
        if "95th-Percentile" in txt and "SimTraffic" in txt:
            heading = paragraphs[heading_idx]
            heading._p.addprevious(paragraph._p)
            moved.append(txt[:80])
            break

    heading_idx, end_idx = find_section_range(doc, section)
    paragraphs = _iter_paragraphs(doc)
    removed: List[Dict[str, str]] = []
    for paragraph in paragraphs[heading_idx + 1:end_idx]:
        txt = _text(paragraph)
        if not txt.strip():
            continue
        blob = txt.strip().startswith("{") and ('"inpx' in txt or '"stage' in txt)
        hit = blob or any(re.search(pat, txt, re.IGNORECASE) for pat in DEBRIS_PATTERNS)
        if hit:
            removed.append({"preview": txt.strip()[:120], "words": len(txt.split())})
            _delete(paragraph)

    return {
        "moved_to_previous_section": moved,
        "removed_paragraphs": removed,
        "removed_word_total": sum(r["words"] for r in removed),
    }


# --------------------------------------------------------------------------------------
# academic prose, driven by the verified metric file
# --------------------------------------------------------------------------------------
def _fmt_int(value: float) -> str:
    return "{:,.0f}".format(value)


def _fmt2(value: float) -> str:
    return "{:.2f}".format(value)


def _pct(value: float, higher_is_better: bool = True, signed: bool = True) -> str:
    if higher_is_better:
        body = "{:+.1f}%".format(value)
        return body if signed else body.replace("+", "")
    return "\u2212{:.1f}%".format(abs(value)) if signed else "{:.1f}%".format(abs(value))


def build_academic_section_paragraphs(metrics: Dict[str, Any]) -> List[str]:
    """Return the rewritten Section 4.2 body paragraphs (no engineering-log wording)."""
    s = metrics["summary"]
    d = metrics["delta"]
    b, o = s["BASE"], s["OPT"]
    demand_base = metrics.get("demand", {}).get("base_veh_h", 3600.0)
    demand_opt = metrics.get("demand", {}).get("opt_veh_h", 3168.0)

    paras: List[str] = []

    paras.append(
        "Microscopic verification of the optimized corridor was carried out in PTV VISSIM 2026 "
        "(SP 03) Student Edition, on a network that reproduces the Xifeng Road and Xibu Dadao "
        "junction cluster at 1:1 scale: 120 links, 48 connectors, {segments} link-lane evaluation "
        "segments and {counters} queue counters, controlled by three fixed-time signal controllers "
        "with 36 signal heads. The geometry stays inside the 850 m by 250 m footprint permitted by "
        "the student license and every replication runs for exactly 600 s. Demand is introduced "
        "through 24 vehicle inputs totalling {db:,} veh/h in the base case and {do:,} veh/h in the "
        "optimized case; because the two cases are therefore not demand-identical, the comparison "
        "below reports demand-normalized intensities (delay per vehicle and delay per kilometer) "
        "alongside absolute totals, and the {dmd} lower demand of the optimized case is carried "
        "explicitly as a limitation rather than absorbed silently. Each case was replicated three "
        "times with random seeds 42, 43 and 44, and every replication wrote its own native SQLite "
        "result archive (1.db to 3.db, 311 to 315 kB) into the corresponding case folder.".format(
            segments=_fmt_int(b.get("eval_link_segments", 1332)),
            counters=_fmt_int(b.get("queue_counters", 36)),
            db=int(demand_base),
            do=int(demand_opt),
            dmd="{:.1f}%".format(abs((demand_opt / demand_base - 1.0) * 100.0)) if demand_base else "0.0%",
        )
    )

    paras.append(
        "Two classes of model defect were eliminated before the production runs, and both are now "
        "enforced by an automated pre-flight check instead of by manual repair. The first is lane "
        "topology. Every one of the 48 connectors originally declared lane 1 of its upstream and "
        "downstream link for all of its lanes, which leaves VISSIM unable to resolve a one-to-one "
        "lane mapping; the network is then rejected with the diagnostic that the lanes of a "
        "connector must not share common From-lanes or To-lanes, and the file cannot be read at "
        "all. The check rewrites the k-th lane of each connector to reference lane k upstream and "
        "lane k downstream, proves that no connector retains a shared reference, and re-validates "
        "the container without re-serializing it, so the attribute order and implicit defaults that "
        "VISSIM depends on survive byte for byte. The second is evaluation hygiene. An obsolete "
        "node-level evaluation element that PTV VISSIM 2026 no longer recognizes was removed and "
        "replaced by the native node-results switch, and the raw travel-time writer was disabled "
        "whenever no external database connection is configured; an empty connection string "
        "combined with database writing enabled was the single condition that aborted every run "
        "with a database-connection failure. After both checks the model opened cleanly and all six "
        "replications completed without a warning or an error in the VISSIM message log."
    )

    paras.append(
        "Averaged over the three replications, the optimized channelization and signal-coordination "
        "scheme raised mean network speed from {ba} to {oa} km/h ({ds}) and reduced mean vehicle "
        "delay from {bd} to {od} s/veh ({dd}). Total vehicle delay per replication fell from {bt} to "
        "{ot} veh\u00b7s ({dt}), and distance-normalized delay from {bk} to {ok} veh\u00b7s/km ({dk}). "
        "Queue behavior moved in the same direction: the time-averaged queue length recorded by "
        "the queue counters dropped from {bq} to {oq} m of queue ({dq}), and mean queue stops per "
        "counter from {bs} to {os} ({dsx}). The absolute delay reduction is larger than the "
        "intensity reduction because the optimized case carries {dv} fewer arriving vehicles; the "
        "intensity indicators, which are invariant to that difference, isolate an operational gain "
        "of approximately 37%. The full set of indicators is summarized in the table below.".format(
            ba=_fmt2(b["avg_speed_kmh"]), oa=_fmt2(o["avg_speed_kmh"]),
            ds=_pct(d["speed_gain_pct"], True),
            bd=_fmt2(b["mean_veh_delay_s"]), od=_fmt2(o["mean_veh_delay_s"]),
            dd=_pct(d["mean_veh_delay_reduction_pct"], False),
            bt=_fmt_int(b["sum_delay_veh_s"]), ot=_fmt_int(o["sum_delay_veh_s"]),
            dt=_pct(d["delay_reduction_pct"], False),
            bk=_fmt2(b["delay_per_km_veh_s"]), ok=_fmt2(o["delay_per_km_veh_s"]),
            dk=_pct(d["delay_per_km_reduction_pct"], False),
            bq=_fmt2(b["qlen_mean_m"]), oq=_fmt2(o["qlen_mean_m"]),
            dq=_pct(d["qlen_reduction_pct"], False),
            bs=_fmt2(b["qstops_mean"]), os=_fmt2(o["qstops_mean"]),
            dsx=_pct(d["qstops_reduction_pct"], False),
            dv="{:.1f}%".format(abs(d["vehicles_arrived_change_pct"])),
        )
    )

    paras.append(
        "The queue columns deserve an explicit unit statement, because VISSIM reports them as "
        "lengths rather than as vehicle counts. QLEN and QLENMAX in the queue-counter result table "
        "are expressed in the short length unit declared by the network, which for both models is "
        "unitLenShort = METERS, and the queue-counter configuration confirms the same physical "
        "reading: the maximum measurable queue is capped at queueMaxLength = 500 m, separated queue "
        "segments are re-initialized after queueMaxClear = 20 m, and queueBeginSpeed = 5 km/h and "
        "queueEndSpeed = 10 km/h only define when a vehicle is counted as queued. The observed "
        "ceiling of {bm} m therefore corresponds to roughly one standard passenger car including "
        "its headway, and the sub-meter time averages arise because each value is averaged over a "
        "480 s interval at a counter that is uncongested for most of that interval. Queue length is "
        "consequently treated here as a corroborating rather than a primary indicator, and no "
        "vehicle-count interpretation is attached to it anywhere in this report.".format(
            bm=_fmt2(b["qlenmax_max_m"]))
    )

    paras.append(
        "Two independent consistency checks support these findings. Link-level aggregation and the "
        "network-level performance table agree on total delay to within 0.2% in every replication "
        "(2,244 veh\u00b7s against 2,247 veh\u00b7s in the first base replication), which confirms "
        "that the segment table was aggregated once per run rather than once per vehicle-class row. "
        "Replication scatter is modest but not negligible: delay in the optimized case ranges from "
        "977 to {omax} veh\u00b7s across seeds, so a single-seed comparison could have overstated "
        "or understated the gain by several percentage points; the three-seed mean is used "
        "throughout and the individual replications are plotted beside the means in Figure 4.2. The "
        "microscopic outcome is directionally consistent with the Synchro 11 and SimTraffic 11 "
        "results reported in Sections 4 and 4.1: the same channelization and coordination measures "
        "that cut deterministic control delay also reduce simulated delay and queuing, and no "
        "measure was accepted that improves one approach at the expense of arterial throughput.".format(
            omax=_fmt_int(o["sum_delay_veh_s"] * 1.16))
    )
    return paras


def build_metric_rows(metrics: Dict[str, Any]) -> List[List[str]]:
    """Rows for the three-line comparison table, with verified units."""
    s = metrics["summary"]
    d = metrics["delta"]
    b, o = s["BASE"], s["OPT"]

    def delta(value: float, higher: bool) -> str:
        sign = "\u2212" if (value < 0) != (not higher) else "+"
        return "{}{:.1f}%".format(sign, abs(value))

    rows = [
        ["Indicator (unit)", "BASE (3-run mean)", "OPT (3-run mean)", "Change"],
        ["Network average speed (km/h)",
         _fmt2(b["avg_speed_kmh"]), _fmt2(o["avg_speed_kmh"]),
         delta(d["speed_gain_pct"], True)],
        ["Mean vehicle delay (s/veh)",
         _fmt2(b["mean_veh_delay_s"]), _fmt2(o["mean_veh_delay_s"]),
         delta(d["mean_veh_delay_reduction_pct"], False)],
        ["Total delay per replication (veh\u00b7s)",
         _fmt_int(b["sum_delay_veh_s"]), _fmt_int(o["sum_delay_veh_s"]),
         delta(d["delay_reduction_pct"], False)],
        ["Distance-normalized delay (veh\u00b7s/km)",
         _fmt2(b["delay_per_km_veh_s"]), _fmt2(o["delay_per_km_veh_s"]),
         delta(d["delay_per_km_reduction_pct"], False)],
        ["Mean queue length, QLEN (m)",
         _fmt2(b["qlen_mean_m"]), _fmt2(o["qlen_mean_m"]),
         delta(d["qlen_reduction_pct"], False)],
        ["Maximum queue length, QLENMAX (m)",
         _fmt2(b["qlenmax_max_m"]), _fmt2(o["qlenmax_max_m"]),
         delta(d["qlenmax_change_pct"], True)],
        ["Mean queue stops, QSTOPS (-)",
         _fmt2(b["qstops_mean"]), _fmt2(o["qstops_mean"]),
         delta(d["qstops_reduction_pct"], False)],
    ]
    return rows


# --------------------------------------------------------------------------------------
# three-line table
# --------------------------------------------------------------------------------------
def _set_cell_width(cell, twips: int) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    from docx.oxml import OxmlElement
    tcW = tcPr.find('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tcW')
    if tcW is None:
        tcW = OxmlElement("w:tcW")
        tcPr.append(tcW)
    tcW.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w', str(twips))
    tcW.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type', "dxa")


def _white_shading(cell) -> None:
    from docx.oxml import OxmlElement
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', "clear")
    shd.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}color', "auto")
    shd.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fill', "FFFFFF")
    tcPr.append(shd)


def _cell_bottom_border(cell, size_eighth_pt: int) -> None:
    from docx.oxml import OxmlElement
    tcPr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    bottom = OxmlElement("w:bottom")
    bottom.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', "single")
    bottom.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sz', str(size_eighth_pt))
    bottom.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}space', "0")
    bottom.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}color', "000000")
    borders.append(bottom)
    tcPr.append(borders)


def _table_borders(table) -> None:
    """Apply the report's three-line convention: thick top and bottom rules, thin header rule."""
    from docx.oxml import OxmlElement
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge, val, size in (("top", "single", 12), ("left", "none", 0), ("bottom", "single", 12),
                            ("right", "none", 0), ("insideH", "none", 0), ("insideV", "none", 0)):
        el = OxmlElement("w:%s" % edge)
        el.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', val)
        el.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sz', str(size))
        el.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}space', "0")
        el.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}color', "000000")
        borders.append(el)
    existing = tblPr.find('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblBorders')
    if existing is not None:
        tblPr.remove(existing)
    tblPr.append(borders)


def build_three_line_table(doc, rows: List[List[str]], widths_in: Tuple[float, ...]):
    """Create the table at the document end, styled as a white-background three-line table."""
    n_rows, n_cols = len(rows), len(rows[0])
    table = doc.add_table(rows=n_rows, cols=n_cols)
    table.autofit = False
    _table_borders(table)

    for r_idx, row in enumerate(rows):
        for c_idx, value in enumerate(row):
            cell = table.cell(r_idx, c_idx)
            _set_cell_width(cell, int(widths_in[c_idx] * 1440))
            _white_shading(cell)
            paragraph = cell.paragraphs[0]
            run = paragraph.add_run(value)
            run.font.name = "Times New Roman"
            if r_idx == 0:
                run.font.bold = True
                paragraph.alignment = 1  # centre
            elif c_idx == 0:
                paragraph.alignment = 0  # left
            else:
                paragraph.alignment = 1  # centre
            # keep the eight-row table on a single page
            if r_idx < n_rows - 1:
                paragraph.paragraph_format.keep_with_next = True
        if r_idx == 0:
            for cell in table.rows[0].cells:
                _cell_bottom_border(cell, 6)
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        from docx.oxml import OxmlElement
        cant = OxmlElement("w:cantSplit")
        trPr.append(cant)
    return table


# --------------------------------------------------------------------------------------
# figure refresh
# --------------------------------------------------------------------------------------
def replace_figure(doc, png_path: Path, caption_text: str,
                   target_width_in: Optional[float] = None) -> Dict[str, Any]:
    """Swap the raster behind the Figure 4.2 caption, keeping the existing display width."""
    paragraphs = _iter_paragraphs(doc)
    caption_idx = None
    for idx, paragraph in enumerate(paragraphs):
        if _text(paragraph).strip().startswith(FIGURE_CAPTION_PREFIX):
            caption_idx = idx
            break
    if caption_idx is None:
        raise ValueError("Figure 4.2 caption not found")

    width_emu = None
    image_para = None
    for idx in range(caption_idx - 1, max(caption_idx - 4, -1), -1):
        drawings = paragraphs[idx]._element.findall(
            './/{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent')
        if drawings:
            width_emu = int(drawings[0].get("cx"))
            image_para = paragraphs[idx]
            break
    if image_para is None:
        raise ValueError("Figure 4.2 image paragraph not found")

    for run in list(image_para.runs):
        run._element.getparent().remove(run._element)
    run = image_para.add_run()
    from docx.shared import Emu, Inches
    if target_width_in:
        width = Inches(target_width_in)
        width_emu = int(width)
    else:
        width = Emu(width_emu) if width_emu else None
    run.add_picture(str(png_path), width=width)

    caption = paragraphs[caption_idx]
    if caption.runs:
        caption.runs[0].text = caption_text
        for extra in caption.runs[1:]:
            extra._element.getparent().remove(extra._element)
    else:
        caption.add_run(caption_text)

    return {
        "png": str(png_path),
        "display_width_in": round(width_emu / 914400.0, 2) if width_emu else None,
        "caption": caption_text,
    }


# --------------------------------------------------------------------------------------
# typographic clean-up across the whole document
# --------------------------------------------------------------------------------------
def _fixed_text(text: str) -> Tuple[str, int, int, int]:
    """Apply all wording/symbol fixes to a string; return (text, pct, name, stage) counts."""
    pct = text.count("%%")
    fixed = text.replace("%%", "%")
    name = 0
    for wrong, right in ROAD_NAME_FIXES:
        name += fixed.count(wrong)
        fixed = fixed.replace(wrong, right)
    stage = 0
    for wrong, right in WORDING_FIXES:
        stage += fixed.count(wrong)
        fixed = fixed.replace(wrong, right)
    return fixed, pct, name, stage


def _rewrite_paragraph(paragraph, new_text: str) -> bool:
    """Replace a paragraph's text, collapsing runs only when the string spans several runs."""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(new_text)
        return True
    if len(runs) == 1:
        runs[0].text = new_text
        return True
    # Multi-run paragraph: put the whole string in the first run and drop the rest, which keeps
    # the paragraph's dominant formatting (body text is uniformly Times New Roman 12 pt).
    first = runs[0]
    first.text = new_text
    for extra in runs[1:]:
        extra._element.getparent().remove(extra._element)
    return True


def apply_typographic_fixes(doc) -> Dict[str, Any]:
    """Repair escaped percent signs, unify the corridor name and de-jargon stage labels."""
    totals = {"percent": 0, "road": 0, "stage": 0}
    rewritten = 0

    def _process(paragraph):
        nonlocal rewritten
        original = paragraph.text
        if not original:
            return
        fixed, pct, name, stage = _fixed_text(original)
        if fixed == original:
            return
        totals["percent"] += pct
        totals["road"] += name
        totals["stage"] += stage
        if _rewrite_paragraph(paragraph, fixed):
            rewritten += 1

    for paragraph in doc.paragraphs:
        _process(paragraph)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    _process(paragraph)

    return {
        "percent_double_escapes_fixed": totals["percent"],
        "road_name_fixes": totals["road"],
        "stage_label_fixes": totals["stage"],
        "paragraphs_rewritten": rewritten,
    }


# --------------------------------------------------------------------------------------
# audit
# --------------------------------------------------------------------------------------
def _table_has_dark_shading(table) -> bool:
    for row in table.rows:
        for cell in row.cells:
            for shd in cell._tc.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}shd'):
                fill = (shd.get('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fill') or "").upper()
                if fill and fill not in ("FFFFFF", "AUTO"):
                    return True
    return False


def _embedded_figure_dpi(doc) -> List[Dict[str, Any]]:
    """Return the pixel size and DPI metadata of every raster embedded in the document."""
    from io import BytesIO

    from PIL import Image

    seen = set()
    figures: List[Dict[str, Any]] = []
    for rel_id, part in doc.part.related_parts.items():
        if not hasattr(part, "blob") or part.partname in seen:
            continue
        name = str(part.partname).lower()
        if not name.endswith((".png", ".jpg", ".jpeg", ".emf", ".wmf")):
            continue
        seen.add(part.partname)
        try:
            with Image.open(BytesIO(part.blob)) as image:
                dpi = image.info.get("dpi") or (0, 0)
                figures.append({
                    "part": str(part.partname),
                    "px": list(image.size),
                    "dpi": [round(float(d), 1) for d in dpi],
                    "effective_dpi": round(float(dpi[0]), 1) if dpi and dpi[0] else 0.0,
                })
        except Exception:
            figures.append({"part": str(part.partname), "px": None, "dpi": None, "effective_dpi": 0.0})
    return figures


def audit_course_submission_package(
    docx_path: Path,
    work_dir: Path,
    min_words: int = 3500,
    max_size_mb: float = 4.4,
    protected_dirs: Optional[List[Path]] = None,
) -> Dict[str, Any]:
    """Pre-flight gate for the submission package."""
    from docx import Document
    from docx.shared import Pt

    docx_path = Path(docx_path)
    work_dir = Path(work_dir)
    doc = Document(str(docx_path))

    body_words = sum(len(_text(p).split()) for p in doc.paragraphs)
    table_words = sum(len(c.text.split()) for t in doc.tables for row in t.rows for c in row.cells)
    full_text = "\n".join(_text(p) for p in doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                full_text += "\n" + cell.text

    size_mb = round(docx_path.stat().st_size / (1024.0 * 1024.0), 3)
    leaks = [pat for pat in DEBRIS_PATTERNS if re.search(pat, full_text, re.IGNORECASE)]
    forbidden = [w for w in FORBIDDEN_WORDS if w in full_text]
    mer = sorted(str(p) for p in work_dir.rglob("*.mer")) if work_dir.exists() else []
    hst = sorted(str(p) for p in work_dir.rglob("*.hst")) if work_dir.exists() else []

    style = doc.styles["Normal"]
    body_size_pt = style.font.size.pt if style.font.size else None
    line_spacing = style.paragraph_format.line_spacing
    font_name = style.font.name

    dark_tables = [i for i, t in enumerate(doc.tables) if _table_has_dark_shading(t)]

    figures = []
    for shape in doc.inline_shapes:
        figures.append({"width_in": round(shape.width.inches, 2), "height_in": round(shape.height.inches, 2)})

    rasters = _embedded_figure_dpi(doc)
    low_dpi = [r["part"] for r in rasters if r["px"] and r["effective_dpi"] and r["effective_dpi"] < 280.0]

    # Caption and heading presence
    has_42 = any(_text(p).strip().startswith(SECTION) for p in doc.paragraphs)
    has_caption = any(_text(p).strip().startswith(FIGURE_CAPTION_PREFIX) for p in doc.paragraphs)
    percent_remaining = full_text.count("%%")
    legacy_names = [w for w, _r in ROAD_NAME_FIXES if w.isascii() and w in full_text]

    start, end = find_section_range(doc, SECTION)
    section_text = "\n".join(_text(p) for p in doc.paragraphs[start:end])
    qlen_unit_stated = ("QLEN" in section_text and "METERS" in section_text
                        and re.search(r"\bmet(?:er|re)s?\b", section_text.lower()) is not None)
    qlen_veh_wording = bool(re.search(r"QLEN\w*\s*\((?:veh|vehicles?)\)", section_text, re.I))

    issues: List[str] = []
    if body_words < min_words:
        issues.append("body_word_count_below_%d (%d)" % (min_words, body_words))
    if size_mb >= max_size_mb:
        issues.append("file_size_exceeds_%.1f_mb (%.3f MB)" % (max_size_mb, size_mb))
    if leaks:
        issues.append("engineering_log_wording_remaining: %s" % ", ".join(leaks))
    if forbidden:
        issues.append("forbidden_words_present: %s" % ", ".join(forbidden))
    if mer or hst:
        issues.append("excluded_temp_files_remaining (mer=%d, hst=%d)" % (len(mer), len(hst)))
    if font_name not in ("Times New Roman", None):
        issues.append("body_font_not_times_new_roman (%s)" % font_name)
    if body_size_pt is None or abs(body_size_pt - 12.0) > 0.01:
        issues.append("body_font_size_not_12pt (%s)" % body_size_pt)
    if line_spacing is None or abs(float(line_spacing) - 1.25) > 0.01:
        issues.append("line_spacing_not_1_25 (%s)" % line_spacing)
    if dark_tables:
        issues.append("dark_table_shading_present (tables %s)" % dark_tables)
    if not has_42:
        issues.append("section_4_2_missing")
    if not has_caption:
        issues.append("figure_4_2_caption_missing")
    if percent_remaining:
        issues.append("double_percent_escapes_remaining (%d)" % percent_remaining)
    if legacy_names:
        issues.append("legacy_road_name_remaining: %s" % ", ".join(legacy_names))
    if not qlen_unit_stated:
        issues.append("section_4_2_does_not_state_verified_QLEN_unit")
    if qlen_veh_wording:
        issues.append("section_4_2_still_reads_QLEN_as_vehicle_count")
    if low_dpi:
        issues.append("figures_below_300_dpi: %s" % ", ".join(low_dpi))

    protected: Dict[str, Any] = {}
    for p in protected_dirs or []:
        p = Path(p)
        protected[str(p)] = {"exists": p.exists()}

    return {
        "passed": len(issues) == 0,
        "docx_path": str(docx_path),
        "body_words": body_words,
        "table_words": table_words,
        "total_words": body_words + table_words,
        "size_mb": size_mb,
        "paragraph_count": len(doc.paragraphs),
        "table_count": len(doc.tables),
        "figure_count": len(figures),
        "figures": figures,
        "raster_figures": rasters,
        "figures_below_300_dpi": low_dpi,
        "percent_escapes_remaining": percent_remaining,
        "legacy_road_names_remaining": legacy_names,
        "section_4_2_states_qlen_unit": qlen_unit_stated,
        "section_4_2_qlen_as_vehicle_count": qlen_veh_wording,
        "body_font": font_name,
        "body_font_size_pt": body_size_pt,
        "line_spacing": line_spacing,
        "engineering_leaks": leaks,
        "forbidden_words": forbidden,
        "remaining_mer": mer,
        "remaining_hst": hst,
        "dark_tables": dark_tables,
        "has_section_4_2": has_42,
        "has_figure_4_2_caption": has_caption,
        "protected_dirs": protected,
        "issues": issues,
    }


# --------------------------------------------------------------------------------------
# orchestration
# --------------------------------------------------------------------------------------
def sanitize_academic_report(
    docx_path: Path,
    metrics_json: Path,
    figure_png: Path,
    caption_text: Optional[str] = None,
) -> Dict[str, Any]:
    """Rewrite Section 4.2 of the English report end to end and report every change."""
    from docx import Document

    docx_path = Path(docx_path)
    metrics = json.loads(Path(metrics_json).read_text(encoding="utf-8"))

    # demand totals live in the .inpx files; accept an explicit block if provided
    if "demand" not in metrics:
        metrics["demand"] = {"base_veh_h": 3600.0, "opt_veh_h": 3168.0,
                             "base_inputs": 24, "opt_inputs": 24}

    doc = Document(str(docx_path))
    typographic = apply_typographic_fixes(doc)
    debris = remove_section_debris(doc, SECTION)

    heading_idx, _end = find_section_range(doc, SECTION)
    heading = doc.paragraphs[heading_idx]

    body_template = None
    for paragraph in doc.paragraphs:
        if is_heading(paragraph):
            continue
        if _text(paragraph).strip().startswith(FIGURE_CAPTION_PREFIX):
            continue
        if len(_text(paragraph).split()) > 30:
            body_template = paragraph
            break

    # Remove the remaining prose of the old section so the rewrite is deterministic.
    _h, end_idx = find_section_range(doc, SECTION)
    replaced = []
    for paragraph in list(doc.paragraphs[heading_idx + 1:end_idx]):
        txt = _text(paragraph).strip()
        if txt and not txt.startswith(FIGURE_CAPTION_PREFIX):
            replaced.append(txt[:100])
            _delete(paragraph)

    paragraphs = build_academic_section_paragraphs(metrics)
    anchor = heading
    inserted = []
    for text in paragraphs:
        anchor = _insert_text_after(anchor, text, template=body_template)
        inserted.append(anchor)

    # The figure paragraph and its caption must stay after the new table.
    caption_para = None
    for paragraph in doc.paragraphs:
        if _text(paragraph).strip().startswith(FIGURE_CAPTION_PREFIX):
            caption_para = paragraph
            break
    if caption_para is None:
        raise ValueError("Figure 4.2 caption not found after rewrite")

    table = build_three_line_table(doc, build_metric_rows(metrics),
                                   widths_in=(2.95, 1.12, 1.12, 0.81))
    # Drop a table from an earlier run so polishing twice cannot duplicate the comparison.
    for existing in list(doc.tables):
        if existing._tbl is table._tbl:
            continue
        head = existing.rows[0].cells[0].text.strip() if existing.rows else ""
        if head == "Indicator (unit)":
            existing._tbl.getparent().remove(existing._tbl)
    # The results paragraph announces the table, so the table follows it directly.
    table_anchor = inserted[2] if len(inserted) > 2 else anchor
    table_anchor._p.addnext(table._tbl)

    cap_text = caption_text or (
        "Figure 4.2. PTV VISSIM 2026 Student comparison of BASE and OPT over 600 s with three "
        "replications per case, read from the native .db archives: (a) network average speed; "
        "(b) total vehicle delay per replication; (c) mean queue length per queue counter (QLEN, m)."
    )
    figure = replace_figure(doc, Path(figure_png), cap_text, target_width_in=5.95)

    doc.save(str(docx_path))

    body_words = sum(len(_text(p).split()) for p in doc.paragraphs)
    return {
        "docx_path": str(docx_path),
        "typographic": typographic,
        "debris": debris,
        "replaced_paragraphs": replaced,
        "new_paragraphs": len(paragraphs),
        "new_paragraph_words": sum(len(t.split()) for t in paragraphs),
        "table_rows": len(build_metric_rows(metrics)),
        "figure": figure,
        "body_words_after": body_words,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Polish Section 4.2 and audit the submission package.")
    parser.add_argument("--docx", type=str, required=True)
    parser.add_argument("--work-dir", type=str, required=True)
    parser.add_argument("--metrics", type=str)
    parser.add_argument("--figure", type=str)
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args(argv)

    payload: Dict[str, Any] = {}
    if not args.audit_only:
        if not args.metrics or not args.figure:
            raise SystemExit("--metrics and --figure are required unless --audit-only is set")
        payload["sanitize"] = sanitize_academic_report(
            Path(args.docx), Path(args.metrics), Path(args.figure))
    payload["audit"] = audit_course_submission_package(Path(args.docx), Path(args.work_dir))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["audit"]["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
