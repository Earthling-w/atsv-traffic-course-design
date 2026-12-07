# -*- coding: utf-8 -*-
from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List

UTDF_MOVEMENTS = ["NBL", "NBT", "NBR", "SBL", "SBT", "SBR", "EBL", "EBT", "EBR", "WBL", "WBT", "WBR"]


def build_utdf_volume_csv(turning_rows: List[Dict[str, object]], out_csv: Path) -> Path:
    """Convert TransCAD turning volume records into Synchro 11 strict UTDF [Volume] CSV."""
    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["[Volume]"])
        writer.writerow(["RECORDNAME", "INTID"] + UTDF_MOVEMENTS)
        for row in turning_rows:
            int_id = row["INTID"]
            vals = [int(round(float(row.get(m, 0)))) for m in UTDF_MOVEMENTS]
            writer.writerow(["Volume", int_id] + vals)
    return out_csv
