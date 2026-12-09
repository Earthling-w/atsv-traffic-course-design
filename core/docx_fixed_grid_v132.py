#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.32 True OOXML Fixed Table Grid Enforcer (Kills Word Column-Width Ignore & Cover Widow Wrap)."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn


def cm_to_dxa(cm_val: float) -> int:
    return int(round(cm_val * 566.929))


def enforce_fixed_table_widths_cm(table: Any, widths_cm: List[float]) -> Dict[str, Any]:
    """Write explicit <w:tblLayout w:type='fixed'/>, <w:tblW>, <w:tblGrid>, and <w:tcW> so Word obeys exact widths."""
    dxa_list = [cm_to_dxa(w) for w in widths_cm]
    total_dxa = sum(dxa_list)

    tbl = table._tbl
    tblPr = tbl.tblPr

    # Replace or append tblW
    for old in tblPr.findall(qn("w:tblW")):
        tblPr.remove(old)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(total_dxa))
    tblW.set(qn("w:type"), "dxa")
    tblPr.append(tblW)

    # Replace or append tblLayout=fixed
    for old in tblPr.findall(qn("w:tblLayout")):
        tblPr.remove(old)
    tblPr.append(parse_xml('<w:tblLayout {} w:type="fixed"/>'.format(nsdecls("w"))))

    # Rebuild tblGrid
    old_grid = tbl.find(qn("w:tblGrid"))
    if old_grid is not None:
        tbl.remove(old_grid)
    new_grid = OxmlElement("w:tblGrid")
    for dxa in dxa_list:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(dxa))
        new_grid.append(gc)
    tblPr.addnext(new_grid)

    # Set explicit tcW on every cell
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            if idx >= len(dxa_list):
                break
            tcPr = cell._tc.get_or_add_tcPr()
            for old in tcPr.findall(qn("w:tcW")):
                tcPr.remove(old)
            tcW = OxmlElement("w:tcW")
            tcW.set(qn("w:w"), str(dxa_list[idx]))
            tcW.set(qn("w:type"), "dxa")
            tcPr.append(tcW)

    return {"ok": True, "total_dxa": total_dxa, "col_dxa": dxa_list}


def detect_single_char_cjk_widow(rendered_lines: List[str]) -> List[Dict[str, Any]]:
    """Detect awkward 1-2 character CJK widow wrap lines such as '院)' on cover tables."""
    widows: List[Dict[str, Any]] = []
    pat = re.compile(r"^[\u4e00-\u9fff]{1}[\)\uff09\.\u3002]?$")
    for idx, line in enumerate(rendered_lines):
        s = line.strip()
        if pat.match(s):
            widows.append({"line_index": idx, "text": s})
    return widows
