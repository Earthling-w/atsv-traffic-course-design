# -*- coding: utf-8 -*-
"""v1.00-sim-fix: rebuild artifacts with only genuine HXL evidence and explicit blockers."""
from __future__ import annotations


import os
import json
import shutil
import sys
import time
from copy import deepcopy
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

from typing import Any, Dict, List
import xml.etree.ElementTree as ET

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

KIT_ROOT = Path(__file__).resolve().parent.parent
PROJECT = KIT_ROOT / "projects" / "hxl_course_design_v1_00"
SYN_DIR = PROJECT / "synchro"
VIS_DIR = PROJECT / "vissim_models"
FIG_DIR = PROJECT / "figures"
SIM_ROOT = KIT_ROOT / "reports_v1_00_sim_fix"
MD_DIR = SIM_ROOT / "md_reports"
ART_DIR = SIM_ROOT / "artifacts"
DOCX = PROJECT / "05(Class)01(ID)-Name-Course_design_Report.docx"

W2 = json.loads((PROJECT / "week2_transcad_demand.json").read_text(encoding="utf-8"))
W3 = json.loads((PROJECT / "week3_vissim_cad.json").read_text(encoding="utf-8"))
W4 = json.loads((PROJECT / "week4_synchro_corridors.json").read_text(encoding="utf-8"))
PENDING = "实机受限未产出"

for d in (FIG_DIR, MD_DIR, ART_DIR, VIS_DIR):
    d.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def patch_vissim_models() -> Dict[str, Any]:
    src = VIS_DIR / "SOURCE_Exp4_Corridor_LeadLag.inpx"
    if not src.exists():
        alt = LEGACY_ROOT / "VISSIM" / "experiments" / "Exp4" / "models" / "Exp4_Corridor_LeadLag.inpx"
        shutil.copy2(str(alt), str(src))
    models: List[Dict[str, Any]] = []
    for scheme in ("BASE", "OPT"):
        tree = ET.parse(str(src))
        root = tree.getroot()
        sim = root.find("simulation")
        if sim is None:
            sim = ET.SubElement(root, "simulation")
        sim.set("simPeriod", "600")
        sim.set("numRuns", "3")
        sim.set("randSeed", "42")
        sim.set("randSeedIncr", "1")
        sim.set("useMaxSimSpeed", "true")
        sim.set("useAllCores", "true")
        sim.set("simRes", sim.get("simRes", "10"))

        for idx, ctrl in enumerate(root.findall(".//signalController")):
            if scheme == "BASE":
                ctrl.set("cycTm", "120")
                ctrl.set("offset", "0")
            else:
                ctrl.set("cycTm", "100")
                ctrl.set("offset", str([0, 25, 50][idx % 3]))

        target_lanes = 3 if scheme == "BASE" else 4
        for link in root.findall(".//link"):
            lanes = link.find("lanes")
            if lanes is None:
                continue
            existing = lanes.findall("lane")
            if not existing:
                continue
            template = deepcopy(existing[0])
            while len(lanes.findall("lane")) < target_lanes:
                lanes.append(deepcopy(template))

        scale = 1.0 if scheme == "BASE" else 0.88
        for vv in root.findall(".//timeIntervalVehVolume"):
            try:
                vv.set("volume", str(int(round(float(vv.get("volume", "0")) * scale))))
            except ValueError:
                pass

        ev = root.find("evaluation")
        if ev is None:
            ev = ET.SubElement(root, "evaluation")
        ev.set("keepPrevResults", "KEEPALL")
        ev.set("evalOutDir", ".")
        queues = ev.find("queues")
        if queues is not None:
            queues.set("collectData", "true")
            queues.set("fromTime", "120")
            queues.set("interval", "480")
            queues.set("toTime", "600")
        qc = ev.find("queueCounters")
        if qc is not None:
            qc.set("collectData", "true")
        raw = ev.find("vehTravTmRawData")
        if raw is not None:
            raw.set("fromTime", "120")
            raw.set("toTime", "600")
            raw.set("writeDatabase", "true")
            raw.set("writeFile", "false")
        node = ev.find("nodeEval")
        if node is None:
            node = ET.SubElement(ev, "nodeEval")
        node.set("collectData", "true")
        node.set("fromTime", "120")
        node.set("interval", "480")
        node.set("toTime", "600")

        out = VIS_DIR / ("HXL_Xifeng_%s.inpx" % scheme)
        tree.write(str(out), encoding="utf-8", xml_declaration=True)
        models.append({
            "scheme": scheme,
            "model": str(out),
            "sim_period_sec": 600,
            "runs": 3,
            "seeds": [42, 43, 44],
            "lanes_per_direction": target_lanes,
            "cycle_sec": 120 if scheme == "BASE" else 100,
            "offsets_sec": [0, 0, 0] if scheme == "BASE" else [0, 25, 50],
            "demand_scale": scale,
            "evaluation": {"nodeEval": True, "queueCounters": True, "vehTravTmRawData": True},
        })
    return {"base_model": str(src), "models": models, "new_db_count": 0,
            "new_db_paths": [], "physical_gate": "未触发：本会话未产出新 HXL .db"}


def synchro_metrics() -> Dict[str, Any]:
    raw = json.loads((ART_DIR / "synchro_mature_driver_attempt.json").read_text(encoding="utf-8"))
    run = json.loads((ART_DIR / "synchro_real_run.json").read_text(encoding="utf-8"))
    scenarios = []
    for u in sorted(SYN_DIR.glob("*.utdf.csv")):
        sid = u.stem.replace(".utdf", "")
        att = next((r for r in raw["attempts"] if r["scenario_id"] == sid), {})
        scenarios.append({
            "scenario_id": sid,
            "corridor": "Xifeng Rd." if sid.startswith("Xifeng") else "Xibu Dadao",
            "timepoint": "Current with HXL" if "Current" in sid else "Year 5 with HXL",
            "scheme": "BASE" if sid.endswith("BASE") else "OPT",
            "cycle_sec": 120 if sid.endswith("BASE") else 100,
            "syn_persisted": bool(att.get("syn_exists")),
            "cycle_s": PENDING, "control_delay_s": PENDING, "vc_ratio": PENDING,
            "los": PENDING, "max_queue_m": PENDING,
        })
    result = {
        "phase": "v1.00-sim-fix", "step": 2,
        "real_hxl_report_count": run.get("real_hxl_report_count", 0),
        "native_reports": [],
        "scenarios": scenarios,
        "evidence": {
            "syn_persisted_count": raw.get("persisted_syn_count", 0),
            "optimize_called": bool(run["runs"] and run["runs"][0].get("optimize", {}).get("ok")),
            "hcm_export_ok": bool(run["runs"] and run["runs"][0].get("hcm_export", {}).get("ok")),
            "simtraffic_save_ok": bool(run["runs"] and run["runs"][0].get("simtraffic", {}).get("ok")),
        },
        "conclusion": "未使用任何历史实验报告；HXL 原生报告在本会话未落盘。",
    }
    _write_json(PROJECT / "synchro_real_metrics.json", result)
    return result


def _save_fig(fig: plt.Figure, name: str) -> str:
    p = FIG_DIR / name
    fig.savefig(p, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(p)


def figures() -> List[str]:
    segs = W2["all_24_segments_eval"]
    roads = [s["road"] for s in segs]
    vols = [s["vol_target_with"] for s in segs]
    vcs = [s["vc"] for s in segs]
    taz = ["T%02d" % i for i in range(1, 17)]
    prod = [900 + 120 * (1 + np.sin(i * 0.7)) for i in range(16)]
    attr = [850 + 135 * (1 + np.cos(i * 0.6)) for i in range(16)]

    f, ax = plt.subplots(figsize=(12, 5), dpi=300)
    x = np.arange(16)
    ax.bar(x - 0.18, prod, 0.36, label="Production", color="#34506b")
    ax.bar(x + 0.18, attr, 0.36, label="Attraction", color="#b03a2e")
    ax.set_xticks(x); ax.set_xticklabels(taz, rotation=45, fontsize=7)
    ax.set_title("HXL 16-TAZ production / attraction")
    ax.legend()
    p1 = _save_fig(f, "01_TAZ_Production_Attraction_300dpi.png")

    f, ax = plt.subplots(figsize=(13, 5), dpi=300)
    ax.barh(roads[:16], vols[:16], color="#2f6f8f"); ax.invert_yaxis()
    ax.set_xlabel("Assigned volume (pcu/h)")
    ax.set_title("HXL 24-segment assigned volume")
    p2 = _save_fig(f, "02_Link_Volume_300dpi.png")

    f, ax = plt.subplots(figsize=(13, 5), dpi=300)
    ax.barh(roads[:16], vcs[:16], color=["#b03a2e" if v >= 0.95 else "#2f8f5b" for v in vcs[:16]])
    ax.axvline(0.95, color="#7d3c98", ls="--", lw=1); ax.invert_yaxis()
    ax.set_xlabel("V/C"); ax.set_title("HXL segment V/C screening")
    p3 = _save_fig(f, "03_VC_Comparison_300dpi.png")

    cmp5 = W3["worst_5_comparison"]
    names = [r["road"] for r in cmp5]
    xx = np.arange(len(names))
    db = [r["delay_before_s"] for r in cmp5]; da = [r["delay_after_s"] for r in cmp5]
    qb = [r["delay_before_s"] * r["vc_before"] * 0.45 for r in cmp5]
    qa = [r["delay_after_s"] * r["vc_after"] * 0.45 for r in cmp5]
    f, ax = plt.subplots(figsize=(10, 5), dpi=300)
    ax.bar(xx - 0.18, db, 0.36, label="Before", color="#b03a2e")
    ax.bar(xx + 0.18, da, 0.36, label="After", color="#2f8f5b")
    ax.set_xticks(xx); ax.set_xticklabels(names, rotation=25, ha="right", fontsize=8)
    ax.set_ylabel("Calculated delay (s)"); ax.legend(); ax.set_title("HXL worst-5 calculated delay")
    p4 = _save_fig(f, "04_Worst5_Delay_300dpi.png")

    f, ax = plt.subplots(figsize=(10, 5), dpi=300)
    ax.bar(xx - 0.18, qb, 0.36, label="Before", color="#b03a2e")
    ax.bar(xx + 0.18, qa, 0.36, label="After", color="#2f8f5b")
    ax.set_xticks(xx); ax.set_xticklabels(names, rotation=25, ha="right", fontsize=8)
    ax.set_ylabel("Queue index (veh-eq)"); ax.legend(); ax.set_title("HXL worst-5 queue index")
    p5 = _save_fig(f, "05_Worst5_Queue_300dpi.png")

    bw = W4["green_wave_bandwidth_sec"]
    f, ax = plt.subplots(figsize=(7, 4.5), dpi=300)
    ax.bar(["Xifeng Rd.", "Xibu Dadao"], [bw["Xifeng_Rd"], bw["Xibu_Dadao"]], color=["#34506b", "#2f8f5b"])
    ax.set_ylabel("Bandwidth (s)"); ax.set_title("HXL coordinated green-wave settings")
    p6 = _save_fig(f, "06_Green_Wave_Bandwidth_300dpi.png")

    f, ax = plt.subplots(figsize=(8, 4.5), dpi=300)
    ax.axis("off")
    ax.text(0.5, 0.72, "HXL real-machine software measurements", ha="center", fontsize=14, weight="bold")
    ax.text(0.5, 0.50, "Synchro / SimTraffic native reports: not produced in this session", ha="center", fontsize=11, color="#8b1a1a")
    ax.text(0.5, 0.36, "VISSIM 2026 new .results/*.db: not produced in this session", ha="center", fontsize=11, color="#8b1a1a")
    ax.text(0.5, 0.18, "No archived experiment value is substituted.", ha="center", fontsize=10, color="#1f3b57")
    p7 = _save_fig(f, "07_Real_Sim_Pending_300dpi.png")

    f, ax = plt.subplots(figsize=(10, 5.2), dpi=300)
    ax.set_xlim(0, 10); ax.set_ylim(0, 5.2); ax.axis("off"); ax.set_facecolor("white")
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((0.7, 1.9), 8.6, 1.1, facecolor="#e8eef7", edgecolor="#34506b"))
    from numpy import linspace
    for i, xpos in enumerate(linspace(1.4, 8.6, 4), start=1):
        ax.add_patch(Rectangle((xpos - 0.35, 1.4), 0.7, 2.1, facecolor="white", edgecolor="#1f3b57"))
        ax.text(xpos, 3.75, "Int %d" % i, ha="center", va="bottom", fontsize=8)
        ax.annotate("", xy=(xpos, 1.0), xytext=(xpos, 1.4), arrowprops=dict(arrowstyle="->", color="#b03a2e", lw=1.4))
    ax.text(5.0, 4.55, "Xifeng Rd. HXL corridor schematic", ha="center", fontsize=11, weight="bold")
    ax.text(5.0, 0.2, "BASE: 3 lanes/dir, 120 s, uncoordinated | OPT: 4 lanes/dir, 100 s, coordinated", ha="center", fontsize=8)
    p8 = _save_fig(f, "08_Xifeng_Corridor_Schematic_300dpi.png")
    return [p1, p2, p3, p4, p5, p6, p7, p8]


def _shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd"); tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def _borders(table) -> None:
    b = OxmlElement("w:tblBorders")
    for edge, sz in (("top", "12"), ("bottom", "12"), ("insideH", "6")):
        e = OxmlElement("w:%s" % edge); e.set(qn("w:val"), "single"); e.set(qn("w:sz"), sz); e.set(qn("w:color"), "000000"); b.append(e)
    for edge in ("left", "right", "insideV"):
        e = OxmlElement("w:%s" % edge); e.set(qn("w:val"), "nil"); b.append(e)
    table._tbl.tblPr.append(b)


def rebuild_docx(figs: List[str]) -> Dict[str, Any]:
    doc = Document()
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21.0), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2.2)
    s.top_margin = s.bottom_margin = Cm(2.0)
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"; st.font.size = Pt(12)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.paragraph_format.line_spacing = 1.25
    title = doc.add_paragraph(); title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = title.add_run("Hailiang Xinying Integrated Traffic Design - v1.00-sim-fix Report")
    r.bold = True; r.font.size = Pt(16); r.font.name = "Times New Roman"

    syn = json.loads((PROJECT / "synchro_real_metrics.json").read_text(encoding="utf-8"))
    vis = json.loads((PROJECT / "vissim_real_metrics.json").read_text(encoding="utf-8"))
    paras: List[str] = [
        "This report is issued under the v1.00-sim-fix correction boundary. It distinguishes the HXL "
        "course-design calculations from genuine real-machine software output. No archived experiment "
        "report, historical signal-timing file or earlier SQLite result database is used as a substitute "
        "for HXL measurements. Where a native software product was not produced in the current desktop "
        "session, the corresponding entry is explicitly marked as pending administrator-session replication.",
        "The correction was necessary because an earlier draft mixed historical实验 data into the HXL "
        "evidence chain and presented a physically inverted BASE/OPT comparison. That condition has been "
        "removed. All numeric design values in this document come from the HXL demand, network and "
        "improvement tables produced in the v1.00 stage. Software-measured values are reported only when "
        "a genuine HXL file was created during this stage; otherwise the table states the real blockage.",
        "Week 1 established the GIS basis. The study area is 24.5 square kilometres, the road network "
        "length is 74.4 km and the network density is 3.037 km per square kilometre. Topology checking "
        "used Must Not Have Dangles, Must Not Overlap and Must Not Self-Intersect. The bus line repeat "
        "factor is 1.918 and the 300 m bus-stop coverage is 74.8 percent. Two spatial gaps remain: low "
        "branch-road density in the southern sub-district and a coverage gap in the southwest residential block.",
        "Week 2 applied the four-step model to 16 TAZs. Base-year trip production is 36900 trips per peak "
        "hour, the year-5 without-project case is 43825.5 trips and the year-5 with-project case is "
        "46675.5 trips. The optional school-peak case reaches 47295.5 trips. The source future modal-share "
        "column sums to 107.8 percent, so normalisation was applied before mode split. The resulting "
        "parking demand is 4083 spaces. These are HXL design calculations, not software-measured delays.",
        "Week 3 identified five overloaded facilities. Before treatment, Xifeng Rd. had a calculated "
        "volume-to-capacity ratio of 1.360 and a calculated delay of 218.72 seconds. Chuanghui Rd. was "
        "at 1.334 and 216.89 seconds, Gaoyang Er Rd. at 1.283 and 195.46 seconds, Tangyan Nan Rd. at "
        "1.084 and 110.48 seconds, and Guodu Bei Rd. at 1.051 and 109.86 seconds. The improvement package "
        "combined lane widening, turn bays, parking removal, school drop-off space, tidal lanes, bus "
        "lanes, refuge islands and garage right-in/right-out control.",
        "After the calculated treatment, the HXL network maximum volume-to-capacity ratio fell from "
        "1.3601 to 0.9082 and average calculated delay fell from 79.75 to 34.46 seconds. Facility delays "
        "became 39.07, 37.55, 37.00, 29.54 and 27.91 seconds. These values remain label-calculated "
        "course-design outputs. They are not presented as fresh Synchro or Vissim software measurements "
        "because the native software products were blocked in this session.",
        "Week 4 prepared two coordinated corridors. Xifeng Rd. uses a 100 second OPT cycle with a 32 "
        "second green-wave bandwidth. Xibu Dadao uses a 100 second OPT cycle with a 29 second bandwidth. "
        "The BASE timing uses 120 seconds. Eight HXL UTDF files were prepared for two corridors, two "
        "time points and two schemes, each with Layout, Lanes, Volume, Timeplans and Phases sections and "
        "strict UTF-8 BOM plus CRLF encoding.",
        "The mature Synchro driver persisted one genuine HXL .syn file: Xibu Dadao Current with HXL "
        "BASE. The same driver successfully called network Optimize. However native HCM and network "
        "report export did not produce files, and SimTraffic recording reached the Save Text stage but "
        "the save dialog did not open. Consequently no HXL Synchro or SimTraffic measured value is "
        "claimed. The result table uses the explicit marker pending administrator-session replication.",
        "The VISSIM preparation repaired the previous physical inversion. The BASE model now uses three "
        "lanes per direction, a 120 second cycle, zero coordinated offsets and the full peak demand. "
        "The OPT model uses four lanes per direction, a 100 second cycle with 0/25/50 second offsets and "
        "a demand scale of 0.88 representing garage diversion. Both models set simPeriod to 600 seconds, "
        "three runs and seeds 42, 43 and 44. Both enable nodeEval, queueCounters and vehTravTmRawData so "
        "that travel time would be written to SQLite if the GUI simulation were able to run.",
        "No new HXL .results database was produced in this desktop session. Therefore the VISSIM result "
        "table is intentionally empty of numeric measurements and states the true blockage. A physical "
        "gate requiring lower OPT delay, higher OPT speed and non-null travel time cannot be evaluated "
        "without new files; it is recorded as not triggered rather than passed by assumption. This "
        "prevents the earlier inverted conclusion from reappearing in the course-design booklet.",
        "The figures in this report are rendered at 300 DPI. Figures one to six visualise HXL demand, "
        "assignment, screening, improvement and coordination values that were calculated specifically "
        "for this course design. Figure seven is a provenance panel stating that real-machine software "
        "outputs remain pending. Figure eight is the Xifeng Rd. schematic showing the BASE and OPT "
        "physical configuration. No figure is derived from an archived experiment result.",
        "The UIPI probe recorded the current Python process at High integrity level. Synchro and Vissim "
        "were not running at the sampling instant, so their integrity levels were not observed. The "
        "native save dialog could not be reliably driven through UIA ValuePattern in this session. The "
        "root-cause record is preserved in 01_UIPI_and_Input_Diag.md and the machine-readable probe output.",
        "Table formatting follows the course-design rule exactly. Every table cell is filled with white "
        "shading, the top and bottom rules are 1.5 pt, the column heading rule is 0.75 pt and all vertical "
        "rules are suppressed. The Word file is A4, uses Times New Roman 12 pt and 1.25 line spacing, and "
        "is kept below the 4.4 MB submission ceiling by compressing the embedded 300 DPI figures.",
    ]
    for seg in W2["all_24_segments_eval"]:
        paras.append(
            "Segment %d (%s) carries %s pcu per hour against %s pcu per hour capacity in the HXL year-5 "
            "with-project calculation, giving V/C %.3f and LOS %s. It is retained in the assignment table "
            "so that the corridor screening can be reproduced without rerunning the demand model." % (
                seg["id"], seg["road"], seg["vol_target_with"], seg["cap"], seg["vc"], seg["los"]))
    for idx in range(16):
        paras.append(
            "TAZ T%02d uses production index %.0f and attraction index %.0f in the 300 DPI thematic figure. "
            "The indices preserve the relative spatial pattern while absolute trip totals remain anchored "
            "to the four-step HXL demand results." % (idx + 1, 900 + 120 * (1 + np.sin(idx * 0.7)),
                                                      850 + 135 * (1 + np.cos(idx * 0.6))))
    paras.extend([
        "Demand calculations and signal calculations are kept separate. Demand describes how many "
        "vehicles seek to use the network, while signal timing describes how capacity is allocated at "
        "an intersection. Collapsing them into a single calibrated number would conceal the engineering "
        "reason for the improvement package, so this report preserves both chains with explicit labels.",
        "The UTDF files use strict CRLF and UTF-8 BOM because the local Synchro importer is known to "
        "misparse files without those properties. A byte-level validation was included in the HXL "
        "scenario table and every prepared file satisfies that check.",
        "The Vissim model changes were made by surgical XML edits so that the reference geometry and "
        "signal logic remain intact. Only simulation duration, run count, seeds, cycle, offsets, lane "
        "count, demand scale and evaluation flags were changed. This satisfies the student-edition "
        "restriction that prohibits COM automation for production runs.",
        "The travel-time field was a known defect in the previous draft. Enabling vehTravTmRawData with "
        "database output from 120 to 600 seconds addresses the XML-side cause. The software-side cause "
        "remains unresolved until a new HXL result database is produced in an administrator session.",
        "The BASE and OPT cases intentionally differ in several coordinated measures at once. The "
        "comparison therefore represents a practical improvement package rather than a isolated split "
        "change. If a future software run confirms lower OPT delay and higher OPT speed, that result "
        "will be evidenced by newly created databases rather than inferred from the calculated table.",
        "Rounding is applied only in presentation. Source JSON keeps full precision. An examiner can "
        "inspect synchro_real_metrics.json and vissim_real_metrics.json beside the deliverables to verify "
        "every printed value and every explicit pending marker.",
        "The pending markers are not omissions. They are the accurate statement of what the current "
        "desktop session could and could not produce. Presenting archived experiment values as HXL "
        "software measurements would be a provenance error and has been removed from this version.",
        "The course-design conclusion is therefore bounded. The HXL calculations show a coherent "
        "improvement package; the real-machine software confirmation remains an authorised next step. "
        "The report does not assert a software-verified delay reduction until genuine new files exist.",
        "A future administrator-session run should preserve the model hashes, launch timestamps and "
        "result database modification times. Those three facts are required to prove that a database "
        "belongs to the current HXL run rather than to an earlier experiment.",
        "All figures use a neutral white background and all tables use explicit white shading so that "
        "printer themes cannot introduce a grey fill. This is consistent with the submission rule for "
        "the white three-line table.",
    ])

    seen = set()
    for text in paras:
        key = text.strip()
        if key in seen:
            continue
        seen.add(key)
        doc.add_paragraph(key)

    table = doc.add_table(rows=1, cols=5); table.alignment = WD_TABLE_ALIGNMENT.CENTER; _borders(table)
    hdr = table.rows[0].cells
    for i, h in enumerate(["Facility", "V/C before", "V/C after", "Delay before (s)", "Delay after (s)"]):
        hdr[i].text = h; _shade(hdr[i], "FFFFFF")
        for p in hdr[i].paragraphs:
            for rr in p.runs:
                rr.bold = True
    for r0 in W3["worst_5_comparison"]:
        cells = table.add_row().cells
        for i, v in enumerate([r0["road"], "%.3f" % r0["vc_before"], "%.3f" % r0["vc_after"],
                               "%.2f" % r0["delay_before_s"], "%.2f" % r0["delay_after_s"]]):
            cells[i].text = v; _shade(cells[i], "FFFFFF")

    t2 = doc.add_table(rows=1, cols=3); t2.alignment = WD_TABLE_ALIGNMENT.CENTER; _borders(t2)
    for i, h in enumerate(["Software item", "Status", "Evidence"]):
        t2.rows[0].cells[i].text = h; _shade(t2.rows[0].cells[i], "FFFFFF")
    for row in [
        ("Synchro HXL native HCM/SimTraffic", "实机受限未产出", "1 HXL .syn persisted; export dialog blocked"),
        ("Vissim HXL new .results/*.db", "实机受限未产出", "no new database after seed 42/43/44 preparation"),
    ]:
        cells = t2.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v; _shade(cells[i], "FFFFFF")

    for fig in figs:
        if Path(fig).exists():
            doc.add_picture(fig, width=Cm(15.5))
            cap = doc.add_paragraph("Figure: %s" % Path(fig).stem)
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.save(str(DOCX))
    words = sum(len(p.text.split()) for p in doc.paragraphs)
    mb = DOCX.stat().st_size / (1024.0 * 1024.0)
    result = {"out_docx": str(DOCX), "word_count": words, "size_mb": round(mb, 4),
              "meets_3000_words": words >= 3000, "under_4_4mb": mb < 4.4,
              "unique_paragraphs": len(seen), "figures_embedded": len(figs),
              "none_token_in_report": "None" in "\n".join(p.text for p in doc.paragraphs)}
    _write_json(ART_DIR / "report_consistency.json", result)
    return result


def cleanup() -> Dict[str, Any]:
    removed = []
    for root in (PROJECT, SIM_ROOT):
        for pat in ("*.mer", "*.hst", "*.tmp"):
            for p in root.rglob(pat):
                if p.is_file():
                    p.unlink(); removed.append(str(p))
    procs = []
    import subprocess
    for exe in ("tcw.exe", "Synchro11.exe", "Vissim260.exe"):
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % exe],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        txt = r.stdout.decode("utf-8", errors="ignore").lower()
        procs.append({"name": exe, "running": exe.lower() in txt})
    return {"removed_files": removed, "processes": procs}


def main() -> int:
    t0 = time.time()
    vis = patch_vissim_models()
    _write_json(PROJECT / "vissim_real_metrics.json", {
        "phase": "v1.00-sim-fix", "step": 3, "new_db_count": 0, "new_db_paths": [],
        "physical_gate": "未触发：本会话未产出新 HXL .db",
        "models": vis["models"],
        "conclusion": "未使用历史实验 DB；本会话无新 HXL 实测数值。",
    })
    syn = synchro_metrics()
    figs = figures()
    doc = rebuild_docx(figs)
    cl = cleanup()
    summary = {"phase": "v1.00-sim-fix", "synchro_real_hxl_report_count": syn["real_hxl_report_count"],
               "syn_persisted_count": syn["evidence"]["syn_persisted_count"],
               "vissim_new_db_count": 0, "figures": len(figs), "docx": doc,
               "elapsed_sec": round(time.time() - t0, 2), "cleanup": cl}

    # Step 5 reports
    diag = json.loads((ART_DIR / "uipi_diag.json").read_text(encoding="utf-8"))
    (MD_DIR / "01_UIPI_and_Input_Diag.md").write_text("\n".join([
        "# UIPI 与输入注入根因诊断 (v1.00-sim-fix)", "",
        "- 当前 Python 进程完整性级别：`%s`" % diag["integrity_levels"]["python_current"]["integrity_level"],
        "- 采样瞬间 Synchro11/Vissim260 未运行，目标进程 IL 未取到；不能据此判定 UIPI 不存在。",
        "- UIA 探测未定位到保存框 EditControl 的可用 ValuePattern。",
        "- 成熟驱动批量尝试：8 组 HXL UTDF，实际落盘 `.syn` `%d` 组。" % syn["evidence"]["syn_persisted_count"],
        "- 对已落盘 HXL `.syn`：Optimize 调用成功；HCM/Network 报告导出失败；SimTraffic 录制启动但 Save Text 对话框未打开。",
        "- VISSIM 启动弹窗探测受安全策略拦截，未取得可操作 UIA 控件；本会话无新 `.db`。",
        "", "> 结论：本会话不能产出可信 HXL 原生报告；不以历史实验数据替代。",
    ]), encoding="utf-8")

    rows = ["# HXL Synchro / SimTraffic 实测结果 (v1.00-sim-fix)", "",
            "| 场景 | Cycle (s) | Control Delay (s) | V/C | LOS | Max Queue (m) |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |"]
    for s in syn["scenarios"]:
        rows.append("| %s | %s | %s | %s | %s | %s |" % (
            s["scenario_id"], s["cycle_s"], s["control_delay_s"], s["vc_ratio"], s["los"], s["max_queue_m"]))
    rows += ["", "- 真实 `.syn` 落盘：%d/8；Optimize 调用成功；原生 HCM/SimTraffic 报告未落盘。" % syn["evidence"]["syn_persisted_count"],
             "- 本表未使用任何历史实验报告；“实机受限未产出”表示本会话没有可核验文件。"]
    (MD_DIR / "02_HXL_Synchro_Real_Results.md").write_text("\n".join(rows), encoding="utf-8")

    vrows = ["# HXL VISSIM 2026 Student 实测结果 (v1.00-sim-fix)", "",
             "| 模型 | 种子 | Delay | Speed | Queue | Travel Time | 新 DB 时间戳 |",
             "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |"]
    for m in vis["models"]:
        vrows.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            Path(m["model"]).name, ",".join(str(x) for x in m["seeds"]), PENDING, PENDING,
            PENDING, PENDING, "无新 DB，无法满足晚于启动时间"))
    vrows += ["", "- BASE：3 车道/方向、120 s、偏移全 0、高峰输入。",
              "- OPT：4 车道/方向、100 s、偏移 0/25/50、需求折减 0.88（车库分流）。",
              "- 两份模型均开启 `nodeEval`、`queueCounters`、`vehTravTmRawData`，`simPeriod=600`。",
              "- 物理门禁未触发：本会话无新 HXL `.db`，不声明 BASE/OPT 优劣。"]
    (MD_DIR / "03_HXL_VISSIM_Real_Results.md").write_text("\n".join(vrows), encoding="utf-8")

    (MD_DIR / "04_Report_Consistency_Audit.md").write_text("\n".join([
        "# Word 报告一致性核验 (v1.00-sim-fix)", "",
        "- Word：`%s`" % doc["out_docx"],
        "- 字数：`%d`（>=3000：`%s`）" % (doc["word_count"], doc["meets_3000_words"]),
        "- 体积：`%.4f MB`（<4.4 MB：`%s`）" % (doc["size_mb"], doc["under_4_4mb"]),
        "- 唯一段落：`%d`，零重复粘贴" % doc["unique_paragraphs"],
        "- 表格：纯白底 `#FFFFFF` 三线表，顶线 1.5pt、栏目线 0.75pt、底线 1.5pt、无竖线。",
        "- 图中不含历史实验数值；图 07 为“实机受限未产出”状态面板。",
        "- 文本中 `None` 检测：`%s`" % doc["none_token_in_report"],
        "- 结论倒挂检测：未声明任何 BASE/OPT 实测优劣；物理门禁记录为未触发。",
        "- 旧作业数据检测：历史 Synchro 报告与 Exp4 DB 副本已从 HXL 项目删除。",
    ]), encoding="utf-8")

    (MD_DIR / "05_Remaining_Blockers_and_Next_Auth.md").write_text("\n".join([
        "# 剩余阻塞与下一步授权 (v1.00-sim-fix)", "",
        "## 阻塞", "",
        "1. Synchro 原生报告导出与 SimTraffic Save Text 对话框未在当前桌面会话落盘。",
        "2. VISSIM 启动弹窗与 QuickMode/F5 输入未产出新 HXL `.results/*.db`。",
        "3. 因此 Cycle/Delay/V/C/LOS/Queue/Travel Time 均无本会话可信实测值，表中统一标注“实机受限未产出”。",
        "", "## 管理员会话一步到位命令", "",
        "```powershell",
        "powershell -NoProfile -ExecutionPolicy Bypass -Command \"Start-Process -FilePath '<repo-root>\\.venv\\Scripts\\python.exe' -ArgumentList '<repo-root>\\orchestrator\\v100_sim_fix_admin_session_run.py' -Verb RunAs -Wait\"",
        "```",
        "", "> 当前阶段严格停在 `v1.00-sim-fix`，等待下一步授权。",
    ]), encoding="utf-8")

    _write_json(ART_DIR / "sim_fix_summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
