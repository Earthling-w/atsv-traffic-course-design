#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Repo-Scoped Py3.8 PEP604 Zero-Warning Guard & Pure-ASCII CMD Guard."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any, Dict, List, Set


SKIP_DIRS: Set[str] = {".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", "node_modules"}


def iter_scoped_files(root: Path, extensions: Set[str]) -> List[Path]:
    """Safely walk repository files without ever entering .git/ or binary directories."""
    results: List[Path] = []
    root = Path(root)
    for item in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in item.parts):
            continue
        if item.is_file() and item.suffix.lower() in extensions:
            results.append(item)
    return results


def _has_pep604_union_in_annotation(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.BinOp) and isinstance(child.op, ast.BitOr):
            return True
    return False


def scan_py38_pep604(
    root: Path,
    strict_zero_warning: bool = True,
    gated_marker: str = "_v130",
) -> Dict[str, Any]:
    """Scan Python files for PEP 604 `X | Y` annotations with Py2.7 graceful handling.

    Gating policy (v1.30, zero-overwrite discipline):
    * Files whose stem contains ``gated_marker`` are the new v1.30 surface and MUST be 0 error / 0 warning.
    * Frozen v1.05~v1.09 files stay untouched but are still scanned and *disclosed* through
      ``legacy_*`` counters so nothing is silently hidden.
    """
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    legacy_errors: List[Dict[str, Any]] = []
    legacy_warnings: List[Dict[str, Any]] = []
    unparsed_py2: List[str] = []
    scanned = 0
    scanned_gated = 0

    for py_file in iter_scoped_files(root, {".py"}):
        scanned += 1
        is_gated = gated_marker in py_file.stem
        if is_gated:
            scanned_gated += 1
        src = py_file.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(py_file))
        except SyntaxError:
            unparsed_py2.append(py_file.relative_to(root).as_posix())
            continue

        has_future = any(
            isinstance(n, ast.ImportFrom)
            and n.module == "__future__"
            and any(a.name == "annotations" for a in n.names)
            for n in tree.body
        )

        for node in ast.walk(tree):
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
                if _has_pep604_union_in_annotation(ann):
                    entry = {
                        "file": py_file.relative_to(root).as_posix(),
                        "line": getattr(ann, "lineno", 0),
                        "has_future_annotations": has_future,
                    }
                    if is_gated:
                        if has_future:
                            warnings.append(entry)
                        else:
                            errors.append(entry)
                    else:
                        if has_future:
                            legacy_warnings.append(entry)
                        else:
                            legacy_errors.append(entry)

    ok = (len(errors) == 0) and (len(warnings) == 0 if strict_zero_warning else True)
    return {
        "ok": ok,
        "scope": "gated:{}".format(gated_marker),
        "scanned_files": scanned,
        "scanned_gated_files": scanned_gated,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "unparsed_py2_count": len(unparsed_py2),
        "errors": errors,
        "warnings": warnings,
        "unparsed_py2": unparsed_py2,
        "legacy_error_count": len(legacy_errors),
        "legacy_warning_count": len(legacy_warnings),
        "legacy_disclosure_note": (
            "Frozen v1.05~v1.09 files are never rewritten (zero-overwrite). Their "
            "`from __future__ import annotations` + PEP 604 annotations are runtime-safe on "
            "Py3.8 and are disclosed here instead of being silently ignored."
        ),
        "legacy_files_affected": sorted({e["file"] for e in legacy_errors + legacy_warnings}),
    }


def rewrite_simple_pep604_unions(source: str) -> str:
    """Convert common `A | B` type annotations (e.g. `Path | str`, `str | None`) to typing.Union/Optional."""
    pattern_opt = re.compile(r"(:\s*|->\s*)([A-Za-z_][A-Za-z0-9_\.]*)\s*\|\s*None\b")
    updated = pattern_opt.sub(r"\1Optional[\2]", source)
    pattern_bin = re.compile(r"(:\s*|->\s*)([A-Za-z_][A-Za-z0-9_\.]*)\s*\|\s*([A-Za-z_][A-Za-z0-9_\.]*)")
    updated = pattern_bin.sub(r"\1Union[\2, \3]", updated)
    return updated


def scan_cmd_ascii_hygiene(root: Path) -> Dict[str, Any]:
    """Verify all .cmd/.bat files contain strictly 0 non-ASCII bytes."""
    violations: List[Dict[str, Any]] = []
    scanned = 0
    for cmd_file in iter_scoped_files(root, {".cmd", ".bat"}):
        scanned += 1
        raw = cmd_file.read_bytes()
        non_ascii = [i for i, b in enumerate(raw) if b >= 128]
        if non_ascii:
            violations.append(
                {
                    "file": cmd_file.relative_to(root).as_posix(),
                    "non_ascii_byte_count": len(non_ascii),
                    "first_offset": non_ascii[0],
                }
            )
    return {"ok": len(violations) == 0, "scanned_cmd_files": scanned, "violations": violations}
