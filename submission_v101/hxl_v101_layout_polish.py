# -*- coding: utf-8 -*-
"""Idempotent layout hygiene for the v1.01 English Word report.

The delivered report carries three artefacts that do not exist in the generator: the
``Figure 6.x`` captions under the twelve 300 DPI section-6 figures, the row-level
``<w:cantSplit/>`` and ``<w:tblHeader/>`` guards that stop a table row being bisected by
a page break, and the ``keep-with-next`` links that stop a caption drifting away from its
figure. Re-exporting the report from :mod:`release_v101.hxl_v101_release_gate` drops all
three, so this module restores them in place and :func:`audit_layout_hygiene` in
:mod:`submission_v101.ooxml_strict_gate` proves afterwards that they are still there.

The module is a no-op on an already polished document: running it twice changes nothing
beyond the ZIP being re-packed with POSIX names.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from submission_v101 import ooxml_strict_gate as gate

#: Section boundary that confines the caption pass to chapter 6.
SECTION6_HEADING_PREFIX = "6. Publication-Grade"
SECTION6_END_PREFIX = "Appendix A"

#: Captions are frozen here so a re-export cannot invent a different numbering.
SECTION6_CAPTIONS = (
    "Figure 6.1. Hailiang Xinyingli (HXL) metric bus network and 300 m / 500 m service "
    "coverage map (UTM 49N, 300 DPI).",
    "Figure 6.2. ArcMap 10.8 public transit KPI benchmark against GB 50220-95 design "
    "standards (300 DPI).",
    "Figure 6.3. SimTraffic 11 eight-scenario maximum and 95th-percentile queue length "
    "comparison (BASE vs. OPT, 300 DPI).",
    "Figure 6.4. Synchro 11 HCM 6th Edition intersection control delay comparison across "
    "four corridor-horizon pairs (300 DPI).",
    "Figure 6.5. Synchro 11 maximum volume-to-capacity (v/c) ratio comparison across four "
    "corridor-horizon pairs (300 DPI).",
    "Figure 6.6. Week-2 TransCAD 6.0 peak-hour trip production and attraction balance "
    "across 16 Traffic Analysis Zones (300 DPI).",
    "Figure 6.7. Assigned peak-hour link volumes across all 24 Hailiang Xinyingli arterial "
    "and collector road segments (300 DPI).",
    "Figure 6.8. Volume-to-capacity (v/c) screening profile identifying the five most "
    "congested peripheral road segments (300 DPI).",
    "Figure 6.9. Before-and-after calculated delay comparison for the five "
    "worst-performing study-area facilities (300 DPI).",
    "Figure 6.10. Before-and-after queue index comparison for the five worst-performing "
    "study-area facilities (300 DPI).",
    "Figure 6.11. Coordinated arterial green-wave progression bandwidth along Xifeng Road "
    "and Xibu Dadao (300 DPI).",
    "Figure 6.12. Xifeng Road Hailiang Xinyingli four-intersection corridor schematic "
    "(BASE 120 s vs. OPT 130-150 s coordinated, 300 DPI).",
)

CAPTION_POINT = 10.5
CAPTION_FONT = "Times New Roman"


def _has_drawing(paragraph: Any) -> bool:
    return bool(paragraph._element.findall(".//{http://schemas.openxmlformats.org/"
                                          "drawingml/2006/main}blip"))


def _section6_images(document: Any) -> List[Any]:
    """Return the image paragraphs between the chapter-6 heading and Appendix A."""
    images: List[Any] = []
    inside = False
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text.startswith(SECTION6_HEADING_PREFIX):
            inside = True
            continue
        if inside and text.startswith(SECTION6_END_PREFIX):
            break
        if inside and _has_drawing(paragraph):
            images.append(paragraph)
    return images


def ensure_table_pagination(document: Any) -> Dict[str, int]:
    """Guarantee ``<w:cantSplit/>`` on every row and ``<w:tblHeader/>`` on row 0."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rows_added = 0
    headers_added = 0
    for table in document.tables:
        for index, row in enumerate(table.rows):
            properties = row._tr.get_or_add_trPr()
            if properties.find(qn("w:cantSplit")) is None:
                properties.append(OxmlElement("w:cantSplit"))
                rows_added += 1
            if index == 0 and properties.find(qn("w:tblHeader")) is None:
                properties.append(OxmlElement("w:tblHeader"))
                headers_added += 1
    return {"cantSplit_rows_added": rows_added, "tblHeader_rows_added": headers_added}


def ensure_keep_with_next(document: Any) -> int:
    """Pin every heading and every image paragraph to the block that follows it."""
    changed = 0
    for paragraph in document.paragraphs:
        pins = paragraph.style.name.startswith("Heading") or _has_drawing(paragraph)
        if pins and not paragraph.paragraph_format.keep_with_next:
            paragraph.paragraph_format.keep_with_next = True
            changed += 1
    return changed


def ensure_figure_captions(document: Any) -> Dict[str, Any]:
    """Insert the frozen ``Figure 6.1``-``Figure 6.12`` captions where they are missing."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    images = _section6_images(document)
    added: List[str] = []
    kept: List[str] = []
    for index, image in enumerate(images):
        if index >= len(SECTION6_CAPTIONS):
            break
        caption_text = SECTION6_CAPTIONS[index]
        nxt = image._element.getnext()
        following_text = ""
        if nxt is not None and nxt.tag.endswith("}p"):
            following_text = "".join(node.text or "" for node in nxt.iter()
                                     if node.tag.endswith("}t")).strip()
        if following_text.startswith("Figure 6."):
            kept.append(following_text[:12])
            continue

        caption = document.add_paragraph(caption_text)
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.space_before = Pt(2)
        caption.paragraph_format.space_after = Pt(10)
        caption.paragraph_format.keep_with_next = False
        for run in caption.runs:
            run.font.name = CAPTION_FONT
            run.font.size = Pt(CAPTION_POINT)
            run.italic = True
        image._element.addnext(caption._element)
        added.append(caption_text[:12])

    return {"images_in_section6": len(images), "captions_added": added,
            "captions_already_present": len(kept)}


def polish_layout(src_docx: Path, out_docx: Optional[Path] = None) -> Dict[str, Any]:
    """Apply the three layout passes and write a strictly packed POSIX ``.docx``."""
    from docx import Document

    src_docx = Path(src_docx)
    out_docx = Path(out_docx) if out_docx else src_docx
    document = Document(str(src_docx))

    pagination = ensure_table_pagination(document)
    pinned = ensure_keep_with_next(document)
    captions = ensure_figure_captions(document)

    staging = out_docx.with_name(out_docx.name + ".layout.tmp")
    document.save(str(staging))
    gate.repack_ooxml_posix_clean(staging, out_docx)
    staging.unlink()

    audit = gate.audit_layout_hygiene(out_docx)
    return {
        "src": str(src_docx),
        "out": str(out_docx),
        "tables": len(document.tables),
        **pagination,
        "paragraphs_pinned": pinned,
        **captions,
        "layout_passed": audit["passed"],
        "layout_defects": audit["defects"],
        "size_mb": round(out_docx.stat().st_size / (1024.0 * 1024.0), 3),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Restore v1.01 report layout hygiene.")
    parser.add_argument("--src-docx", type=str, required=True)
    parser.add_argument("--out-docx", type=str)
    args = parser.parse_args(argv)
    result = polish_layout(Path(args.src_docx),
                           Path(args.out_docx) if args.out_docx else None)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["layout_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
