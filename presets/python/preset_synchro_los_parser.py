# -*- coding: utf-8 -*-
"""
presets/python/preset_synchro_los_parser.py (Python 3.8+)
ATSV v1.05 Preset: Synchro 11 UTDF 5-File Integrity Check + Signal Timing & HCM LOS Parser.

Parses Synchro 11 text report exports (Cycle Length, Control Delay, ICU/v/c, HCM LOS)
and compares Baseline vs Optimized signal timing plans while verifying UTDF completeness.

Usage:
  run_atsv.cmd presets/python/preset_synchro_los_parser.py --utdf-dir <dir> [--base-report base.txt --opt-report opt.txt]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


def _hcm_los_from_delay(delay_s: float) -> str:
    if delay_s <= 10.0:
        return "A"
    if delay_s <= 20.0:
        return "B"
    if delay_s <= 35.0:
        return "C"
    if delay_s <= 55.0:
        return "D"
    if delay_s <= 80.0:
        return "E"
    return "F"


def parse_synchro_text_report(report_path: Path | str) -> Dict[str, Any]:
    rp = Path(report_path).resolve()
    if not rp.is_file():
        raise FileNotFoundError(f"Synchro report not found: {rp}")
    text = rp.read_text(encoding="utf-8", errors="ignore")

    cycle_m = re.search(r"Cycle\s+Length\s*[:=]?\s*(\d+(?:\.\d+)?)", text, re.I)
    delay_m = re.search(r"(?:HCM\s+Control\s+Delay|Intersection\s+Delay)\s*[:=]?\s*(\d+(?:\.\d+)?)", text, re.I)
    los_m = re.search(r"(?:HCM\s+Level\s+of\s+Service|Intersection\s+LOS)\s*[:=]?\s*([A-F])\b", text, re.I)
    vc_m = re.search(r"(?:Volume\s+to\s+Capacity\s+Ratio|ICU\s+Level|v/c)\s*[:=]?\s*(\d+(?:\.\d+)?)", text, re.I)

    delay_val = float(delay_m.group(1)) if delay_m else None
    los_val = los_m.group(1).upper() if los_m else (_hcm_los_from_delay(delay_val) if delay_val is not None else None)
    return {
        "report_path": str(rp),
        "cycle_length_s": float(cycle_m.group(1)) if cycle_m else None,
        "control_delay_s": delay_val,
        "hcm_los": los_val,
        "vc_ratio": float(vc_m.group(1)) if vc_m else None,
    }


def audit_synchro_bundle_and_los(
    utdf_dir: Optional[Path | str] = None,
    base_report: Optional[Path | str] = None,
    opt_report: Optional[Path | str] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    utdf_status: Optional[Dict[str, Any]] = None

    if utdf_dir:
        udir = Path(utdf_dir).resolve()
        if not udir.is_dir():
            errors.append(f"UTDF directory not found: {udir}")
        else:
            required = ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV")
            upper_map = {p.name.upper(): p for p in udir.iterdir() if p.is_file()}
            files_info: Dict[str, Any] = {}
            for req in required:
                if req not in upper_map:
                    files_info[req] = {"exists": False, "data_rows": 0}
                    errors.append(f"Missing UTDF file: {req}")
                else:
                    non_empty = [
                        ln for ln in upper_map[req].read_text(encoding="utf-8", errors="ignore").splitlines()
                        if ln.strip()
                    ]
                    data_rows = max(0, len(non_empty) - 2)
                    files_info[req] = {"exists": True, "data_rows": data_rows}
                    if data_rows < 1:
                        errors.append(f"Empty UTDF data rows in: {req}")
            hst_files = [p.name for p in udir.rglob("*.hst")]
            if hst_files:
                errors.append(f"Forbidden .hst files detected: {hst_files}")
            utdf_status = {"dir": str(udir), "files": files_info, "hst_count": len(hst_files)}

    comparison: Optional[Dict[str, Any]] = None
    if base_report and opt_report:
        b = parse_synchro_text_report(base_report)
        o = parse_synchro_text_report(opt_report)
        delay_reduction_pct = None
        if b["control_delay_s"] and o["control_delay_s"] is not None:
            delay_reduction_pct = round(
                ((b["control_delay_s"] - o["control_delay_s"]) / b["control_delay_s"]) * 100.0, 2
            )
        comparison = {
            "baseline": b,
            "optimized": o,
            "delay_reduction_pct": delay_reduction_pct,
        }

    return {
        "ok": len(errors) == 0,
        "software": "Synchro",
        "utdf_status": utdf_status,
        "los_comparison": comparison,
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV Synchro 11 UTDF & HCM LOS Parser")
    ap.add_argument("--utdf-dir", default=None, help="Directory containing 5 UTDF CSV files")
    ap.add_argument("--base-report", default=None, help="Optional Synchro baseline text report")
    ap.add_argument("--opt-report", default=None, help="Optional Synchro optimized text report")
    args = ap.parse_args(argv)

    rep = audit_synchro_bundle_and_los(
        utdf_dir=args.utdf_dir, base_report=args.base_report, opt_report=args.opt_report
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
