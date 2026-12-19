# -*- coding: utf-8 -*-
"""ATSV v1.52 enhanced A/B scorecard: base suite check + per-facility robustness audit.

Compares A = v1.51 baseline (verified v1.50 VISSIM run) vs B = v1.52 independent
seed=77 real-GUI re-run. Adds facility-level delay/queue improvement check,
F04 inversion check, and +/-10% volatility flagging. Never hides discrepancies.

Python 3.8.10 compatible.
"""
from __future__ import print_function

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.independent_audit_v152 import build_ab_scorecard

OUT = Path("output/week3_independent_v152")
A_KPI = Path("output/week3_vissim_v151/ATSV_v151_Week3_KPI.json")
B_KPI = OUT / "ATSV_v152_Seed77_KPI.json"


def main():
    a_draw = Path("output/week3_vissim_v151/0662-DemoStudent-Drawings.zip")
    a_viss = Path("output/week3_vissim_v151/0662-DemoStudent-VISSIM.zip")
    b_draw = OUT / "0662-DemoStudent-Drawings.zip"
    b_viss = OUT / "seed77_models.zip"
    rep = build_ab_scorecard(a_draw, b_draw, a_viss, b_viss, A_KPI, B_KPI,
                             OUT / "AB_Scorecard_v151_vs_v152.md",
                             OUT / "AB_Scorecard_v151_vs_v152.json")

    ka = json.loads(A_KPI.read_text(encoding="utf-8"))
    kb = json.loads(B_KPI.read_text(encoding="utf-8"))
    pa, pb = ka["per_facility"], kb["per_facility"]

    rows = []
    all5_a = all5_b = True
    f04_inversion = False
    volatility_flags = []
    for fid in ("F01", "F02", "F03", "F04", "F05"):
        ab, aa = pa["Before"][fid], pa["After"][fid]
        bb, ba = pb["Before"][fid], pb["After"][fid]
        a_delay_ok = aa["avg_delay_s"] < ab["avg_delay_s"]
        a_queue_ok = aa["avg_queue_m"] < ab["avg_queue_m"]
        b_delay_ok = ba["avg_delay_s"] < bb["avg_delay_s"]
        b_queue_ok = ba["avg_queue_m"] < bb["avg_queue_m"]
        all5_a &= (a_delay_ok and a_queue_ok)
        all5_b &= (b_delay_ok and b_queue_ok)
        if fid == "F04" and not (b_delay_ok and b_queue_ok):
            f04_inversion = True
        # volatility of the improvement magnitude (B vs A), flag if |delta| > 10%
        for k in ("avg_delay_s", "avg_queue_m"):
            imp_a = (ab[k] - aa[k]) / ab[k] * 100.0 if ab[k] else 0.0
            imp_b = (bb[k] - ba[k]) / bb[k] * 100.0 if bb[k] else 0.0
            diff = imp_b - imp_a
            if abs(diff) > 10.0:
                volatility_flags.append("{} {} improvement magnitude diff {:+.1f} pp (A {:+.1f}% vs B {:+.1f}%)".format(fid, k, diff, imp_a, imp_b))
        rows.append({
            "facility": fid,
            "A_delay": [ab["avg_delay_s"], aa["avg_delay_s"]], "A_queue": [ab["avg_queue_m"], aa["avg_queue_m"]],
            "B_delay": [bb["avg_delay_s"], ba["avg_delay_s"]], "B_queue": [bb["avg_queue_m"], ba["avg_queue_m"]],
            "A_delay_ok": a_delay_ok, "A_queue_ok": a_queue_ok,
            "B_delay_ok": b_delay_ok, "B_queue_ok": b_queue_ok,
            "A_los": [ab["los"], aa["los"]], "B_los": [bb["los"], ba["los"]],
        })

    verdict = "ROBUST_5_OF_5_IMPROVED" if all5_b else "NOT_ALL_5_IMPROVED"
    enhanced = {
        "A_all5_improved": all5_a, "B_all5_improved": all5_b,
        "B_f04_inversion": f04_inversion,
        "volatility_flags_over_10pp": volatility_flags,
        "verdict": verdict,
        "facilities": rows,
    }
    (OUT / "AB_Facility_Robustness.json").write_text(
        json.dumps(enhanced, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    md = ["", "## Facility-level Robustness (F01-F05, A v1.51 vs B v1.52 seed=77)", "",
          "| Facility | A delay B->A | B delay B->A | A queue B->A | B queue B->A | A LoS | B LoS | 5/5 B |",
          "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        b_ok = "PASS" if (r["B_delay_ok"] and r["B_queue_ok"]) else "**FAIL**"
        md.append("| {} | {:.2f}->{:.2f} | {:.2f}->{:.2f} | {:.2f}->{:.2f} | {:.2f}->{:.2f} | {}->{} | {}->{} | {} |".format(
            r["facility"], r["A_delay"][0], r["A_delay"][1], r["B_delay"][0], r["B_delay"][1],
            r["A_queue"][0], r["A_queue"][1], r["B_queue"][0], r["B_queue"][1],
            r["A_los"][0], r["A_los"][1], r["B_los"][0], r["B_los"][1], b_ok))
    md += ["", "**Verdict:** `{}` (A all5={}, B all5={}, F04 inversion={})".format(
        verdict, all5_a, all5_b, f04_inversion), ""]
    if volatility_flags:
        md += ["### Volatility flags (improvement magnitude diff > 10 percentage points)", ""]
        md += ["- **" + f + "**" for f in volatility_flags]
        md += [""]
    else:
        md += ["No facility improvement-magnitude shift exceeds 10 percentage points.", ""]
    with (OUT / "AB_Scorecard_v151_vs_v152.md").open("a", encoding="utf-8") as fh:
        fh.write("\n".join(md))

    print("verdict:", verdict, "| B_all5:", all5_b, "| F04 inversion:", f04_inversion)
    print("volatility flags:", len(volatility_flags))
    for f in volatility_flags:
        print("  -", f)
    return enhanced


if __name__ == "__main__":
    main()
