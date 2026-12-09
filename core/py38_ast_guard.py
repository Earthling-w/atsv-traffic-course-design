# -*- coding: utf-8 -*-
"""
core/py38_ast_guard.py (Python 3.8+)
ATSV v1.09 AST-Based Python 3.8 Compatibility Guard.

Prevents PEP 604 (`X | Y` inside type annotations) from slipping into ATSV
modules and triggering static AST checks under Python 3.8.10.
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def _contains_bitor(node: Optional[ast.AST]) -> bool:
    if node is None:
        return False
    for child in ast.walk(node):
        if isinstance(child, ast.BinOp) and isinstance(child.op, ast.BitOr):
            return True
    return False


def _has_future_annotations(tree: ast.AST) -> bool:
    """有 `from __future__ import annotations` 时，注解不会在运行时求值，PEP 604 只是风格问题。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            for alias in node.names:
                if alias.name == "annotations":
                    return True
    return False


def scan_file_for_pep604(py_path: Path) -> List[Dict[str, Any]]:
    src = py_path.read_text(encoding="utf-8", errors="ignore")
    tree = ast.parse(src, filename=str(py_path))
    violations: List[Dict[str, Any]] = []
    # 严重度分档（v1.09 真机修正）：注解在没有 future 导入时会被真实求值，
    # 3.8.10 上直接 TypeError，这是**运行时崩溃**；有 future 导入时注解是字符串，
    # 只是风格不统一。混为一谈会让"全仓 76 处"看起来像 76 个雷，实际一个都不会炸。
    severity = "warning" if _has_future_annotations(tree) else "error"

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            all_args = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
            if node.args.vararg:
                all_args.append(node.args.vararg)
            if node.args.kwarg:
                all_args.append(node.args.kwarg)
            for arg in all_args:
                if _contains_bitor(arg.annotation):
                    violations.append(
                        {
                            "file": py_path.name,
                            "line": arg.lineno,
                            "symbol": f"{node.name}({arg.arg})",
                            "issue": "PEP 604 '|' union in parameter annotation (use typing.Union/Optional for Py3.8)",
                            "severity": severity,
                        }
                    )
            if _contains_bitor(node.returns):
                violations.append(
                    {
                        "file": py_path.name,
                        "line": node.lineno,
                        "symbol": f"{node.name}->return",
                        "issue": "PEP 604 '|' union in return annotation (use typing.Union/Optional for Py3.8)",
                    }
                )
        elif isinstance(node, ast.AnnAssign):
            if _contains_bitor(node.annotation):
                violations.append(
                    {
                        "file": py_path.name,
                        "line": node.lineno,
                        "symbol": "annotated_assignment",
                        "issue": "PEP 604 '|' union in variable annotation",
                        "severity": severity,
                    }
                )
    return violations


def scan_paths_py38(paths: List[Path]) -> Dict[str, Any]:
    all_violations: List[Dict[str, Any]] = []
    unparsed: List[Dict[str, str]] = []
    scanned = 0
    for target in paths:
        if target.is_file() and target.suffix == ".py":
            scanned += 1
            all_violations.extend(scan_file_for_pep604(target))
        elif target.is_dir():
            for fp in sorted(target.rglob("*.py")):
                if "__pycache__" in fp.parts or ".venv" in fp.parts:
                    continue
                scanned += 1
                try:
                    all_violations.extend(scan_file_for_pep604(fp))
                except SyntaxError as exc:
                    # `adapters/` 里还有 ArcGIS 10.8 的 py2.7 worker，3.8 的 `ast.parse`
                    # 直接抛 SyntaxError。这不是本门禁要判的问题，但不能让它把整个扫描带崩。
                    unparsed.append({"file": fp.name, "error": str(exc)[:120]})
    errors = [v for v in all_violations if v.get("severity") == "error"]
    warnings = [v for v in all_violations if v.get("severity") != "error"]
    return {
        # 只有"注解会被真实求值"的那部分才算失败；风格类统一记 warning。
        "ok": len(errors) == 0,
        "scanned_files": scanned,
        "violation_count": len(all_violations),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "violations": all_violations,
        "unparsed_count": len(unparsed),
        "unparsed": unparsed,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV v1.09 Python 3.8 PEP 604 AST Guard")
    ap.add_argument("paths", nargs="+", help="Python files or directories to scan")
    args = ap.parse_args(argv)
    rep = scan_paths_py38([Path(p).resolve() for p in args.paths])
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
