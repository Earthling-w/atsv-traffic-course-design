# -*- coding: utf-8 -*-
"""Batch-patch IntSel for the 8 HXL main .sim files so SimTraffic reports real queues.

Root cause: .sim IntSel bitmask selects which intersections participate in the
Queuing and Blocking report. IntSel=0 -> no intersection selected -> report is
a header-only 'Page 0'. The HXL networks contain 4 intersections, so the full
selection mask is 0b1111 = 15 (confirmed by legacy '-Scenario 1-<GUID>' copies
in the same directory that already carry IntSel=15).

For each of the 8 main .sim files:
  - back up to <name>.sim.bak (only if not already present)
  - rewrite IntSel -> 15 (regardless of previous value 0 or 1)
  - also flip AllInts / SelectAll / AllIntervals = 0 -> 1 if present

Writes a JSON runlog. Usage:
  python patch_sim_intsel_batch8.py
"""
import json
import os
import re
import shutil
import sys
from pathlib import Path

ATSV_ROOT = str(Path(__file__).resolve().parent.parent)
SYNCHRO_PROJ = os.path.join(ATSV_ROOT, "projects", "hxl_course_design_v1_00", "synchro")
LOG_DIR = os.path.join(ATSV_ROOT, "reports_v1_00_sim_real", "artifacts")

TARGET_INTSEL = 15  # 0b1111 -> all 4 intersections selected

SCENARIOS = [
    "Xibu_Dadao__Current_with_HXL__BASE",
    "Xibu_Dadao__Current_with_HXL__OPT",
    "Xibu_Dadao__Year_5_with_HXL__BASE",
    "Xibu_Dadao__Year_5_with_HXL__OPT",
    "Xifeng_Rd__Current_with_HXL__BASE",
    "Xifeng_Rd__Current_with_HXL__OPT",
    "Xifeng_Rd__Year_5_with_HXL__BASE",
    "Xifeng_Rd__Year_5_with_HXL__OPT",
]


def patch_one(sim_path: Path) -> dict:
    entry = {"path": str(sim_path), "patched": False, "changes": [], "error": None}
    if not sim_path.exists():
        entry["error"] = "sim_file_missing"
        return entry

    raw = sim_path.read_text(encoding="utf-8-sig", errors="replace")
    bak = sim_path.with_suffix(sim_path.suffix + ".bak")
    if not bak.exists():
        shutil.copy2(str(sim_path), str(bak))
        entry["backup"] = str(bak)

    lines = raw.splitlines()
    new_lines = []
    for line in lines:
        m = re.match(r"^(\s*IntSel\s*=\s*)(-?\d+)(\s*)$", line, re.IGNORECASE)
        if m:
            old = int(m.group(2))
            new_lines.append("%s%d%s" % (m.group(1), TARGET_INTSEL, m.group(3)))
            entry["changes"].append("IntSel: %d -> %d" % (old, TARGET_INTSEL))
            continue
        m_all = re.match(r"^(\s*(?:AllInts|SelectAll|AllIntervals)\s*=\s*)(0)(\s*)$",
                         line, re.IGNORECASE)
        if m_all:
            new_lines.append("%s1%s" % (m_all.group(1), m_all.group(3)))
            entry["changes"].append("%s: 0 -> 1" % m_all.group(1).strip().rstrip("="))
            continue
        new_lines.append(line)

    sim_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    entry["patched"] = len(entry["changes"]) > 0
    return entry


def main() -> int:
    os.makedirs(LOG_DIR, exist_ok=True)
    results = []
    for sc in SCENARIOS:
        sim_path = Path(os.path.join(SYNCHRO_PROJ, sc + ".sim"))
        res = patch_one(sim_path)
        res["scenario"] = sc
        results.append(res)

    ok = sum(1 for r in results if r["patched"])
    summary = {"total": len(results), "patched": ok, "results": results}
    out = os.path.join(LOG_DIR, "patch_sim_intsel_batch8.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps({"summary": {"total": summary["total"], "patched": ok},
                      "log": out}, ensure_ascii=False))
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
