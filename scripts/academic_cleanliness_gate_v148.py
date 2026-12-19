# -*- coding: utf-8 -*-
"""
ATSV v1.48 Academic Cleanliness Gate for Chang'an University Student Reports (.docx).
Blocks internal engineering/version-control chatter from leaking into teacher-submitted reports.
"""

import re
from pathlib import Path
from typing import Any, Dict, List


FORBIDDEN_ACADEMIC_PATTERNS = [
    r"\bv1\.4[0-9]\b",
    r"SHA-?256",
    r"handoff",
    r"WEEK2_GATE_PASS",
    r"FRESH_SIM_VERIFIED",
    r"OVERLAP_PASS_ZERO",
    r"STALE_OR_UNRUN_FAIL",
    r"KPI BLOCKER",
    r"\.json\b",
    r"legacy",
]


def audit_docx_academic_cleanliness(docx_path: Path) -> Dict[str, Any]:
    """Scan all paragraphs and tables in a .docx for forbidden internal dev/version terms."""
    from docx import Document

    doc = Document(str(docx_path))
    chunks: List[str] = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                chunks.append(cell.text)
    full_text = "\n".join(chunks)

    hits: List[str] = []
    for pat in FORBIDDEN_ACADEMIC_PATTERNS:
        m = re.search(pat, full_text, flags=re.IGNORECASE)
        if m:
            hits.append("{}: '{}'".format(pat, m.group(0)))

    return {
        "docx": str(docx_path),
        "gate_status": "ACADEMIC_CLEAN_PASS" if not hits else "ACADEMIC_DIRTY_FAIL",
        "violation_count": len(hits),
        "violations": hits,
    }
