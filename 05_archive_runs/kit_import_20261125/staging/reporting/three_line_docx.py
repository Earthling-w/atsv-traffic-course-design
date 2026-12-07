# -*- coding: utf-8 -*-
from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Dict, List, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image


def _set_white_three_line_cell_borders(cell: Any, top_sz: Optional[int] = None, bottom_sz: Optional[int] = None) -> None:
    """Apply journal-standard white-background (#FFFFFF) three-line table borders via OOXML."""
    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:tcBorders")):
        tc_pr.remove(existing)
    for existing in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(existing)

    tc_borders = OxmlElement("w:tcBorders")
    for side in ("left", "right", "insideH", "insideV"):
        el = OxmlElement("w:%s" % side)
        el.set(qn("w:val"), "none")
        tc_borders.append(el)

    for side, sz in (("top", top_sz), ("bottom", bottom_sz)):
        el = OxmlElement("w:%s" % side)
        if sz:
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(sz))  # 1/8 pt units: 12 = 1.5pt, 6 = 0.75pt
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "000000")
        else:
            el.set(qn("w:val"), "none")
        tc_borders.append(el)
    tc_pr.append(tc_borders)

    # Strictly enforce pure white background (#FFFFFF)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "FFFFFF")
    tc_pr.append(shd)


def add_three_line_table(
    doc: Document,
    caption: str,
    headers: List[str],
    rows: List[List[Any]],
) -> Any:
    cap_p = doc.add_paragraph()
    cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap_run = cap_p.add_run(caption)
    cap_run.bold = True
    cap_run.font.name = "Times New Roman"
    cap_run.font.size = Pt(10.5)
    cap_run.font.color.rgb = RGBColor(0, 0, 0)

    n_rows = len(rows) + 1
    table = doc.add_table(rows=n_rows, cols=len(headers))
    table.autofit = True

    all_rows = [headers] + rows
    for r_idx, row_vals in enumerate(all_rows):
        row = table.rows[r_idx]
        for c_idx, val in enumerate(row_vals):
            cell = row.cells[c_idx]
            cell.text = ""
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(str(val))
            run.font.name = "Times New Roman"
            run.font.size = Pt(9.5)
            run.font.color.rgb = RGBColor(0, 0, 0)
            if r_idx == 0:
                run.bold = True
            top_sz = 12 if r_idx == 0 else None
            bot_sz = 6 if r_idx == 0 else (12 if r_idx == n_rows - 1 else None)
            _set_white_three_line_cell_borders(cell, top_sz=top_sz, bottom_sz=bot_sz)
    doc.add_paragraph("")
    return table


def _compress_image_stream(img_path: Path, max_width_px: int = 1800, jpeg_quality: int = 90) -> io.BytesIO:
    buf = io.BytesIO()
    with Image.open(str(img_path)) as im:
        rgb = im.convert("RGB")
        if rgb.width > max_width_px:
            ratio = float(max_width_px) / float(rgb.width)
            rgb = rgb.resize((max_width_px, int(rgb.height * ratio)), Image.LANCZOS)
        rgb.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
    buf.seek(0)
    return buf


def build_bilingual_three_line_report(
    out_docx: Path,
    title_zh: str,
    title_en: str,
    summary_text: str,
    tables: List[Dict[str, Any]],
    figures: List[Dict[str, Any]],
    max_mb: float = 4.4,
) -> Dict[str, Any]:
    """Build academic Word report with pure white three-line tables and automatic <4.4 MB guard."""
    out_docx = Path(out_docx)
    out_docx.parent.mkdir(parents=True, exist_ok=True)

    for max_w, qual in ((1800, 92), (1400, 85), (1100, 78)):
        doc = Document()
        h1 = doc.add_heading(title_zh, level=1)
        h1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_en = doc.add_paragraph(title_en)
        p_en.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_en.runs[0].italic = True
        p_en.runs[0].font.name = "Times New Roman"
        p_en.runs[0].font.size = Pt(11)

        doc.add_heading("1. Executive Summary / 摘要", level=2)
        doc.add_paragraph(summary_text)

        doc.add_heading("2. Quantitative Results (White-Background Three-Line Tables) / 核心指标对比", level=2)
        for tbl in tables:
            add_three_line_table(doc, tbl["caption"], tbl["headers"], tbl["rows"])

        if figures:
            doc.add_heading("3. Visual Diagnostics / 仿真与标定图表", level=2)
            for fig in figures:
                img_path = Path(fig["path"])
                if img_path.exists():
                    stream = _compress_image_stream(img_path, max_width_px=max_w, jpeg_quality=qual)
                    p_img = doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(stream, width=Inches(5.8))
                    p_cap = doc.add_paragraph(fig["caption"])
                    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_cap.runs[0].font.size = Pt(9.5)

        doc.save(str(out_docx))
        size_mb = out_docx.stat().st_size / (1024.0 * 1024.0)
        if size_mb <= max_mb:
            return {
                "out_docx": str(out_docx),
                "size_mb": round(size_mb, 3),
                "under_limit": True,
                "compression_tier": {"max_width_px": max_w, "jpeg_quality": qual},
            }

    final_mb = out_docx.stat().st_size / (1024.0 * 1024.0)
    raise RuntimeError("Generated DOCX %.2f MB still exceeds %.2f MB limit" % (final_mb, max_mb))
