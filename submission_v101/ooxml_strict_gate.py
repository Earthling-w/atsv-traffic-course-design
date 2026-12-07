# -*- coding: utf-8 -*-
"""Permanent OOXML container gate and academic-table signature gate for v1.01.

Why this module exists
----------------------
The v1.01 report was rejected by strict OOXML consumers (Word Online, macOS Word, the
cloud preview chain) because the ``.docx`` ZIP container carried Windows backslash
entries such as ``word\\_rels/``, ``word\\media/`` and ``word\\theme/``. Those names are
produced when a package is re-zipped on Windows without converting ``os.sep`` to ``/``,
and they violate ECMA-376 part naming.

A naive gate that inspects ``ZipFile.namelist()`` cannot see the defect on Windows:
CPython rewrites ``os.sep`` to ``/`` inside ``ZipInfo.__init__`` while the central
directory is being read, so the backslashes are silently flattened and the corrupted
package looks clean on the very platform that produced it. The raw name survives in
``ZipInfo.orig_filename``, which is what this module inspects instead. Detection is
therefore platform independent.

Public API
----------
``audit_ooxml_zip_strict(path)``      strict read-only audit of one ``.docx`` container
``repack_ooxml_posix_clean(src, dst)`` byte-preserving POSIX re-zip, directory entries dropped
``ensure_strict_ooxml(path)``         audit, self-heal the container in place, audit again
``audit_academic_content(path)``      declared table/identifier defect signatures
"""

import os
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

VERSION = "v1.01"

#: Parts that every WordprocessingML package must carry.
REQUIRED_PARTS = ("[Content_Types].xml", "_rels/.rels", "word/document.xml")

#: Raw scenario identifiers and code enumerations that must never reach a report.
SCENARIO_ID_PATTERNS = (
    r"__BASE\b",
    r"__OPT\b",
    r"_with_HXL\b",
    r"\b[A-Za-z0-9]+__[A-Za-z0-9]+__[A-Za-z0-9]+\b",
)
CODE_ENUM_PATTERN = r"\b(?:geom_is|attr_XY_is|datum_is)_[A-Za-z0-9_]+"

#: British spellings; the report body is written in US English throughout.
BRITISH_ISE_STEMS = (
    "normalis", "summaris", "optimis", "organis", "recognis", "characteris",
    "utilis", "standardis", "categoris", "realis", "maximis", "minimis",
    "prioritis", "visualis", "initialis", "serialis",
)
BRITISH_WORDS = ("behaviour", "metre", "metres", "favour", "licence",
                 "centre", "colour", "programme", "modelling", "labour")
BRITISH_SPELLING_PATTERN = (
    r"\b(?:%s)(?:e|ed|es|ing|ation|ations|able)\b|\b(?:%s)\w*\b"
    % ("|".join(BRITISH_ISE_STEMS), "|".join(BRITISH_WORDS))
)

BOOL_LITERALS = ("True", "False")
MINUS = "\u2212"

#: The twelve section-6 figures are numbered 6.1-6.12; the caption text itself lives in
#: :mod:`submission_v101.hxl_v101_layout_polish`, this tuple only pins the sequence.
EXPECTED_FIGURE_LABELS = tuple("Figure 6.%d." % n for n in range(1, 13))


def _raw_name(info: zipfile.ZipInfo) -> str:
    """Return the entry name exactly as stored in the ZIP central directory."""
    return getattr(info, "orig_filename", info.filename)


CONTENT_TYPES_NS = "{http://schemas.openxmlformats.org/package/2006/content-types}"
REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _content_type_defects(archive: zipfile.ZipFile, names) -> "tuple":
    """Return (overrides pointing at absent parts, parts carrying no content type)."""
    dangling: List[str] = []
    untyped: List[str] = []
    if "[Content_Types].xml" not in names:
        return dangling, untyped
    try:
        root = ET.fromstring(archive.read("[Content_Types].xml"))
    except Exception:
        return dangling, untyped

    defaults = {element.get("Extension", "").lower()
                for element in root.findall(CONTENT_TYPES_NS + "Default")}
    overrides = {element.get("PartName", "") for element in root.findall(CONTENT_TYPES_NS + "Override")}

    for part_name in sorted(overrides):
        if part_name.lstrip("/") not in names:
            dangling.append(part_name)

    for name in sorted(names):
        if name == "[Content_Types].xml" or name.endswith("/"):
            continue
        if "/" + name in overrides:
            continue
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if extension not in defaults:
            untyped.append(name)
    return dangling, untyped


def _dangling_rel_targets(archive: zipfile.ZipFile, names) -> List[str]:
    """Return relationship targets that resolve to a part the package does not carry."""
    dangling: List[str] = []
    for rels_name in sorted(name for name in names if name.endswith(".rels")):
        try:
            root = ET.fromstring(archive.read(rels_name))
        except Exception:
            continue
        base = posixpath.dirname(posixpath.dirname(rels_name))
        for element in root.findall(REL_NS + "Relationship"):
            if (element.get("TargetMode") or "").lower() == "external":
                continue
            target = element.get("Target") or ""
            if not target or target.startswith("#"):
                continue
            resolved = posixpath.normpath(posixpath.join(base, target)).lstrip("/")
            if resolved not in names:
                dangling.append("%s -> %s" % (rels_name, target))
    return dangling


def audit_ooxml_zip_strict(docx_path) -> Dict[str, Any]:
    """Audit a ``.docx`` container against ECMA-376 part-naming and relationship rules.

    The audit is read-only and never rewrites the file. It reports container hygiene
    (backslashes, directory-only entries, duplicates), integrity (CRC), XML well-
    formedness, dangling ``r:embed``/``r:link`` targets and python-docx loadability.
    """
    docx_path = Path(docx_path)
    report: Dict[str, Any] = {
        "docx": str(docx_path),
        "passed": False,
        "detection": "zipinfo.orig_filename",
        "opens": False,
        "entry_count": 0,
        "testzip_bad": None,
        "backslash_entries": [],
        "dir_entries": [],
        "duplicate_entries": [],
        "missing_parts": [],
        "xml_errors": [],
        "missing_embeds": [],
        "dangling_overrides": [],
        "untyped_parts": [],
        "dangling_rel_targets": [],
        "size_mb": round(docx_path.stat().st_size / 1048576.0, 3) if docx_path.exists() else 0.0,
    }

    try:
        handle = zipfile.ZipFile(str(docx_path), "r")
    except Exception as exc:  # corrupt or non-zip payload
        report["open_error"] = "%s: %s" % (type(exc).__name__, exc)
        return report

    with handle as archive:
        report["opens"] = True
        try:
            report["testzip_bad"] = archive.testzip()
        except Exception as exc:
            report["testzip_bad"] = "error: %s" % exc

        infos = archive.infolist()
        report["entry_count"] = len(infos)
        seen = set()
        for info in infos:
            raw = _raw_name(info)
            if "\\" in raw:
                report["backslash_entries"].append(raw)
            if info.is_dir() or raw.endswith("/"):
                report["dir_entries"].append(raw)
            folded = raw.replace("\\", "/")
            if folded in seen:
                report["duplicate_entries"].append(raw)
            seen.add(folded)

        names = {info.filename for info in infos}
        report["missing_parts"] = [part for part in REQUIRED_PARTS if part not in names]

        for info in infos:
            name = info.filename
            if info.is_dir() or not name.endswith((".xml", ".rels")):
                continue
            try:
                ET.fromstring(archive.read(info))
            except Exception as exc:
                report["xml_errors"].append("%s: %s" % (name, exc))

        if "word/document.xml" in names and "word/_rels/document.xml.rels" in names:
            document_xml = archive.read("word/document.xml").decode("utf-8", "replace")
            rels_xml = archive.read("word/_rels/document.xml.rels").decode("utf-8", "replace")
            rel_ids = set(re.findall(r'\bId="([^"]+)"', rels_xml))
            for attribute in ("r:embed", "r:link"):
                targets = set(re.findall(attribute + r'="([^"]+)"', document_xml))
                for target in sorted(targets - rel_ids):
                    report["missing_embeds"].append("%s=%s" % (attribute, target))

        report["dangling_overrides"], report["untyped_parts"] = _content_type_defects(archive, names)
        report["dangling_rel_targets"] = _dangling_rel_targets(archive, names)

    try:
        from docx import Document
        document = Document(str(docx_path))
        report["paragraphs"] = len(document.paragraphs)
        report["tables"] = len(document.tables)
        report["inline_shapes"] = len(document.inline_shapes)
    except Exception as exc:
        report["docx_open_error"] = "%s: %s" % (type(exc).__name__, exc)

    report["passed"] = bool(
        report["opens"]
        and report["testzip_bad"] is None
        and not report["backslash_entries"]
        and not report["dir_entries"]
        and not report["duplicate_entries"]
        and not report["missing_parts"]
        and not report["xml_errors"]
        and not report["missing_embeds"]
        and not report["dangling_overrides"]
        and not report["untyped_parts"]
        and not report["dangling_rel_targets"]
        and "docx_open_error" not in report
    )
    return report


def repack_ooxml_posix_clean(src_docx, dst_docx) -> Dict[str, Any]:
    """Re-zip ``src_docx`` with POSIX part names, dropping directory-only entries.

    Part payloads are copied byte for byte, so a package repaired here differs from its
    source only in the ZIP container itself and never in document content.
    """
    src_docx = Path(src_docx)
    dst_docx = Path(dst_docx)
    dst_docx.parent.mkdir(parents=True, exist_ok=True)

    written = 0
    dropped_dirs = 0
    normalized = 0
    renamed: List[str] = []

    with zipfile.ZipFile(str(src_docx), "r") as zin, \
            zipfile.ZipFile(str(dst_docx), "w", zipfile.ZIP_DEFLATED) as zout:
        seen = set()
        for info in zin.infolist():
            raw = _raw_name(info)
            posix = raw.replace("\\", "/").lstrip("/")
            if "\\" in raw:
                normalized += 1
                renamed.append(raw)
            if info.is_dir() or posix.endswith("/") or not posix:
                dropped_dirs += 1
                continue
            if posix in seen:
                continue
            seen.add(posix)
            entry = zipfile.ZipInfo(posix, date_time=info.date_time)
            entry.compress_type = info.compress_type
            entry.external_attr = info.external_attr
            entry.internal_attr = info.internal_attr
            entry.create_system = info.create_system
            zout.writestr(entry, zin.read(info))
            written += 1

    return {
        "written_parts": written,
        "dropped_dir_entries": dropped_dirs,
        "normalized_backslash_entries": normalized,
        "renamed_entries": renamed,
    }


def ensure_strict_ooxml(docx_path) -> Dict[str, Any]:
    """Audit ``docx_path``; if only the ZIP container is dirty, self-heal it in place.

    A container that carries backslash names, directory-only entries or duplicate part
    names is repaired by a POSIX re-zip and audited again. Any defect that a re-zip
    cannot fix (malformed XML, dangling image relationship, missing mandatory part,
    broken CRC) is left in place and stays blocking.
    """
    docx_path = Path(docx_path)
    before = audit_ooxml_zip_strict(docx_path)
    outcome: Dict[str, Any] = {
        "docx": str(docx_path),
        "passed": before["passed"],
        "repair_applied": False,
        "repair": None,
        "audit_before": before,
        "audit": before,
    }

    container_dirty = bool(before["backslash_entries"] or before["dir_entries"]
                           or before["duplicate_entries"])
    repairable = bool(before["opens"] and before["testzip_bad"] is None
                      and not before["xml_errors"] and not before["missing_embeds"]
                      and not before["missing_parts"] and not before["dangling_overrides"]
                      and not before["untyped_parts"] and not before["dangling_rel_targets"]
                      and "docx_open_error" not in before)
    if container_dirty and repairable:
        staging = docx_path.with_name(docx_path.name + ".repack.tmp")
        repair = repack_ooxml_posix_clean(docx_path, staging)
        os.replace(str(staging), str(docx_path))
        after = audit_ooxml_zip_strict(docx_path)
        outcome.update({
            "passed": after["passed"],
            "repair_applied": True,
            "repair": repair,
            "audit": after,
        })
    return outcome


def audit_academic_content(docx_path) -> Dict[str, Any]:
    """Detect the declared v1.01 academic defects in tables and body paragraphs.

    Blocking defects reproduce the signatures that reached the submitted report:
    a missing Unicode minus on a reduction, raw code enumerations, internal scenario
    identifiers, Python boolean literals inside a table, and British spellings inside an
    otherwise US-English body.
    """
    from docx import Document

    document = Document(str(Path(docx_path)))
    defects: List[Dict[str, str]] = []

    def _scan(where: str, text: str) -> None:
        stripped = text.strip()
        if not stripped:
            return
        for pattern in SCENARIO_ID_PATTERNS:
            hit = re.search(pattern, stripped)
            if hit:
                defects.append({"code": "SCENARIO_ID_RESIDUE", "where": where,
                                "detail": hit.group(0)})
                break
        hit = re.search(CODE_ENUM_PATTERN, stripped)
        if hit:
            defects.append({"code": "CODE_ENUM_RESIDUE", "where": where,
                            "detail": hit.group(0)})
        for hit in re.finditer(BRITISH_SPELLING_PATTERN, stripped, re.IGNORECASE):
            defects.append({"code": "BRITISH_SPELLING_RESIDUE", "where": where,
                            "detail": hit.group(0)})

    for t_index, table in enumerate(document.tables):
        for r_index, row in enumerate(table.rows):
            cells = [cell.text for cell in row.cells]
            for text in cells:
                if text.strip() in BOOL_LITERALS:
                    defects.append({"code": "BOOL_LITERAL_RESIDUE",
                                    "where": "table %d row %d" % (t_index, r_index),
                                    "detail": text.strip()})
            if any("Synchro 11 HCM 6th control delay" in text for text in cells):
                for text in cells:
                    if re.match(r"^\+?\d+(?:\.\d+)?%$", text.strip()):
                        defects.append({
                            "code": "MINUS_SIGN_MISSING",
                            "where": "table %d row %d" % (t_index, r_index),
                            "detail": text.strip()})
            for c_index, text in enumerate(cells):
                _scan("table %d row %d cell %d" % (t_index, r_index, c_index), text)

    for p_index, paragraph in enumerate(document.paragraphs):
        _scan("paragraph %d" % p_index, paragraph.text)

    return {
        "docx": str(Path(docx_path)),
        "passed": not defects,
        "defects": defects,
        "defect_codes": sorted({item["code"] for item in defects}),
        "table_count": len(document.tables),
        "paragraph_count": len(document.paragraphs),
        "minus_sign_present": any(MINUS + "87.3%" in cell.text
                                  for table in document.tables
                                  for row in table.rows for cell in row.cells),
    }


def audit_layout_hygiene(docx_path) -> Dict[str, Any]:
    """Detect the layout defects a page-level review found on the rendered report.

    Blocking signatures: a table row that a page break may bisect, a table whose header
    does not repeat when it spans pages, a section-6 figure without its numbered caption,
    a caption that may drift away from its figure, a heading left stranded at a page
    foot, a caption whose typography departs from the frozen academic convention, and a
    stale ``100 s`` optimized cycle left over from the superseded signal plan.
    """
    from docx import Document
    from docx.oxml.ns import qn

    document = Document(str(Path(docx_path)))
    defects: List[Dict[str, str]] = []
    drawing_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"

    unpinned_rows = 0
    headers_missing = 0
    for t_index, table in enumerate(document.tables):
        for r_index, row in enumerate(table.rows):
            properties = row._tr.trPr
            pinned = properties is not None and properties.find(qn("w:cantSplit")) is not None
            if not pinned:
                unpinned_rows += 1
                defects.append({"code": "TABLE_ROW_SPLITTABLE",
                                "where": "table %d row %d" % (t_index, r_index),
                                "detail": "row may be bisected by a page break"})
            repeating = (properties is not None
                         and properties.find(qn("w:tblHeader")) is not None)
            if r_index == 0 and not repeating:
                headers_missing += 1
                defects.append({"code": "TABLE_HEADER_NOT_REPEATING",
                                "where": "table %d row 0" % t_index,
                                "detail": "header row will not repeat across pages"})

    inside = False
    saw_section6 = False
    image_index = 0
    captions: List[str] = []
    unpinned_headings = 0
    for p_index, paragraph in enumerate(document.paragraphs):
        text = paragraph.text.strip()
        style = paragraph.style.name

        if style.startswith("Heading") and not paragraph.paragraph_format.keep_with_next:
            unpinned_headings += 1
            defects.append({"code": "HEADING_NOT_PINNED",
                            "where": "paragraph %d" % p_index,
                            "detail": text[:60]})

        if text.startswith("6. Publication-Grade"):
            inside = True
            saw_section6 = True
            continue
        if inside and text.startswith("Appendix A"):
            inside = False
        if not inside:
            continue

        if paragraph._element.findall(".//" + drawing_ns):
            image_index += 1
            if not paragraph.paragraph_format.keep_with_next:
                defects.append({"code": "FIGURE_NOT_PINNED_TO_CAPTION",
                                "where": "paragraph %d" % p_index,
                                "detail": "figure can drift away from its caption"})
            following = paragraph._element.getnext()
            following_text = ""
            if following is not None and following.tag.endswith("}p"):
                following_text = "".join(node.text or ""
                                         for node in following.iter()
                                         if node.tag.endswith("}t")).strip()
            if not following_text.startswith("Figure 6."):
                defects.append({"code": "FIGURE_CAPTION_MISSING",
                                "where": "paragraph %d" % p_index,
                                "detail": "expected Figure 6.%d here" % image_index})
            continue

        if text.startswith("Figure 6."):
            captions.append(text)
            runs = [run for run in paragraph.runs if run.text.strip()]
            sized = round(runs[0].font.size.pt, 1) if (runs and runs[0].font.size) else None
            if (sized != 10.5 or not runs[0].italic
                    or (runs[0].font.name or "") != "Times New Roman"
                    or paragraph.alignment != 1):
                defects.append({"code": "FIGURE_CAPTION_FORMAT",
                                "where": "paragraph %d" % p_index,
                                "detail": "expected centered TNR 10.5 pt italic"})

    expected = list(EXPECTED_FIGURE_LABELS)
    inline_images = len(document.inline_shapes)
    if not saw_section6 and inline_images >= len(expected):
        defects.append({"code": "SECTION6_HEADING_MISSING", "where": "chapter 6",
                        "detail": "%d figures but no '6. Publication-Grade' heading"
                                  % inline_images})
    if saw_section6:
        seen = [item.split(" ")[0] + " " + item.split(" ")[1] for item in captions]
        if seen != expected:
            defects.append({"code": "FIGURE_CAPTION_SEQUENCE",
                            "where": "chapter 6",
                            "detail": "found %s, expected 6.1-6.%d"
                                      % (",".join(s.rstrip(".") for s in seen) or "none",
                                         len(expected))})
        if image_index != len(expected):
            defects.append({"code": "FIGURE_COUNT_IN_SECTION6",
                            "where": "chapter 6",
                            "detail": "%d figures, expected %d" % (image_index, len(expected))})

    blob = "\n".join(paragraph.text for paragraph in document.paragraphs)
    stale_cycle = sorted(set(re.findall(r"\b100(?:-|\s)?s(?:econd)?s?\b", blob)))
    for token in stale_cycle:
        defects.append({"code": "STALE_CYCLE_NOTE", "where": "body text",
                        "detail": "%s (superseded plan; use 130-150 s)" % token})

    return {
        "docx": str(Path(docx_path)),
        "passed": not defects,
        "defects": defects,
        "defect_codes": sorted({item["code"] for item in defects}),
        "table_count": len(document.tables),
        "table_rows": sum(len(table.rows) for table in document.tables),
        "splittable_rows": unpinned_rows,
        "headers_not_repeating": headers_missing,
        "headings_not_pinned": unpinned_headings,
        "figures_in_section6": image_index,
        "captions": captions,
        "caption_count": len(captions),
        "stale_cycle_mentions": stale_cycle,
        "paragraph_count": len(document.paragraphs),
    }


def audit_submission_report(docx_path, strict_academic: bool = True,
                            strict_layout: bool = True) -> Dict[str, Any]:
    """Convenience wrapper: container gate + academic gate + layout gate, one verdict."""
    container = ensure_strict_ooxml(docx_path)
    academic = audit_academic_content(docx_path) if strict_academic else None
    layout = audit_layout_hygiene(docx_path) if strict_layout else None
    issues: List[str] = []
    if not container["passed"]:
        audit = container["audit"]
        for key in ("backslash_entries", "dir_entries", "duplicate_entries",
                    "missing_parts", "xml_errors", "missing_embeds",
                    "dangling_overrides", "untyped_parts", "dangling_rel_targets"):
            if audit.get(key):
                issues.append("%s: %s" % (key, "; ".join(str(v) for v in audit[key])))
        if audit.get("open_error"):
            issues.append("open_error: %s" % audit["open_error"])
        if audit.get("docx_open_error"):
            issues.append("docx_open_error: %s" % audit["docx_open_error"])
        if audit.get("testzip_bad"):
            issues.append("crc_error: %s" % audit["testzip_bad"])
    if academic is not None and not academic["passed"]:
        for item in academic["defects"]:
            issues.append("academic_%s@%s: %s" % (item["code"], item["where"], item["detail"]))
    if layout is not None and not layout["passed"]:
        for item in layout["defects"]:
            issues.append("layout_%s@%s: %s" % (item["code"], item["where"], item["detail"]))
    return {
        "docx": str(Path(docx_path)),
        "passed": not issues,
        "issues": issues,
        "container": container,
        "academic": academic,
        "layout": layout,
    }
