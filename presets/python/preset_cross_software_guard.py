# -*- coding: utf-8 -*-
"""
presets/python/preset_cross_software_guard.py (Python 3.8+)
ATSV v1.05 Preset: Unified CLI entry for the Active Prevention Guard across all 4
traffic software platforms (ArcGIS / TransCAD / VISSIM / Synchro) plus DOCX/CMD/Hygiene.

Usage:
  run_atsv.cmd presets/python/preset_cross_software_guard.py --software all --target <dir> --record-hits
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional


def _ensure_root_on_path() -> Path:
    env_root = os.environ.get("ATSV_ROOT")
    candidates: List[Path] = []
    if env_root:
        candidates.append(Path(env_root))
    here = Path(__file__).resolve()
    candidates.extend([here.parent.parent.parent, Path.cwd()])
    for cand in candidates:
        if (cand / "core" / "prevention_guard.py").is_file():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            return cand
    raise FileNotFoundError("Cannot locate ATSV root containing core/prevention_guard.py")


def main(argv: Optional[List[str]] = None) -> int:
    root = _ensure_root_on_path()
    from core.prevention_guard import run_prevention_guard

    ap = argparse.ArgumentParser(description="ATSV v1.05 Cross-Software Active Prevention Guard")
    ap.add_argument(
        "--software",
        default="all",
        choices=["all", "arcgis", "transcad", "vissim", "synchro", "docx", "cmd", "hygiene"],
    )
    ap.add_argument("--target", default=None, help="Target file or directory to inspect")
    ap.add_argument("--base", default=None, help="VISSIM BASE .inpx path")
    ap.add_argument("--opt", default=None, help="VISSIM OPT .inpx path")
    ap.add_argument(
        "--rules",
        default=str(root / "knowledge" / "prevention_rules.json"),
        help="Path to prevention_rules.json",
    )
    ap.add_argument("--record-hits", action="store_true", help="Increment prevented_count on triggered rules")
    args = ap.parse_args(argv)

    rep = run_prevention_guard(
        rules_path=args.rules,
        software=args.software,
        target=args.target,
        base_inpx=args.base,
        opt_inpx=args.opt,
        record_hits=args.record_hits,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
