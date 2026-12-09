# -*- coding: utf-8 -*-
"""
ATSV v1.36 ArcGIS Export Classifier & Non-Destructive Sync (Python 3.8.10 compatible).
Fixes P-03, P-04, P-06, P-09 (S0-09 device-path bypass), P-12, and N-02/N-08 residuals.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from PIL import Image  # type: ignore
except Exception:
    Image = None  # type: ignore

LEDGER_NAME = ".atsv_managed_files.json"
LEDGER_BACKUP_NAME = ".atsv_managed_files.bak.json"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


def _is_blank_path(val: Any) -> bool:
    if not isinstance(val, (str, Path)):
        return True
    return str(val).strip() == ""


def _strip_win_device_prefix(raw: str) -> str:
    """Strip Windows extended-length device prefixes (\\\\?\\, //?/, \\\\?\\UNC\\)."""
    s = str(raw).strip()
    if s.startswith("\\\\?\\UNC\\") or s.startswith("//?/UNC/"):
        return "\\\\" + s[8:]
    if s.startswith("\\\\?\\") or s.startswith("//?/"):
        return s[4:]
    return s


def canonical_path_str_v136(p: Any) -> str:
    """Canonicalize path across Windows \\\\?\\ prefixes, symlinks, slashes, and case."""
    cleaned = _strip_win_device_prefix(str(p))
    # Normalize slashes for cross-platform safety
    real = os.path.realpath(os.path.abspath(cleaned))
    return os.path.normcase(os.path.normpath(real))


def _is_fs_root(p: Path) -> bool:
    try:
        resolved = p.resolve()
        return resolved == resolved.parent
    except Exception:
        return False


def paths_overlap_v136(a: Any, b: Any) -> bool:
    """
    P-09 / S0-09 hardened overlap detector.
    Returns True if a == b, a is parent of b, b is parent of a, or samefile.
    Immune to Windows \\\\?\\ extended-length prefix and case/slash variations.
    """
    ca = canonical_path_str_v136(a)
    cb = canonical_path_str_v136(b)
    if ca == cb:
        return True
    try:
        if os.path.exists(ca) and os.path.exists(cb):
            if os.path.samefile(ca, cb):
                return True
    except Exception:
        pass
    try:
        common = os.path.commonpath([ca, cb])
        if common == ca or common == cb:
            return True
    except ValueError:
        # Different drives on Windows -> no overlap
        return False
    return False


def _read_ledger(dest_dir: Path) -> Tuple[Optional[Set[str]], bool]:
    """
    Read managed filenames from primary ledger or backup ledger.
    Returns (set_of_names_or_None_if_missing, corrupt_flag).
    """
    for fname in (LEDGER_NAME, LEDGER_BACKUP_NAME):
        lp = dest_dir / fname
        if lp.exists() and lp.is_file():
            try:
                data = json.loads(lp.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("managed_files"), list):
                    return set(str(x) for x in data["managed_files"]), False
                return None, True
            except Exception:
                return None, True
    return None, False


def _write_ledger(dest_dir: Path, managed_names: List[str]) -> None:
    payload = json.dumps(
        {"schema_version": "1.36", "managed_files": sorted(set(managed_names))},
        ensure_ascii=False,
        indent=2,
    )
    for fname in (LEDGER_NAME, LEDGER_BACKUP_NAME):
        lp = dest_dir / fname
        with open(str(lp), "w", encoding="utf-8", newline="\n") as f:
            f.write(payload)


def _classify_image(img_path: Path) -> Tuple[str, Dict[str, Any]]:
    """
    Classify an ArcGIS export image into 'publication', 'evidence', or 'rejected'.
    Enforces aspect <= 1.75 on BOTH DPI-present and DPI-absent branches (S1-20).
    """
    if Image is None:
        return "rejected", {"reason": "pillow_unavailable"}
    try:
        with Image.open(str(img_path)) as im:
            w, h = im.size
            dpi_info = im.info.get("dpi")
            dpi_x = float(dpi_info[0]) if isinstance(dpi_info, (tuple, list)) and len(dpi_info) >= 2 else None
    except Exception as exc:
        return "rejected", {"reason": "unreadable_image", "detail": str(exc)}

    if w <= 0 or h <= 0:
        return "rejected", {"reason": "zero_dimensions"}

    aspect = max(float(w) / float(h), float(h) / float(w))
    meta = {"width": w, "height": h, "dpi": dpi_x, "aspect": round(aspect, 4)}

    # S1-20: enforce aspect <= 1.75 universally
    if aspect > 1.75:
        return "evidence", meta

    if dpi_x is not None:
        if dpi_x >= 299.5 and w >= 2400 and h >= 1800:
            return "publication", meta
        if dpi_x >= 299.5 and w >= 1800 and h >= 2400 and (w * h) >= (2400 * 1800):
            return "publication", meta
        return "evidence", meta
    else:
        if w >= 2400 and h >= 1800:
            return "publication", meta
        if w >= 1800 and h >= 2400 and (w * h) >= (2400 * 1800):
            return "publication", meta
        return "evidence", meta


def _sync_managed_dir(
    dest_dir: Path,
    target_files: List[Path],
    all_source_image_names: Set[str],
    dry_run: bool,
) -> Tuple[List[str], List[str], Optional[str]]:
    """
    Non-destructively sync target_files into dest_dir while preserving all user files.
    P-03 fix: if both ledgers are missing (not corrupt), stale files whose names match
    current source images (and are not in target_files) are cleaned safely without touching
    any user documents (e.g. week3_report.docx, handnote.txt).
    Returns (removed_stale, preserved_user_files, error_code_or_None).
    """
    target_names = set(p.name for p in target_files)
    removed_stale: List[str] = []
    preserved_user: List[str] = []

    if not dry_run:
        dest_dir.mkdir(parents=True, exist_ok=True)

    prev_managed, ledger_corrupt = _read_ledger(dest_dir) if dest_dir.exists() else (None, False)

    if dest_dir.exists():
        for existing in sorted(dest_dir.iterdir()):
            if not existing.is_file():
                continue
            if existing.name in (LEDGER_NAME, LEDGER_BACKUP_NAME):
                continue
            if existing.name in target_names:
                continue

            is_stale_managed = False
            if ledger_corrupt:
                # Conservative: never delete if ledger is corrupt
                is_stale_managed = False
            elif prev_managed is not None:
                is_stale_managed = existing.name in prev_managed
            else:
                # P-03: ledger lost/moved -> only clean files matching known source image names
                is_stale_managed = existing.name in all_source_image_names

            if is_stale_managed:
                if not dry_run:
                    try:
                        existing.unlink()
                    except OSError:
                        pass
                removed_stale.append(existing.name)
            else:
                preserved_user.append(existing.name)

    if not dry_run:
        for src_file in target_files:
            dst_file = dest_dir / src_file.name
            try:
                if dst_file.exists() and os.path.samefile(str(src_file), str(dst_file)):
                    return removed_stale, preserved_user, "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
            except OSError:
                pass
            shutil.copy2(str(src_file), str(dst_file))
        _write_ledger(dest_dir, sorted(target_names))

    return removed_stale, preserved_user, None


def split_arcgis_exports_v136(
    src_dir: Any,
    pub_dir: Any,
    evidence_dir: Any,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Classify and non-destructively sync ArcGIS exports into publication and evidence dirs.
    """
    # P-06 & P-12: strictly reject empty/whitespace paths before Path('') -> '.'
    if _is_blank_path(src_dir) or _is_blank_path(pub_dir) or _is_blank_path(evidence_dir):
        return {
            "ok": False,
            "error_code": "ATSV-ARC-EMPTY-PATH",
            "counts": {"publication": 0, "evidence": 0, "rejected": 0},
            "removed_stale": [],
            "preserved_user_files": [],
        }

    src = Path(_strip_win_device_prefix(str(src_dir)))
    pub = Path(_strip_win_device_prefix(str(pub_dir)))
    ev = Path(_strip_win_device_prefix(str(evidence_dir)))

    # Reject filesystem root as source/dest
    if _is_fs_root(src) or _is_fs_root(pub) or _is_fs_root(ev):
        return {
            "ok": False,
            "error_code": "ATSV-ARC-ROOT-PATH-FORBIDDEN",
            "counts": {"publication": 0, "evidence": 0, "rejected": 0},
            "removed_stale": [],
            "preserved_user_files": [],
        }

    # P-09 / S0-09: overlap guard across device prefixes, case, and nesting
    if (
        paths_overlap_v136(src_dir, pub_dir)
        or paths_overlap_v136(src_dir, evidence_dir)
        or paths_overlap_v136(pub_dir, evidence_dir)
    ):
        return {
            "ok": False,
            "error_code": "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE",
            "counts": {"publication": 0, "evidence": 0, "rejected": 0},
            "removed_stale": [],
            "preserved_user_files": [],
        }

    # P-04: explicit error codes for missing or empty source dir
    if not src.exists() or not src.is_dir():
        return {
            "ok": False,
            "error_code": "ATSV-ARC-SOURCE-MISSING",
            "counts": {"publication": 0, "evidence": 0, "rejected": 0},
            "removed_stale": [],
            "preserved_user_files": [],
        }

    images = sorted(
        p for p in src.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    )
    if not images:
        return {
            "ok": False,
            "error_code": "ATSV-ARC-SOURCE-EMPTY",
            "counts": {"publication": 0, "evidence": 0, "rejected": 0},
            "removed_stale": [],
            "preserved_user_files": [],
        }

    all_src_names = set(p.name for p in images)
    pub_files: List[Path] = []
    ev_files: List[Path] = []
    rej_files: List[Path] = []

    for img in images:
        bucket, _meta = _classify_image(img)
        if bucket == "publication":
            pub_files.append(img)
        elif bucket == "evidence":
            ev_files.append(img)
        else:
            rej_files.append(img)

    rem_pub, pres_pub, err_pub = _sync_managed_dir(pub, pub_files, all_src_names, dry_run=bool(dry_run))
    if err_pub is not None:
        return {
            "ok": False,
            "error_code": err_pub,
            "counts": {"publication": len(pub_files), "evidence": len(ev_files), "rejected": len(rej_files)},
            "removed_stale": rem_pub,
            "preserved_user_files": pres_pub,
        }

    rem_ev, pres_ev, err_ev = _sync_managed_dir(ev, ev_files, all_src_names, dry_run=bool(dry_run))
    if err_ev is not None:
        return {
            "ok": False,
            "error_code": err_ev,
            "counts": {"publication": len(pub_files), "evidence": len(ev_files), "rejected": len(rej_files)},
            "removed_stale": rem_pub + rem_ev,
            "preserved_user_files": pres_pub + pres_ev,
        }

    ok = len(pub_files) > 0
    return {
        "ok": ok,
        "error_code": None if ok else "ATSV-ARC-NO-PUBLICATION-MAP",
        "counts": {
            "publication": len(pub_files),
            "evidence": len(ev_files),
            "rejected": len(rej_files),
        },
        "removed_stale_publication": rem_pub,
        "removed_stale_evidence": rem_ev,
        "removed_stale": rem_pub + rem_ev,
        "preserved_user_files": sorted(set(pres_pub + pres_ev)),
        "dry_run": bool(dry_run),
    }
