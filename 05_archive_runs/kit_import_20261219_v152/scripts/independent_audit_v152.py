# -*- coding: utf-8 -*-
"""Independent read-only A/B auditor for ATSV Week-3 deliverables.

Audits Drawings ZIP (DXF standards + scale + entities + text alignment),
VISSIM ZIP (links, connectors, signal heads, .mer=0, demand), and KPI JSON,
then writes a side-by-side Markdown + JSON scorecard comparing A (baseline) vs B (new).

Python 3.8.10 compatible.
"""
from __future__ import print_function

import json
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional


def audit_drawings_zip(zip_path):
    # type: (Path) -> Dict[str, object]
    zip_path = Path(zip_path)
    if not zip_path.exists():
        return {"exists": False, "path": str(zip_path)}

    dxf_reports = []
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        names = zf.namelist()
        dxf_names = sorted([n for n in names if n.lower().endswith(".dxf")])
        png_names = sorted([n for n in names if n.lower().endswith(".png")])
        scr_names = [n for n in names if n.lower().endswith(".scr")]
        for dn in dxf_names:
            txt = zf.read(dn).decode("utf-8", errors="ignore")
            lines = [l.strip() for l in txt.splitlines()]
            ents = Counter()
            xs, ys = [], []
            acadver = ""
            has_ltype_table = False
            has_dashed_def = False
            has_align_72 = False
            for i in range(len(lines) - 1):
                if lines[i] == "$ACADVER" and i + 2 < len(lines) and lines[i + 1] == "1":
                    acadver = lines[i + 2]
                if lines[i] == "2" and lines[i + 1] == "LTYPE":
                    has_ltype_table = True
                if has_ltype_table and lines[i] == "2" and lines[i + 1] == "DASHED":
                    has_dashed_def = True
                if lines[i] == "0" and lines[i + 1] in (
                    "LINE", "CIRCLE", "TEXT", "ARC", "LWPOLYLINE",
                    "POLYLINE", "HATCH", "SOLID", "DIMENSION"
                ):
                    ents[lines[i + 1]] += 1
                if lines[i] == "72":
                    has_align_72 = True
                if lines[i] in ("10", "11"):
                    try:
                        xs.append(float(lines[i + 1]))
                    except ValueError:
                        pass
                if lines[i] in ("20", "21"):
                    try:
                        ys.append(float(lines[i + 1]))
                    except ValueError:
                        pass

            has_insunits = "$INSUNITS" in txt
            ver_conflict = (acadver == "AC1009" and has_insunits)
            x_span = (max(xs) - min(xs)) if xs else 0.0
            y_span = (max(ys) - min(ys)) if ys else 0.0
            dxf_reports.append({
                "file": Path(dn).name,
                "bytes": len(txt),
                "acadver": acadver,
                "has_ltype_table": has_ltype_table,
                "has_dashed_def": has_dashed_def,
                "has_align_72": has_align_72,
                "has_insunits": has_insunits,
                "version_groupcode_conflict": ver_conflict,
                "entities": dict(ents),
                "x_span": round(x_span, 2),
                "y_span": round(y_span, 2),
                "issues": _collect_dxf_issues(
                    acadver, has_ltype_table, has_dashed_def,
                    has_align_72, ver_conflict, ents
                ),
            })

        scr_uses_relpath = False
        for sn in scr_names:
            sc = zf.read(sn).decode("utf-8", errors="ignore")
            if '_.OPEN "0662-' in sc:
                scr_uses_relpath = True

    total_issues = sum(len(r["issues"]) for r in dxf_reports)
    return {
        "exists": True,
        "path": str(zip_path),
        "entry_count": len(names),
        "dxf_count": len(dxf_names),
        "png_count": len(png_names),
        "scr_uses_relpath": scr_uses_relpath,
        "total_dxf_issues": total_issues,
        "dxf_pass": (total_issues == 0 and len(dxf_names) == 10 and len(png_names) == 10),
        "dxf_files": dxf_reports,
    }


def _collect_dxf_issues(acadver, has_ltype, has_dashed, has_align72, ver_conflict, ents):
    issues = []
    if not has_ltype or not has_dashed:
        issues.append("MISSING_LTYPE_DASHED_TABLE")
    if ver_conflict:
        issues.append("AC1009_WITH_INSUNITS_CONFLICT")
    if not has_align72:
        issues.append("MISSING_TEXT_ALIGN_72")
    if ents.get("SOLID", 0) == 0 and ents.get("HATCH", 0) == 0:
        issues.append("NO_SOLID_OR_HATCH_FILL_IN_DXF")
    if ents.get("DIMENSION", 0) == 0:
        issues.append("NO_NATIVE_DIMENSION_ENTITIES")
    return issues


def audit_vissim_zip(zip_path):
    # type: (Path) -> Dict[str, object]
    zip_path = Path(zip_path)
    if not zip_path.exists():
        return {"exists": False, "path": str(zip_path)}

    models = {}
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        names = zf.namelist()
        mer_files = [n for n in names if n.lower().endswith(".mer")]
        for inpx in [n for n in names if n.lower().endswith(".inpx")]:
            root = ET.fromstring(zf.read(inpx))
            links = [l for l in root.findall(".//link") if l.find("fromLinkEndPt") is None]
            conns = [l for l in root.findall(".//link") if l.find("fromLinkEndPt") is not None]
            shs = root.findall(".//signalHead")
            qcs = root.findall(".//queueCounter")
            vis = root.findall(".//vehicleInput")
            demand = 0.0
            for vi in vis:
                tv = vi.find(".//timeIntVehVol")
                if tv is not None and "volume" in tv.attrib:
                    demand += float(tv.attrib["volume"])
            models[Path(inpx).name] = {
                "links": len(links),
                "connectors": len(conns),
                "signal_heads": len(shs),
                "queue_counters": len(qcs),
                "vehicle_inputs": len(vis),
                "demand_veh_h": round(demand, 2),
                "link_lanes": {
                    l.attrib.get("no", ""): len(l.findall("./lanes/lane"))
                    for l in links
                },
            }
    return {
        "exists": True,
        "path": str(zip_path),
        "entry_count": len(names),
        "mer_count": len(mer_files),
        "models": models,
    }


def compare_kpis(kpi_a_path, kpi_b_path):
    # type: (Optional[Path], Optional[Path]) -> Dict[str, object]
    out = {"available": False}
    if not kpi_a_path or not kpi_b_path:
        return out
    pa, pb = Path(kpi_a_path), Path(kpi_b_path)
    if not pa.exists() or not pb.exists():
        return out
    ka = json.loads(pa.read_text(encoding="utf-8"))
    kb = json.loads(pb.read_text(encoding="utf-8"))
    deltas = {}
    for scope in ("network_before", "network_after"):
        if scope in ka and scope in kb:
            deltas[scope] = {}
            for key in ("throughput_veh", "avg_delay_s", "avg_queue_m", "avg_speed_kmh"):
                va = float(ka[scope].get(key, 0.0))
                vb = float(kb[scope].get(key, 0.0))
                deltas[scope][key] = {"A": va, "B": vb, "diff": round(vb - va, 2)}
    return {"available": True, "A_path": str(pa), "B_path": str(pb), "deltas": deltas}


def build_ab_scorecard(a_drawings, b_drawings, a_vissim, b_vissim, a_kpi, b_kpi, out_md, out_json):
    report = {
        "A_baseline": {
            "drawings": audit_drawings_zip(a_drawings),
            "vissim": audit_vissim_zip(a_vissim),
        },
        "B_independent_rerun": {
            "drawings": audit_drawings_zip(b_drawings),
            "vissim": audit_vissim_zip(b_vissim),
        },
        "kpi_comparison": compare_kpis(a_kpi, b_kpi),
    }
    Path(out_json).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    da = report["A_baseline"]["drawings"]
    db = report["B_independent_rerun"]["drawings"]
    va = report["A_baseline"]["vissim"]
    vb = report["B_independent_rerun"]["vissim"]

    lines = [
        "# Week 3 Independent Re-Run A/B Audit Scorecard (v1.51 vs v1.52)",
        "",
        "| Check Item | A (v1.51 Baseline) | B (v1.52 Re-Run) |",
        "|---|---|---|",
        "| Drawings ZIP entries | {} | {} |".format(da.get("entry_count", "n/a"), db.get("entry_count", "n/a")),
        "| Total DXF standard issues | {} | {} |".format(da.get("total_dxf_issues", "n/a"), db.get("total_dxf_issues", "n/a")),
        "| DXF gate status | {} | {} |".format(da.get("dxf_pass", "n/a"), db.get("dxf_pass", "n/a")),
        "| SCR uses relative path | {} | {} |".format(da.get("scr_uses_relpath", "n/a"), db.get("scr_uses_relpath", "n/a")),
        "| VISSIM .mer count | {} | {} |".format(va.get("mer_count", "n/a"), vb.get("mer_count", "n/a")),
        "",
    ]
    if report["kpi_comparison"].get("available"):
        lines.append("## KPI Comparison (A vs B)")
        lines.append("")
        lines.append("| Scope | Metric | A | B | Diff (B-A) |")
        lines.append("|---|---|---:|---:|---:|")
        for sc, metrics in report["kpi_comparison"]["deltas"].items():
            for mk, mv in metrics.items():
                lines.append("| {} | {} | {} | {} | {} |".format(sc, mk, mv["A"], mv["B"], mv["diff"]))
    Path(out_md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report
