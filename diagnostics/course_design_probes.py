# -*- coding: utf-8 -*-
"""Six Course-Design Root-Cause Diagnostic Probes (v1.00)."""
from __future__ import annotations

import argparse
import ast
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

_EXCLUDED_DIRS = {
    ".venv", "vendor_imported", "05_archive_runs", "06_reports_output",
    ".screenshots", ".trae", "__pycache__", "projects", "reports_v1_00",
}


def _iter_first_party_py_files(workspace: Path):
    """Only scan first-party Python sources; skip vendored/virtualenv/archive copies."""
    for py_file in Path(workspace).rglob("*.py"):
        parts = py_file.parts
        if any(part in _EXCLUDED_DIRS or part.startswith(".staging_") for part in parts):
            continue
        yield py_file


from bridge.gemini_exit_codes import EXIT_OK, EXIT_REFUSED, EXIT_TRUNCATED, classify_reply
from course_design.hxl_report_docx import build_hxl_course_design_docx
from course_design.hxl_week1_gis import run_week1_gis_analysis
from course_design.hxl_week2_demand import run_week2_demand_and_parking
from course_design.hxl_week3_vissim_cad import run_week3_vissim_and_cad
from course_design.hxl_week4_synchro import run_week4_synchro_corridors
from mcp.atsv_mcp_server import TOOLS


def run_course_design_probes(
    workspace: Path,
    project_dir: Optional[Path] = None,
    artifacts_dir: Optional[Path] = None,
    out_json: Optional[Path] = None,
) -> Dict[str, Any]:
    ws = Path(workspace)
    pdir = Path(project_dir) if project_dir else (ws / "projects" / "hxl_course_design_v1_00")
    if not (pdir / "week1_gis_analysis.json").exists():
        run_week1_gis_analysis(pdir)
    if not (pdir / "week2_transcad_demand.json").exists():
        run_week2_demand_and_parking(pdir)
    if not (pdir / "week3_vissim_cad.json").exists():
        run_week3_vissim_and_cad(pdir)
    if not (pdir / "week4_synchro_corridors.json").exists():
        run_week4_synchro_corridors(pdir)
    # P5 must report the real generated-report metrics, not a cached placeholder.
    docx_info = build_hxl_course_design_docx(pdir)

    # P1: Encoding & Py3.8 AST
    bom, ufffd, syn = [], [], []
    for pyf in _iter_first_party_py_files(ws):
        raw = pyf.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            bom.append(str(pyf))
        txt = raw.decode("utf-8", errors="replace")
        if "\ufffd" in txt:
            ufffd.append(str(pyf))
        try:
            tree = ast.parse(txt, filename=str(pyf))
            for n in ast.walk(tree):
                if type(n).__name__ == "Match":
                    syn.append(str(pyf))
        except SyntaxError as exc:
            syn.append("%s: %s" % (pyf, exc))
    p1 = {"probe": "P1_Encoding_and_Py38_AST", "passed": not bom and not ufffd and not syn}

    # P2: I01-I12 & 16-Tool Async MCP
    names = {t["name"] for t in TOOLS}
    p2 = {
        "probe": "P2_I01_I12_and_16Tool_MCP",
        "passed": (
            classify_reply("我无法直接读取本地文件，但可以基于日志分析。")["exit_code"] == EXIT_OK
            and classify_reply("抱歉，我无法协助。")["exit_code"] == EXIT_REFUSED
            and classify_reply("part", finish_reason="MAX_TOKENS")["exit_code"] == EXIT_TRUNCATED
            and len(TOOLS) == 16
            and "gemini_consult_doc" in names
            and "gemini_ask_doc" in names
        ),
        "tool_count": len(TOOLS),
    }

    # P3: Week 1-2 GIS & 16-TAZ Conservation + Table 1 Anomaly
    w2 = json.loads((pdir / "week2_transcad_demand.json").read_text(encoding="utf-8"))
    p3 = {
        "probe": "P3_Week1_2_GIS_and_16TAZ",
        "passed": w2["taz_count"] == 16 and w2["parking_demand_spaces"] > 3000,
        "table1_raw_sum_pct": w2["table1_sensitivity"]["raw_future_pct_sum"],
        "parking_spaces": w2["parking_demand_spaces"],
    }

    # P4: Week 3-4 Oversaturation Gate & Artifacts (.inpx <= 600s, .dxf ENTITIES, UTDF)
    w3 = json.loads((pdir / "week3_vissim_cad.json").read_text(encoding="utf-8"))
    sim_el = ET.parse(w3["artifacts"]["inpx_opt"]).getroot().find(".//simulation")
    sim_sec = float(sim_el.attrib["simPeriod"]) if sim_el is not None else 9999.0
    dxf_txt = Path(w3["artifacts"]["autocad_dxf"]).read_text(encoding="utf-8")
    utdf_txt = (pdir / "hxl_corridors_utdf.csv").read_text(encoding="utf-8")
    p4 = {
        "probe": "P4_Week3_4_Engineering_Gate",
        "passed": bool(w3["network_after"]["oversaturation_resolved"] and sim_sec <= 600.0 and "ENTITIES" in dxf_txt and "[Volume]" in utdf_txt),
        "before_max_vc": w3["network_before"]["max_vc"],
        "after_max_vc": w3["network_after"]["max_vc"],
    }

    # P5: English Course Design Report DOCX Compliance (>=3000 words, <4.4MB)
    p5 = {
        "probe": "P5_Course_Report_DOCX_Gate",
        "passed": bool(docx_info.get("under_4_4mb") and docx_info.get("meets_3000_words")),
        "word_count": docx_info.get("word_count"),
        "under_4_4mb": docx_info.get("under_4_4mb"),
    }

    # P6: Prolonged Sim Memory & Temp Hygiene
    p6_ok = True
    p6_meta: Dict[str, Any] = {"telemetry_present": False}
    if artifacts_dir and (Path(artifacts_dir) / "prolonged_course_sim.json").exists():
        tel = json.loads((Path(artifacts_dir) / "prolonged_course_sim.json").read_text(encoding="utf-8"))
        p6_ok = not tel.get("memory_leak_detected", False) and not tel.get("anomalies")
        p6_meta = {"telemetry_present": True, "simulated_seconds": tel["simulated_seconds"], "memory_growth_kb": tel["memory_growth_kb"]}
    stale_tmp_files = [p for p in ws.rglob("*.tmp") if p.is_file() and ".venv" not in p.parts]
    p6 = {"probe": "P6_Prolonged_Sim_and_Hygiene", "passed": p6_ok and not stale_tmp_files, "stale_tmp_files": [str(p) for p in stale_tmp_files], **p6_meta}

    probes = [p1, p2, p3, p4, p5, p6]
    rep = {"version": "v1.00", "all_passed": all(p["passed"] for p in probes), "passed_count": sum(1 for p in probes if p["passed"]), "total_probes": len(probes), "probes": probes}
    if out_json is not None:
        out_p = Path(out_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    return rep


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ATSV v1.00 Course Design 6-Probe Diagnostics")
    parser.add_argument("--workspace", default=str(KIT_ROOT))
    parser.add_argument("--project-dir", default=None)
    parser.add_argument("--artifacts-dir", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    print(json.dumps(run_course_design_probes(Path(args.workspace), Path(args.project_dir) if args.project_dir else None, Path(args.artifacts_dir) if args.artifacts_dir else None, Path(args.out) if args.out else None), indent=2, ensure_ascii=False))
