# -*- coding: utf-8 -*-
"""HXL v1.01 clean submission bundler and manifest auditor.

Collects the v1.01 English Word report, every 300 DPI figure and the clean v1.01
VISSIM models into a single professor-ready folder while excluding ``*.mer``,
``*.hst``, ``*.bak``, ``*.pyc`` and ``__pycache__``. The folder is then audited
against the Chang'an University course-design constraints and a manifest is written
next to the deliverables so the package can be verified without opening Word.

The bundled report additionally passes :mod:`submission_v101.ooxml_strict_gate`: a
``.docx`` whose ZIP container carries Windows backslash entries or directory-only
entries is repaired by a POSIX re-zip before the manifest is sealed, and the declared
academic defect signatures (missing minus sign, code enumerations, scenario identifiers,
boolean literals, British spellings) are blocking.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from submission_v101 import ooxml_strict_gate as ooxml_gate

EXCLUDED_SUFFIXES = (".mer", ".hst", ".bak", ".pyc", ".tmp")
EXCLUDED_DIR_NAMES = ("__pycache__", ".ipynb_checkpoints")
FORBIDDEN_LEAKS = (
    r"\bPhase\s*[5-9]\b",
    r"\bPhase\s*10\b",
    r"%%",
    r"Save-?As",
    r"title\s+gate",
)
PENDING_FIGURE_MARKER = "Real_Sim_Pending"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_v101_submission_bundle(
    docx_path: Path,
    figure_dirs: Optional[Sequence[Path]],
    vissim_models_dir: Optional[Path],
    bundle_dir: Path,
    target_figure_width_in: float = 5.8,
    expected_figures: Optional[int] = 13,
    expected_inline_figures: Optional[int] = 13,
    expected_models: Optional[int] = 2,
    min_words: int = 4000,
    strict_academic: bool = True,
) -> Dict[str, Any]:
    """Copy the v1.01 deliverables into ``bundle_dir``, then audit the result."""
    from docx import Document

    docx_path = Path(docx_path)
    bundle_dir = Path(bundle_dir)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    dst_docx = bundle_dir / docx_path.name
    shutil.copy2(str(docx_path), str(dst_docx))

    # Permanent OOXML gate: a dirty ZIP container is self-healed by a POSIX re-zip, so the
    # package can never ship the Windows backslash entries that make Word report corruption.
    ooxml = ooxml_gate.audit_submission_report(dst_docx, strict_academic=strict_academic)

    copied_figs: List[str] = []
    fig_out = bundle_dir / "figures_300dpi"
    if figure_dirs:
        fig_out.mkdir(parents=True, exist_ok=True)
        seen = set()
        for directory in figure_dirs:
            directory = Path(directory)
            if not directory.exists():
                continue
            for fp in sorted(directory.glob("*.png")):
                if PENDING_FIGURE_MARKER in fp.name or fp.name in seen:
                    continue
                shutil.copy2(str(fp), str(fig_out / fp.name))
                copied_figs.append(fp.name)
                seen.add(fp.name)

    copied_models: List[str] = []
    if vissim_models_dir and Path(vissim_models_dir).exists():
        mod_out = bundle_dir / "vissim_models_v1.01"
        mod_out.mkdir(parents=True, exist_ok=True)
        for fp in sorted(Path(vissim_models_dir).glob("*.inpx")):
            shutil.copy2(str(fp), str(mod_out / fp.name))
            copied_models.append(fp.name)

    container = ooxml["container"]
    if container["audit"].get("docx_open_error"):
        raise ValueError("bundled report cannot be opened: %s"
                         % container["audit"]["docx_open_error"])

    doc = Document(str(dst_docx))
    paragraph_text = [p.text for p in doc.paragraphs]
    full_text = "\n".join(paragraph_text)
    table_text = "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    word_count = sum(len(t.split()) for t in paragraph_text)
    size_mb = round(dst_docx.stat().st_size / (1024.0 * 1024.0), 3)
    leaks = [pat for pat in FORBIDDEN_LEAKS if re.search(pat, full_text, re.IGNORECASE)]
    widths = sorted({round(float(s.width) / 914400.0, 3) for s in doc.inline_shapes})
    off_width = [w for w in widths if abs(w - target_figure_width_in) > 0.02]

    excluded_found = [
        str(p.relative_to(bundle_dir))
        for p in sorted(bundle_dir.rglob("*"))
        if p.is_file() and (p.suffix.lower() in EXCLUDED_SUFFIXES
                            or any(part in EXCLUDED_DIR_NAMES for part in p.parts))
    ]

    issues: List[str] = []
    if word_count < min_words:
        issues.append("word_count_below_%d (%d)" % (min_words, word_count))
    if size_mb >= 4.4:
        issues.append("size_exceeds_4_4_mb (%.3f)" % size_mb)
    if leaks:
        issues.append("leaks_found: %s" % ", ".join(leaks))
    if excluded_found:
        issues.append("excluded_files_found: %s" % ", ".join(excluded_found))
    if off_width:
        issues.append("figure_width_not_%.3fin: %s" % (target_figure_width_in, off_width))
    if expected_figures is not None:
        if len(copied_figs) != expected_figures:
            issues.append("bundled_figure_count_%d" % len(copied_figs))
    if expected_inline_figures is not None and len(doc.inline_shapes) != expected_inline_figures:
        issues.append("inline_figure_count_%d" % len(doc.inline_shapes))
    if expected_models is not None and len(copied_models) != expected_models:
        issues.append("bundled_model_count_%d" % len(copied_models))
    issues.extend(ooxml["issues"])

    audit = container["audit"]
    academic = ooxml["academic"] or {}
    layout = ooxml.get("layout") or {}
    manifest = {
        "version": "v1.01",
        "passed": len(issues) == 0,
        "ooxml_strict_passed": bool(ooxml["passed"]),
        "bundle_dir": str(bundle_dir),
        "report": {
            "filename": dst_docx.name,
            "sha256": _sha256(dst_docx),
            "word_count": word_count,
            "size_mb": size_mb,
            "table_count": len(doc.tables),
            "inline_figures": len(doc.inline_shapes),
            "figure_widths_in": widths,
            "has_section_4_2_1": any(t.startswith("4.2.1") for t in paragraph_text),
            "table_words": len(table_text.split()),
            "total_words": word_count + len(table_text.split()),
        },
        "ooxml": {
            "strict_passed": bool(container["passed"]),
            "academic_passed": bool(academic.get("passed", True)),
            "detection": audit.get("detection"),
            "entry_count": audit.get("entry_count"),
            "backslash_entries": audit.get("backslash_entries", []),
            "dir_entries": audit.get("dir_entries", []),
            "duplicate_entries": audit.get("duplicate_entries", []),
            "missing_parts": audit.get("missing_parts", []),
            "xml_errors": audit.get("xml_errors", []),
            "missing_embeds": audit.get("missing_embeds", []),
            "dangling_overrides": audit.get("dangling_overrides", []),
            "untyped_parts": audit.get("untyped_parts", []),
            "dangling_rel_targets": audit.get("dangling_rel_targets", []),
            "testzip_bad": audit.get("testzip_bad"),
            "repair_applied": bool(container["repair_applied"]),
            "repair": container["repair"],
            "academic_defects": academic.get("defects", []),
            "minus_sign_present": academic.get("minus_sign_present"),
        },
        "layout": {
            "passed": bool(layout.get("passed", True)),
            "table_count": layout.get("table_count"),
            "table_rows": layout.get("table_rows"),
            "splittable_rows": layout.get("splittable_rows"),
            "headers_not_repeating": layout.get("headers_not_repeating"),
            "headings_not_pinned": layout.get("headings_not_pinned"),
            "figures_in_section6": layout.get("figures_in_section6"),
            "caption_count": layout.get("caption_count"),
            "captions": layout.get("captions", []),
            "stale_cycle_mentions": layout.get("stale_cycle_mentions", []),
            "defects": layout.get("defects", []),
        },
        "figure_sha256": {name: _sha256(fig_out / name) for name in copied_figs},
        "copied_figures_count": len(copied_figs),
        "copied_figures": copied_figs,
        "copied_models_count": len(copied_models),
        "copied_models": copied_models,
        "excluded_files_found": excluded_found,
        "leak_patterns_checked": list(FORBIDDEN_LEAKS),
        "issues": issues,
    }
    (bundle_dir / "submission_manifest_v1.01.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build the clean v1.01 submission bundle.")
    parser.add_argument("--docx", type=str, required=True)
    parser.add_argument("--figures-dir", nargs="*", default=[])
    parser.add_argument("--vissim-models-dir", type=str)
    parser.add_argument("--bundle-dir", type=str, required=True)
    args = parser.parse_args(argv)

    res = build_v101_submission_bundle(
        Path(args.docx),
        [Path(p) for p in args.figures_dir],
        Path(args.vissim_models_dir) if args.vissim_models_dir else None,
        Path(args.bundle_dir),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
