# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List


def _esc(val: Any) -> str:
    s = str(val)
    for ch, rep in (("\\", "\\textbackslash{}"), ("&", "\\&"), ("%", "\\%"), ("_", "\\_"), ("#", "\\#")):
        s = s.replace(ch, rep)
    return s


def export_booktabs_latex(
    out_tex: Path,
    title_en: str,
    tables: List[Dict[str, Any]],
) -> Path:
    """Export publication-grade LaTeX source with white-background booktabs three-line tables."""
    out_tex = Path(out_tex)
    out_tex.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage{booktabs}",
        r"\usepackage{geometry}",
        r"\geometry{margin=2.5cm}",
        r"\begin{document}",
        r"\section*{" + _esc(title_en) + r"}",
    ]
    for tbl in tables:
        headers = tbl["headers"]
        col_spec = "l" + "c" * (len(headers) - 1)
        lines.append(r"\begin{table}[htbp]")
        lines.append(r"\centering")
        lines.append(r"\caption{" + _esc(tbl["caption"]) + r"}")
        lines.append(r"\begin{tabular}{" + col_spec + r"}")
        lines.append(r"\toprule")
        lines.append(" & ".join(r"\textbf{" + _esc(h) + r"}" for h in headers) + r" \\")
        lines.append(r"\midrule")
        for row in tbl["rows"]:
            lines.append(" & ".join(_esc(v) for v in row) + r" \\")
        lines.append(r"\bottomrule")
        lines.append(r"\end{tabular}")
        lines.append(r"\end{table}")
        lines.append("")
    lines.append(r"\end{document}")
    out_tex.write_text("\n".join(lines), encoding="utf-8")
    return out_tex
