# -*- coding: utf-8 -*-
"""
presets/python/preset_vissim_att_extractor.py (Python 3.8+)
ATSV v1.06 Preset: Native PTV VISSIM 2026 `.att` Evaluation Table Extractor.

Bridges the gap between raw PTV VISSIM semicolon-delimited `.att` exports
(`$VISION` metadata header + `$VEHICLE...` / `$NODEEVALUATION:` table header)
and the clean multi-seed KPI CSV consumed by `preset_vissim_kpi_comparator.py`.

Usage:
  run_atsv.cmd presets/python/preset_vissim_att_extractor.py --att <eval.att> --out-csv <kpi.csv>
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional


def _match_header_col(headers: List[str], patterns: List[str]) -> Optional[int]:
    for idx, h in enumerate(headers):
        hl = h.strip().lower()
        for pat in patterns:
            if pat in hl:
                return idx
    return None


def extract_vissim_att_to_kpi_csv(
    att_path: Path | str,
    out_csv: Optional[Path | str] = None,
) -> Dict[str, Any]:
    ap = Path(att_path).resolve()
    if not ap.is_file():
        raise FileNotFoundError(f"VISSIM .att file not found: {ap}")

    lines = ap.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    header_idx: Optional[int] = None
    headers: List[str] = []

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("*"):
            continue
        if stripped.startswith("$") and ":" in stripped and ";" in stripped:
            _, rest = stripped.split(":", 1)
            headers = [h.strip() for h in rest.split(";")]
            header_idx = idx
            break

    if header_idx is None or not headers:
        return {
            "ok": False,
            "software": "VISSIM",
            "att_path": str(ap),
            "errors": ["No valid VISSIM `$SECTION:COL1;COL2;...` header found in .att file"],
        }

    col_run = _match_header_col(headers, ["simrun", "run", "seed"])
    col_delay = _match_header_col(headers, ["vehdelay", "delay"])
    col_queue = _match_header_col(headers, ["qlen", "queue"])
    col_speed = _match_header_col(headers, ["speed"])
    col_stops = _match_header_col(headers, ["stops"])

    by_seed: Dict[str, Dict[str, List[float]]] = defaultdict(
        lambda: {"avg_delay_s": [], "avg_queue_m": [], "avg_speed_kmh": [], "stops_per_veh": []}
    )

    parsed_rows = 0
    for line in lines[header_idx + 1:]:
        s = line.strip()
        if not s or s.startswith("*") or s.startswith("$"):
            continue
        parts = [p.strip() for p in s.split(";")]
        if len(parts) < 2:
            continue
        seed_key = parts[col_run] if (col_run is not None and col_run < len(parts) and parts[col_run]) else "1"
        parsed_rows += 1
        for col_i, metric_key in (
            (col_delay, "avg_delay_s"),
            (col_queue, "avg_queue_m"),
            (col_speed, "avg_speed_kmh"),
            (col_stops, "stops_per_veh"),
        ):
            if col_i is not None and col_i < len(parts) and parts[col_i]:
                try:
                    by_seed[seed_key][metric_key].append(float(parts[col_i]))
                except ValueError:
                    continue

    seed_rows: List[Dict[str, Any]] = []
    for seed_key in sorted(by_seed.keys()):
        row_out: Dict[str, Any] = {"seed": seed_key}
        for m_key in ("avg_delay_s", "avg_queue_m", "avg_speed_kmh", "stops_per_veh"):
            vals = by_seed[seed_key][m_key]
            row_out[m_key] = round(sum(vals) / len(vals), 3) if vals else ""
        seed_rows.append(row_out)

    if out_csv and seed_rows:
        oc = Path(out_csv).resolve()
        oc.parent.mkdir(parents=True, exist_ok=True)
        with oc.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh, fieldnames=["seed", "avg_delay_s", "avg_queue_m", "avg_speed_kmh", "stops_per_veh"]
            )
            writer.writeheader()
            writer.writerows(seed_rows)

    return {
        "ok": len(seed_rows) > 0,
        "software": "VISSIM",
        "att_path": str(ap),
        "out_csv": str(Path(out_csv).resolve()) if out_csv else None,
        "parsed_data_rows": parsed_rows,
        "seed_count": len(seed_rows),
        "seeds": seed_rows,
        "errors": [] if seed_rows else ["No numeric evaluation rows extracted from .att"],
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV VISSIM 2026 Native .att KPI Extractor")
    ap.add_argument("--att", required=True, help="Path to VISSIM .att evaluation file")
    ap.add_argument("--out-csv", default=None, help="Output KPI CSV path")
    args = ap.parse_args(argv)

    rep = extract_vissim_att_to_kpi_csv(args.att, out_csv=args.out_csv)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
