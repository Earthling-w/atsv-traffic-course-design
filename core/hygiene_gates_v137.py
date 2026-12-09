# -*- coding: utf-8 -*-
"""
ATSV v1.37 Hygiene & Document Gates (Python 3.8.10 compatible).
Adds exclude_prefixes to Py3.8 & shell ASCII scanners for clean overnight soak isolation.
"""
from __future__ import annotations

import ast
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

try:
    from docx import Document  # type: ignore
except Exception:
    Document = None  # type: ignore

DATE_PREFIX_RE = re.compile(r"^\d{4}[.\-/]\d{1,2}(?:[.\-/]\d{1,2})?(?:\s|$|[^\d])")
NUMERIC_MEASURE_RE = re.compile(
    r"^\d+(?:\.\d+)?\s*"
    r"(?:%|‰|倍|万元|元|辆|人|个|条|次|年|月|日|小时|分钟|秒|℃|°|"
    r"(?:ms|min|km/h|pcu/h|veh/h|pcu|veh|km|dB|s|h|m)(?=$|\s|[^A-Za-z]))"
)
SECTION_HEADING_RE = re.compile(
    r"^(?:\d{1,2}(?:\.\d{1,2})*(?:\.\s+|\s+|、)|第[一二三四五六七八九十百0-9]+[章节部分]\s*)[^\d%‰\s]"
)
DOUBLE_SIGN_RE = re.compile(r"[+＋]\s*[-−–—]|[-−–—]\s*[+＋]")
PAGE_INSTR_RE = re.compile(r"^\s*PAGE(?:\s+.*)?$", re.IGNORECASE)
DEFAULT_SCRIPT_EXTENSIONS = (".cmd", ".bat", ".ps1", ".psm1", ".psd1", ".vbs", ".reg")


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def has_page_field_in_xml(xml_text: str) -> bool:
    if not xml_text or not xml_text.strip():
        return False
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return False
    for elem in root.iter():
        lname = _local_name(elem.tag)
        if lname == "fldSimple":
            for k, v in elem.attrib.items():
                if _local_name(k) == "instr" and PAGE_INSTR_RE.match(str(v)):
                    return True
        elif lname == "instrText":
            if PAGE_INSTR_RE.match((elem.text or "").strip()):
                return True
    return False


def is_section_heading_v137(text: str, style_name: str = "") -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if DATE_PREFIX_RE.match(t) or NUMERIC_MEASURE_RE.match(t):
        return False
    sn = (style_name or "").lower()
    if sn.startswith("heading") or "标题" in sn:
        return True
    return bool(len(t) <= 60 and SECTION_HEADING_RE.match(t))


def gate_docx_v137(docx_path: Any, require_page_field: bool = True) -> Dict[str, Any]:
    if not isinstance(docx_path, (str, Path)) or not str(docx_path).strip():
        return {"ok": False, "error_code": "ATSV-DOCX-EMPTY-PATH", "issues": [], "page_field_location": "none"}
    p = Path(str(docx_path))
    if not p.exists():
        return {"ok": False, "error_code": "ATSV-DOCX-MISSING", "issues": [], "page_field_location": "none"}
    if not p.is_file():
        return {"ok": False, "error_code": "ATSV-DOCX-INVALID-OOXML", "issues": [{"kind": "not_a_file"}], "page_field_location": "none"}

    footer_has = False
    header_has = False
    try:
        with zipfile.ZipFile(str(p), "r") as zf:
            names = set(zf.namelist())
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                return {"ok": False, "error_code": "ATSV-DOCX-INVALID-OOXML", "issues": [{"kind": "invalid_ooxml"}], "page_field_location": "none"}
            for name in sorted(names):
                low = name.lower()
                if low.startswith("word/footer") and low.endswith(".xml"):
                    if has_page_field_in_xml(zf.read(name).decode("utf-8", errors="replace")):
                        footer_has = True
                elif low.startswith("word/header") and low.endswith(".xml"):
                    if has_page_field_in_xml(zf.read(name).decode("utf-8", errors="replace")):
                        header_has = True
    except Exception as exc:
        return {"ok": False, "error_code": "ATSV-DOCX-INVALID-OOXML", "issues": [{"kind": "corrupt_zip", "detail": str(exc)}], "page_field_location": "none"}

    page_loc = "both" if (footer_has and header_has) else ("footer" if footer_has else ("header" if header_has else "none"))
    if Document is None:
        return {"ok": False, "error_code": "ATSV-DOCX-LIB-MISSING", "issues": [], "page_field_location": page_loc}

    try:
        doc = Document(str(p))
        paras = list(doc.paragraphs)
    except Exception as exc:
        return {"ok": False, "error_code": "ATSV-DOCX-INVALID-OOXML", "issues": [{"kind": "invalid_ooxml", "detail": str(exc)}], "page_field_location": page_loc}

    issues: List[Dict[str, str]] = []
    if require_page_field and page_loc == "none":
        issues.append({"kind": "page_field_missing", "detail": "No genuine PAGE field in header or footer"})

    for idx, para in enumerate(paras):
        txt = para.text or ""
        sn = ""
        try:
            sn = para.style.name if para.style else ""
        except Exception:
            sn = ""
        if DOUBLE_SIGN_RE.search(txt):
            issues.append({"kind": "double_sign_typo", "detail": "Paragraph %d" % idx})
        if is_section_heading_v137(txt, sn):
            kwn = False
            try:
                kwn = bool(para.paragraph_format.keep_with_next)
            except Exception:
                kwn = False
            if not kwn:
                issues.append({"kind": "orphan_heading_risk", "detail": "Paragraph %d" % idx})

    ok = len(issues) == 0
    return {"ok": ok, "error_code": None if ok else "ATSV-DOCX-QUALITY-FAILED", "issues": issues, "page_field_location": page_loc}


def _is_excluded(rel_posix: str, exclude_prefixes: Sequence[str]) -> bool:
    low = rel_posix.lower().lstrip("/")
    for pref in exclude_prefixes:
        p = str(pref).replace("\\", "/").strip().lower().lstrip("/")
        if not p:
            continue
        if low == p or low.startswith(p.rstrip("/") + "/"):
            return True
    return False


def scan_py38_v137(
    root_dir: Any,
    suffix_filter: str = "_v137",
    exclude_prefixes: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    root = Path(str(root_dir))
    if not root.exists() or not root.is_dir():
        return {"ok": False, "error_code": "ATSV-PY38-ROOT-MISSING", "scanned_files": 0, "violation_count": 0, "violations": []}

    excludes = tuple(exclude_prefixes or ())
    py_files: List[Path] = []
    for p in sorted(root.rglob("*.py")):
        parts = set(p.parts)
        if ".venv" in parts or "__pycache__" in parts or ".git" in parts:
            continue
        rel_posix = p.relative_to(root).as_posix()
        if excludes and _is_excluded(rel_posix, excludes):
            continue
        if suffix_filter and suffix_filter not in p.name:
            continue
        py_files.append(p)

    if not py_files:
        return {"ok": False, "error_code": "ATSV-PY38-SCAN-EMPTY", "scanned_files": 0, "violation_count": 0, "violations": []}

    violations: List[Dict[str, Any]] = []
    for p in py_files:
        src = p.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as exc:
            violations.append({"file": str(p), "line": exc.lineno or 0, "rule": "syntax_error", "detail": str(exc)})
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                ann_nodes: List[ast.AST] = []
                if node.returns is not None:
                    ann_nodes.append(node.returns)
                for arg in list(node.args.args) + list(node.args.kwonlyargs):
                    if arg.annotation is not None:
                        ann_nodes.append(arg.annotation)
                for an in ann_nodes:
                    for sub in ast.walk(an):
                        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
                            violations.append({"file": str(p), "line": getattr(sub, "lineno", 0), "rule": "pep604_annotation"})
                        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str) and "|" in sub.value:
                            violations.append({"file": str(p), "line": getattr(sub, "lineno", 0), "rule": "quoted_pep604"})
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("removeprefix", "removesuffix"):
                    violations.append({"file": str(p), "line": getattr(node, "lineno", 0), "rule": "py39_str_method"})
                elif node.func.attr == "write_text":
                    for kw in node.keywords:
                        if kw.arg == "newline":
                            violations.append({"file": str(p), "line": getattr(node, "lineno", 0), "rule": "py310_write_text_newline"})

    return {
        "ok": len(violations) == 0,
        "error_code": None if len(violations) == 0 else "ATSV-PY38-VIOLATION",
        "scanned_files": len(py_files),
        "violation_count": len(violations),
        "violations": violations,
    }


def scan_shell_ascii_v137(
    root_dir: Any,
    extensions: Optional[Sequence[str]] = None,
    exclude_prefixes: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    exts = tuple(e.lower() if e.startswith(".") else ("." + e.lower()) for e in (extensions or DEFAULT_SCRIPT_EXTENSIONS))
    excludes = tuple(exclude_prefixes or ())
    root = Path(str(root_dir))
    if not root.exists() or not root.is_dir():
        return {"ok": False, "error_code": "ATSV-SHELL-ROOT-MISSING", "scanned_total": 0, "counts_by_ext": {e: 0 for e in exts}, "violations": []}

    counts_by_ext: Dict[str, int] = {e: 0 for e in exts}
    violations: List[Dict[str, Any]] = []
    scanned_total = 0

    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        parts = set(p.parts)
        if ".venv" in parts or ".git" in parts or "__pycache__" in parts:
            continue
        rel_posix = p.relative_to(root).as_posix()
        if excludes and _is_excluded(rel_posix, excludes):
            continue
        ext = p.suffix.lower()
        if ext not in counts_by_ext:
            continue
        counts_by_ext[ext] += 1
        scanned_total += 1
        raw = p.read_bytes()
        non_ascii = [i for i, b in enumerate(raw) if b >= 128]
        if non_ascii:
            violations.append({"file": str(p), "ext": ext, "non_ascii_byte_count": len(non_ascii), "first_offset": non_ascii[0]})

    if scanned_total == 0:
        return {"ok": False, "error_code": "ATSV-SHELL-SCAN-EMPTY", "scanned_total": 0, "counts_by_ext": counts_by_ext, "violations": []}
    return {
        "ok": len(violations) == 0,
        "error_code": None if len(violations) == 0 else "ATSV-SHELL-NON-ASCII",
        "scanned_total": scanned_total,
        "counts_by_ext": counts_by_ext,
        "violations": violations,
    }
