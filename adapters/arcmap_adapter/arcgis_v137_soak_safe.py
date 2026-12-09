# -*- coding: utf-8 -*-
"""
ATSV v1.37 ArcGIS Export Sync with Transactional Read-Only Rollback (Q-01 fix).
Python 3.8.10 compatible.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

try:
    from PIL import Image  # type: ignore
except Exception:
    Image = None  # type: ignore

from core.coursework_isolation_guard_v137 import is_protected_coursework_path_v137

LEDGER_NAME = ".atsv_managed_files.json"
LEDGER_BACKUP_NAME = ".atsv_managed_files.bak.json"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


def _is_blank(val: Any) -> bool:
    return (not isinstance(val, (str, Path))) or (str(val).strip() == "")


def _strip_dev(raw: str) -> str:
    s = str(raw).strip()
    if s.startswith("\\\\?\\UNC\\") or s.startswith("//?/UNC/"):
        return "\\\\" + s[8:]
    if s.startswith("\\\\?\\") or s.startswith("//?/"):
        return s[4:]
    return s


def canonical_path_v137(p: Any) -> str:
    return os.path.normcase(os.path.normpath(os.path.realpath(os.path.abspath(_strip_dev(str(p))))))


def _is_fs_root(p: Path) -> bool:
    try:
        r = p.resolve()
        return r == r.parent
    except Exception:
        return False


def paths_overlap_v137(a: Any, b: Any) -> bool:
    ca = canonical_path_v137(a)
    cb = canonical_path_v137(b)
    if ca == cb:
        return True
    try:
        if os.path.exists(ca) and os.path.exists(cb) and os.path.samefile(ca, cb):
            return True
    except Exception:
        pass
    try:
        common = os.path.commonpath([ca, cb])
        return common == ca or common == cb
    except ValueError:
        return False


def _read_ledger(dest_dir: Path) -> Tuple[Optional[Set[str]], bool]:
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
        {"schema_version": "1.37", "managed_files": sorted(set(managed_names))},
        ensure_ascii=False,
        indent=2,
    )
    for fname in (LEDGER_NAME, LEDGER_BACKUP_NAME):
        lp = dest_dir / fname
        with open(str(lp), "w", encoding="utf-8", newline="\n") as f:
            f.write(payload)


def _classify_image(img_path: Path) -> str:
    if Image is None:
        return "rejected"
    try:
        with Image.open(str(img_path)) as im:
            w, h = im.size
            dpi_info = im.info.get("dpi")
            dpi_x = float(dpi_info[0]) if isinstance(dpi_info, (tuple, list)) and len(dpi_info) >= 2 else None
    except Exception:
        return "rejected"
    if w <= 0 or h <= 0:
        return "rejected"
    aspect = max(float(w) / float(h), float(h) / float(w))
    if aspect > 1.75:
        return "evidence"
    if dpi_x is not None:
        if dpi_x >= 299.5 and ((w >= 2400 and h >= 1800) or (w >= 1800 and h >= 2400 and (w * h) >= (2400 * 1800))):
            return "publication"
        return "evidence"
    if (w >= 2400 and h >= 1800) or (w >= 1800 and h >= 2400 and (w * h) >= (2400 * 1800)):
        return "publication"
    return "evidence"


def _sync_managed_dir_v137(
    dest_dir: Path,
    target_files: List[Path],
    all_src_names: Set[str],
    dry_run: bool,
) -> Dict[str, Any]:
    """
    Q-01 transactional sync:
    - If any destination file is read-only or raises PermissionError, rolls back all
      newly written/overwritten files in this directory and returns ATSV-ARC-TARGET-READONLY.
    """
    target_names = set(p.name for p in target_files)
    removed_stale: List[str] = []
    preserved_user: List[str] = []

    if not dry_run:
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
        except PermissionError as exc:
            return {"ok": False, "error_code": "ATSV-ARC-TARGET-READONLY", "detail": str(exc), "rolled_back": True, "removed_stale": [], "preserved_user": []}

    # Q-01 pre-flight check: verify no target file is read-only before mutating anything
    if not dry_run and dest_dir.exists():
        for src_file in target_files:
            dst_file = dest_dir / src_file.name
            if dst_file.exists():
                try:
                    if os.path.samefile(str(src_file), str(dst_file)):
                        return {"ok": False, "error_code": "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE", "detail": str(dst_file), "rolled_back": True, "removed_stale": [], "preserved_user": []}
                except OSError:
                    pass
                if not os.access(str(dst_file), os.W_OK):
                    return {
                        "ok": False,
                        "error_code": "ATSV-ARC-TARGET-READONLY",
                        "detail": "Read-only destination file: %s" % dst_file,
                        "rolled_back": True,
                        "removed_stale": [],
                        "preserved_user": [],
                    }

    prev_managed, ledger_corrupt = _read_ledger(dest_dir) if dest_dir.exists() else (None, False)
    stale_candidates: List[Path] = []
    if dest_dir.exists():
        for existing in sorted(dest_dir.iterdir()):
            if not existing.is_file() or existing.name in (LEDGER_NAME, LEDGER_BACKUP_NAME) or existing.name in target_names:
                continue
            if ledger_corrupt:
                is_stale = False
            elif prev_managed is not None:
                is_stale = existing.name in prev_managed
            else:
                is_stale = existing.name in all_src_names
            if is_stale:
                stale_candidates.append(existing)
            else:
                preserved_user.append(existing.name)

    if dry_run:
        return {
            "ok": True,
            "error_code": None,
            "rolled_back": False,
            "removed_stale": [p.name for p in stale_candidates],
            "preserved_user": preserved_user,
        }

    # Transactional copy with rollback backup for any overwritten files
    created_new: List[Path] = []
    backups: List[Tuple[Path, bytes]] = []
    try:
        for src_file in target_files:
            dst_file = dest_dir / src_file.name
            if dst_file.exists():
                backups.append((dst_file, dst_file.read_bytes()))
            else:
                created_new.append(dst_file)
            shutil.copy2(str(src_file), str(dst_file))

        for stale_p in stale_candidates:
            try:
                stale_p.unlink()
                removed_stale.append(stale_p.name)
            except PermissionError as exc:
                raise exc

        _write_ledger(dest_dir, sorted(target_names))
        return {
            "ok": True,
            "error_code": None,
            "rolled_back": False,
            "removed_stale": removed_stale,
            "preserved_user": preserved_user,
        }
    except PermissionError as exc:
        # Roll back newly created files and restore overwritten backups
        for p in created_new:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        for p, raw in backups:
            try:
                p.write_bytes(raw)
            except OSError:
                pass
        return {
            "ok": False,
            "error_code": "ATSV-ARC-TARGET-READONLY",
            "detail": str(exc),
            "rolled_back": True,
            "removed_stale": [],
            "preserved_user": preserved_user,
        }
    except OSError as exc:
        for p in created_new:
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        for p, raw in backups:
            try:
                p.write_bytes(raw)
            except OSError:
                pass
        return {
            "ok": False,
            "error_code": "ATSV-ARC-IO-ERROR",
            "detail": str(exc),
            "rolled_back": True,
            "removed_stale": [],
            "preserved_user": preserved_user,
        }


def split_arcgis_exports_v137(
    src_dir: Any,
    pub_dir: Any,
    evidence_dir: Any,
    dry_run: bool = False,
    enforce_coursework_guard: bool = False,
    protected_dirs: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    if _is_blank(src_dir) or _is_blank(pub_dir) or _is_blank(evidence_dir):
        return {"ok": False, "error_code": "ATSV-ARC-EMPTY-PATH", "counts": {"publication": 0, "evidence": 0, "rejected": 0}, "removed_stale": [], "preserved_user_files": []}

    if enforce_coursework_guard:
        for out_p in (pub_dir, evidence_dir):
            g = is_protected_coursework_path_v137(out_p, protected_dirs=protected_dirs)
            if g["protected"]:
                return {"ok": False, "error_code": "ATSV-ARC-PROTECTED-COURSEWORK-PATH", "detail": g["reason"], "counts": {"publication": 0, "evidence": 0, "rejected": 0}, "removed_stale": [], "preserved_user_files": []}

    src = Path(_strip_dev(str(src_dir)))
    pub = Path(_strip_dev(str(pub_dir)))
    ev = Path(_strip_dev(str(evidence_dir)))

    if _is_fs_root(src) or _is_fs_root(pub) or _is_fs_root(ev):
        return {"ok": False, "error_code": "ATSV-ARC-ROOT-PATH-FORBIDDEN", "counts": {"publication": 0, "evidence": 0, "rejected": 0}, "removed_stale": [], "preserved_user_files": []}

    if paths_overlap_v137(src_dir, pub_dir) or paths_overlap_v137(src_dir, evidence_dir) or paths_overlap_v137(pub_dir, evidence_dir):
        return {"ok": False, "error_code": "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE", "counts": {"publication": 0, "evidence": 0, "rejected": 0}, "removed_stale": [], "preserved_user_files": []}

    if not src.exists() or not src.is_dir():
        return {"ok": False, "error_code": "ATSV-ARC-SOURCE-MISSING", "counts": {"publication": 0, "evidence": 0, "rejected": 0}, "removed_stale": [], "preserved_user_files": []}

    images = sorted(p for p in src.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
    if not images:
        return {"ok": False, "error_code": "ATSV-ARC-SOURCE-EMPTY", "counts": {"publication": 0, "evidence": 0, "rejected": 0}, "removed_stale": [], "preserved_user_files": []}

    all_src_names = set(p.name for p in images)
    pub_files: List[Path] = []
    ev_files: List[Path] = []
    rej_files: List[Path] = []
    for img in images:
        b = _classify_image(img)
        if b == "publication":
            pub_files.append(img)
        elif b == "evidence":
            ev_files.append(img)
        else:
            rej_files.append(img)

    r_pub = _sync_managed_dir_v137(pub, pub_files, all_src_names, dry_run=bool(dry_run))
    if not r_pub["ok"]:
        return {
            "ok": False,
            "error_code": r_pub["error_code"],
            "detail": r_pub.get("detail"),
            "rolled_back": r_pub.get("rolled_back", True),
            "counts": {"publication": len(pub_files), "evidence": len(ev_files), "rejected": len(rej_files)},
            "removed_stale": [],
            "preserved_user_files": r_pub.get("preserved_user", []),
        }

    r_ev = _sync_managed_dir_v137(ev, ev_files, all_src_names, dry_run=bool(dry_run))
    if not r_ev["ok"]:
        return {
            "ok": False,
            "error_code": r_ev["error_code"],
            "detail": r_ev.get("detail"),
            "rolled_back": r_ev.get("rolled_back", True),
            "counts": {"publication": len(pub_files), "evidence": len(ev_files), "rejected": len(rej_files)},
            "removed_stale": r_pub.get("removed_stale", []),
            "preserved_user_files": sorted(set(r_pub.get("preserved_user", []) + r_ev.get("preserved_user", []))),
        }

    ok = len(pub_files) > 0
    return {
        "ok": ok,
        "error_code": None if ok else "ATSV-ARC-NO-PUBLICATION-MAP",
        "counts": {"publication": len(pub_files), "evidence": len(ev_files), "rejected": len(rej_files)},
        "removed_stale_publication": r_pub["removed_stale"],
        "removed_stale_evidence": r_ev["removed_stale"],
        "removed_stale": r_pub["removed_stale"] + r_ev["removed_stale"],
        "preserved_user_files": sorted(set(r_pub["preserved_user"] + r_ev["preserved_user"])),
        "dry_run": bool(dry_run),
    }
