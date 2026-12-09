# -*- coding: utf-8 -*-
"""
ATSV v1.04 Preset Runner: TransCAD 6.0 Four-Step & B08 Projection Gate
Reads a transcad_4step_spec.json file and executes TransCADAdapter input gate
(B08 UTM 49N projection audit on .map) and output gate (6 mandatory files + charts).

Usage:
  run_atsv.cmd preset_transcad_gate_runner.py --spec transcad_4step_spec.json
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


def _resolve_path(raw: str, base_dir: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    by_spec = (base_dir / p).resolve()
    if by_spec.exists():
        return by_spec
    return (Path.cwd() / p).resolve()


def run_transcad_spec(
    spec_path: Path | str, out_report: Path | str | None = None
) -> Dict[str, Any]:
    _ensure_atsv_on_path()
    from adapters import TransCADAdapter, AdapterGateError

    sp = Path(spec_path).resolve()
    if not sp.is_file():
        raise FileNotFoundError(f"TransCAD spec JSON not found: {sp}")
    spec = json.loads(sp.read_text(encoding="utf-8"))
    base_dir = sp.parent

    adapter = TransCADAdapter()
    model_dir = _resolve_path(str(spec.get("model_dir", "")), base_dir)
    charts_raw = str(spec.get("charts_dir", "")).strip()
    charts_dir = _resolve_path(charts_raw, base_dir) if charts_raw else None
    check_proj = bool(spec.get("check_map_projection_utm49n", True))
    min_charts = int(spec.get("min_charts", 12))

    report: Dict[str, Any] = {
        "software": "TransCAD",
        "spec_path": str(sp),
        "model_dir": str(model_dir),
        "input_gate": None,
        "output_gate": None,
        "ok": True,
        "errors": [],
    }

    try:
        report["input_gate"] = adapter.validate_inputs(
            model_dir=model_dir, check_map_proj=check_proj
        )
    except (AdapterGateError, FileNotFoundError) as exc:
        report["ok"] = False
        report["errors"].append(f"input_gate: {exc}")

    try:
        report["output_gate"] = adapter.verify_outputs(
            model_dir=model_dir,
            charts_dir=charts_dir,
            min_charts=min_charts,
        )
    except (AdapterGateError, FileNotFoundError) as exc:
        report["ok"] = False
        report["errors"].append(f"output_gate: {exc}")

    if out_report:
        rp = Path(out_report).resolve()
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    return report


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ATSV TransCAD 6.0 Preset Gate Runner")
    parser.add_argument("--spec", required=True, help="Path to transcad_4step_spec.json")
    parser.add_argument("--out", help="Optional path to save JSON audit report")
    args = parser.parse_args(argv)

    result = run_transcad_spec(args.spec, args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
