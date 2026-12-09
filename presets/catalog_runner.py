# -*- coding: utf-8 -*-
"""
presets/catalog_runner.py (Python 3.8+)
ATSV v1.06 Unified Presets Vault Catalog & Scaffolder.

Unifies `presets/manifest.json` (v1.04) and `presets/manifest_v105.json` (v1.05)
so every JSON template, Python runner, and software prompt across all 4 platforms
(ArcGIS 10.8, TransCAD 6.0, VISSIM 2026 Student, Synchro 11) + cross-software
tools can be listed, verified for disk integrity, and scaffolded with one command.

Usage:
  run_atsv.cmd presets/catalog_runner.py --verify
  run_atsv.cmd presets/catalog_runner.py --list
  run_atsv.cmd presets/catalog_runner.py --scaffold vissim --out-dir output/week3_workspace
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


def _locate_root(explicit_root: Optional[Path] = None) -> Path:
    if explicit_root is not None:
        return explicit_root.resolve()
    here = Path(__file__).resolve()
    for cand in (here.parent.parent, Path.cwd()):
        if (cand / "presets").is_dir():
            return cand.resolve()
    return here.parent.parent


def load_unified_catalog(root_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    root = _locate_root(Path(root_dir) if root_dir else None)
    p_dir = root / "presets"

    catalog: Dict[str, Dict[str, Any]] = {}
    for sw in ("arcgis", "transcad", "vissim", "synchro"):
        catalog[sw] = {
            "label": sw.upper(),
            "json_templates": [],
            "py_runners": [],
            "prompt_templates": [],
            "prevention_rules": [],
        }
    cross = {"json_templates": [], "py_runners": [], "prevention_rules": []}

    # Merge every `manifest*.json` in presets/ instead of hardcoding the v1.04 and
    # v1.05 filenames. Hardcoding is exactly how the vault drifted in the first place:
    # each new version appended a manifest, and the catalog silently stopped seeing it.
    # Two shapes are supported, both keyed by whether the file declares "presets"
    # (v1.04 singular json_template/py_runner) or "software_presets" (v1.05+ lists).
    manifests = sorted(p_dir.glob("manifest*.json")) if p_dir.is_dir() else []
    for m_path in manifests:
        data = json.loads(m_path.read_text(encoding="utf-8"))

        for sw, entry in (data.get("presets") or {}).items():
            key = sw.lower()
            if key not in catalog:
                continue
            catalog[key]["label"] = entry.get("label", catalog[key]["label"])
            for field, dest in (("json_template", "json_templates"), ("py_runner", "py_runners")):
                val = entry.get(field)
                if val and val not in catalog[key][dest]:
                    catalog[key][dest].append(val)

        for sw, entry in (data.get("software_presets") or {}).items():
            key = sw.lower()
            if key not in catalog:
                continue
            catalog[key]["label"] = entry.get("label", catalog[key]["label"])
            for dest in ("json_templates", "py_runners", "prompt_templates", "prevention_rules"):
                for val in entry.get(dest, []):
                    if val not in catalog[key][dest]:
                        catalog[key][dest].append(val)

        c_entry = data.get("cross_software_presets") or {}
        for dest in ("json_templates", "py_runners", "prevention_rules"):
            for val in c_entry.get(dest, []):
                if val not in cross[dest]:
                    cross[dest].append(val)

    return {
        "root": str(root),
        "manifest_files": [str(p.relative_to(root)).replace("\\", "/") for p in manifests],
        "software_presets": catalog,
        "cross_software_presets": cross,
    }


def verify_catalog_integrity(root_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    cat = load_unified_catalog(root_dir)
    root = Path(cat["root"])
    checked = 0
    missing: List[str] = []

    for sw, entry in cat["software_presets"].items():
        for bucket in ("json_templates", "py_runners", "prompt_templates"):
            for rel in entry[bucket]:
                checked += 1
                if not (root / rel).is_file():
                    missing.append(f"{sw}:{rel}")

    for bucket in ("json_templates", "py_runners"):
        for rel in cat["cross_software_presets"][bucket]:
            checked += 1
            if not (root / rel).is_file():
                missing.append(f"cross:{rel}")

    return {
        "ok": len(missing) == 0,
        "root": str(root),
        "checked_files": checked,
        "missing_files": missing,
    }


def scaffold_full_software_workspace(
    software: str,
    out_dir: Path | str,
    root_dir: Optional[Path | str] = None,
    include_cross_software: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    sw = software.strip().lower()
    cat = load_unified_catalog(root_dir)
    if sw not in cat["software_presets"]:
        raise ValueError(f"Unsupported software '{software}'. Choose arcgis|transcad|vissim|synchro.")

    root = Path(cat["root"])
    target = Path(out_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    entry = cat["software_presets"][sw]

    to_copy: List[str] = (
        list(entry["json_templates"])
        + list(entry["py_runners"])
        + list(entry["prompt_templates"])
    )
    if include_cross_software:
        to_copy.extend(cat["cross_software_presets"]["json_templates"])
        to_copy.extend(cat["cross_software_presets"]["py_runners"])

    created: List[str] = []
    skipped: List[str] = []
    missing: List[str] = []

    for rel in to_copy:
        src = root / rel
        if not src.is_file():
            missing.append(rel)
            continue
        dst_name = src.name.replace(".template.json", ".json")
        dst = target / dst_name
        if dst.exists() and not force:
            skipped.append(str(dst))
        else:
            shutil.copy2(src, dst)
            created.append(str(dst))

    return {
        "ok": len(missing) == 0,
        "software": sw,
        "out_dir": str(target),
        "created_count": len(created),
        "skipped_count": len(skipped),
        "missing_sources": missing,
        "created": created,
        "skipped": skipped,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV v1.06 Unified Presets Catalog & Scaffolder")
    ap.add_argument("--root", default=None, help="Optional ATSV repository root")
    ap.add_argument("--list", action="store_true", help="List all software & cross-software presets")
    ap.add_argument("--verify", action="store_true", help="Verify all cataloged preset files exist on disk")
    ap.add_argument("--scaffold", choices=["arcgis", "transcad", "vissim", "synchro"], default=None)
    ap.add_argument("--out-dir", default=None, help="Destination workspace directory for --scaffold")
    ap.add_argument("--with-cross", action="store_true", help="Also copy cross-software report/guard presets")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    if args.verify:
        res = verify_catalog_integrity(args.root)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 3

    if args.list:
        cat = load_unified_catalog(args.root)
        print(json.dumps(cat, ensure_ascii=False, indent=2))
        return 0

    if args.scaffold:
        if not args.out_dir:
            print(json.dumps({"ok": False, "error": "--out-dir is required with --scaffold"}), file=sys.stderr)
            return 2
        res = scaffold_full_software_workspace(
            software=args.scaffold,
            out_dir=args.out_dir,
            root_dir=args.root,
            include_cross_software=args.with_cross,
            force=args.force,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 3

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
