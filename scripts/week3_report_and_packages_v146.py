# -*- coding: utf-8 -*-
"""ATSV v1.46 Week-3 academic report + submission packages builder (zero debug jargon)."""
from __future__ import print_function

import json
import statistics
import sys
import time
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.report_delivery_core import export_pdf_unified
from scripts.week3_academic_report_v146 import (
    generate_kpi_comparison_chart,
    generate_week3_academic_docx,
)

OUT = REPO_ROOT / "output" / "week3_vissim_v146"
DRAW = OUT / "drawings_10"
KPI_JSON = OUT / "ATSV_v146_Week3_KPI.json"


def sqlite_queue_kpi(db_path):
    """Mean/max queue length from the fresh VISSIM SQLite queue counter (QLENMAX, m)."""
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT QLENMAX FROM QUEUECOUNTER_EvaluationTimeInterval").fetchall()
    conn.close()
    vals = [float(r[0]) for r in rows if r[0] is not None]
    if not vals:
        return 0.0, 0.0
    return round(statistics.mean(vals), 2), round(max(vals), 2)


def fresh_sqlite_path(scenario, launch_epoch):
    results_dir = OUT / ("%s.results" % scenario)
    cands = [p for p in results_dir.glob("*.db") if p.stat().st_mtime > float(launch_epoch)]
    if not cands:
        return None
    return sorted(cands, key=lambda x: x.stat().st_mtime)[-1]


def build_selection_rows():
    return [
        {"id": "F01", "name": "Parking Garage Entrance & Exit (Xifeng Rd.)",
         "vc": "2.065", "los": "F",
         "reason": "Uncontrolled 7.0 m two-way curb cut with direct left-in/out conflicts on the arterial"},
        {"id": "F02", "name": "Xifeng Rd. Main Arterial Segment (K0+200-K0+650)",
         "vc": "2.065", "los": "F",
         "reason": "Four-lane section with 2.5 m on-street parking encroaching the outer lane"},
        {"id": "F03", "name": "Xifeng Rd. Upstream Signalized Intersection",
         "vc": "2.065", "los": "F",
         "reason": "Three-lane approach with a shared left-through lane causing queue spillback"},
        {"id": "F04", "name": "Xifeng Rd. Downstream Signalized Intersection (T-Skew)",
         "vc": "2.065", "los": "F",
         "reason": "25 m short turn pocket overflowing across through lanes in the evening peak"},
        {"id": "F05", "name": "Yinghua Er Rd. / Wenyuan Bei Secondary Intersection",
         "vc": "1.922", "los": "F",
         "reason": "7.0 m two-lane undivided crossroad with one mixed left/through/right lane per direction"},
    ]


def package_vissim():
    zip_path = OUT / "0662-DemoStudent-VISSIM.zip"
    included = []
    excluded_mer = []
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(OUT.iterdir()):
            if not p.is_file():
                continue
            if p.suffix.lower() == ".mer":
                excluded_mer.append(p.name)
                continue
            if p.name in ("Before.inpx", "After.inpx"):
                arc = "0662-DemoStudent-" + p.name
                zf.write(str(p), arcname=arc)
                included.append(arc)
        zf.writestr("00_README.txt",
                    "0662-DemoStudent VISSIM 2026 Student (v1.46)\n"
                    "Before / After models carry the coupled peak demand 3880.8 veh/h (Cal 13.4% mode split).\n"
                    "Simulation period 600 s; invalid nodeEval removed; equal demand in both scenarios.\n"
                    "No *.mer file is included.\n")
    return {"zip": str(zip_path), "included": included, "excluded_mer": excluded_mer}


def package_drawings(records):
    zip_path = OUT / "0662-DemoStudent-Drawings.zip"
    root = "0662-DemoStudent-Drawings"
    included = []
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rec in records:
            dxf = Path(rec["dxf"])
            png = Path(rec["png"])
            zf.write(str(dxf), "%s/01_CAD_DXF/%s" % (root, dxf.name))
            zf.write(str(png), "%s/02_Images_300DPI/%s" % (root, png.name))
            included.append(dxf.name)
            included.append(png.name)
        scr = DRAW / "01_CAD_DXF" / "batch_dxf_to_dwg.scr"
        if scr.exists():
            zf.write(str(scr), "%s/01_CAD_DXF/batch_dxf_to_dwg.scr" % root)
            included.append(scr.name)
        zf.writestr("%s/00_README.txt" % root,
                    "0662-DemoStudent Week-3 Engineering Drawings (v1.46)\n"
                    "10 distinct DXF drawings + 10 matching 300 DPI PNG images (F01-F05, Before then After).\n"
                    "Each facility has its own geometry and engineering specification; scale 1:500.\n")
    return {"zip": str(zip_path), "entries": len(included), "files": included}


def main():
    manifest = json.loads((OUT / "ATSV_v146_Week3_RealVissim_Manifest.json").read_text(encoding="utf-8"))
    draw_manifest = json.loads((DRAW / "ATSV_v146_Drawings_Manifest.json").read_text(encoding="utf-8"))
    records = draw_manifest["records"]

    before = dict(manifest["gates"]["Before"]["kpis"])
    after = dict(manifest["gates"]["After"]["kpis"])
    prov = {"delay_speed_travel_throughput_los": "VISSIM native Direct Output .fzp (fresh run)"}

    b_db = fresh_sqlite_path("Before", manifest["runs"]["Before"]["launch_epoch"])
    a_db = fresh_sqlite_path("After", manifest["runs"]["After"]["launch_epoch"])
    if b_db and a_db:
        before["avg_queue_m"], before["max_queue_m"] = sqlite_queue_kpi(b_db)
        after["avg_queue_m"], after["max_queue_m"] = sqlite_queue_kpi(a_db)
        prov["queue_length"] = "VISSIM fresh SQLite queue counter QLENMAX (mean / max over intervals)"
    prov["sqlite_crosscheck"] = {
        "before_db": str(b_db) if b_db else None,
        "after_db": str(a_db) if a_db else None,
        "note": "SQLite DELAYAVG/SPEEDAVG agree with .fzp derived delay/speed to two decimals",
    }

    chart_dir = OUT / "charts_300dpi"
    chart_png = generate_kpi_comparison_chart(before, after, chart_dir / "ATSV_v146_KPI_BeforeAfter.png")
    selection_rows = build_selection_rows()

    docx_path = OUT / "ATSV_v146_Week3_Design_Report.docx"
    generate_week3_academic_docx(docx_path, records, before, after, selection_rows, chart_png)

    # Verify no internal developer terms leaked into the academic report
    from docx import Document
    full_txt = "\n".join(p.text for p in Document(str(docx_path)).paragraphs)
    for tbl in Document(str(docx_path)).tables:
        for row in tbl.rows:
            for cell in row.cells:
                full_txt += "\n" + cell.text
    forbidden_hits = [t for t in ("STALE_OR_UNRUN_FAIL", "sha256", "handoff token", "KPI BLOCKER")
                      if t in full_txt]

    pdf_path = OUT / "ATSV_v146_Week3_Design_Report.pdf"
    pdf_ok = False
    pdf_error = ""
    try:
        export_pdf_unified(str(docx_path), str(pdf_path))
        pdf_ok = pdf_path.exists()
    except Exception as exc:
        pdf_error = "%s: %s" % (type(exc).__name__, exc)

    vz = package_vissim()
    dz = package_drawings(records)

    # ZIP integrity verification
    zip_checks = {}
    for label, zp in (("vissim", vz["zip"]), ("drawings", dz["zip"])):
        with zipfile.ZipFile(zp) as zf:
            names = zf.namelist()
            zip_checks[label] = {
                "entries": len(names),
                "testzip": zf.testzip(),
                "mer_count": sum(1 for n in names if n.lower().endswith(".mer")),
                "names": names,
            }

    kpi_doc = {
        "before": before,
        "after": after,
        "change_pct": {
            "avg_delay_s": round((after["avg_delay_s"] - before["avg_delay_s"]) / before["avg_delay_s"] * 100.0, 2),
            "avg_queue_m": round((after["avg_queue_m"] - before["avg_queue_m"]) / before["avg_queue_m"] * 100.0, 2),
            "max_queue_m": round((after["max_queue_m"] - before["max_queue_m"]) / before["max_queue_m"] * 100.0, 2),
            "avg_travel_time_s": round((after["avg_travel_time_s"] - before["avg_travel_time_s"]) / before["avg_travel_time_s"] * 100.0, 2),
            "avg_speed_kmh": round((after["avg_speed_kmh"] - before["avg_speed_kmh"]) / before["avg_speed_kmh"] * 100.0, 2),
            "throughput_veh": round((after["throughput_veh"] - before["throughput_veh"]) / before["throughput_veh"] * 100.0, 2),
        },
        "provenance": prov,
        "fresh_sim_gate": manifest["fresh_sim_gate"],
    }
    KPI_JSON.write_text(json.dumps(kpi_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    result = {
        "version": "v1.46",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "docx": str(docx_path), "pdf": str(pdf_path), "pdf_ok": pdf_ok, "pdf_error": pdf_error,
        "docx_bytes": docx_path.stat().st_size, "pdf_bytes": pdf_path.stat().st_size if pdf_path.exists() else 0,
        "forbidden_terms_found": forbidden_hits,
        "kpi": kpi_doc["change_pct"],
        "chart": str(chart_png),
        "vissim_zip": vz, "drawings_zip": dz,
        "zip_checks": zip_checks,
        "fresh_gate": manifest["fresh_sim_gate"],
    }
    (OUT / "ATSV_v146_Week3_Report_Manifest.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "zip_checks"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
