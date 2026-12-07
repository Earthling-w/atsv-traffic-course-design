# -*- coding: utf-8 -*-
"""Idempotent academic normalizer for the v1.01 Word report.

The v1.01 report reached the submission bundle with four classes of residue that were
invisible in a rendered page but fatal or embarrassing in a strict pipeline:

1. the ``.docx`` ZIP carried Windows backslash entries (handled by
   :mod:`submission_v101.ooxml_strict_gate`);
2. a reduction figure in the Section 4.2.1 cross-check table lost its minus sign;
3. raw code enumerations and internal scenario identifiers were pasted into tables 0 and 3;
4. British spellings survived inside an otherwise US-English body.

This module performs the document-level part of the repair. It is idempotent: running it
on an already clean report changes nothing and still yields a strict-clean container.
Every edit is recorded in the returned report so a reviewer can diff the result against
the input without opening Word.
"""

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from submission_v101 import ooxml_strict_gate as gate

VERSION = "v1.01"

#: Reduction cell that must carry an explicit Unicode minus.
SYNCHRO_DELAY_ROW = "Synchro 11 HCM 6th control delay"
REDUCTION_CELL_OLD = "87.3%"
REDUCTION_CELL_NEW = "\u221287.3%"

#: Raw pipeline identifiers mapped to academic labels.
SCENARIO_LABEL_MAP = {
    "Xibu_Dadao__Current_with_HXL__BASE": "Xibu Dadao (Current, BASE)",
    "Xibu_Dadao__Current_with_HXL__OPT": "Xibu Dadao (Current, OPT)",
    "Xibu_Dadao__Year_5_with_HXL__BASE": "Xibu Dadao (Year-5, BASE)",
    "Xibu_Dadao__Year_5_with_HXL__OPT": "Xibu Dadao (Year-5, OPT)",
    "Xifeng_Rd__Current_with_HXL__BASE": "Xifeng Road (Current, BASE)",
    "Xifeng_Rd__Current_with_HXL__OPT": "Xifeng Road (Current, OPT)",
    "Xifeng_Rd__Year_5_with_HXL__BASE": "Xifeng Road (Year-5, BASE)",
    "Xifeng_Rd__Year_5_with_HXL__OPT": "Xifeng Road (Year-5, OPT)",
}

#: Code enumeration that leaked into the datum-verification table.
CODE_ENUM_OLD = "geom_is_WGS84_attr_XY_is_GCJ02"
CODE_ENUM_NEW = "Shapefile Geometry: WGS-84; Attribute X/Y: GCJ-02"

#: British to US spellings, applied to every run and every table cell.
SPELLING_MAP = (
    ("normalised", "normalized"),
    ("normalisation", "normalization"),
    ("summarised", "summarized"),
    ("recognises", "recognizes"),
    ("recognised", "recognized"),
    ("initialised", "initialized"),
    ("serialisation", "serialization"),
    ("behaviour", "behavior"),
    ("favour", "favor"),
    ("licence", "license"),
    ("sub-metre", "sub-meter"),
    ("metres", "meters"),
    ("metre", "meter"),
)

#: Python literals that must never appear as a table verdict.
BOOL_LITERAL_MAP = (("True", "Verified"), ("False", "Rejected"))


def _rewrite_paragraph(paragraph, old: str, new: str) -> int:
    """Replace ``old`` with ``new`` inside one paragraph without losing run styling."""
    changed = 0
    for run in paragraph.runs:
        if old in run.text:
            run.text = run.text.replace(old, new)
            changed += 1
    if changed == 0 and old in paragraph.text:
        # The token straddles a run boundary: fold the paragraph into its first run so the
        # edit lands, keeping the first run's formatting.
        if paragraph.runs:
            paragraph.runs[0].text = paragraph.text.replace(old, new)
            for run in paragraph.runs[1:]:
                run.text = ""
            changed += 1
    return changed


def normalize_report(src_docx, dst_docx) -> Dict[str, Any]:
    """Apply the academic edits to ``src_docx`` and write a strict-clean ``dst_docx``."""
    from docx import Document

    src_docx = Path(src_docx)
    dst_docx = Path(dst_docx)
    dst_docx.parent.mkdir(parents=True, exist_ok=True)

    document = Document(str(src_docx))
    edits: Dict[str, int] = {
        "minus_sign_fixed": 0,
        "code_enum_cleaned": 0,
        "scenario_labels_cleaned": 0,
        "bool_literal_cleaned": 0,
        "spelling_cleaned": 0,
    }

    for table in document.tables:
        for row in table.rows:
            row_text = " ".join(cell.text.strip() for cell in row.cells)
            for cell in row.cells:
                stripped = cell.text.strip()
                if stripped == REDUCTION_CELL_OLD and SYNCHRO_DELAY_ROW in row_text:
                    for paragraph in cell.paragraphs:
                        edits["minus_sign_fixed"] += _rewrite_paragraph(
                            paragraph, REDUCTION_CELL_OLD, REDUCTION_CELL_NEW)
                elif stripped == CODE_ENUM_OLD:
                    for paragraph in cell.paragraphs:
                        edits["code_enum_cleaned"] += _rewrite_paragraph(
                            paragraph, CODE_ENUM_OLD, CODE_ENUM_NEW)
                elif stripped in SCENARIO_LABEL_MAP:
                    for paragraph in cell.paragraphs:
                        edits["scenario_labels_cleaned"] += _rewrite_paragraph(
                            paragraph, stripped, SCENARIO_LABEL_MAP[stripped])
                elif stripped in dict(BOOL_LITERAL_MAP) and (
                        "BASE" in row_text or "OPT" in row_text):
                    for paragraph in cell.paragraphs:
                        edits["bool_literal_cleaned"] += _rewrite_paragraph(
                            paragraph, stripped, dict(BOOL_LITERAL_MAP)[stripped])

    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    for old, new in SPELLING_MAP:
                        edits["spelling_cleaned"] += _rewrite_paragraph(paragraph, old, new)

    for paragraph in document.paragraphs:
        for old, new in SPELLING_MAP:
            edits["spelling_cleaned"] += _rewrite_paragraph(paragraph, old, new)

    with tempfile.TemporaryDirectory() as staging:
        staged = Path(staging) / "normalized.docx"
        document.save(str(staged))
        repack = gate.repack_ooxml_posix_clean(staged, dst_docx)

    audit = gate.audit_ooxml_zip_strict(dst_docx)
    academic = gate.audit_academic_content(dst_docx)
    return {
        "version": VERSION,
        "source": str(src_docx),
        "output": str(dst_docx),
        "edits": edits,
        "repack": repack,
        "audit": audit,
        "academic": academic,
        "passed": bool(audit["passed"] and academic["passed"]),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Normalize the v1.01 report text and guarantee a strict OOXML container.")
    parser.add_argument("--src-docx", required=True)
    parser.add_argument("--out-docx", required=True)
    args = parser.parse_args(argv)

    result = normalize_report(Path(args.src_docx), Path(args.out_docx))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
