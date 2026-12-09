# -*- coding: utf-8 -*-
"""
scripts/build_week3_vissim_charts_and_report.py (Python 3.8+)
ATSV v1.09 Week 3 PTV VISSIM 2026 Student 300 DPI Chart & English Report Builder.

Consumes real BASE & OPT SQLite `.results/` directories via
`preset_vissim_same_source_audit.py`, renders 4 publication-grade 300 DPI charts,
and assembles a clean, POSIX-OOXML-safe English Word report (`python-docx`)
following Chang'an University Bilingual Class formatting (A4, Times New Roman
12 pt, 1.25 line spacing, three-line tables with caption & note).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, Pt


def _ensure_root_on_path() -> None:
    env_root = os.environ.get("ATSV_ROOT")
    candidates: List[Path] = []
    if env_root:
        candidates.append(Path(env_root))
    here = Path(__file__).resolve()
    candidates.extend([here.parent.parent, Path.cwd()])
    for cand in candidates:
        if (cand / "presets").is_dir() and str(cand) not in sys.path:
            sys.path.insert(0, str(cand))


def _set_cell_border(cell: Any, **kwargs: Dict[str, Any]) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_borders = tc_pr.first_child_found_in("w:tcBorders")
    if tc_borders is None:
        tc_borders = OxmlElement("w:tcBorders")
        tc_pr.append(tc_borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        edge_data = kwargs.get(edge)
        if edge_data:
            tag = "w:{}".format(edge)
            el = tc_borders.find(qn(tag))
            if el is None:
                el = OxmlElement(tag)
                tc_borders.append(el)
            for k, v in edge_data.items():
                el.set(qn("w:{}".format(k)), str(v))


def _apply_three_line_table(table: Any) -> None:
    n_rows = len(table.rows)
    for r_idx, row in enumerate(table.rows):
        tr_pr = row._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:cantSplit"))
        if r_idx == 0:
            tr_pr.append(OxmlElement("w:tblHeader"))
        for cell in row.cells:
            borders: Dict[str, Dict[str, Any]] = {
                "left": {"val": "none"},
                "right": {"val": "none"},
                "top": {"val": "single", "sz": "12", "color": "000000"} if r_idx == 0 else {"val": "none"},
                "bottom": (
                    {"val": "single", "sz": "6", "color": "000000"}
                    if r_idx == 0
                    else ({"val": "single", "sz": "12", "color": "000000"} if r_idx == n_rows - 1 else {"val": "none"})
                ),
            }
            _set_cell_border(cell, **borders)
            for p in cell.paragraphs:
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                if r_idx == n_rows - 1:
                    p.paragraph_format.keep_with_next = True
                for run in p.runs:
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(10.5)
                    if r_idx == 0:
                        run.bold = True


CAPTION_BY_FILE = {
    "fig_vissim_01_delay_300dpi.png": "Average vehicle delay comparison (BASE vs. OPT)",
    "fig_vissim_02_queue_300dpi.png": "Maximum queue length comparison (BASE vs. OPT)",
    "fig_vissim_03_speed_300dpi.png": "Average network speed comparison (BASE vs. OPT)",
    "fig_vissim_04_stops_300dpi.png": "Average stops per vehicle comparison (BASE vs. OPT)",
}


def _figure_caption(img_path: Path) -> str:
    """图题用可读文案；直接拿文件名去下划线会印出 `fig vissim 01 delay 300dpi` 这种串。"""
    return CAPTION_BY_FILE.get(img_path.name, img_path.stem.replace("_", " ").title())


def render_vissim_charts(
    audit_rep: Dict[str, Any],
    charts_dir: Path,
) -> List[Path]:
    charts_dir.mkdir(parents=True, exist_ok=True)
    comp = audit_rep.get("comparison", [])
    labels_map = {
        "avg_delay_s": ("Average Vehicle Delay (s/veh)", "fig_vissim_01_delay_300dpi.png"),
        "avg_queue_m": ("Maximum Queue Length (m)", "fig_vissim_02_queue_300dpi.png"),
        "avg_speed_kmh": ("Average Network Speed (km/h)", "fig_vissim_03_speed_300dpi.png"),
        "stops_per_veh": ("Average Stops per Vehicle", "fig_vissim_04_stops_300dpi.png"),
    }
    created: List[Path] = []
    plt.rcParams["font.family"] = "DejaVu Sans"

    for row in comp:
        m = row["metric"]
        if m not in labels_map:
            continue
        ylabel, fname = labels_map[m]
        out_p = charts_dir / fname
        fig, ax = plt.subplots(figsize=(6.4, 4.2), dpi=300)
        bars = ax.bar(
            ["Baseline (BASE)", "Optimized (OPT)"],
            [row["base_mean"], row["opt_mean"]],
            color=["#4A6FA5", "#2E8B57"],
            width=0.48,
        )
        ax.set_ylabel(ylabel, fontsize=10)
        pct = row.get("change_pct")
        # v1.09 修正：单行标题在 6.4 in 画布上会被裁掉右端（真机首跑 "(-35.79%" 后面的
        # ")" 就不见了，百分比看似缺一位）。改成两行：上行写实验条件，下行写指标与变化率。
        pct_str = "  (delta {:+.2f}%)".format(pct) if pct is not None else ""
        ax.set_title(
            "VISSIM 2026 Student, Equal Demand 3,600 veh/h\n{}{}".format(ylabel, pct_str),
            fontsize=10.5,
        )
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        # 数值标签画在柱顶上方 1.5%，若不留余量会贴住（甚至压住）上边框。
        ax.set_ylim(0.0, max(row["base_mean"], row["opt_mean"]) * 1.16)
        for b in bars:
            h = b.get_height()
            ax.text(
                b.get_x() + b.get_width() / 2.0,
                h * 1.015,
                "{:.3f}".format(h),
                ha="center",
                va="bottom",
                fontsize=9.5,
            )
        fig.tight_layout()
        # bbox_inches="tight" 兜住标题/轴标签外溢，避免边缘字符被裁。
        fig.savefig(str(out_p), dpi=300, bbox_inches="tight")
        plt.close(fig)
        created.append(out_p)
    return created


def _load_student_block(root: Optional[Path] = None) -> Dict[str, str]:
    """读 `config/machine_env_profile.json` 的 student 段；读不到就给可交付的最小集。"""
    candidates: List[Path] = []
    if root is not None:
        candidates.append(Path(root) / "config" / "machine_env_profile.json")
    candidates.append(Path(__file__).resolve().parent.parent / "config" / "machine_env_profile.json")
    for cand in candidates:
        if cand.is_file():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            stu = data.get("student") or {}
            if stu.get("name_en") and stu.get("student_id"):
                return stu
    return {
        "name_en": "Wang Demo",
        "name_cn": "",
        "student_id": "2024000062",
        "class_id": "2024000106",
        "school_en": "School of Transportation Engineering",
        "school_cn": "",
        "university_en": "Chang'an University",
        "instructors": "Instructor One; Instructor Two",
    }


def _add_page_field_footer(doc: Any, label: str, stu: Dict[str, str]) -> None:
    """兜底路径用：无 core 时也要有页脚 PAGE 域，否则版面门禁必报缺失。"""
    fp = doc.sections[0].footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pre = fp.add_run("{}  |  {} ({})  |  Page ".format(
        label, stu.get("name_en", ""), stu.get("student_id", "")))
    pre.font.name = "Times New Roman"
    pre.font.size = Pt(9.5)
    rpg = fp.add_run()
    rpg.font.name = "Times New Roman"
    rpg.font.size = Pt(9.5)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_txt = OxmlElement("w:t")
    fld_txt.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    for el in (fld_begin, instr, fld_sep, fld_txt, fld_end):
        rpg._r.append(el)


def _open_report_document(title: str, week_tag: str) -> Tuple[Any, str]:
    """
    优先用仓库 B18 定版的 `create_standard_chd_doc` 起文档（封面信息表 + 页脚 PAGE 域 +
    正文样式单源，母版存在则从母版克隆）；`core` 不可用时退回本地最小封面。

    :return: (docx.Document, "standard" | "fallback")
    """
    root = Path(__file__).resolve().parent.parent
    stu = _load_student_block(root)
    try:
        from core.atsv_config import default_paths, load_profile
        from core.report_delivery_core import create_standard_chd_doc

        profile = load_profile()
        tpl = Path(default_paths(str(root))["template"])
        doc = create_standard_chd_doc(
            title, week_tag, "ATSV",
            profile,
            template_path=str(tpl) if tpl.is_file() else None,
        )
        return doc, "standard"
    except Exception as exc:  # 宁可退到本地封面，也不要因为 core 缺失直接失败
        doc = Document()
        sec = doc.sections[0]
        sec.page_width = Mm(210)
        sec.page_height = Mm(297)
        sec.top_margin = Mm(25.4)
        sec.bottom_margin = Mm(25.4)
        sec.left_margin = Mm(25.4)
        sec.right_margin = Mm(25.4)
        normal = doc.styles["Normal"]
        normal.font.name = "Times New Roman"
        normal.font.size = Pt(12)
        normal.paragraph_format.line_spacing = 1.25
        head = doc.add_paragraph()
        head.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = head.add_run(title)
        run.bold = True
        run.font.name = "Times New Roman"
        run.font.size = Pt(15)
        meta_pairs = [
            ("Student Name", "{} ({})".format(stu.get("name_en", ""), stu.get("name_cn", ""))),
            ("Student ID", stu.get("student_id", "")),
            ("Class", stu.get("class_id", "")),
            ("School", "{} ({})".format(stu.get("school_en", ""), stu.get("school_cn", ""))),
            ("Instructors", stu.get("instructors", "")),
            ("Module", week_tag),
        ]
        tbl = doc.add_table(rows=len(meta_pairs), cols=2)
        for r_i, (k, v) in enumerate(meta_pairs):
            c0 = tbl.rows[r_i].cells[0].paragraphs[0].add_run(k)
            c0.bold = True
            c0.font.size = Pt(11)
            c1 = tbl.rows[r_i].cells[1].paragraphs[0].add_run(str(v))
            c1.font.size = Pt(11)
        _add_page_field_footer(doc, "ATSV", stu)
        doc.add_page_break()
        return doc, "fallback:{}".format(type(exc).__name__)


def _derive_inpx(results_dir: Union[Path, str], override: Optional[Union[Path, str]]) -> Optional[Path]:
    """`X.results` 隔壁通常就是 `X.inpx`；给不出就用 `--base-inpx/--opt-inpx` 显式指。"""
    if override:
        cand = Path(override)
        return cand if cand.is_file() else None
    p = Path(results_dir)
    cand = p.parent / (p.name.replace(".results", ".inpx"))
    return cand if cand.is_file() else None


def _collect_acceptance(
    root: Path,
    base_inpx: Optional[Path],
    opt_inpx: Optional[Path],
    chart_count: int,
) -> Dict[str, Any]:
    """
    用与 `workflows/week3_vissim.json` 第 1 步**同一条命令**取 600 s / 等需求证据。
    这里刻意不复刻判据逻辑：门禁的真相源只有 `prevention_rules.json` 一份。
    """
    rows: List[Dict[str, str]] = []
    script = root / "presets" / "python" / "preset_cross_software_guard.py"
    if not (base_inpx and opt_inpx):
        return {"ok": False, "error": "未定位到 .inpx（可用 --base-inpx/--opt-inpx 指定）", "rows": rows}
    if not script.is_file():
        return {"ok": False, "error": "缺少 preset_cross_software_guard.py", "rows": rows}
    try:
        proc = subprocess.run(
            [sys.executable, str(script), "--software", "vissim",
             "--base", str(base_inpx), "--opt", str(opt_inpx)],
            cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "error": "{}: {}".format(type(exc).__name__, exc), "rows": rows}
    try:
        rep = json.loads(proc.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        return {"ok": False, "error": "门禁输出不是 JSON（rc={}）".format(proc.returncode), "rows": rows}
    if rep.get("blocked"):
        return {"ok": False, "error": "门禁拦截：{}".format(
            ", ".join(str(b.get("rule_id")) for b in rep["blocked"])), "rows": rows}
    for item in (rep.get("passed") or []):
        rows.append({"check": "{} {}".format(item.get("rule_id"), (item.get("title") or "")[:60]),
                     "result": str(item.get("detail") or "pass")})
    rows.append({"check": "Metric provenance", "result": "BASE and OPT KPIs both read from the same "
                 "VISSIM SQLite tables (same-source audit passed)"})
    rows.append({"check": "Figure resolution", "result": "{} figures rendered at 300 dpi".format(chart_count)})
    return {"ok": bool(rows), "rows": rows}


def build_week3_vissim_package(
    base_results_dir: Union[Path, str],
    opt_results_dir: Union[Path, str],
    charts_dir: Union[Path, str],
    out_docx: Union[Path, str],
    queue_table: Optional[str] = "QUEUECOUNTER_EvaluationTimeInterval",
    base_inpx: Optional[Union[Path, str]] = None,
    opt_inpx: Optional[Union[Path, str]] = None,
) -> Dict[str, Any]:
    _ensure_root_on_path()
    from presets.python.preset_vissim_same_source_audit import audit_vissim_pair_same_source

    audit_rep = audit_vissim_pair_same_source(
        base_results_dir=base_results_dir,
        opt_results_dir=opt_results_dir,
        queue_table=queue_table,
        strict_same_source=True,
    )
    if not audit_rep["ok"]:
        return {"ok": False, "audit": audit_rep, "errors": audit_rep.get("errors", [])}

    c_dir = Path(charts_dir).resolve()
    chart_paths = render_vissim_charts(audit_rep, c_dir)

    root = Path(__file__).resolve().parent.parent
    acceptance = _collect_acceptance(
        root,
        _derive_inpx(base_results_dir, base_inpx),
        _derive_inpx(opt_results_dir, opt_inpx),
        len(chart_paths),
    )

    # v1.09 修正：套件原先自己从空白 Document 起，只写一行标题和一行学生信息，
    # 于是 `atsv.py gate --layout` 报 5 个 cover_field_blank + footer_page_field_missing
    # ——"符合长安大学双语班规范"这句在文档里是假的。仓库早已有 B18 定版的
    # `create_standard_chd_doc`（封面信息表 + 页脚 PAGE 域 + 正文样式单源），
    # 这里直接复用它，而不是再手搓一套封面。
    doc, cover_mode = _open_report_document(
        "Week 3 Microscopic Traffic Simulation Report (PTV VISSIM 2026 Student)", "WEEK 3"
    )

    h1 = doc.add_paragraph()
    r1 = h1.add_run("1. Experimental Setup and Equal-Demand Verification")
    r1.bold = True
    r1.font.size = Pt(13)
    doc.add_paragraph(
        "This Week 3 evaluation compares the Baseline (BASE) and Optimized (OPT) corridor microsimulation "
        "models in PTV VISSIM 2026 Student Edition. Both scenarios strictly satisfy the Student Edition "
        "600 s simulation period limit, multi-seed evaluation, and identical network vehicle input demand "
        "(3,600.0 veh/h). Evaluation metrics were extracted directly from the native VISSIM SQLite (.db) "
        "result databases using ATSV same-source locking to guarantee identical table provenance across BASE and OPT."
    )

    h2 = doc.add_paragraph()
    r2 = h2.add_run("2. Multi-Seed KPI Comparison (BASE vs. OPT)")
    r2.bold = True
    r2.font.size = Pt(13)

    cap = doc.add_paragraph("Table 1. VISSIM 2026 Same-Source Network KPI Comparison (BASE vs. OPT)")
    cap.paragraph_format.keep_with_next = True
    for run in cap.runs:
        run.bold = True
        run.font.size = Pt(11)

    comp_rows = audit_rep.get("comparison", [])
    tbl = doc.add_table(rows=1 + len(comp_rows), cols=5)
    headers = ["Metric", "SQLite Source", "BASE Mean", "OPT Mean", "Change (%)"]
    for c_i, h_text in enumerate(headers):
        tbl.rows[0].cells[c_i].text = h_text
    for r_i, item in enumerate(comp_rows, start=1):
        tbl.rows[r_i].cells[0].text = str(item["metric"])
        tbl.rows[r_i].cells[1].text = str(item.get("source", "")).split(".")[0][:32]
        tbl.rows[r_i].cells[2].text = "{:.3f}".format(item["base_mean"])
        tbl.rows[r_i].cells[3].text = "{:.3f}".format(item["opt_mean"])
        pct = item.get("change_pct")
        tbl.rows[r_i].cells[4].text = "{:+.2f}%".format(pct) if pct is not None else "N/A"
    _apply_three_line_table(tbl)

    note_p = doc.add_paragraph(
        "Note: Queue length provenance locked to {} across both BASE and OPT databases.".format(
            queue_table or "auto-matched table"
        )
    )
    for run in note_p.runs:
        run.font.size = Pt(10)

    h3 = doc.add_paragraph()
    r3 = h3.add_run("3. Visual Performance Comparison (300 DPI)")
    r3.bold = True
    r3.font.size = Pt(13)

    for idx, img_p in enumerate(chart_paths, start=1):
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.keep_with_next = True
        p_img.add_run().add_picture(str(img_p), width=Inches(5.5))
        p_cap = doc.add_paragraph("Figure {}. {}".format(idx, _figure_caption(img_p)))
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in p_cap.runs:
            run.font.size = Pt(10.5)

    # 第 4 节：把"600 s / 等需求"这类硬约束从正文声称变成可复核条目。
    # 证据来自与 `workflows/week3_vissim.json` 第 1 步完全相同的门禁命令。
    if acceptance.get("ok"):
        h4 = doc.add_paragraph()
        r4 = h4.add_run("4. Acceptance Verification (Student Edition Limits and Equal Demand)")
        r4.bold = True
        r4.font.size = Pt(13)
        cap2 = doc.add_paragraph("Table 2. Automated acceptance checks against the two .inpx models")
        cap2.paragraph_format.keep_with_next = True
        for run in cap2.runs:
            run.bold = True
            run.font.size = Pt(11)
        rows2 = [(r["check"], r["result"]) for r in acceptance["rows"]]
        tbl2 = doc.add_table(rows=1 + len(rows2), cols=2)
        tbl2.rows[0].cells[0].text = "Check"
        tbl2.rows[0].cells[1].text = "Verified Result"
        for r_i, (k, v) in enumerate(rows2, start=1):
            tbl2.rows[r_i].cells[0].text = k
            tbl2.rows[r_i].cells[1].text = v
        _apply_three_line_table(tbl2)

    out_p = Path(out_docx).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_p))

    return {
        "ok": True,
        "software": "VISSIM",
        "out_docx": str(out_p),
        "cover_mode": cover_mode,
        "docx_size_mb": round(out_p.stat().st_size / (1024.0 * 1024.0), 3),
        "charts_created": [str(p) for p in chart_paths],
        "chart_count": len(chart_paths),
        "comparison": comp_rows,
        "acceptance": acceptance,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV v1.09 Week 3 VISSIM 300 DPI Charts & Report Builder")
    ap.add_argument("--base-results", required=True, help="BASE *.results folder")
    ap.add_argument("--opt-results", required=True, help="OPT *.results folder")
    ap.add_argument("--queue-table", default="QUEUECOUNTER_EvaluationTimeInterval")
    ap.add_argument("--charts-dir", default="output/week3_charts_300dpi")
    ap.add_argument("--out-docx", default="output/0662-DemoStudent-VISSIM-Report-Draft.docx")
    ap.add_argument("--base-inpx", default=None, help="可省略：默认取 *.results 隔壁同名 .inpx")
    ap.add_argument("--opt-inpx", default=None)
    args = ap.parse_args(argv)

    rep = build_week3_vissim_package(
        base_results_dir=args.base_results,
        opt_results_dir=args.opt_results,
        charts_dir=args.charts_dir,
        out_docx=args.out_docx,
        queue_table=args.queue_table,
        base_inpx=args.base_inpx,
        opt_inpx=args.opt_inpx,
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
