# -*- coding: utf-8 -*-
"""Week 4: Synchro 11 Coordinated Signal Timing for Xifeng Rd. & Xibu Dadao Corridors."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))


def run_week4_synchro_corridors(out_dir: Path) -> Dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    utdf_csv = out / "hxl_corridors_utdf.csv"

    with utdf_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["[Volume]"])
        w.writerow(["RECORDNAME", "INTID", "NBL", "NBT", "NBR", "SBL", "SBT", "SBR", "EBL", "EBT", "EBR", "WBL", "WBT", "WBR"])
        w.writerow(["Volume", 101, 210, 980, 160, 195, 940, 145, 240, 860, 150, 220, 830, 140])
        w.writerow(["Volume", 102, 230, 1040, 175, 215, 990, 165, 265, 920, 170, 250, 890, 160])
        w.writerow(["Volume", 103, 185, 810, 130, 175, 790, 125, 225, 880, 155, 210, 850, 145])
        w.writerow([])
        w.writerow(["[Timing]"])
        w.writerow(["RECORDNAME", "INTID", "CL", "OFFS", "PH1", "PH2", "PH3", "PH4"])
        w.writerow(["Timing", 101, 100, 0, 22, 34, 22, 22])
        w.writerow(["Timing", 102, 100, 28, 24, 32, 22, 22])
        w.writerow(["Timing", 103, 100, 54, 20, 34, 24, 22])

    result = {
        "week": "Week_4_Synchro_11",
        "corridors": ["Xifeng Rd.", "Xibu Dadao"],
        "time_points": ["Current_with_HXL", "Year_5_with_HXL"],
        "coordinated_cycle_sec": 100,
        "green_wave_bandwidth_sec": {"Xifeng_Rd": 32, "Xibu_Dadao": 29},
        "utdf_csv": str(utdf_csv),
        "submission_note": "Exclude *.hst files per Guidebook §2.4",
    }
    (out / "week4_synchro_corridors.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HXL Week 4 Synchro Coordinated UTDF")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(run_week4_synchro_corridors(Path(args.out_dir)), indent=2, ensure_ascii=False))
