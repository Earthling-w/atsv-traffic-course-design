# -*- coding: utf-8 -*-
"""
presets/python/preset_chd_report_preflight.py (Python 3.8+)
ATSV v1.05 Preset: Chang'an University English Academic Report Pre-Submission Inspector.

Validates:
1. DOCX exists and size <= 4.4 MB.
2. Zero Windows backslash OOXML entry paths (POSIX gate).
3. Embedded media count vs figures directory file count consistency.
4. Zero restricted closure wording inside word/document.xml.

Usage:
  run_atsv.cmd presets/python/preset_chd_report_preflight.py --docx output/0662-DemoStudent-TransCAD-Report.docx --figures-dir charts_300dpi
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

RESTRICTED_CODEPOINTS = (
    (23436, 32467),
    (26368, 32456),
    (25910, 23614),
    (32456, 31295),
)


def _zip_names_raw(docx_path: Path) -> List[str]:
    """
    Byte-level entry names, shared with core/prevention_guard.py.

    zipfile normalises os.sep to "/" on Windows, so namelist() can never reveal a
    backslash entry -- the very defect this gate exists to catch. Reuse the guard's
    central-directory reader when the repo root is importable, and fall back to a
    local copy of the same parse so the preset still runs from any directory.
    """
    here = Path(__file__).resolve()
    for cand in (here.parent.parent.parent, Path.cwd()):
        if (cand / "core" / "prevention_guard.py").is_file():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            from core.prevention_guard import zip_entry_names_raw
            return zip_entry_names_raw(docx_path)
    raw = docx_path.read_bytes()
    names: List[str] = []
    pos = 0
    while True:
        idx = raw.find(b"PK\x01\x02", pos)
        if idx < 0 or idx + 46 > len(raw):
            break
        n_len = int.from_bytes(raw[idx + 28:idx + 30], "little")
        x_len = int.from_bytes(raw[idx + 30:idx + 32], "little")
        c_len = int.from_bytes(raw[idx + 32:idx + 34], "little")
        names.append(raw[idx + 46:idx + 46 + n_len].decode("utf-8", errors="replace"))
        pos = idx + 46 + n_len + x_len + c_len
    return names


def preflight_chd_report(
    docx_path: Path | str,
    figures_dir: Optional[Path | str] = None,
    max_mb: float = 4.4,
) -> Dict[str, Any]:
    dp = Path(docx_path).resolve()
    if not dp.is_file():
        raise FileNotFoundError(f"DOCX report not found: {dp}")

    errors: List[str] = []
    size_mb = round(dp.stat().st_size / (1024.0 * 1024.0), 3)
    if size_mb > max_mb:
        errors.append(f"DOCX size {size_mb} MB exceeds ceiling {max_mb} MB")

    names = _zip_names_raw(dp)
    backslashes = [n for n in names if "\\" in n]
    if backslashes:
        errors.append(f"POSIX OOXML violation: {len(backslashes)} backslash entries")
    with zipfile.ZipFile(dp, "r") as zf:
        stored = zf.namelist()
        media = [n for n in stored if n.startswith("word/media/") and not n.endswith("/")]
        doc_xml = ""
        if "word/document.xml" in stored:
            doc_xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")

    terms = ["".join(chr(c) for c in seq) for seq in RESTRICTED_CODEPOINTS]
    wording_hits = [t for t in terms if t in doc_xml or t in dp.name]
    if wording_hits:
        errors.append(f"Restricted closure wording detected ({len(wording_hits)} hit(s))")

    dir_fig_count: Optional[int] = None
    if figures_dir:
        fdir = Path(figures_dir).resolve()
        if not fdir.is_dir():
            errors.append(f"Figures directory not found: {fdir}")
        else:
            figs = [
                p for p in fdir.rglob("*")
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff")
            ]
            dir_fig_count = len(figs)
            if dir_fig_count != len(media):
                errors.append(
                    f"Figure count mismatch: DOCX has {len(media)} embedded media, directory has {dir_fig_count}"
                )

    return {
        "ok": len(errors) == 0,
        "docx_path": str(dp),
        "size_mb": size_mb,
        "max_mb": max_mb,
        "posix_backslashes": len(backslashes),
        "embedded_media_count": len(media),
        "figures_dir_count": dir_fig_count,
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV CHD English Academic Report Preflight")
    ap.add_argument("--docx", required=True, help="Path to .docx report")
    ap.add_argument("--figures-dir", default=None, help="Optional figures directory to verify count")
    ap.add_argument("--max-mb", type=float, default=4.4)
    args = ap.parse_args(argv)

    rep = preflight_chd_report(args.docx, figures_dir=args.figures_dir, max_mb=args.max_mb)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
