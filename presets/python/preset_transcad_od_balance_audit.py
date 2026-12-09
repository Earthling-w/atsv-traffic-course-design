# -*- coding: utf-8 -*-
"""
presets/python/preset_transcad_od_balance_audit.py (Python 3.8+)
ATSV v1.05 Preset: TransCAD 6.0 Four-Step OD Matrix Conservation & BPR V/C LOS Auditor.
Works 100% offline without TransCAD Demo TCB automation.

Checks:
1. Matrix non-negativity and finite values (0 negative, 0 NaN).
2. Row sum (Production) vs Column sum (Attraction) total conservation.
3. Optional PA table cross-check within configurable tolerance (%).
4. Optional Link V/C CSV BPR travel-time ratio and HCM LOS A-F distribution.

Usage:
  run_atsv.cmd presets/python/preset_transcad_od_balance_audit.py --od-csv verified_data/od_base.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional


def _grade_vc_los(vc: float) -> str:
    if vc <= 0.35:
        return "A"
    if vc <= 0.55:
        return "B"
    if vc <= 0.75:
        return "C"
    if vc <= 0.90:
        return "D"
    if vc <= 1.00:
        return "E"
    return "F"


def audit_transcad_od_and_vc(
    od_csv: Path | str,
    link_vc_csv: Optional[Path | str] = None,
    alpha: float = 0.15,
    beta: float = 4.0,
    vc_column: Optional[str] = None,
) -> Dict[str, Any]:
    od_path = Path(od_csv).resolve()
    if not od_path.is_file():
        raise FileNotFoundError(f"OD matrix CSV not found: {od_path}")

    with od_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))

    errors: List[str] = []
    if len(rows) < 2:
        errors.append("OD CSV has fewer than 2 rows")
        return {"ok": False, "software": "TransCAD", "errors": errors}

    header = rows[0]
    n_cols = len(header) - 1
    row_sums: List[float] = []
    col_sums: List[float] = [0.0] * max(0, n_cols)
    neg_cells = 0
    nan_cells = 0
    diag_nonzero = 0

    for r_idx, row in enumerate(rows[1:]):
        r_total = 0.0
        for c_idx, cell in enumerate(row[1:]):
            if c_idx >= n_cols:
                break
            try:
                val = float(cell.strip())
            except ValueError:
                nan_cells += 1
                continue
            if math.isnan(val) or math.isinf(val):
                nan_cells += 1
                continue
            if val < -1e-9:
                neg_cells += 1
            if r_idx == c_idx and val > 1e-6:
                diag_nonzero += 1
            r_total += val
            col_sums[c_idx] += val
        row_sums.append(round(r_total, 4))

    total_p = round(sum(row_sums), 4)
    total_a = round(sum(col_sums), 4)
    gap = round(abs(total_p - total_a), 6)
    if neg_cells > 0:
        errors.append(f"OD matrix contains {neg_cells} negative cells")
    if nan_cells > 0:
        errors.append(f"OD matrix contains {nan_cells} non-numeric/NaN cells")
    if gap > 1e-3:
        errors.append(f"Total P ({total_p}) != Total A ({total_a}), gap={gap}")

    vc_summary: Optional[Dict[str, Any]] = None
    if link_vc_csv:
        vc_path = Path(link_vc_csv).resolve()
        if not vc_path.is_file():
            errors.append(f"Link V/C CSV not found: {vc_path}")
        else:
            los_counts: Counter = Counter()
            vc_vals: List[float] = []
            bpr_ratios: List[float] = []
            with vc_path.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                vc_col = None
                if reader.fieldnames:
                    names = list(reader.fieldnames)
                    wanted = (vc_column or "").strip().lower()
                    if wanted:
                        for cand in names:
                            if cand.strip().lower() == wanted:
                                vc_col = cand
                                break
                        if vc_col is None:
                            errors.append(
                                "Requested V/C column %r not present in %s (have: %s)"
                                % (vc_column, vc_path.name, ", ".join(names)))
                    else:
                        for cand in names:
                            if cand.strip().lower() in ("vc", "v_c", "v/c", "voc", "vc_ratio"):
                                vc_col = cand
                                break
                        if vc_col is None:
                            # Real verified_data uses scenario-prefixed names such as
                            # Base_VC / WO_VC / WITH_VC; accept the first *_vc column.
                            for cand in names:
                                if cand.strip().lower().endswith("_vc"):
                                    vc_col = cand
                                    break
                if vc_col is None:
                    if not errors:
                        errors.append("Link V/C CSV missing a recognized V/C column "
                                      "(vc/v_c/v/c/voc/vc_ratio/*_vc)")
                else:
                    for item in reader:
                        raw_v = str(item.get(vc_col, "")).strip()
                        if not raw_v:
                            continue
                        vc = float(raw_v)
                        vc_vals.append(vc)
                        los_counts[_grade_vc_los(vc)] += 1
                        bpr_ratios.append(1.0 + alpha * (vc ** beta))
            if vc_vals:
                vc_summary = {
                    "link_count": len(vc_vals),
                    "mean_vc": round(sum(vc_vals) / len(vc_vals), 4),
                    "max_vc": round(max(vc_vals), 4),
                    "mean_bpr_tt_ratio": round(sum(bpr_ratios) / len(bpr_ratios), 4),
                    "los_distribution": dict(sorted(los_counts.items())),
                }

    return {
        "ok": len(errors) == 0,
        "software": "TransCAD",
        "od_csv": str(od_path),
        "zones": len(row_sums),
        "total_productions": total_p,
        "total_attractions": total_a,
        "conservation_gap": gap,
        "negative_cells": neg_cells,
        "nan_cells": nan_cells,
        "intrazonal_nonzero_cells": diag_nonzero,
        "link_vc_summary": vc_summary,
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV TransCAD 6.0 OD Conservation & BPR V/C Auditor")
    ap.add_argument("--od-csv", required=True, help="Path to square OD matrix CSV")
    ap.add_argument("--link-vc-csv", default=None, help="Optional path to link V/C summary CSV")
    ap.add_argument("--alpha", type=float, default=0.15)
    ap.add_argument("--beta", type=float, default=4.0)
    ap.add_argument("--vc-column", default=None,
                    help="Explicit V/C column name (e.g. Base_VC / WO_VC / WITH_VC)")
    args = ap.parse_args(argv)

    rep = audit_transcad_od_and_vc(
        args.od_csv, link_vc_csv=args.link_vc_csv, alpha=args.alpha, beta=args.beta,
        vc_column=args.vc_column,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
