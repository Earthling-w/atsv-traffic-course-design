# -*- coding: utf-8 -*-
"""Uniform 5.8-inch figure width for the HXL English report.

`enforce_uniform_figure_width_docx` is deliberately written against the small common subset of
the python-docx API (`doc.inline_shapes`, `shape.width`, `shape.height`, `doc.save`) that the
editor-backed tencent-docx library also implements, so the same width rule can be applied to a
file on disk in offline tests and to the live document in the preview panel.
"""

import argparse
import json
from pathlib import Path
from typing import Any, Dict

TARGET_FIG_WIDTH_INCHES = 5.8
EMU_PER_INCH = 914400


def uniform_widths(document: Any, target_width_in: float = TARGET_FIG_WIDTH_INCHES) -> Dict[str, Any]:
    """Scale every inline shape to `target_width_in`, preserving its aspect ratio."""
    target_emu = int(round(target_width_in * EMU_PER_INCH))
    total = len(document.inline_shapes)
    adjusted = 0
    widths = []
    for shape in document.inline_shapes:
        old_w, old_h = int(shape.width), int(shape.height)
        if old_w and old_h and abs(old_w - target_emu) > 1000:
            ratio = float(old_h) / float(old_w)
            shape.width = target_emu
            shape.height = int(round(target_emu * ratio))
            adjusted += 1
        widths.append(round(float(shape.width) / EMU_PER_INCH, 2))
    return {
        "total_inline_figures": total,
        "figures_adjusted": adjusted,
        "target_width_in": target_width_in,
        "widths_in": widths,
    }


def enforce_uniform_figure_width_docx(
    docx_path: Path,
    target_width_in: float = TARGET_FIG_WIDTH_INCHES,
) -> Dict[str, Any]:
    """Open a `.docx` from disk, apply the uniform width rule and save it in place."""
    from docx import Document

    docx_path = Path(docx_path)
    doc = Document(str(docx_path))
    result = uniform_widths(doc, target_width_in=target_width_in)
    doc.save(str(docx_path))
    result.update({
        "docx_path": str(docx_path),
        "word_count": sum(len(p.text.split()) for p in doc.paragraphs),
        "size_mb": round(docx_path.stat().st_size / (1024.0 * 1024.0), 3),
    })
    result["under_4_4_mb"] = result["size_mb"] < 4.4
    result["figures_adjusted_to_5_8_in"] = result["figures_adjusted"]
    return result


def main(argv: Any = None) -> int:
    parser = argparse.ArgumentParser(
        description="Unify embedded figure widths to 5.8 in across the English Word report.")
    parser.add_argument("--docx", required=True)
    parser.add_argument("--width-in", type=float, default=TARGET_FIG_WIDTH_INCHES)
    args = parser.parse_args(argv)
    print(json.dumps(enforce_uniform_figure_width_docx(
        Path(args.docx), target_width_in=args.width_in), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
