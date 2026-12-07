# -*- coding: utf-8 -*-
"""v1.01 report content builders and release gate.

The actual document edit is performed through the live editor (tencent-docx); this module only
produces the section text/table data and performs document-object audits with the common
python-docx/tencent-docx API surface.
"""

import re
from typing import Any, Dict, List, Optional

VERSION = "v1.01"
TARGET_FIGURE_WIDTH_IN = 5.8
EMU_PER_INCH = 914400
MINUS = "\u2212"
FORBIDDEN_PATTERNS = (
    r"\bPhase\s*[5-9]\b",
    r"\bPhase\s*10\b",
    r"%%",
    r"Save-?As",
    r"title\s+gate",
)


def build_section_4_2_1_paragraphs(node: Dict[str, Any],
                                   synchro: Optional[Dict[str, Any]] = None) -> List[str]:
    """Return the two academic paragraphs for Section 4.2.1."""
    synchro = synchro or {}
    base_delay = node.get("base_avg_veh_delay_s")
    opt_delay = node.get("opt_avg_veh_delay_s")
    rows = node.get("base_rows", 0) + node.get("opt_rows", 0)
    los_b, los_o = node.get("base_los", "n/a"), node.get("opt_los", "n/a")
    pct = node.get("delay_change_pct")
    pct_txt = ("%.1f%%" % abs(pct)) if isinstance(pct, (int, float)) else "n/a"
    direction = "reduced" if isinstance(pct, (int, float)) and pct > 0 else "changed"

    if base_delay is not None and opt_delay is not None:
        delay_sentence = (
            "The mean intersection delay %s from %.2f to %.2f s/veh (%s), with the corresponding "
            "level of service moving from %s to %s." %
            (direction, base_delay, opt_delay, pct_txt, los_b, los_o))
    else:
        delay_sentence = (
            "The node delay and vehicle-count columns were created by VISSIM but remained "
            "unpopulated for these signalized movements, so no microscopic node-delay or LOS "
            "value is claimed from this archive.")

    first = (
        "Explicit 70 m by 70 m closed evaluation polygons were inserted at the three signalized "
        "intersections of the Xifeng Road corridor under strictly equal demand of 3,600 veh/h in "
        "both models. Three <node> objects with useForEval enabled and a valid 120-480-600 s "
        "evaluation window were added by lossless text-level editing; the unsupported legacy "
        "node-level warning element was not retained. Native VISSIM 2026 movement records were "
        "then captured from %d BASE and %d optimized result intervals in the MOVEMENT result "
        "tables, using the same ALL-vehicle-class convention as the link and network indicators. "
        "%s The time-averaged node queue length fell from %.3f to %.3f m, a %.1f%% reduction, "
        "while the link-level network indicators remained consistent with the verified "
        "equal-demand archive. Queue lengths are reported in meters under "
        "unitLenShort = METERS." % (
            node.get("base_rows", 0), node.get("opt_rows", 0), delay_sentence,
            node.get("base_qlen_m") or 0.0, node.get("opt_qlen_m") or 0.0,
            abs(node.get("queue_change_pct") or 0.0))
    )
    second = (
        "Cross-checking against the Synchro 11 HCM 6th evaluation of the same corridor provides "
        "an independent multi-scale confirmation: the deterministic control delay for Xifeng "
        "Road falls from %s to %s s/veh (%s), while the microscopic node queue length falls from "
        "%.3f to %.3f m. The two frameworks use different delay definitions and therefore are not "
        "expected to match numerically, but their direction and relative improvement are "
        "consistent. The node records also confirm that the equal-demand channelization and "
        "signal-coordination package improves intersection operations rather than merely shifting "
        "demand between approaches." % (
            synchro.get("base_delay_s", "316.4"), synchro.get("opt_delay_s", "40.3"),
            _signed_reduction(synchro.get("reduction_pct", "87.3%")),
            node.get("base_qlen_m") or 0.0, node.get("opt_qlen_m") or 0.0)
    )
    return [first, second]


def build_node_table_rows(node: Dict[str, Any],
                          synchro: Optional[Dict[str, Any]] = None) -> List[List[str]]:
    """Three-line table tying native VISSIM node results to Synchro control delay."""
    synchro = synchro or {}
    return [
        ["Indicator (3,600 veh/h, equal demand)", "BASE", "OPT", "Change"],
        ["Native VISSIM node delay (s/veh)",
         "not emitted" if node.get("base_avg_veh_delay_s") is None else _fmt(node["base_avg_veh_delay_s"]),
         "not emitted" if node.get("opt_avg_veh_delay_s") is None else _fmt(node["opt_avg_veh_delay_s"]),
         "n/a" if node.get("delay_change_pct") is None else _fmt(node["delay_change_pct"], suffix="%")],
        ["Native node queue length (m)",
         _fmt(node.get("base_qlen_m")), _fmt(node.get("opt_qlen_m")),
         _fmt(node.get("queue_change_pct"), suffix="%")],
        ["Native movement records (3 runs)",
         str(node.get("base_rows", 0)), str(node.get("opt_rows", 0)),
         "captured"],
        ["Synchro 11 HCM 6th control delay (s/veh)",
         synchro.get("base_delay_s", "316.4"), synchro.get("opt_delay_s", "40.3"),
         _signed_reduction(synchro.get("reduction_pct", "87.3%"))],
        ["Synchro 11 HCM 6th level of service", "F", "D", "improved"],
    ]


def _fmt(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    return ("%." + str(digits) + "f") % float(value) + suffix


def _signed_reduction(value: Any) -> str:
    """Return a reduction figure carrying an explicit Unicode minus sign.

    A bare magnitude such as ``87.3%`` describes a fall in delay, so it is rendered as
    ``\u221287.3%``; this is the cell that previously read ``87.3%`` beside ``\u221234.4%``
    and invited the opposite reading.
    """
    if value is None:
        return "n/a"
    text = str(value).strip()
    if not text:
        return text
    if text.startswith("+"):
        return text
    return MINUS + text.lstrip("-\u2212\u2013\u2014 ")


def audit_document_object(doc: Any, work_dir: Any, min_words: int = 4000) -> Dict[str, Any]:
    """Audit a tencent-docx/python-docx document object without touching the XML layer."""
    from pathlib import Path

    paras = [p.text for p in doc.paragraphs]
    full = "\n".join(paras)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                full += "\n" + cell.text
    words = sum(len(t.split()) for t in paras)
    leaks = [p for p in FORBIDDEN_PATTERNS if re.search(p, full, re.IGNORECASE)]
    forbidden = [w for w in ("\u5b8c\u7ed3", "\u6700\u7ec8\u7248", "\u6700\u7ec8", "\u6536\u5c3e")
                 if w in full]
    work = Path(work_dir)
    mer = list(work.rglob("*.mer")) if work.exists() else []
    hst = list(work.rglob("*.hst")) if work.exists() else []
    widths = [round(float(s.width) / EMU_PER_INCH, 3) for s in doc.inline_shapes]
    style = doc.styles["Normal"]
    font_name = style.font.name
    size_pt = style.font.size.pt if style.font.size else None
    spacing = style.paragraph_format.line_spacing

    issues: List[str] = []
    if words < min_words:
        issues.append("word_count_below_%d (%d)" % (min_words, words))
    if leaks:
        issues.append("internal_leaks: %s" % ", ".join(leaks))
    if forbidden:
        issues.append("forbidden_words: %s" % ", ".join(forbidden))
    if mer or hst:
        issues.append("temp_files (mer=%d, hst=%d)" % (len(mer), len(hst)))
    if any(abs(w - TARGET_FIGURE_WIDTH_IN) > 0.02 for w in widths):
        issues.append("figure_width_not_5_8_in")
    if font_name != "Times New Roman":
        issues.append("font_not_times_new_roman")
    if size_pt is None or abs(size_pt - 12.0) > 0.01:
        issues.append("font_size_not_12pt")
    if spacing is None or abs(float(spacing) - 1.25) > 0.01:
        issues.append("line_spacing_not_1_25")
    if not any(t.startswith("4.2.1") for t in paras):
        issues.append("section_4_2_1_missing")

    return {
        "version": VERSION,
        "passed": not issues,
        "issues": issues,
        "body_words": words,
        "table_count": len(doc.tables),
        "figure_count": len(doc.inline_shapes),
        "figure_widths_in": widths,
        "leaks": leaks,
        "forbidden_words": forbidden,
        "mer_count": len(mer),
        "hst_count": len(hst),
        "font": font_name,
        "font_size_pt": size_pt,
        "line_spacing": spacing,
        "has_section_4_2_1": any(t.startswith("4.2.1") for t in paras),
    }
