#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Precision Hygiene & DOCX Gates: Exact XML PAGE Field (N-03), Date-Safe Headings & Multi-Line Widows (N-01), .cmd/.bat/.ps1 ASCII (N-06)."""

from __future__ import annotations

import ast
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Set

from docx import Document


SKIP_DIRS: Set[str] = {".git", ".venv", "venv", "__pycache__"}
DOUBLE_SIGN_RE = re.compile(r"(\+\s*[\-\u2212]|\-\s*\+|\u2212\s*\+|\u2212\s*\u2212)")
# Fix N-01: exclude 4-digit year dates (2026.12.09); match only 1-2 digit section numbering
DATE_PREFIX_RE = re.compile(r"^\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}\b")
SECTION_HEADING_RE = re.compile(r"^\d{1,2}(?:\.\d{1,2})*[.、\s]+\S")
PAGE_TOKEN_RE = re.compile(r"^\s*PAGE(?:\s+.*)?$", re.IGNORECASE)


def _footer_xml_has_real_page_field(xml_bytes: bytes) -> bool:
    """Fix N-03: strictly parse OOXML elements so NUMPAGES + literal 'PAGE' text NEVER passes as a PAGE field."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return False
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "fldSimple":
            for k, v in el.attrib.items():
                if k.split("}")[-1] == "instr" and PAGE_TOKEN_RE.match(str(v).strip()):
                    return True
        elif tag == "instrText":
            txt = (el.text or "").strip()
            if PAGE_TOKEN_RE.match(txt):
                return True
    return False


def detect_wrapped_widows_v135(paragraphs: List[str]) -> List[Dict[str, Any]]:
    """Fix N-01: only flag 1-2 char widow on the LAST line of a multi-line paragraph (never standalone caption '图')."""
    widows: List[Dict[str, Any]] = []
    cjk_pat = re.compile(r"^[\u4e00-\u9fff]{1}[\)\uff09\.\u3002]?$")
    latin_pat = re.compile(r"^[a-z]{1,2}[\)\.,]?$")
    for p_idx, p_txt in enumerate(paragraphs):
        lines = [ln.strip() for ln in p_txt.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        last_ln = lines[-1]
        if cjk_pat.match(last_ln) or latin_pat.match(last_ln):
            widows.append({"paragraph": p_idx, "text": last_ln})
    return widows


def gate_docx_v135(docx_path: Path, max_mb: float = 4.4) -> Dict[str, Any]:
    """Fixes N-03 (strict XML PAGE field) and N-01 (date-safe heading regex + multi-line widow context)."""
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
            footer_names = [n for n in names if "footer" in n.lower() and n.endswith(".xml")]
            has_real_page = any(_footer_xml_has_real_page_field(zf.read(fn)) for fn in footer_names)
            if not footer_names:
                issues.append({"kind": "footer_missing"})
            if not has_real_page:
                issues.append({"kind": "footer_page_field_missing"})
    except zipfile.BadZipFile:
        return {"ok": False, "error_code": "ATSV-DOCX-NOT-ZIP", "issues": [{"kind": "not_a_zip"}]}

    doc = Document(str(docx_path))
    para_texts: List[str] = []
    for idx, p in enumerate(doc.paragraphs):
        txt = p.text.strip()
        if not txt:
            continue
        para_texts.append(txt)
        if DOUBLE_SIGN_RE.search(txt):
            issues.append({"kind": "double_sign_typo", "paragraph": idx, "detail": txt[:80]})
        if (not DATE_PREFIX_RE.match(txt)) and SECTION_HEADING_RE.match(txt) and not p.paragraph_format.keep_with_next:
            issues.append({"kind": "orphan_heading_risk", "paragraph": idx, "detail": txt[:80]})

    for w in detect_wrapped_widows_v135(para_texts):
        issues.append({"kind": "bilingual_widow_line", "detail": w["text"]})

    return {"ok": len(issues) == 0, "size_mb": size_mb, "issue_count": len(issues), "issues": issues}


def scan_shell_ascii_v135(root: Path) -> Dict[str, Any]:
    """Fix N-06: scan *.cmd, *.bat, AND *.ps1 scripts for non-ASCII bytes."""
    bad: List[Dict[str, Any]] = []
    counts = {".cmd": 0, ".bat": 0, ".ps1": 0}
    for p in sorted(Path(root).rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts) or not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in counts:
            continue
        counts[ext] += 1
        non_ascii = [i for i, b in enumerate(p.read_bytes()) if b >= 128]
        if non_ascii:
            bad.append({"file": p.name, "ext": ext, "non_ascii_count": len(non_ascii)})
    total = sum(counts.values())
    return {
        "ok": total > 0 and len(bad) == 0,
        "scanned_cmd": counts[".cmd"],
        "scanned_bat": counts[".bat"],
        "scanned_ps1": counts[".ps1"],
        "scanned_total": total,
        "violations": bad,
    }


def scan_py38_v135(root: Path, suffix_filter: str = "_v135") -> Dict[str, Any]:
    violations: List[Dict[str, Any]] = []
    scanned = 0
    for p in sorted(Path(root).rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if suffix_filter and suffix_filter not in p.name:
            continue
        scanned += 1
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"), filename=str(p))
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
                    elif isinstance(sub, ast.Constant) and isinstance(sub.value, str) and "|" in sub.value:
                        try:
                            if any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) for n in ast.walk(ast.parse(sub.value, mode="eval"))):
                                violations.append({"file": p.name, "kind": "pep604_union_quoted"})
                        except SyntaxError:
                            pass
    return {"ok": scanned > 0 and len(violations) == 0, "scanned_files": scanned, "violation_count": len(violations), "violations": violations}
