#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Hygiene & DOCX Gates: Quoted PEP604 (S3-16), .cmd+.bat (S3-13), Footer Required (S2-08), Bilingual Headings (S3-15), ECMA-376 CT_TblPr Order (S3-03)."""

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
# Fix S3-15: match BOTH English headings ("1. Setup") and Chinese headings ("3.2 信号配时方法")
BILINGUAL_HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*)[.、\s]+\S")
# Official ECMA-376 Part 1 §17.4.60 CT_TblPr child element order
CT_TBLPR_ORDER = [
    "tblStyle", "tblpPr", "tblOverlap", "bidiVisual",
    "tblStyleRowBandSize", "tblStyleColBandSize",
    "tblW", "jc", "tblCellSpacing", "tblInd", "tblBorders",
    "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption", "tblDescription",
]


def _check_annotation_ast(ann: ast.AST, filename: str, violations: List[Dict[str, Any]]) -> None:
    """Fix S3-16: inspect both raw AST BinOp(BitOr) and quoted string annotations like 'int | None'."""
    for sub in ast.walk(ann):
        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
            violations.append({"file": filename, "kind": "pep604_union"})
        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str) and "|" in sub.value:
            try:
                parsed = ast.parse(sub.value, mode="eval")
                if any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) for n in ast.walk(parsed)):
                    violations.append({"file": filename, "kind": "pep604_union_quoted", "expr": sub.value})
            except SyntaxError:
                pass


def scan_py38_v134(root: Path, suffix_filter: str = "_v134") -> Dict[str, Any]:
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
                _check_annotation_ast(ann, p.name, violations)

    ok = scanned > 0 and len(violations) == 0
    return {"ok": ok, "scanned_files": scanned, "violation_count": len(violations), "violations": violations}


def scan_shell_ascii_v134(root: Path) -> Dict[str, Any]:
    """Fix S3-13: scan BOTH *.cmd and *.bat scripts for non-ASCII bytes."""
    bad: List[Dict[str, Any]] = []
    scanned_cmd = 0
    scanned_bat = 0
    for p in sorted(Path(root).rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts) or not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in (".cmd", ".bat"):
            continue
        if ext == ".cmd":
            scanned_cmd += 1
        else:
            scanned_bat += 1
        non_ascii = [i for i, b in enumerate(p.read_bytes()) if b >= 128]
        if non_ascii:
            bad.append({"file": p.name, "ext": ext, "non_ascii_count": len(non_ascii)})
    total = scanned_cmd + scanned_bat
    return {
        "ok": total > 0 and len(bad) == 0,
        "scanned_cmd": scanned_cmd,
        "scanned_bat": scanned_bat,
        "scanned_total": total,
        "violations": bad,
    }


def detect_bilingual_widows_v134(lines: List[str]) -> List[Dict[str, Any]]:
    widows: List[Dict[str, Any]] = []
    cjk_pat = re.compile(r"^[\u4e00-\u9fff]{1}[\)\uff09\.\u3002]?$")
    latin_pat = re.compile(r"^[a-z]{1,2}[\)\.,]?$")
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if cjk_pat.match(s) or latin_pat.match(s):
            widows.append({"line_index": idx, "text": s})
    return widows


def gate_docx_v134(docx_path: Path, max_mb: float = 4.4) -> Dict[str, Any]:
    """Fixes S2-08 (missing footer cannot pass), S3-15 (Chinese+English headings), and wires S3-02 widow check."""
    docx_path = Path(docx_path)
    if not docx_path.exists():
        return {"ok": False, "error_code": "ATSV-DOCX-MISSING", "issues": [{"kind": "missing_file"}]}

    issues: List[Dict[str, Any]] = []
    size_mb = round(docx_path.stat().st_size / (1024.0 * 1024.0), 3)
    if size_mb >= max_mb:
        issues.append({"kind": "size_exceeded", "detail": "{:.3f} MB".format(size_mb)})

    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                return {"ok": False, "error_code": "ATSV-DOCX-INVALID-OOXML", "issues": [{"kind": "missing_document_xml"}]}
            for n in names:
                if "\\" in n:
                    issues.append({"kind": "non_posix_zip_path", "detail": n})
            footer_xmls = [zf.read(n).decode("utf-8", errors="replace") for n in names if "footer" in n.lower() and n.endswith(".xml")]
            has_page_field = any(("PAGE" in fx and ("fldSimple" in fx or "instrText" in fx)) for fx in footer_xmls)
            # Fix S2-08: missing footer is an explicit failure, never short-circuited!
            if not footer_xmls:
                issues.append({"kind": "footer_missing"})
            if not has_page_field:
                issues.append({"kind": "footer_page_field_missing"})
    except zipfile.BadZipFile:
        return {"ok": False, "error_code": "ATSV-DOCX-NOT-ZIP", "issues": [{"kind": "not_a_zip"}]}

    doc = Document(str(docx_path))
    all_lines: List[str] = []
    for idx, p in enumerate(doc.paragraphs):
        txt = p.text.strip()
        if not txt:
            continue
        all_lines.extend(txt.splitlines())
        if DOUBLE_SIGN_RE.search(txt):
            issues.append({"kind": "double_sign_typo", "paragraph": idx, "detail": txt[:80]})
        if BILINGUAL_HEADING_RE.match(txt) and not p.paragraph_format.keep_with_next:
            issues.append({"kind": "orphan_heading_risk", "paragraph": idx, "detail": txt[:80]})

    # Fix S3-02: wire bilingual widow detector directly into production gate
    for w in detect_bilingual_widows_v134(all_lines):
        issues.append({"kind": "bilingual_widow_line", "detail": w["text"]})

    return {"ok": len(issues) == 0, "size_mb": size_mb, "issue_count": len(issues), "issues": issues}


def enforce_ecma376_fixed_grid_v134(table: Any, widths_cm: List[float], max_a4_dxa: int = 9600) -> Dict[str, Any]:
    """Fix S3-03: insert tblW and tblLayout in exact ECMA-376 CT_TblPr schema order even on styled tables."""
    dxa_list = [int(round(w * 566.929)) for w in widths_cm]
    total_dxa = sum(dxa_list)
    if total_dxa > max_a4_dxa:
        return {"ok": False, "error_code": "ATSV-DOCX-TABLE-OVERWIDE", "total_dxa": total_dxa}

    tbl = table._tbl
    tblPr = tbl.tblPr
    for tag in ("w:tblW", "w:tblLayout"):
        for old in tblPr.findall(qn(tag)):
            tblPr.remove(old)

    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(total_dxa))
    tblW.set(qn("w:type"), "dxa")
    tblLayout = parse_xml('<w:tblLayout {} w:type="fixed"/>'.format(nsdecls("w")))
    tblPr.append(tblW)
    tblPr.append(tblLayout)

    # Reorder all tblPr children strictly according to ECMA-376 CT_TblPr order
    order_rank = {name: i for i, name in enumerate(CT_TBLPR_ORDER)}
    children = list(tblPr)
    for ch in children:
        tblPr.remove(ch)
    children.sort(key=lambda el: order_rank.get(el.tag.split("}")[-1], 999))
    for ch in children:
        tblPr.append(ch)

    old_grid = tbl.find(qn("w:tblGrid"))
    if old_grid is not None:
        tbl.remove(old_grid)
    new_grid = OxmlElement("w:tblGrid")
    for dxa in dxa_list:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(dxa))
        new_grid.append(gc)
    tblPr.addnext(new_grid)

    ordered_names = [el.tag.split("}")[-1] for el in tblPr]
    return {"ok": True, "total_dxa": total_dxa, "tblPr_child_order": ordered_names}
