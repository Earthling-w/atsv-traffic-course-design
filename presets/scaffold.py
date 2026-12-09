# -*- coding: utf-8 -*-
"""
ATSV v1.04 Multi-Format Presets Vault Scaffolder
One-click instantiation of standardized .json task specs and .py gate runners
for all 4 traffic engineering platforms (ArcGIS 10.8, TransCAD 6.0, VISSIM 2026
Student, Synchro 11).

Usage:
  run_atsv.cmd presets/scaffold.py --list
  run_atsv.cmd presets/scaffold.py --software vissim --out-dir projects/week3_vissim
  run_atsv.cmd presets/scaffold.py --software synchro --out-dir projects/week4_synchro --force
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Dict, Any, List


def _find_manifest(explicit_root: Path | None = None) -> Path:
    if explicit_root is not None:
        candidate = explicit_root / "presets" / "manifest.json"
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"manifest.json not found under {explicit_root}")

    here = Path(__file__).resolve()
    candidates = [
        here.parent / "manifest.json",
        here.parent.parent / "presets" / "manifest.json",
        Path.cwd() / "presets" / "manifest.json",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError("Cannot locate presets/manifest.json")


def load_manifest(root: Path | None = None) -> Dict[str, Any]:
    manifest_path = _find_manifest(root)
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "presets" not in data or not isinstance(data["presets"], dict):
        raise ValueError(f"Invalid manifest schema in {manifest_path}")
    data["_manifest_path"] = str(manifest_path)
    data["_vault_root"] = str(manifest_path.parent.parent)
    return data


def list_presets(root: Path | None = None) -> List[Dict[str, str]]:
    manifest = load_manifest(root)
    vault_root = Path(manifest["_vault_root"])
    rows: List[Dict[str, str]] = []
    for key, entry in manifest["presets"].items():
        json_rel = entry["json_template"]
        py_rel = entry["py_runner"]
        rows.append(
            {
                "software": key,
                "label": entry.get("label", key),
                "json_template": json_rel,
                "json_exists": str((vault_root / json_rel).is_file()),
                "py_runner": py_rel,
                "py_exists": str((vault_root / py_rel).is_file()),
                "skill_doc": entry.get("skill_doc", ""),
            }
        )
    return rows


def scaffold_preset(
    software: str,
    out_dir: Path | str,
    root: Path | None = None,
    force: bool = False,
) -> Dict[str, Any]:
    sw = software.strip().lower()
    manifest = load_manifest(root)
    presets = manifest["presets"]
    if sw not in presets:
        valid = ", ".join(sorted(presets.keys()))
        raise ValueError(f"Unsupported software '{software}'. Expected one of: {valid}")

    vault_root = Path(manifest["_vault_root"])
    entry = presets[sw]
    src_json = vault_root / entry["json_template"]
    src_py = vault_root / entry["py_runner"]

    if not src_json.is_file():
        raise FileNotFoundError(f"Missing JSON preset template: {src_json}")
    if not src_py.is_file():
        raise FileNotFoundError(f"Missing Python runner preset: {src_py}")

    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    json_name = src_json.name.replace(".template.json", ".json")
    dst_json = target_dir / json_name
    dst_py = target_dir / src_py.name

    created: List[str] = []
    skipped: List[str] = []
    for src, dst in ((src_json, dst_json), (src_py, dst_py)):
        if dst.exists() and not force:
            skipped.append(str(dst))
        else:
            shutil.copy2(src, dst)
            created.append(str(dst))

    run_hint = f'run_atsv.cmd "{dst_py}" --spec "{dst_json}"'
    return {
        "ok": True,
        "software": sw,
        "label": entry.get("label", sw),
        "out_dir": str(target_dir),
        "spec_path": str(dst_json),
        "runner_path": str(dst_py),
        "skill_doc": entry.get("skill_doc", ""),
        "created": created,
        "skipped": skipped,
        "run_hint": run_hint,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="ATSV v1.04 Presets Vault Scaffolder (ArcGIS / TransCAD / VISSIM / Synchro)"
    )
    p.add_argument("--list", action="store_true", help="List all registered software presets")
    p.add_argument(
        "--software",
        choices=["arcgis", "transcad", "vissim", "synchro"],
        help="Target traffic engineering platform to scaffold",
    )
    p.add_argument("--out-dir", help="Destination directory for instantiated .json spec and .py runner")
    p.add_argument("--root", help="Optional explicit ATSV repository root directory")
    p.add_argument("--force", action="store_true", help="Overwrite existing files in --out-dir")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    return p


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else None

    if args.list:
        rows = list_presets(root)
        if args.json:
            print(json.dumps({"ok": True, "presets": rows}, ensure_ascii=False, indent=2))
        else:
            for r in rows:
                print(
                    f"[{r['software']:8s}] {r['label']} | json={r['json_template']} | py={r['py_runner']}"
                )
        return 0

    if not args.software or not args.out_dir:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "Provide either --list or both --software and --out-dir",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2

    res = scaffold_preset(
        software=args.software,
        out_dir=args.out_dir,
        root=root,
        force=args.force,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
