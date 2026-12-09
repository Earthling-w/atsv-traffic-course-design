# -*- coding: utf-8 -*-
"""ATSV v1.30 DOCX visual acceptance renderer (Word COM -> PDF -> per-page PNG).

Usage:
    python scripts/render_docx_pages_v130.py <report.docx> <out_dir>

Produces <out_dir>/<name>.pdf plus page_01.png ... for human / pixel-level layout review
(truncation, orphan headings, table splits). Requires Microsoft Word + PyMuPDF.
"""

from __future__ import annotations

import sys
from pathlib import Path

import fitz
import win32com.client


def render(docx_path: Path, out_dir: Path) -> dict:
    docx_path = Path(docx_path).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = out_dir / (docx_path.stem + ".pdf")

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        doc = word.Documents.Open(str(docx_path), ReadOnly=True, AddToRecentFiles=False)
        doc.ExportAsFixedFormat(str(pdf), 17, False, 0, 0, 0, 0, 0, True, True, 0, True, True, False)
        doc.Close(False)
    finally:
        word.Quit()

    pages = []
    with fitz.open(str(pdf)) as handle:
        for i, page in enumerate(handle):
            target = out_dir / ("page_{:02d}.png".format(i + 1))
            page.get_pixmap(dpi=110).save(str(target))
            pages.append(str(target))
    return {"ok": True, "pdf": str(pdf), "page_count": len(pages), "pages": pages}


def main(argv: list) -> int:
    if len(argv) < 3:
        print("usage: render_docx_pages_v130.py <report.docx> <out_dir>")
        return 2
    res = render(Path(argv[1]), Path(argv[2]))
    print("PDF: {}\nPAGES: {}".format(res["pdf"], res["page_count"]))
    for p in res["pages"]:
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
