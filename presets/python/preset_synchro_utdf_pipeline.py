# -*- coding: utf-8 -*-
"""
ATSV v1.04 Preset Runner: Synchro 11 / SimTraffic 11 UTDF 5-File Pipeline & .hst Gate
Reads a synchro_utdf_corridor_spec.json file, validates intersections via SynchroAdapter,
generates the official 5 UTDF CSV files (LAYOUT.CSV, LANES.CSV, VOLUMES.CSV, TIMING.CSV,
PHASING.CSV) with non-empty read-back verification, and optionally audits submission
packages for zero .hst files.

Usage:
  run_atsv.cmd preset_synchro_utdf_pipeline.py --spec synchro_utdf_corridor_spec.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List


def _ensure_atsv_on_path() -> None:
    env_root = os.environ.get("ATSV_ROOT")
    candidates: List[Path] = []
    if env_root:
        candidates.append(Path(env_root))
    here = Path(__file__).resolve()
    candidates.extend([here.parent, here.parent.parent, here.parent.parent.parent, Path.cwd()])
    for cand in candidates:
        if (cand / "adapters").is_dir() and str(cand) not in sys.path:
            sys.path.insert(0, str(cand))


def _resolve_path(raw: str, base_dir: Path, for_output: bool = False) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    if for_output:
        return (base_dir / p).resolve()
    by_spec = (base_dir / p).resolve()
    if by_spec.exists():
        return by_spec
    return (Path.cwd() / p).resolve()


def run_synchro_spec(
    spec_path: Path | str, out_report: Path | str | None = None
) -> Dict[str, Any]:
    _ensure_atsv_on_path()
    from adapters import SynchroAdapter, AdapterGateError, generate_utdf_bundle

    sp = Path(spec_path).resolve()
    if not sp.is_file():
        raise FileNotFoundError(f"Synchro spec JSON not found: {sp}")
    spec = json.loads(sp.read_text(encoding="utf-8"))
    base_dir = sp.parent

    adapter = SynchroAdapter()
    intersections = spec.get("intersections", [])
    utdf_out = _resolve_path(
        str(spec.get("utdf_out_dir", "output/synchro_utdf_bundle")),
        base_dir,
        for_output=True,
    )
    submission_raw = str(spec.get("submission_dir_or_zip", "")).strip()

    report: Dict[str, Any] = {
        "software": "Synchro",
        "spec_path": str(sp),
        "utdf_out_dir": str(utdf_out),
        "input_gate": None,
        "utdf_bundle": None,
        "output_gate": None,
        "ok": True,
        "errors": [],
    }

    try:
        report["input_gate"] = adapter.validate_inputs(intersections=intersections)
        report["utdf_bundle"] = generate_utdf_bundle(
            intersections=intersections, out_dir=utdf_out
        )
    except (AdapterGateError, FileNotFoundError, ValueError) as exc:
        report["ok"] = False
        report["errors"].append(f"utdf_generation: {exc}")

    if submission_raw:
        sub_path = _resolve_path(submission_raw, base_dir)
        try:
            report["output_gate"] = adapter.verify_outputs(submission_dir_or_zip=sub_path)
        except (AdapterGateError, FileNotFoundError) as exc:
            report["ok"] = False
            report["errors"].append(f"output_gate: {exc}")

    if out_report:
        rp = Path(out_report).resolve()
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    return report


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ATSV Synchro 11 Preset UTDF Pipeline Runner")
    parser.add_argument("--spec", required=True, help="Path to synchro_utdf_corridor_spec.json")
    parser.add_argument("--out", help="Optional path to save JSON audit report")
    args = parser.parse_args(argv)

    result = run_synchro_spec(args.spec, args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
