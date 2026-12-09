#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Non-Vacuous Hygiene, DOCX Gate (fldSimple+instrText+BadZipFile), and Bilingual Widow Detector."""

from __future__ import annotations

import ast
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Set

from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn


SKIP_DIRS: Set[str] = {".git", ".venv", "venv", "__pycache__"}
DOUBLE_SIGN_RE = re.compile(r"(\+\s*[\-\u2212]|\-\s*\+|\u2212\s*\+|\u2212\s*\u2212)")


def scan_py38_non_vacuous_v133(root: Path, suffix_filter: str = "_v133") -> Dict[str, Any]:
    """Fix S1-02: require scanned_files > 0; check Py3.10+ write_text(newline=), Py3.9+ removeprefix, and PEP604."""
    violations: List[Dict[str, Any]] = []
    scanned = 0
    for p in sorted(Path(root).rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if suffix_filter and suffix_filter not in p.name:
            continue
        scanned += 1
        src = p.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as exc:
            violations.append({"file": p.name, "kind": "syntax_error", "detail": str(exc)})
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "write_text" and any(kw.arg == "newline" for kw in node.keywords):
                    violations.append({"file": p.name, "kind": "py310_write_text_newline"})
                if node.func.attr in ("removeprefix", "removesuffix"):
                    violations.append({"file": p.name, "kind": "py39_str_method"})
            anns: List[ast.AST] = []
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.returns is not None:
                    anns.append(node.returns)
                for a in node.args.args + node.args.kwonlyargs:
                    if a.annotation is not None:
                        anns.append(a.annotation)
            elif isinstance(node, ast.AnnAssign) and node.annotation is not None:
                anns.append(node.annotation)
            for ann in anns:
                for sub in ast.walk(ann):
                    if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
                        violations.append({"file": p.name, "kind": "pep604_union"})

    ok = scanned > 0 and len(violations) == 0
    return {
        "ok": ok,
        "scanned_files": scanned,
        "violation_count": len(violations),
        "reason": "no_files_scanned" if scanned == 0 else ("ok" if ok else "violations_found"),
        "violations": violations,
    }


def scan_cmd_ascii_non_vacuous_v133(root: Path) -> Dict[str, Any]:
    """Fix S1-02: require scanned_cmd > 0 and 0 non-ASCII bytes."""
    bad: List[Dict[str, Any]] = []
    scanned = 0
    for p in sorted(Path(root).rglob("*.cmd")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        scanned += 1
        raw = p.read_bytes()
        non_ascii = [i for i, b in enumerate(raw) if b >= 128]
        if non_ascii:
            bad.append({"file": p.name, "non_ascii_count": len(non_ascii)})
    ok = scanned > 0 and len(bad) == 0
    return {"ok": ok, "scanned_cmd": scanned, "reason": "no_cmd_files_scanned" if scanned == 0 else "ok", "violations": bad}


def gate_docx_strict_v133(docx_path: Path, max_mb: float = 4.4) -> Dict[str, Any]:
    """Fix S0-08, S1-01, S1-15: default runs ALL gates, catches BadZipFile, accepts fldSimple & instrText PAGE."""
    docx_path = Path(docx_path)
    if not docx_path.exists():
        return {"ok": False, "error_code": "ATSV-DOCX-MISSING", "issues": [{"kind": "missing_file"}]}

    issues: List[Dict[str, Any]] = []
    size_mb = round(docx_path.stat().st_size / (1024.0 * 1024.0), 3)
    if size_mb >= max_mb:
        issues.append({"kind": "size_exceeded", "detail": "{:.3f} MB >= {:.1f} MB".format(size_mb, max_mb)})

    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                return {"ok": False, "error_code": "ATSV-DOCX-INVALID-OOXML", "issues": [{"kind": "missing_document_xml"}]}
            for n in names:
                if "\\" in n:
                    issues.append({"kind": "non_posix_zip_path", "detail": n})
            # Fix S1-15: accept BOTH fldSimple w:instr="PAGE" AND instrText PAGE in footer XML
            footer_xmls = [zf.read(n).decode("utf-8", errors="replace") for n in names if "footer" in n.lower() and n.endswith(".xml")]
            has_page_field = any(("PAGE" in fx and ("fldSimple" in fx or "instrText" in fx)) for fx in footer_xmls)
            if footer_xmls and not has_page_field:
                issues.append({"kind": "footer_page_field_missing"})
    except zipfile.BadZipFile:
        return {"ok": False, "error_code": "ATSV-DOCX-NOT-ZIP", "issues": [{"kind": "not_a_zip_ooxml_file"}]}

    doc = Document(str(docx_path))
    for idx, p in enumerate(doc.paragraphs):
        txt = p.text.strip()
        if not txt:
            continue
        if DOUBLE_SIGN_RE.search(txt):
            issues.append({"kind": "double_sign_typo", "paragraph": idx, "detail": txt[:80]})
        if re.match(r"^[1-9]\.\s+[A-Z]", txt) and not p.paragraph_format.keep_with_next:
            issues.append({"kind": "orphan_heading_risk", "paragraph": idx, "detail": txt})

    return {"ok": len(issues) == 0, "size_mb": size_mb, "issue_count": len(issues), "issues": issues}


def enforce_ooxml_fixed_grid_v133(table: Any, widths_cm: List[float], max_a4_dxa: int = 9600) -> Dict[str, Any]:
    """Fix S3-03: insert tblW/tblLayout in valid OOXML schema order and reject over-wide A4 tables."""
    dxa_list = [int(round(w * 566.929)) for w in widths_cm]
    total_dxa = sum(dxa_list)
    if total_dxa > max_a4_dxa:
        return {"ok": False, "error_code": "ATSV-DOCX-TABLE-OVERWIDE", "total_dxa": total_dxa, "max_dxa": max_a4_dxa}

    tbl = table._tbl
    tblPr = tbl.tblPr
    for tag in ("w:tblW", "w:tblLayout"):
        for old in tblPr.findall(qn(tag)):
            tblPr.remove(old)

    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(total_dxa))
    tblW.set(qn("w:type"), "dxa")
    # Insert tblW at start of tblPr (schema-valid before jc/tblBorders/tblLook)
    tblPr.insert(0, tblW)
    tblLayout = parse_xml('<w:tblLayout {} w:type="fixed"/>'.format(nsdecls("w")))
    tblPr.insert(1, tblLayout)

    old_grid = tbl.find(qn("w:tblGrid"))
    if old_grid is not None:
        tbl.remove(old_grid)
    new_grid = OxmlElement("w:tblGrid")
    for dxa in dxa_list:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(dxa))
        new_grid.append(gc)
    tblPr.addnext(new_grid)

    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            if idx < len(dxa_list):
                tcPr = cell._tc.get_or_add_tcPr()
                for old in tcPr.findall(qn("w:tcW")):
                    tcPr.remove(old)
                tcW = OxmlElement("w:tcW")
                tcW.set(qn("w:w"), str(dxa_list[idx]))
                tcW.set(qn("w:type"), "dxa")
                tcPr.insert(0, tcW)
    return {"ok": True, "total_dxa": total_dxa}


def detect_bilingual_widow_lines_v133(lines: List[str]) -> List[Dict[str, Any]]:
    """Fix S3-02: detect BOTH CJK single-char widows ('院)') AND Latin 1-2 char orphan fragments ('s', 'ed')."""
    widows: List[Dict[str, Any]] = []
    cjk_pat = re.compile(r"^[\u4e00-\u9fff]{1}[\)\uff09\.\u3002]?$")
    latin_pat = re.compile(r"^[a-z]{1,2}[\)\.,]?$")
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if cjk_pat.match(s) or latin_pat.match(s):
            widows.append({"line_index": idx, "text": s})
    return widows
