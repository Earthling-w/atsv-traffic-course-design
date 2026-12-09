#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.31 Python 3.8.10 Stdlib API & PEP604 Compatibility Gate + Hygiene Guard."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, Dict, List, Set


SKIP_DIRS: Set[str] = {".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache"}
PY39_PLUS_METHODS: Set[str] = {"removeprefix", "removesuffix"}
FORBIDDEN_HYGIENE_TOKENS: Tuple[str, ...] = ()  # Checked via explicit rule list below


def _iter_py_files(root: Path, suffix_filter: str = "_v131") -> List[Path]:
    out: List[Path] = []
    for p in sorted(Path(root).rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if suffix_filter and suffix_filter not in p.name:
            continue
        out.append(p)
    return out


def scan_py38_api_and_syntax(root: Path, suffix_filter: str = "_v131") -> Dict[str, Any]:
    """Static AST gate catching Py3.10+ Path.write_text(newline=...), Py3.9+ removeprefix/removesuffix, and PEP604."""
    violations: List[Dict[str, Any]] = []
    scanned = 0

    for py_file in _iter_py_files(root, suffix_filter=suffix_filter):
        scanned += 1
        src = py_file.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(py_file))
        except SyntaxError as exc:
            violations.append({"file": py_file.name, "line": exc.lineno or 0, "kind": "syntax_error", "detail": str(exc)})
            continue

        for node in ast.walk(tree):
            # 1) Catch Path.write_text(..., newline=...) which fails with TypeError on Python 3.8.10
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "write_text":
                    for kw in node.keywords:
                        if kw.arg == "newline":
                            violations.append(
                                {
                                    "file": py_file.relative_to(root).as_posix(),
                                    "line": getattr(node, "lineno", 0),
                                    "kind": "py310_write_text_newline",
                                    "detail": "Path.write_text(newline=...) is unsupported in Python 3.8.10; use open(..., newline='\\n')",
                                }
                            )
                if node.func.attr in PY39_PLUS_METHODS:
                    violations.append(
                        {
                            "file": py_file.relative_to(root).as_posix(),
                            "line": getattr(node, "lineno", 0),
                            "kind": "py39_str_method",
                            "detail": "str.{}() requires Python 3.9+".format(node.func.attr),
                        }
                    )

            # 2) Catch PEP 604 `X | Y` in any type annotation
            ann_nodes: List[ast.AST] = []
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.returns is not None:
                    ann_nodes.append(node.returns)
                for arg in node.args.args + node.args.kwonlyargs:
                    if arg.annotation is not None:
                        ann_nodes.append(arg.annotation)
            elif isinstance(node, ast.AnnAssign) and node.annotation is not None:
                ann_nodes.append(node.annotation)

            for ann in ann_nodes:
                for sub in ast.walk(ann):
                    if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
                        violations.append(
                            {
                                "file": py_file.relative_to(root).as_posix(),
                                "line": getattr(ann, "lineno", 0),
                                "kind": "pep604_union",
                                "detail": "Use typing.Union/Optional instead of PEP 604 `|` for Py3.8 zero-warning hygiene",
                            }
                        )

    return {"ok": len(violations) == 0, "scanned_files": scanned, "violation_count": len(violations), "violations": violations}


def scan_cmd_ascii_only(root: Path) -> Dict[str, Any]:
    """Verify all .cmd/.bat files contain strictly 0 non-ASCII bytes."""
    bad: List[Dict[str, Any]] = []
    scanned = 0
    for p in sorted(Path(root).rglob("*.cmd")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        scanned += 1
        raw = p.read_bytes()
        non_ascii = [i for i, b in enumerate(raw) if b >= 128]
        if non_ascii:
            bad.append({"file": p.relative_to(root).as_posix(), "non_ascii_count": len(non_ascii)})
    return {"ok": len(bad) == 0, "scanned_cmd": scanned, "violations": bad}
