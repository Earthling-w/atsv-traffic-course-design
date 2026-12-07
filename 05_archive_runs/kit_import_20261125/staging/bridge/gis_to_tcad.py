# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from core.filename_sanitizer import sanitize_dbf_field_name, scan_directory_for_corrupted_files, validate_dbf_field_names


def prepare_gis_for_transcad(shp_dir: Path, field_names: List[str], write_cpg: bool = True) -> Dict[str, Any]:
    """Validate filenames (no U+FFFD), ensure <=10-char ASCII DBF fields, and enforce CP936 .cpg."""
    scan = scan_directory_for_corrupted_files(shp_dir)
    if scan.get("corrupted_count", 0) > 0:
        raise ValueError("Refusing corrupted U+FFFD files: %s" % scan["corrupted"][:5])

    field_check = validate_dbf_field_names(field_names)
    mapping: Dict[str, str] = {}
    used: List[str] = []
    for f in field_names:
        safe = sanitize_dbf_field_name(f, used)
        used.append(safe)
        mapping[f] = safe

    cpg_written: List[str] = []
    if write_cpg and Path(shp_dir).exists():
        for shp in Path(shp_dir).glob("*.shp"):
            cpg = shp.with_suffix(".cpg")
            if not cpg.exists():
                cpg.write_text("CP936", encoding="ascii")
                cpg_written.append(str(cpg))

    return {
        "shp_dir": str(shp_dir),
        "filename_clean": True,
        "field_check": field_check,
        "field_mapping": mapping,
        "cpg_written": cpg_written,
    }
