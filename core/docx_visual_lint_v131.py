#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.31 Automated DOCX Text/Sign/Pagination/Budget Visual Lint Gate."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List

from docx import Document


DOUBLE_SIGN_RE = re.compile(r"(\+\s*[\-\u2212]|\-\s*\+|\u2212\s*\+|\u2212\s*\u2212)")


def lint_docx_publication_quality(docx_path: Path, max_mb: float = 4.4) -> Dict[str, Any]:
    """Audit a generated DOCX for double-sign typos (+- / +−), orphan headings, POSIX paths & size budget."""
    docx_path = Path(docx_path)
    issues: List[Dict[str, Any]] = []

    # 1. Size & POSIX zip check
    size_mb = round(docx_path.stat().st_size / (1024.0 * 1024.0), 3)
    if size_mb >= max_mb:
        issues.append({"kind": "size_exceeded", "detail": "{:.3f} MB >= {:.1f} MB".format(size_mb, max_mb)})

    with zipfile.ZipFile(docx_path, "r") as zf:
        for name in zf.namelist():
            if "\\" in name:
                issues.append({"kind": "non_posix_zip_path", "detail": name})

    # 2. Paragraph & Table inspection
    doc = Document(str(docx_path))
    for idx, p in enumerate(doc.paragraphs):
        txt = p.text.strip()
        if not txt:
            continue
        m = DOUBLE_SIGN_RE.search(txt)
        if m:
            issues.append({"kind": "double_sign_typo", "paragraph": idx, "detail": "Found '{}' in: {}".format(m.group(0), txt[:100])})
        if re.match(r"^[1-9]\.\s+[A-Z]", txt) and not p.paragraph_format.keep_with_next:
            issues.append({"kind": "orphan_heading_risk", "paragraph": idx, "detail": txt})

    for t_idx, tbl in enumerate(doc.tables):
        for r_idx, row in enumerate(tbl.rows):
            for c_idx, cell in enumerate(row.cells):
                ctext = cell.text.strip()
                m = DOUBLE_SIGN_RE.search(ctext)
                if m:
                    issues.append({"kind": "table_double_sign", "table": t_idx, "row": r_idx, "col": c_idx, "detail": ctext[:80]})

    return {
        "ok": len(issues) == 0,
        "docx_path": str(docx_path),
        "size_mb": size_mb,
        "issue_count": len(issues),
        "issues": issues,
    }
