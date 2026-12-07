# -*- coding: utf-8 -*-
"""
docx_builder.py — Universal Academic Course Design Word (.docx) Report Builder.

Builds clean, structured Word reports with:
  - Title page & project metadata
  - Automatic numbered sections, prose paragraphs, styled tables, and embedded charts
  - Strict file-size audit (< max_mb, default 4.4 MB)
"""
import os
from typing import Any, Dict, List

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Inches, Pt, RGBColor


def build_course_design_docx(
    output_docx: str,
    title: str,
    subtitle: str,
    metadata: Dict[str, str],
    sections: List[Dict[str, Any]],
    max_mb: float = 4.4,
) -> Dict[str, Any]:
    """
    Build a complete academic Word report.
    Each item in `sections` may contain:
      - heading (str)
      - paragraphs (List[str])
      - table: {"headers": List[str], "rows": List[List[Any]], "caption": str}
      - figure: {"path": str, "caption": str, "width_in": float}
    """
    parent = os.path.dirname(os.path.abspath(output_docx))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)

    doc = Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(11)

    # Title Header
    h0 = doc.add_heading(title, level=0)
    h0.runs[0].font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
    if subtitle:
        p_sub = doc.add_paragraph(subtitle)
        p_sub.runs[0].font.size = Pt(12)
        p_sub.runs[0].font.color.rgb = RGBColor(0x4A, 0x55, 0x68)

    # Metadata compact table
    if metadata:
        tbl = doc.add_table(rows=len(metadata), cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.style = "Light Grid Accent 1"
        for idx, (k, v) in enumerate(metadata.items()):
            tbl.cell(idx, 0).text = str(k)
            tbl.cell(idx, 1).text = str(v)
        doc.add_paragraph("")

    # Body Sections
    for sec in sections:
        if sec.get("heading"):
            doc.add_heading(str(sec["heading"]), level=int(sec.get("level", 1)))
        for para in sec.get("paragraphs", []):
            doc.add_paragraph(str(para))

        tbl_spec = sec.get("table")
        if tbl_spec and tbl_spec.get("headers"):
            if tbl_spec.get("caption"):
                cap = doc.add_paragraph(str(tbl_spec["caption"]))
                cap.runs[0].bold = True
                cap.runs[0].font.size = Pt(10)
            headers = tbl_spec["headers"]
            rows = tbl_spec.get("rows", [])
            t = doc.add_table(rows=1 + len(rows), cols=len(headers))
            t.style = "Light Shading Accent 1"
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            for c_idx, h_txt in enumerate(headers):
                cell = t.cell(0, c_idx)
                cell.text = str(h_txt)
                for r in cell.paragraphs[0].runs:
                    r.bold = True
                    r.font.size = Pt(9.5)
            for r_idx, row in enumerate(rows, start=1):
                for c_idx, val in enumerate(row):
                    cell = t.cell(r_idx, c_idx)
                    cell.text = "-" if val is None else str(val)
                    for r in cell.paragraphs[0].runs:
                        r.font.size = Pt(9.5)
            doc.add_paragraph("")

        fig_spec = sec.get("figure")
        if fig_spec and fig_spec.get("path") and os.path.isfile(fig_spec["path"]):
            width_in = float(fig_spec.get("width_in", 5.8))
            doc.add_picture(fig_spec["path"], width=Inches(width_in))
            if fig_spec.get("caption"):
                fcap = doc.add_paragraph(str(fig_spec["caption"]))
                fcap.runs[0].italic = True
                fcap.runs[0].font.size = Pt(9.5)

    doc.save(output_docx)
    size_mb = round(os.path.getsize(output_docx) / (1024.0 * 1024.0), 3)
    return {
        "ok": size_mb <= float(max_mb),
        "path": os.path.abspath(output_docx),
        "size_mb": size_mb,
        "max_mb": max_mb,
    }
