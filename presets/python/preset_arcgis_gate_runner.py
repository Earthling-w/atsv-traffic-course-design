# -*- coding: utf-8 -*-
"""
ATSV v1.04 Preset Runner: ArcGIS Desktop 10.8 Spatial & 300 DPI Cartography Gate
Reads an arcgis_task_spec.json file and executes ArcGISAdapter input (.prj UTM 49N)
and output (non-blank stddev > 2.0, min width >= 800 px) verification gates.

Usage:
  run_atsv.cmd preset_arcgis_gate_runner.py --spec arcgis_task_spec.json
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


def run_arcgis_spec(spec_path: Path | str, out_report: Path | str | None = None) -> Dict[str, Any]:
    _ensure_atsv_on_path()
    from adapters import ArcGISAdapter, AdapterGateError

    sp = Path(spec_path).resolve()
    if not sp.is_file():
        raise FileNotFoundError(f"ArcGIS spec JSON not found: {sp}")
    spec = json.loads(sp.read_text(encoding="utf-8"))
    base_dir = sp.parent

    adapter = ArcGISAdapter()
    qgate = spec.get("quality_gate", {})
    min_width = int(qgate.get("min_width_px", 800))
    min_stddev = float(qgate.get("min_gray_stddev", 2.0))
    require_utm = bool(spec.get("require_utm49n_on_all_shps", True))

    report: Dict[str, Any] = {
        "software": "ArcGIS",
        "spec_path": str(sp),
        "input_gate": None,
        "output_gate": None,
        "ok": True,
        "errors": [],
    }

    shp_dir_raw = str(spec.get("shp_dir", "")).strip()
    if shp_dir_raw:
        shp_dir = _resolve_path(shp_dir_raw, base_dir)
        try:
            report["input_gate"] = adapter.validate_inputs(
                shp_dir=shp_dir, require_utm49n=require_utm
            )
        except (AdapterGateError, FileNotFoundError) as exc:
            report["ok"] = False
            report["errors"].append(f"input_gate: {exc}")

    raw_images = spec.get("export_images", [])
    if raw_images:
        img_paths = [_resolve_path(str(item), base_dir) for item in raw_images]
        try:
            report["output_gate"] = adapter.verify_outputs(
                image_paths=img_paths,
                min_stddev=min_stddev,
                min_width=min_width,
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
    parser = argparse.ArgumentParser(description="ATSV ArcGIS 10.8 Preset Gate Runner")
    parser.add_argument("--spec", required=True, help="Path to arcgis_task_spec.json")
    parser.add_argument("--out", help="Optional path to save JSON audit report")
    args = parser.parse_args(argv)

    result = run_arcgis_spec(args.spec, args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
