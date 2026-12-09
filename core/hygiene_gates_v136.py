# -*- coding: utf-8 -*-
"""
ATSV v1.36 Hygiene & Document Gates (Python 3.8.10 compatible).
Fixes P-01, P-02, P-10, P-11 and N-01 residuals from v1.35 real-machine UAT.
"""
from __future__ import annotations

import ast
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from docx import Document  # type: ignore
except Exception:
    Document = None  # type: ignore


DATE_PREFIX_RE = re.compile(
    r"^\d{4}[.\-/]\d{1,2}(?:[.\-/]\d{1,2})?(?:\s|$|[^\d])"
)

# P-01 fix: numeric measurement sentences (e.g. "1.5倍载客率提升", "2.5 s 延误下降", "3.0% 的增长率")
NUMERIC_MEASURE_RE = re.compile(
    r"^\d+(?:\.\d+)?\s*"
    r"(?:%|‰|倍|万元|元|辆|人|个|条|次|年|月|日|小时|分钟|秒|℃|°|"
    r"(?:ms|min|km/h|pcu/h|veh/h|pcu|veh|km|dB|s|h|m)(?=$|\s|[^A-Za-z]))"
)

# P-01 fix: strict heading pattern -- dot only valid when followed by whitespace
# and title start must not be a digit or percent sign.
SECTION_HEADING_RE = re.compile(
    r"^(?:\d{1,2}(?:\.\d{1,2})*(?:\.\s+|\s+|、)|第[一二三四五六七八九十百0-9]+[章节部分]\s*)[^\d%‰\s]"
)

DOUBLE_SIGN_RE = re.compile(r"[+＋]\s*[-−–—]|[-−–—]\s*[+＋]")
PAGE_INSTR_RE = re.compile(r"^\s*PAGE(?:\s+.*)?$", re.IGNORECASE)

DEFAULT_SCRIPT_EXTENSIONS = (".cmd", ".bat", ".ps1", ".psm1", ".psd1", ".vbs", ".reg")


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def has_page_field_in_xml(xml_text: str) -> bool:
    """Strictly verify a genuine OOXML PAGE field (never matches NUMPAGES or plain text)."""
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
            txt = (elem.text or "").strip()
            if PAGE_INSTR_RE.match(txt):
                return True
    return False


def is_date_line_v136(text: str) -> bool:
    return bool(DATE_PREFIX_RE.match((text or "").strip()))


def is_numeric_measure_line_v136(text: str) -> bool:
    return bool(NUMERIC_MEASURE_RE.match((text or "").strip()))


def is_section_heading_v136(text: str, style_name: str = "") -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if is_date_line_v136(t) or is_numeric_measure_line_v136(t):
        return False
    sn = (style_name or "").lower()
    if sn.startswith("heading") or "标题" in sn:
        return True
    if len(t) <= 60 and SECTION_HEADING_RE.match(t):
        return True
    return False


def detect_wrapped_widows_v136(
    paragraph_text: str,
    visual_char_limit: Optional[int] = None,
) -> bool:
    """
    Detect single-character widows on the last line of a multi-line paragraph.
    - Default (visual_char_limit=None): inspects explicit hard line breaks ('\\n' / <w:br/>),
      never flags single-line captions like '图'.
    - Optional visual_char_limit (int >= 10): also checks approximate visual wrap remainder.
    """
    if not paragraph_text:
        return False
    raw_lines = [ln.strip() for ln in paragraph_text.splitlines() if ln.strip()]
    if len(raw_lines) >= 2:
        if len(raw_lines[-1]) == 1:
            return True
    if visual_char_limit is not None and not isinstance(visual_char_limit, bool):
        if isinstance(visual_char_limit, int) and visual_char_limit >= 10:
            compact = paragraph_text.strip()
            if len(compact) > visual_char_limit and (len(compact) % visual_char_limit) == 1:
                return True
    return False


def gate_docx_v136(
    docx_path: Any,
    require_page_field: bool = True,
    visual_char_limit: Optional[int] = None,
) -> Dict[str, Any]:
    """
    P-01 / P-02 / P-10 hardened DOCX quality gate.
    - Never raises bare PermissionError / KeyError / BadZipFile on directory or corrupt OOXML.
    - Accepts genuine PAGE field in either footer OR header (P-10).
    - Excludes date lines and numeric measurement lines from heading orphan checks (P-01).
    """
    if not isinstance(docx_path, (str, Path)) or not str(docx_path).strip():
        return {
            "ok": False,
            "error_code": "ATSV-DOCX-EMPTY-PATH",
            "issues": [{"kind": "empty_path", "detail": "docx_path is empty"}],
            "page_field_location": "none",
            "widow_detection_mode": "hard_break_only",
        }

    p = Path(str(docx_path))
    if not p.exists():
        return {
            "ok": False,
            "error_code": "ATSV-DOCX-MISSING",
            "issues": [{"kind": "missing", "detail": str(p)}],
            "page_field_location": "none",
            "widow_detection_mode": "hard_break_only",
        }
    if not p.is_file():
        return {
            "ok": False,
            "error_code": "ATSV-DOCX-INVALID-OOXML",
            "issues": [{"kind": "not_a_file", "detail": "Target path is a directory, not a .docx file"}],
            "page_field_location": "none",
            "widow_detection_mode": "hard_break_only",
        }

    footer_has_page = False
    header_has_page = False
    try:
        with zipfile.ZipFile(str(p), "r") as zf:
            names = set(zf.namelist())
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                return {
                    "ok": False,
                    "error_code": "ATSV-DOCX-INVALID-OOXML",
                    "issues": [{"kind": "invalid_ooxml", "detail": "Missing [Content_Types].xml or word/document.xml"}],
                    "page_field_location": "none",
                    "widow_detection_mode": "hard_break_only",
                }
            for name in sorted(names):
                low = name.lower()
                if low.startswith("word/footer") and low.endswith(".xml"):
                    xml_txt = zf.read(name).decode("utf-8", errors="replace")
                    if has_page_field_in_xml(xml_txt):
                        footer_has_page = True
                elif low.startswith("word/header") and low.endswith(".xml"):
                    xml_txt = zf.read(name).decode("utf-8", errors="replace")
                    if has_page_field_in_xml(xml_txt):
                        header_has_page = True
    except Exception as exc:
        return {
            "ok": False,
            "error_code": "ATSV-DOCX-INVALID-OOXML",
            "issues": [{"kind": "corrupt_zip", "detail": str(exc)}],
            "page_field_location": "none",
            "widow_detection_mode": "hard_break_only",
        }

    if footer_has_page and header_has_page:
        page_loc = "both"
    elif footer_has_page:
        page_loc = "footer"
    elif header_has_page:
        page_loc = "header"
    else:
        page_loc = "none"

    if Document is None:
        return {
            "ok": False,
            "error_code": "ATSV-DOCX-LIB-MISSING",
            "issues": [{"kind": "lib_missing", "detail": "python-docx unavailable"}],
            "page_field_location": page_loc,
            "widow_detection_mode": "hard_break_only",
        }

    try:
        doc = Document(str(p))
        paragraphs = list(doc.paragraphs)
    except Exception as exc:
        return {
            "ok": False,
            "error_code": "ATSV-DOCX-INVALID-OOXML",
            "issues": [{"kind": "invalid_ooxml", "detail": str(exc)}],
            "page_field_location": page_loc,
            "widow_detection_mode": "hard_break_only",
        }

    issues: List[Dict[str, str]] = []
    if require_page_field and page_loc == "none":
        issues.append({
            "kind": "page_field_missing",
            "detail": "No genuine PAGE field found in word/footer*.xml or word/header*.xml",
        })

    for idx, para in enumerate(paragraphs):
        txt = para.text or ""
        style_name = ""
        try:
            style_name = para.style.name if para.style else ""
        except Exception:
            style_name = ""

        if DOUBLE_SIGN_RE.search(txt):
            issues.append({
                "kind": "double_sign_typo",
                "detail": "Paragraph %d contains double-sign typo: %s" % (idx, txt[:60]),
            })

        if is_section_heading_v136(txt, style_name):
            kwn = False
            try:
                kwn = bool(para.paragraph_format.keep_with_next)
            except Exception:
                kwn = False
            if not kwn:
                issues.append({
                    "kind": "orphan_heading_risk",
                    "detail": "Heading paragraph %d missing keep_with_next: %s" % (idx, txt[:60]),
                })

        if detect_wrapped_widows_v136(txt, visual_char_limit=visual_char_limit):
            issues.append({
                "kind": "wrapped_widow_char",
                "detail": "Paragraph %d ends with single-char widow line" % idx,
            })

    ok = len(issues) == 0
    return {
        "ok": ok,
        "error_code": None if ok else "ATSV-DOCX-QUALITY-FAILED",
        "issues": issues,
        "page_field_location": page_loc,
        "widow_detection_mode": (
            "hard_break_plus_visual_estimate" if visual_char_limit else "hard_break_only"
        ),
    }


def scan_py38_v136(root_dir: Any, suffix_filter: str = "_v136") -> Dict[str, Any]:
    """Scan Python files for Py3.8 incompatibilities (PEP 604, quoted PEP 604, Py3.10+ APIs)."""
    root = Path(str(root_dir))
    if not root.exists() or not root.is_dir():
        return {
            "ok": False,
            "error_code": "ATSV-PY38-ROOT-MISSING",
            "scanned_files": 0,
            "violation_count": 0,
            "violations": [],
        }

    py_files: List[Path] = []
    for p in sorted(root.rglob("*.py")):
        parts = set(p.parts)
        if ".venv" in parts or "__pycache__" in parts or ".git" in parts:
            continue
        if suffix_filter and suffix_filter not in p.name:
            continue
        py_files.append(p)

    if not py_files:
        return {
            "ok": False,
            "error_code": "ATSV-PY38-SCAN-EMPTY",
            "scanned_files": 0,
            "violation_count": 0,
            "violations": [],
        }

    violations: List[Dict[str, Any]] = []
    quoted_union_re = re.compile(r"['\"][A-Za-z_][A-Za-z0-9_\[\], ]*\s*\|\s*[A-Za-z_][A-Za-z0-9_\[\], ]*['\"]")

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
                            violations.append({
                                "file": str(p),
                                "line": getattr(sub, "lineno", 0),
                                "rule": "pep604_annotation",
                                "detail": "PEP 604 '|' union in annotation",
                            })
                        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                            if "|" in sub.value:
                                violations.append({
                                    "file": str(p),
                                    "line": getattr(sub, "lineno", 0),
                                    "rule": "quoted_pep604",
                                    "detail": "Quoted PEP 604 union: %s" % sub.value,
                                })
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("removeprefix", "removesuffix"):
                    violations.append({
                        "file": str(p),
                        "line": getattr(node, "lineno", 0),
                        "rule": "py39_str_method",
                        "detail": node.func.attr,
                    })
                elif node.func.attr == "write_text":
                    for kw in node.keywords:
                        if kw.arg == "newline":
                            violations.append({
                                "file": str(p),
                                "line": getattr(node, "lineno", 0),
                                "rule": "py310_write_text_newline",
                                "detail": "Path.write_text(newline=...) requires Py3.10+",
                            })

        for lineno, line in enumerate(src.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if ":" in line and quoted_union_re.search(line) and "re.compile" not in line:
                if "def " in line or "->" in line:
                    violations.append({
                        "file": str(p),
                        "line": lineno,
                        "rule": "quoted_pep604_line",
                        "detail": stripped[:80],
                    })

    return {
        "ok": len(violations) == 0,
        "error_code": None if len(violations) == 0 else "ATSV-PY38-VIOLATION",
        "scanned_files": len(py_files),
        "violation_count": len(violations),
        "violations": violations,
    }


def scan_shell_ascii_v136(
    root_dir: Any,
    extensions: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    P-11 hardened ASCII scanner for Windows shell/script files.
    Covers .cmd, .bat, .ps1, .psm1, .psd1, .vbs, .reg by default.
    """
    exts = tuple(e.lower() if e.startswith(".") else ("." + e.lower()) for e in (extensions or DEFAULT_SCRIPT_EXTENSIONS))
    root = Path(str(root_dir))
    if not root.exists() or not root.is_dir():
        return {
            "ok": False,
            "error_code": "ATSV-SHELL-ROOT-MISSING",
            "scanned_total": 0,
            "counts_by_ext": {e: 0 for e in exts},
            "violations": [],
        }

    counts_by_ext: Dict[str, int] = {e: 0 for e in exts}
    violations: List[Dict[str, Any]] = []
    scanned_total = 0

    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        parts = set(p.parts)
        if ".venv" in parts or ".git" in parts or "__pycache__" in parts:
            continue
        ext = p.suffix.lower()
        if ext not in counts_by_ext:
            continue
        counts_by_ext[ext] += 1
        scanned_total += 1
        raw = p.read_bytes()
        non_ascii = [i for i, b in enumerate(raw) if b >= 128]
        if non_ascii:
            violations.append({
                "file": str(p),
                "ext": ext,
                "non_ascii_byte_count": len(non_ascii),
                "first_offset": non_ascii[0],
            })

    if scanned_total == 0:
        return {
            "ok": False,
            "error_code": "ATSV-SHELL-SCAN-EMPTY",
            "scanned_total": 0,
            "counts_by_ext": counts_by_ext,
            "violations": [],
        }

    return {
        "ok": len(violations) == 0,
        "error_code": None if len(violations) == 0 else "ATSV-SHELL-NON-ASCII",
        "scanned_total": scanned_total,
        "counts_by_ext": counts_by_ext,
        "violations": violations,
    }
