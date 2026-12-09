# -*- coding: utf-8 -*-
"""
presets/python/preset_synchro_turning_template_builder.py (Python 3.8+)
ATSV v1.06 Preset: Week 4 Synchro 11 Field Turning-Movement Worksheet & Anti-Placeholder Gate.

Prevents synthetic smoke-test numbers from accidentally entering formal Week 4
Synchro submissions:
1. `--init-worksheet <csv>` creates a clean 12-movement (EBL..SBR) entry sheet
   marked explicitly with `UNVERIFIED_FIELD_INPUT` in the `data_source` column.
2. `--validate-to-spec <csv> --out-json <spec.json>` refuses to emit a formal
   Synchro UTDF spec JSON unless EVERY intersection row has non-negative integers
   AND a verified `data_source` (not `UNVERIFIED_FIELD_INPUT` or `SYNTHETIC`).

Usage:
  run_atsv.cmd presets/python/preset_synchro_turning_template_builder.py --init-worksheet output/week4_turns.csv
  run_atsv.cmd presets/python/preset_synchro_turning_template_builder.py --validate-to-spec output/week4_turns.csv --out-json output/week4_synchro_spec.json
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

MOVEMENTS = ("EBL", "EBT", "EBR", "WBL", "WBT", "WBR", "NBL", "NBT", "NBR", "SBL", "SBT", "SBR")
UNVERIFIED_TOKENS = ("UNVERIFIED", "SYNTHETIC", "PLACEHOLDER", "DUMMY", "FAKE")


def init_turning_worksheet(out_csv: Path | str) -> Dict[str, Any]:
    oc = Path(out_csv).resolve()
    oc.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["int_id", "name", "x_m", "y_m", "cycle_s", "offset_s", "data_source"] + list(MOVEMENTS)
    skeleton_rows = [
        {
            "int_id": 101,
            "name": "Xifeng Rd & Yanhuan Rd",
            "x_m": 303230,
            "y_m": 3784620,
            "cycle_s": 120,
            "offset_s": 0,
            "data_source": "UNVERIFIED_FIELD_INPUT",
            **{m: "" for m in MOVEMENTS},
        },
        {
            "int_id": 102,
            "name": "Xifeng Rd & Xibu Dadao",
            "x_m": 303237,
            "y_m": 3784174,
            "cycle_s": 120,
            "offset_s": 28,
            "data_source": "UNVERIFIED_FIELD_INPUT",
            **{m: "" for m in MOVEMENTS},
        },
    ]
    with oc.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(skeleton_rows)
    return {"ok": True, "worksheet_csv": str(oc), "rows": len(skeleton_rows)}


def validate_worksheet_to_spec(
    worksheet_csv: Path | str,
    out_json: Optional[Path | str] = None,
) -> Dict[str, Any]:
    wc = Path(worksheet_csv).resolve()
    if not wc.is_file():
        raise FileNotFoundError(f"Turning worksheet CSV not found: {wc}")

    errors: List[str] = []
    intersections: List[Dict[str, Any]] = []

    with wc.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader, start=2):
            src_tag = str(row.get("data_source", "")).strip()
            if (not src_tag) or any(tok in src_tag.upper() for tok in UNVERIFIED_TOKENS):
                errors.append(
                    f"Row {idx} ({row.get('name', '')}): data_source='{src_tag}' is unverified/synthetic"
                )
                continue
            vols: Dict[str, int] = {}
            row_bad = False
            for m in MOVEMENTS:
                raw_val = str(row.get(m, "")).strip()
                if not raw_val:
                    errors.append(f"Row {idx}: missing turning volume for {m}")
                    row_bad = True
                    continue
                try:
                    iv = int(float(raw_val))
                except ValueError:
                    errors.append(f"Row {idx}: non-numeric turning volume {m}='{raw_val}'")
                    row_bad = True
                    continue
                if iv < 0:
                    errors.append(f"Row {idx}: negative turning volume {m}={iv}")
                    row_bad = True
                    continue
                vols[m] = iv
            if not row_bad:
                intersections.append(
                    {
                        "int_id": int(row["int_id"]),
                        "name": str(row["name"]).strip(),
                        "x_m": float(row["x_m"]),
                        "y_m": float(row["y_m"]),
                        "cycle_s": int(float(row["cycle_s"])),
                        "offset_s": int(float(row["offset_s"])),
                        "data_source": src_tag,
                        "volumes": vols,
                    }
                )

    ok = (len(errors) == 0) and (len(intersections) > 0)
    if ok and out_json:
        oj = Path(out_json).resolve()
        oj.parent.mkdir(parents=True, exist_ok=True)
        oj.write_text(
            json.dumps(
                {
                    "software": "Synchro",
                    "verified_field_data": True,
                    "intersections": intersections,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    return {
        "ok": ok,
        "software": "Synchro",
        "worksheet_csv": str(wc),
        "verified_intersections": len(intersections),
        "out_json": str(Path(out_json).resolve()) if (ok and out_json) else None,
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV Synchro 11 Anti-Placeholder Turning Worksheet Tool")
    ap.add_argument("--init-worksheet", default=None, help="Create empty turning-movement CSV template")
    ap.add_argument("--validate-to-spec", default=None, help="Validate filled CSV and emit UTDF JSON spec")
    ap.add_argument("--out-json", default=None, help="Output JSON spec path when validating")
    args = ap.parse_args(argv)

    if args.init_worksheet:
        rep = init_turning_worksheet(args.init_worksheet)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0
    if args.validate_to_spec:
        rep = validate_worksheet_to_spec(args.validate_to_spec, out_json=args.out_json)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["ok"] else 3

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
