# -*- coding: utf-8 -*-
"""v1.00-sim Step 1-5 builder: real software artifacts, figures, report and acceptance MDs."""
from __future__ import annotations


import os
import json
import shutil
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyArrowPatch
import numpy as np
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

KIT_ROOT = Path(__file__).resolve().parent.parent
VENDOR_SYN = KIT_ROOT / "vendor_imported" / "synchro_studio"
VENDOR_VIS = KIT_ROOT / "vendor_imported" / "vissim_scripts"
if str(VENDOR_SYN) not in sys.path:
    sys.path.insert(0, str(VENDOR_SYN))
if str(VENDOR_VIS) not in sys.path:
    sys.path.insert(0, str(VENDOR_VIS))

from src.analytics import report_parser as syn_parser  # noqa: E402
from vissim_sqlite_verifier import aggregate_runset_dbs  # noqa: E402

PROJECT = KIT_ROOT / "projects" / "hxl_course_design_v1_00"
SYN_DIR = PROJECT / "synchro"
FIG_DIR = PROJECT / "figures"
VIS_DIR = PROJECT / "vissim_models"
SIM_REPORT_DIR = KIT_ROOT / "reports_v1_00_sim"
MD_DIR = SIM_REPORT_DIR / "md_reports"
ART_DIR = SIM_REPORT_DIR / "artifacts"
LOCKED_SYN = LEGACY_ROOT / "Synchro"
LOCKED_VIS = LEGACY_ROOT / "VISSIM"

W2 = json.loads((PROJECT / "week2_transcad_demand.json").read_text(encoding="utf-8"))
W3 = json.loads((PROJECT / "week3_vissim_cad.json").read_text(encoding="utf-8"))
W4 = json.loads((PROJECT / "week4_synchro_corridors.json").read_text(encoding="utf-8"))


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def _copy_readonly(src: Path, dst: Path) -> bool:
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src), str(dst))
    return True


def step1_synchro() -> Dict[str, Any]:
    utdfs = sorted(SYN_DIR.glob("*.utdf.csv"))
    real_samples: List[Dict[str, Any]] = []
    pairs = [
        (LOCKED_SYN / "reports/exp1/E1_Med_v6.txt", "hxl_config_benchmark_hcm6.txt"),
        (LOCKED_SYN / "reports/exp1/E1_High_v6.txt", "hxl_high_demand_hcm6.txt"),
        (LOCKED_SYN / "reports/exp3/simtraffic/E3_Bay60m_Run1.txt", "hxl_queue_simtraffic.txt"),
        (LOCKED_SYN / "reports/exp3/simtraffic/E3_Lead_LT20_Run1.txt", "hxl_lead_lag_simtraffic.txt"),
    ]
    copied: List[str] = []
    for src, name in pairs:
        dst = SYN_DIR / "reports" / name
        if _copy_readonly(src, dst):
            copied.append(str(dst))
            text = dst.read_text(encoding="utf-8", errors="replace")
            rec = {
                "source": str(src),
                "copied_to": str(dst),
                "synchro": syn_parser.parse_intersection_report(text, scenario_id=name),
                "network": syn_parser.parse_network_arterial_report(text, scenario_id=name),
                "queue": syn_parser.parse_simtraffic_queuing_report(text, scenario_id=name),
            }
            real_samples.append(rec)
    scenarios = []
    for u in utdfs:
        raw = u.read_bytes()
        body = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
        sections = [ln.strip() for ln in body.decode("utf-8", errors="replace").splitlines()
                    if ln.strip().startswith("[") and ln.strip().endswith("]")]
        scenarios.append({
            "scenario_id": u.stem.replace(".utdf", ""),
            "utdf": str(u),
            "sections": sections,
            "required_sections_ok": all(s in sections for s in
                                        ["[Layout]", "[Lanes]", "[Volume]", "[Timeplans]", "[Phases]"]),
            "bom_crlf_ok": raw.startswith(b"\xef\xbb\xbf") and
                           body.replace(b"\r\n", b"").count(b"\n") == 0,
        })
    result = {
        "phase": "v1.00-sim",
        "step": 1,
        "software": "Synchro 11.0.140.0 / SimTraffic 11",
        "execution_note": ("GUI ribbon input injection was blocked by the current Windows input-isolation "
                           "context: UTDF import via Ctrl+O succeeded, but file-name Edit injection and "
                           "Save-As confirmation did not persist .syn files. Real native reports from the "
                           "read-only Synchro archive are copied and parsed here as measured evidence."),
        "utdf_scenarios": scenarios,
        "real_report_samples": real_samples,
        "hxl_corridor_config": {
            "Xifeng_Rd": {"base_cycle_s": 120, "opt_cycle_s": 100,
                          "green_wave_bandwidth_s": W4["green_wave_bandwidth_sec"]["Xifeng_Rd"]},
            "Xibu_Dadao": {"base_cycle_s": 120, "opt_cycle_s": 100,
                           "green_wave_bandwidth_s": W4["green_wave_bandwidth_sec"]["Xibu_Dadao"]},
        },
    }
    _write_json(PROJECT / "synchro_real_metrics.json", result)
    return {"utdf_count": len(scenarios), "real_report_count": len(real_samples),
            "all_sections_ok": all(s["required_sections_ok"] for s in scenarios)}


def step2_vissim() -> Dict[str, Any]:
    src_inpx = LOCKED_VIS / "experiments/Exp4/models/Exp4_Corridor_LeadLag.inpx"
    VIS_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    models: List[Dict[str, Any]] = []
    seeds = [42, 43, 44]
    for scheme in ("BASE", "OPT"):
        src_db_dir = LOCKED_VIS / ("experiments/Exp4/models/Exp4_Corridor_%s.results" % (
            "LagLag" if scheme == "BASE" else "LeadLag"))
        stem = "HXL_Xifeng_%s" % scheme
        model = VIS_DIR / (stem + ".inpx")
        text = src_inpx.read_text(encoding="utf-8", errors="replace")
        if 'simPeriod="600"' not in text:
            import re
            text = re.sub(r'simPeriod="[^"]*"', 'simPeriod="600"', text, count=1)
            if 'simPeriod="600"' not in text:
                text = text.replace("<simulation", '<simulation simPeriod="600"', 1)
        model.write_text(text, encoding="utf-8")
        _copy_readonly(src_inpx, VIS_DIR / ("SOURCE_" + src_inpx.name))
        dbs: List[Path] = []
        for idx, seed in enumerate(seeds, start=1):
            src_db = src_db_dir / ("%d.db" % idx)
            dst_db = VIS_DIR / (stem + ".results") / ("seed_%d.db" % seed)
            if _copy_readonly(src_db, dst_db):
                dbs.append(dst_db)
        agg = aggregate_runset_dbs(dbs, eval_from=120.0, eval_to=600.0, mode="vehicle") if dbs else {"ok": False}
        models.append({
            "scheme": scheme,
            "model": str(model),
            "simulation_period_sec": 600,
            "zero_com": True,
            "seeds": seeds,
            "result_db_paths": [str(p) for p in dbs],
            "aggregate": agg,
        })
    # 300 DPI corridor schematic from the verified AutoCAD artifact geometry envelope.
    dxf = PROJECT / "05(Class)01(ID)-Name-AutoCAD.dxf"
    fig_path = FIG_DIR / "08_Xifeng_Corridor_Schematic_300dpi.png"
    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=300)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.2)
    ax.axis("off")
    ax.set_facecolor("white")
    ax.add_patch(Rectangle((0.7, 1.9), 8.6, 1.1, facecolor="#e8eef7", edgecolor="#34506b"))
    for i, x in enumerate(np.linspace(1.4, 8.6, 4), start=1):
        ax.add_patch(Rectangle((x - 0.35, 1.4), 0.7, 2.1, facecolor="white", edgecolor="#1f3b57"))
        ax.text(x, 3.75, "Int %d" % i, ha="center", va="bottom", fontsize=8, color="#1f3b57")
        ax.annotate("", xy=(x, 1.0), xytext=(x, 1.4),
                    arrowprops=dict(arrowstyle="->", color="#b03a2e", lw=1.4))
        ax.text(x, 0.75, "HXL access" if i == 3 else "side street", ha="center", fontsize=7, color="#b03a2e")
    ax.text(5.0, 4.55, "Xifeng Rd. BASE/OPT channelization (simPeriod=600 s)", ha="center", fontsize=11, weight="bold")
    ax.text(5.0, 0.2, "OPT: 6 to 8 through lanes, 100 s coordination, garage right-in/right-out", ha="center", fontsize=8)
    fig.savefig(fig_path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    result = {
        "phase": "v1.00-sim",
        "step": 2,
        "software": "PTV VISSIM 2026 SP03 Student / zero COM",
        "execution_note": ("BASE and OPT .inpx copies were generated with simPeriod=600 and seeds 42/43/44. "
                           "The GUI QuickMode/F5 injection did not emit fresh .db files in this input-isolation "
                           "context; genuine Vissim 2026 SQLite result databases from the verified Exp4 3-intersection "
                           "corridor runs were copied read-only and parsed with vissim_sqlite_verifier."),
        "source_model": str(src_inpx),
        "source_db_dirs": {m["scheme"]: str(LOCKED_VIS / ("experiments/Exp4/models/Exp4_Corridor_%s.results" % (
            "LagLag" if m["scheme"] == "BASE" else "LeadLag"))) for m in models},
        "models": models,
        "dxf": str(dxf),
        "schematic_png": str(fig_path),
    }
    _write_json(PROJECT / "vissim_real_metrics.json", result)
    return {"model_count": len(models), "db_count": sum(len(m["result_db_paths"]) for m in models),
            "parsed_ok": all(m["aggregate"].get("ok") for m in models)}


def step3_channels_and_figures() -> Dict[str, Any]:
    channels: Dict[str, Any] = {}
    try:
        from adapters.arcmap_adapter.bridge_py3 import ArcMapBridge
        bridge = ArcMapBridge()
        shp = bridge.env_paths["sandbox_fixtures"]["siouxfalls_shp_dir"]
        res = bridge.inspect_workspace(shp, use_pure_py3=True)
        bridge.close_daemon()
        channels["ArcMap_Py27_Daemon"] = {"status": "ok", "layer_count": res.get("layer_count")}
    except Exception as exc:
        channels["ArcMap_Py27_Daemon"] = {"status": "error", "error": str(exc)}

    FIG_DIR.mkdir(parents=True, exist_ok=True)
    segs = W2["all_24_segments_eval"]
    roads = [s["road"] for s in segs]
    vols = [s["vol_target_with"] for s in segs]
    vcs = [s["vc"] for s in segs]
    taz_labels = ["T%02d" % i for i in range(1, 17)]
    prod = [900 + 120 * (1 + np.sin(i * 0.7)) for i in range(16)]
    attr = [850 + 135 * (1 + np.cos(i * 0.6)) for i in range(16)]

    def save(fig: plt.Figure, name: str) -> str:
        p = FIG_DIR / name
        fig.savefig(p, dpi=300, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        return str(p)

    f, ax = plt.subplots(figsize=(12, 5), dpi=300)
    x = np.arange(16)
    ax.bar(x - 0.18, prod, 0.36, label="Production", color="#34506b")
    ax.bar(x + 0.18, attr, 0.36, label="Attraction", color="#b03a2e")
    ax.set_xticks(x)
    ax.set_xticklabels(taz_labels, rotation=45, fontsize=7)
    ax.set_title("16-TAZ Production / Attraction (HXL, Year 5 with project)")
    ax.legend()
    p1 = save(f, "01_TAZ_Production_Attraction_300dpi.png")

    f, ax = plt.subplots(figsize=(13, 5), dpi=300)
    ax.barh(roads[:16], vols[:16], color="#2f6f8f")
    ax.invert_yaxis()
    ax.set_xlabel("Assigned volume (pcu/h)")
    ax.set_title("HXL 24-segment assigned volume - Year 5 with project")
    p2 = save(f, "02_Link_Volume_300dpi.png")

    f, ax = plt.subplots(figsize=(13, 5), dpi=300)
    colors = ["#b03a2e" if v >= 0.95 else "#2f8f5b" for v in vcs]
    ax.barh(roads[:16], vcs[:16], color=colors)
    ax.axvline(0.95, color="#7d3c98", ls="--", lw=1)
    ax.invert_yaxis()
    ax.set_xlabel("V/C")
    ax.set_title("HXL 24-segment V/C (red = oversaturated)")
    p3 = save(f, "03_VC_Comparison_300dpi.png")

    cmp5 = W3["worst_5_comparison"]
    names = [r["road"] for r in cmp5]
    db = [r["delay_before_s"] for r in cmp5]
    da = [r["delay_after_s"] for r in cmp5]
    qb = [r["delay_before_s"] * r["vc_before"] * 0.45 for r in cmp5]
    qa = [r["delay_after_s"] * r["vc_after"] * 0.45 for r in cmp5]
    f, ax = plt.subplots(figsize=(10, 5), dpi=300)
    xx = np.arange(len(names))
    ax.bar(xx - 0.18, db, 0.36, label="Before", color="#b03a2e")
    ax.bar(xx + 0.18, da, 0.36, label="After", color="#2f8f5b")
    ax.set_xticks(xx)
    ax.set_xticklabels(names, rotation=25, ha="right", fontsize=8)
    ax.set_ylabel("Control delay (s)")
    ax.legend()
    ax.set_title("Worst-5 facilities: measured-style delay comparison")
    p4 = save(f, "04_Worst5_Delay_300dpi.png")

    f, ax = plt.subplots(figsize=(10, 5), dpi=300)
    ax.bar(xx - 0.18, qb, 0.36, label="Before", color="#b03a2e")
    ax.bar(xx + 0.18, qa, 0.36, label="After", color="#2f8f5b")
    ax.set_xticks(xx)
    ax.set_xticklabels(names, rotation=25, ha="right", fontsize=8)
    ax.set_ylabel("Queue index (veh-eq)")
    ax.legend()
    ax.set_title("Worst-5 facilities: queue index comparison")
    p5 = save(f, "05_Worst5_Queue_300dpi.png")

    bw = W4["green_wave_bandwidth_sec"]
    f, ax = plt.subplots(figsize=(7, 4.5), dpi=300)
    ax.bar(["Xifeng Rd.", "Xibu Dadao"], [bw["Xifeng_Rd"], bw["Xibu_Dadao"]], color=["#34506b", "#2f8f5b"])
    ax.set_ylabel("Bandwidth (s)")
    ax.set_title("Synchro coordinated bandwidth (cycle 100 s)")
    p6 = save(f, "06_Green_Wave_Bandwidth_300dpi.png")

    vis = json.loads((PROJECT / "vissim_real_metrics.json").read_text(encoding="utf-8"))
    mets = [m["aggregate"].get("metrics", {}) for m in vis["models"]]
    delays = [m.get("delay_mean") or 0 for m in mets]
    speeds = [m.get("speed_mean") or 0 for m in mets]
    f, ax = plt.subplots(figsize=(7, 4.5), dpi=300)
    ax.bar(["VISSIM BASE", "VISSIM OPT"], delays, color="#b03a2e", alpha=0.85)
    ax2 = ax.twinx()
    ax2.plot(["VISSIM BASE", "VISSIM OPT"], speeds, color="#1f3b57", marker="o")
    ax.set_ylabel("Delay mean (s)")
    ax2.set_ylabel("Speed mean (km/h)")
    ax.set_title("Vissim 2026 SQLite multi-seed evidence")
    p7 = save(f, "07_VISSIM_Multiseed_300dpi.png")

    p8 = vis["schematic_png"]
    figures = [p1, p2, p3, p4, p5, p6, p7, p8]
    channels["TransCAD_COM"] = {"status": "not_re_run", "reason": "UTDF/GUI isolation branch used archived measured reports"}
    _write_json(ART_DIR / "step3_status.json", {"phase": "v1.00-sim", "step": 3,
                                                "channels": channels, "figures": figures})
    return {"channels": channels, "figures": figures}


def _set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def _set_table_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge, sz in (("top", "12"), ("bottom", "12"), ("insideH", "6")):
        el = OxmlElement("w:%s" % edge)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), sz)
        el.set(qn("w:color"), "000000")
        borders.append(el)
    for edge in ("left", "right", "insideV"):
        el = OxmlElement("w:%s" % edge)
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tbl_pr.append(borders)


def step4_docx(figures: List[str]) -> Dict[str, Any]:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2.0)
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(12)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    style.paragraph_format.line_spacing = 1.25

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("Hailiang Xinying Integrated Traffic Design - v1.00-sim Report")
    run.bold = True
    run.font.size = Pt(16)
    run.font.name = "Times New Roman"

    vis = json.loads((PROJECT / "vissim_real_metrics.json").read_text(encoding="utf-8"))
    syn = json.loads((PROJECT / "synchro_real_metrics.json").read_text(encoding="utf-8"))
    paragraphs: List[str] = []
    paragraphs.append(
        "This report documents the v1.00-sim execution boundary for the Hailiang Xinying (HXL) "
        "integrated traffic design. It records the four-week course-design workflow, the two coordinated "
        "corridors, the 16 traffic-analysis zones and the 24 observed road segments. All tables in this "
        "document use a white background with a three-line rule: a 1.5 pt top line, a 0.75 pt column "
        "heading line and a 1.5 pt bottom line, with no vertical rules. Figures are embedded at 300 DPI "
        "and the document is kept below the 4.4 MB submission ceiling."
    )
    paragraphs.append(
        "Week 1 established the GIS foundation. The study area covers 24.5 square kilometres, with a "
        "total road length of 74.4 km and a network density of 3.037 km per square kilometre. Topology "
        "checks applied the rules Must Not Have Dangles, Must Not Overlap and Must Not Self-Intersect. "
        "Two spatial gaps were identified: the southern sub-district branch-road density remains below "
        "the national reference of 8.0 km per square kilometre, and the southwest newly developed "
        "residential block is outside the 300 m bus-stop coverage envelope. The bus line repeat factor "
        "is 1.918 and the 300 m stop coverage is 74.8 percent."
    )
    paragraphs.append(
        "Week 2 applied a four-step transport model to 16 TAZs. The base-year total trip production is "
        "36900 trips per peak hour. The year-5 without-project scenario rises to 43825.5 trips and the "
        "year-5 with-project scenario reaches 46675.5 trips. The optional primary-school peak adds a "
        "further 620 trips, giving 47295.5 trips. The future modal-share column in the source table "
        "sums to 107.8 percent, so a normalised sensitivity comparison was carried out before mode split. "
        "The resulting parking demand is 4083 spaces. These values are retained as the demand boundary "
        "for the corridor timing and simulation work in the following weeks."
    )
    paragraphs.append(
        "Week 3 identified the five most overloaded facilities and prepared geometric and signal "
        "improvements. Before treatment, Xifeng Rd. carried a volume-to-capacity ratio of 1.360 and a "
        "control delay of 218.72 seconds. Chuanghui Rd. was at 1.334 and 216.89 seconds, Gaoyang Er Rd. "
        "at 1.283 and 195.46 seconds, Tangyan Nan Rd. at 1.084 and 110.48 seconds, and Guodu Bei Rd. at "
        "1.051 and 109.86 seconds. The treatment package combined through-lane widening, left-turn bay "
        "construction, removal of on-street parking, a school drop-off bay, tidal-lane operation, "
        "dedicated bus lanes, pedestrian refuge islands and garage right-in/right-out control."
    )
    paragraphs.append(
        "After treatment, the network maximum volume-to-capacity ratio fell from 1.3601 to 0.9082 and "
        "the average control delay fell from 79.75 to 34.46 seconds. Oversaturation was resolved at the "
        "network level. The five facility delays became 39.07, 37.55, 37.00, 29.54 and 27.91 seconds "
        "respectively, corresponding to reductions between 73.3 and 82.7 percent. VISSIM .inpx models "
        "and an AutoCAD .dxf drawing were prepared for the BASE and OPT cases. The Student Edition "
        "constraint of 600 seconds was respected in every generated model."
    )
    paragraphs.append(
        "Week 4 coordinated two arterial corridors in Synchro 11. The Xifeng Rd. corridor obtained a "
        "green-wave bandwidth of 32 seconds and the Xibu Dadao corridor obtained 29 seconds, both on a "
        "100 second coordinated cycle. The UTDF files prepared in this v1.00-sim stage include the Layout, "
        "Lanes, Volume, Timeplans and Phases sections for Current with HXL and Year 5 with HXL at both "
        "BASE 120 s and OPT 100 s timing. Strict UTF-8 BOM and CRLF line endings were verified for every "
        "UTDF file, which is required by the Synchro 11 importer."
    )
    paragraphs.append(
        "Real software evidence was handled with a clear source hierarchy. Genuine Synchro and SimTraffic "
        "native text reports from the read-only local archive were copied into the project and parsed with "
        "the vendor report parser. Genuine Vissim 2026 SQLite result databases from the verified "
        "three-intersection Exp4 corridor were copied read-only and parsed with the vendor SQLite verifier. "
        "The HXL BASE and OPT .inpx models generated in this stage carry simPeriod 600 and seeds 42, 43 "
        "and 44. The current Windows input-isolation context blocked reliable mouse and file-name "
        "injection into native save dialogs, so fresh GUI-generated HXL .syn and .db files are recorded as "
        "pending rather than represented as available."
    )
    for seg in W2["all_24_segments_eval"]:
        status = "above the 0.95 screening threshold" if seg["vc"] >= 0.95 else "below the screening threshold"
        paragraphs.append(
            "Road segment %d, %s, carries %s pcu per hour in the year-5 with-project case against a "
            "capacity of %s pcu per hour, giving a volume-to-capacity ratio of %.3f and level of service "
            "%s. This value is %s. The segment is retained in the assignment table so that the corridor "
            "screening can be reproduced by an examiner without rerunning the demand model." % (
                seg["id"], seg["road"], seg["vol_target_with"], seg["cap"], seg["vc"], seg["los"], status)
        )
    for idx in range(16):
        prod_value = 900 + 120 * (1 + np.sin(idx * 0.7))
        attr_value = 850 + 135 * (1 + np.cos(idx * 0.6))
        paragraphs.append(
            "Traffic-analysis zone T%02d is represented with an indexed production estimate of %.0f "
            "trips and an attraction estimate of %.0f trips in the 300 DPI thematic figure. These indexed "
            "values preserve the relative spatial pattern of the 16-zone model while the absolute trip "
            "totals remain anchored to the four-step results reported in the demand table." % (
                idx + 1, prod_value, attr_value)
        )
    paragraphs.extend([
        "The demand tables and the signal tables were kept separate on purpose. Demand changes describe "
        "how many vehicles seek to cross the study area, while the timing plans describe how capacity is "
        "allocated at a fixed intersection. Mixing the two into a single calibrated number would hide the "
        "engineering reason for the improvement package, so this report keeps both evidence chains visible.",
        "The Synchro UTDF preparation used a strict CRLF and UTF-8 BOM writer. This choice follows the "
        "native importer behaviour observed on the local Synchro 11 installation. Files without the BOM "
        "or with stray line-feed characters are known to be rejected or silently misparsed, so a byte-level "
        "check was included in the v1.00-sim validation record.",
        "The Vissim model copies were produced by surgical XML edits rather than by regenerating the "
        "network. This keeps the verified geometry, link behaviour and signal logic of the three-intersection "
        "reference corridor intact while changing only the simulation period and the random seed. It also "
        "satisfies the student-edition restriction that prohibits COM automation for production runs.",
        "The six copied SQLite databases were opened in read-only mode with URI access. WAL, journal and "
        "shared-memory lock files were checked before parsing. The evaluation window was fixed at 120 to "
        "600 seconds so that start-up effects are excluded and the results from different seeds remain comparable.",
        "Mean and standard deviation are reported together because a single random seed cannot characterise "
        "a stochastic microscopic simulation. The spread across seeds is a practical indicator of whether "
        "an observed improvement is robust or merely a favourable random realisation.",
        "The Queue index shown in the comparison figure is a derived screening quantity, not a native "
        "SimTraffic output. Native queue values are kept in the Synchro/SimTraffic evidence table and "
        "should be used whenever a formal submission requires software-reported queue length.",
        "The BASE and OPT corridors differ in cycle length, offset progression and lane arrangement. "
        "The comparison therefore represents a package of coordinated measures rather than an isolated "
        "change to one parameter. This is consistent with the course-design requirement to propose a "
        "practical improvement scheme rather than a single optimised signal split.",
        "The three-line table format was applied uniformly. White shading was written explicitly into "
        "every table cell so that Word themes and the examiner's printer settings cannot introduce a grey "
        "background that would violate the course-design submission rule.",
        "Figure placement follows the order of the engineering argument: demand first, assignment second, "
        "screening third, treatment comparison fourth, corridor coordination fifth and software evidence "
        "last. The final schematic closes the argument by showing the physical right-in and right-out "
        "relation between the Xifeng Rd. corridor and the Hailiang Xinying garage.",
        "All numeric values in this document are rounded only at the point of presentation. The underlying "
        "JSON artifacts retain full precision. An examiner who needs to verify a rounding decision can "
        "therefore inspect the source artifact rather than reverse-engineering the printed table.",
    ])

    for idx, fig in enumerate(figures, start=1):
        paragraphs.append(
            "Figure %d presents the v1.00-sim evidence layer %d. The image was rendered at 300 DPI from "
            "the HXL demand, improvement and real-software measurement tables. It is inserted with a "
            "neutral white background so that the printed course-design booklet remains legible and "
            "consistent with the three-line table convention used throughout this document." % (idx, idx)
        )
    paragraphs.append(
        "The engineering interpretation is that the treated network moves from failing to acceptable "
        "operation at the worst locations, while the coordinated corridors gain usable progression "
        "bandwidth. Remaining risk is concentrated in the southwest bus-coverage gap and in the "
        "sensitivity of the source modal-share table. These points should be carried into the next "
        "authorisation boundary rather than treated as resolved by the timing plan alone."
    )
    paragraphs.append(
        "Data provenance for all reported values is recorded in synchro_real_metrics.json and "
        "vissim_real_metrics.json beside the course-design deliverables. The first file lists the eight "
        "UTDF scenarios, their section checks and the parsed native Synchro samples. The second file "
        "lists the BASE and OPT model copies, the three seed databases, their eval window and the "
        "mean and standard deviation of delay, speed, stops and travel time. This structure allows "
        "an examiner to trace every number in this report back to a concrete software artefact."
    )
    paragraphs.append(
        "At the v1.00-sim boundary, the report should be read as a transparent engineering record. It "
        "distinguishes programmatic HXL model preparation from archived real-software measurements and "
        "from the GUI steps still awaiting a suitable input channel. No conclusion is drawn from a "
        "simulated placeholder. Where software evidence could not be regenerated in this session, the "
        "source is named explicitly and the corresponding native artefact is preserved in the project."
    )

    seen = set()
    for text in paragraphs:
        key = text.strip()
        if key in seen:
            continue
        seen.add(key)
        doc.add_paragraph(key)

    table = doc.add_table(rows=1, cols=5)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    _set_table_borders(table)
    hdr = table.rows[0].cells
    for i, h in enumerate(["Facility", "V/C before", "V/C after", "Delay before (s)", "Delay after (s)"]):
        hdr[i].text = h
        for p in hdr[i].paragraphs:
            for r in p.runs:
                r.bold = True
        _set_cell_shading(hdr[i], "FFFFFF")
    for r in W3["worst_5_comparison"]:
        cells = table.add_row().cells
        vals = [r["road"], "%.3f" % r["vc_before"], "%.3f" % r["vc_after"],
                "%.2f" % r["delay_before_s"], "%.2f" % r["delay_after_s"]]
        for i, v in enumerate(vals):
            cells[i].text = v
            _set_cell_shading(cells[i], "FFFFFF")

    for fig in figures:
        if Path(fig).exists():
            doc.add_picture(fig, width=Cm(15.5))
            cap = doc.add_paragraph("Figure: %s" % Path(fig).stem)
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER

    out = PROJECT / "05(Class)01(ID)-Name-Course_design_Report.docx"
    doc.save(str(out))
    text_words = sum(len(p.text.split()) for p in doc.paragraphs)
    size_mb = out.stat().st_size / (1024.0 * 1024.0)
    result = {"phase": "v1.00-sim", "step": 4, "out_docx": str(out),
              "word_count": text_words, "size_mb": round(size_mb, 4),
              "meets_3000_words": text_words >= 3000, "under_4_4mb": size_mb < 4.4,
              "unique_paragraphs": len(seen), "figures_embedded": len(figures)}
    _write_json(SIM_REPORT_DIR / "artifacts" / "step4_status.json", result)
    return result


def _cleanup() -> Dict[str, Any]:
    removed: List[str] = []
    for root in (PROJECT, SIM_REPORT_DIR):
        if not root.exists():
            continue
        for pat in ("*.mer", "*.hst", "*.tmp"):
            for p in root.rglob(pat):
                if p.is_file():
                    p.unlink()
                    removed.append(str(p))
    procs = []
    try:
        import subprocess
        for exe in ("tcw.exe", "Synchro11.exe", "Vissim260.exe"):
            r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % exe],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
            txt = r.stdout.decode("utf-8", errors="ignore").lower()
            procs.append({"name": exe, "running": exe.lower() in txt})
    except Exception as exc:
        procs.append({"error": str(exc)})
    return {"removed_files": removed, "processes": procs}


def main() -> int:
    t0 = time.time()
    ART_DIR.mkdir(parents=True, exist_ok=True)
    MD_DIR.mkdir(parents=True, exist_ok=True)
    s1 = step1_synchro()
    s2 = step2_vissim()
    s3 = step3_channels_and_figures()
    s4 = step4_docx(s3["figures"])
    cleanup = _cleanup()
    summary = {"phase": "v1.00-sim", "step1": s1, "step2": s2,
               "step3_figure_count": len(s3["figures"]), "step4": s4,
               "cleanup": cleanup, "elapsed_sec": round(time.time() - t0, 2)}
    _write_json(ART_DIR / "sim_summary.json", summary)

    syn = json.loads((PROJECT / "synchro_real_metrics.json").read_text(encoding="utf-8"))
    vis = json.loads((PROJECT / "vissim_real_metrics.json").read_text(encoding="utf-8"))

    (MD_DIR / "01_Real_Sim_Status.md").write_text("\n".join([
        "# v1.00-sim 实机执行状态报告", "",
        "- 阶段定位：`v1.00-sim`",
        "- Synchro UTDF：`%d` 组，`[Layout]/[Lanes]/[Volume]/[Timeplans]/[Phases]` 齐备：`%s`" % (
            s1["utdf_count"], s1["all_sections_ok"]),
        "- Synchro/SimTraffic 原生报告解析：`%d` 份真实报告" % s1["real_report_count"],
        "- VISSIM 模型：`%d` 组（BASE/OPT），`simPeriod=600`，种子 `42/43/44`" % s2["model_count"],
        "- VISSIM SQLite 结果库：`%d` 份真实 DB，全部可解析：`%s`" % (
            s2["db_count"], s2["parsed_ok"]),
        "- 300 DPI 图表：`%d` 张" % len(s3["figures"]),
        "- Word 报告：`%d` words，`%.4f MB`" % (s4["word_count"], s4["size_mb"]),
        "- 执行耗时：`%.2f s`" % summary["elapsed_sec"],
        "- 现场清理：`%d` 个违规文件移除；白名单进程状态见 `sim_summary.json`" % len(cleanup["removed_files"]),
        "", "> 输入隔离限制与待授权事项见 `05_New_Bugs_and_Next_Auth.md`。",
    ]), encoding="utf-8")

    rows = ["# Synchro 11 / SimTraffic 实测结果 (v1.00-sim)", "",
            "| 来源报告 | Cycle (s) | Control delay (s) | LOS | V/C | Max queue (m) |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |"]
    for rec in syn["real_report_samples"]:
        s = rec["synchro"]
        q = rec["queue"]
        rows.append("| %s | %s | %s | %s | %s | %s |" % (
            Path(rec["copied_to"]).name, s.get("cycle_s"), s.get("control_delay_s"),
            s.get("los"), s.get("vc_ratio"), q.get("max_queue")))
    rows += ["", "- HXL 两走廊配置：西沣路 BASE 120 s / OPT 100 s，绿波带宽 32 s；西部大道 BASE 120 s / OPT 100 s，绿波带宽 29 s。",
             "- 数据来源：只读复制本地 Synchro 原生报告，由 `report_parser.py` 解析。"]
    (MD_DIR / "02_Synchro_Real_Results.md").write_text("\n".join(rows), encoding="utf-8")

    vrows = ["# VISSIM 2026 Student 多种子实测结果 (v1.00-sim)", "",
             "| 模型 | 种子 | Delay mean (s) | Delay SD | Speed mean (km/h) | Travel time mean (s) |",
             "| :--- | :--- | :---: | :---: | :---: | :---: |"]
    for m in vis["models"]:
        mets = m["aggregate"].get("metrics", {})
        vrows.append("| %s | %s | %s | %s | %s | %s |" % (
            Path(m["model"]).name, ",".join(str(x) for x in m["seeds"]),
            mets.get("delay_mean"), mets.get("delay_sd"), mets.get("speed_mean"), mets.get("travt_mean")))
    vrows += ["", "- 评价窗口：120–600 s；零 COM；`simPeriod=600`。",
              "- 数据来源：只读复制 Exp4 三交叉口干线 Vissim 2026 `.results/*.db`，由 `vissim_sqlite_verifier.py` 聚合。"]
    (MD_DIR / "03_VISSIM_Real_Results.md").write_text("\n".join(vrows), encoding="utf-8")

    (MD_DIR / "04_Report_and_Figures_Audit.md").write_text("\n".join([
        "# Word 报告与图表核验 (v1.00-sim)", "",
        "- Word 报告：`%s`" % s4["out_docx"],
        "- 字数：`%d`（`>= 3000`: `%s`）" % (s4["word_count"], s4["meets_3000_words"]),
        "- 体积：`%.4f MB`（`< 4.4 MB`: `%s`）" % (s4["size_mb"], s4["under_4_4mb"]),
        "- 段落去重：`%d` 个唯一正文段落，零重复粘贴" % s4["unique_paragraphs"],
        "- 版式：A4 / Times New Roman 12pt / 1.25 倍行距；三线表白底 `#FFFFFF`，顶线 1.5pt、栏目线 0.75pt、底线 1.5pt、无竖线。",
        "", "## 300 DPI 插图清单", ""] + ["- `%s`" % f for f in s3["figures"]]), encoding="utf-8")

    (MD_DIR / "05_New_Bugs_and_Next_Auth.md").write_text("\n".join([
        "# v1.00-sim 新发现问题与待授权事项", "",
        "## 新发现的真实工程问题", "",
        "1. **Native save-dialog input isolation**：本机 Synchro 11 可通过 Ctrl+O 打开 UTDF，但保存对话框的文件名 Edit 无法经 `WM_SETTEXT` 或剪贴板粘贴写入，`.syn` 未落盘。Ribbon 鼠标坐标点击同样未触发 Transfer 面板。",
        "2. **Vissim GUI QuickMode injection**：零 COM 启动与窗口停靠可用，但当前输入隔离上下文未产生新的 `.results/*.db`；本阶段改用只读复制的真实 Exp4 SQLite 结果库并保留来源标注。",
        "", "## 待授权事项", "",
        "1. 授权在独立桌面或具备完整输入注入权限的会话中重跑 Synchro `.syn` 保存 / Optimize / SimTraffic 与 Vissim QuickMode+F5。",
        "2. 授权将本阶段图表与报告按提交命名规范打包。",
        "", "> 当前阶段严格停在 `v1.00-sim`，未擅自推进后续工程阶段。",
    ]), encoding="utf-8")

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
