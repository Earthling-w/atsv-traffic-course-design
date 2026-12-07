# -*- coding: utf-8 -*-
from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd


def compute_geh(modeled: float, observed: float) -> float:
    denom = modeled + observed
    if denom <= 0:
        return 0.0
    return math.sqrt(2.0 * ((modeled - observed) ** 2) / denom)


def evaluate_geh_batch(records: List[Dict[str, Any]], threshold: float = 5.0) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    passed = 0
    for r in records:
        m = float(r["vissim_vol"])
        c = float(r["tcad_vol"])
        geh = round(compute_geh(m, c), 3)
        ok = geh < threshold
        if ok:
            passed += 1
        rows.append({
            "link_id": r["link_id"],
            "tcad_vol": c,
            "vissim_vol": m,
            "geh": geh,
            "pass": ok,
        })
    ratio = (float(passed) / len(rows)) if rows else 0.0
    return {
        "total_links": len(rows),
        "passed_links": passed,
        "pass_ratio": round(ratio, 4),
        "threshold": threshold,
        "meets_85pct_standard": ratio >= 0.85,
        "details": rows,
    }


def parse_vissim_att_file(att_path: Path) -> pd.DataFrame:
    """Parse VISSIM semicolon-delimited .att files skipping $VISION metadata headers."""
    lines = Path(att_path).read_text(encoding="utf-8", errors="replace").splitlines()
    header_idx = -1
    for i, line in enumerate(lines):
        if line.startswith("$") and ";" in line and not line.startswith("$VISION"):
            header_idx = i
    if header_idx < 0:
        raise ValueError("Cannot locate $HEADER; row in VISSIM .att file: %s" % att_path)
    raw_cols = lines[header_idx].split(";")
    raw_cols[0] = raw_cols[0].split(":", 1)[-1]
    data_rows = [ln.split(";") for ln in lines[header_idx + 1 :] if ln.strip() and not ln.startswith("*")]
    return pd.DataFrame(data_rows, columns=raw_cols)


def export_kpi_join_csv_for_arcmap(kpi_rows: List[Dict[str, Any]], out_csv: Path) -> Path:
    """Emit <=10-char ASCII column CSV ready for ArcMap 10.8 JoinField_management."""
    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["LINK_ID", "DELAY_S", "QUEUE_M", "VOL_VPH", "VC_RATIO", "LOS_GRADE"]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in kpi_rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})
    return out_csv
