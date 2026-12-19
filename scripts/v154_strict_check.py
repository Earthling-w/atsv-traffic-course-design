# -*- coding: utf-8 -*-
"""Regenerate the v1.54 report, extract PDF text with PyMuPDF, run the strict auditor."""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import fitz
from scripts.academic_audit_v154 import audit_report_text_and_pages
from scripts.week3_report_v154 import main as build_report


def main():
    build_report()
    pdf = REPO / "output" / "week3_vissim_v154" / "ATSV_v154_Week3_Design_Report.pdf"
    pages = [p.get_text() for p in fitz.open(str(pdf))]
    ms = json.loads((REPO / "output" / "week3_vissim_v153" / "ATSV_v153_MultiSeed_KPI.json").read_text(encoding="utf-8"))
    res = audit_report_text_and_pages(pages, ms)
    print("\n=== STRICT AUDIT ===")
    print("gate:", res["gate_status"], "| pages:", res["page_count"], "| issues:", res["issue_count"])
    for i in res["issues"]:
        print("  -", i)
    for i, t in enumerate(pages):
        lines = [l for l in t.splitlines() if l.strip() and "Integrated Traffic Design |" not in l]
        first = " | ".join(l.strip() for l in lines[:2])[:90]
        print("  page {:>2}: {:>3} lines | {}".format(i + 1, len(lines), first))
    return res


if __name__ == "__main__":
    main()
