# -*- coding: utf-8 -*-
"""
core/report_delivery_core.py  (Python 3.8+, v1.02)

统一报告构建、严格 POSIX OOXML 门禁、PDF 导出与洁净提交 ZIP 打包器。

v1.02 相对 v1.01 的实质变更（每条都对应一次真实返工）：
  1. **新增三线表与表注**（v1.01 的 docstring 声称支持，但代码里根本没有实现，
     只有封面信息表）。表注用 w:keepNext 绑定到表格末行，物理上不可能与表格分离，
     也不可能被挤到下一张图的图题上方。
  2. **新增图题/表题与结构校验**。add_table_caption 置 keepNext 保证表题不孤行；
     validate_layout 走 XML 邻接关系做机器校验，不再靠人眼翻 PDF。
  3. **门禁从 assert 改为显式异常**。assert 在 python -O 下会被编译器整个删掉，
     等于门禁失效——这是最危险的一类“假绿”。
  4. **门禁增加体积上限**（读 profile 的 max_docx_mb，默认 4.4MB）与
     [Content_Types].xml 存在性校验，防止 Word 打不开的残包被当成合格件。
  5. **Word COM 严格释放**。v1.01 在 SaveAs 抛异常时既不 Close 也不 Quit，
     会残留 WINWORD.EXE 僵尸进程，第二份报告起开始报
     "无法打开文档：文件已被占用"。现在 finally 兜底 + 只清理本进程新起的 WINWORD。
  6. **LibreOffice 回退先探测可执行文件**，不再把 CalledProcessError 裸抛给上层。
  7. **打包器增加必需文件清单校验**（自动识别空文件），目录排除改为 endswith，
     避免 "xxx.gdb_backup" 被误排除、"my_gdb" 漏排除。

v1.02.1（吸收 Gemini 反馈后合并，未采纳其整文件替换——那版缺 12 个函数并回退了 assert 门禁）：
  8. **表注前缀改为可配置白名单**（注/资料来源/数据来源/来源/Note/Source/Data source），
     要求带冒号，避免把正文"来源分析表明…"误判为表注。
  9. **create_standard_chd_doc 支持真克隆母版**（template_path），先取分页符位置再改封面，
     否则改标题会连带清掉分页符，导致示例正文残留在正式报告里。
 10. **新增 shrink_figures_to_fit**：超体积时 300→200→150 DPI 阶梯只重采样插图，
     每步回读校验可打开，仍超则抛错并列体积 Top5，不静默降质。
 11. **validate_layout 扩三条硬校验**：封面必填字段非空、页脚存在真实 PAGE 域、
     图表编号连续（只认居中题注，防止正文"表 1 显示…"被误计）。
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime

from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor, Emu
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls

try:  # 包内导入：from core import report_delivery_core
    from .atsv_errors import (
        AtsvReportError, AtsvPosixGateError, AtsvDocSizeGateError,
        AtsvPdfExportError, AtsvPackError, AtsvBundleIncompleteError,
    )
except ImportError:  # 直接执行：python core/report_delivery_core.py
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from core.atsv_errors import (
        AtsvReportError, AtsvPosixGateError, AtsvDocSizeGateError,
        AtsvPdfExportError, AtsvPackError, AtsvBundleIncompleteError,
    )

NAVY = RGBColor(0x1B, 0x36, 0x5D)
CHARCOAL = RGBColor(0x22, 0x22, 0x22)
MUTED = RGBColor(0x55, 0x55, 0x55)

# 只按**扩展名**排除，不做子串匹配（子串会把 xxx.gdb_backup 一起误杀）
# .lok 是 TransCAD 的读锁文件（不是 .lock），实测每个地理文件都会生成一个，
# 打进提交包毫无意义，且容易被误认为数据文件。
EXCLUDED_PACK_EXTS = (".tmp", ".bak", ".lock", ".lok", ".log", ".pyc",
                      ".hst", ".mer", ".err", ".posix.tmp")
# 只按**目录名后缀/全等**排除
EXCLUDED_PACK_DIR_SUFFIX = (".gdb", ".posix.tmp")
EXCLUDED_PACK_DIR_NAMES = ("__pycache__", "_scratch", ".git", ".idea", ".venv")
# 冒烟/调试目录：默认不进入交付包（B15）。用**前缀**匹配，故 deploy_smoke_20261125 也能命中。
EXCLUDED_SMOKE_DIR_PREFIXES = ("unittest_smoke", "deploy_smoke", "verify_smoke")

DEFAULT_MAX_DOCX_MB = 4.4
DEFAULT_DPI_LADDER = (300, 200, 150)

# 表注前缀白名单（B05）。学术报告的"资料来源/数据来源"长期被旧正则漏判，
# 现在改为可配置：优先读 profile 的 report_format_policy.table_note_prefixes，
# 缺省用这张表。**必须带冒号才算表注**，否则正文里"来源分析表明…"会被误判。
DEFAULT_TABLE_NOTE_PREFIXES = (
    "注：", "注:",
    "资料来源：", "资料来源:", "数据来源：", "数据来源:", "来源：", "来源:",
    "Note:", "Note：", "Source:", "Source：", "Data source:", "Data source：",
)


# =====================================================================  基础样式
def set_font_tnr(run, size_pt=12, bold=False, italic=False, color=CHARCOAL):
    """把 run 强制为 Times New Roman（含 ascii/hAnsi/cs，东亚字符用宋体），并设字号/加粗/颜色。"""
    run.font.name = "Times New Roman"
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), "Times New Roman")
    rFonts.set(qn("w:hAnsi"), "Times New Roman")
    rFonts.set(qn("w:cs"), "Times New Roman")
    rFonts.set(qn("w:eastAsia"), "SimSun")


def _set_par_keep_next(par, keep=True):
    """
    给段落设 keepNext。表格末行设它 → 行与紧随其后的段落（表注）不可分页。

    坑：直接 pPr.append(w:keepNext) 会把它追加到 w:spacing / w:jc 之后，
    违反 ECMA-376 中 w:pPr 子元素的**严格顺序**（keepNext 必须在 spacing/ind/jc 之前）。
    Word 通常容忍，但遇到严格校验器或"修复"提示就会丢属性——所以走 python-docx
    自带的 keep_with_next 属性，由它按 schema 正确插入。
    """
    par.paragraph_format.keep_with_next = bool(keep)


# w:trPr 子元素的 schema 顺序（截取本项目用到的部分）
_TRPR_ORDER = ("cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter",
               "cantSplit", "trHeight", "tblHeader", "tblCellSpacing")


def _set_row_flags(row, cant_split=True, header=False):
    """一次性设 cantSplit / tblHeader，并在最后按 schema 顺序重排 w:trPr 子元素。"""
    trPr = row._tr.get_or_add_trPr()
    want = []
    if cant_split:
        want.append("cantSplit")
    if header:
        want.append("tblHeader")
    for name in want:
        tag = qn("w:" + name)
        if trPr.find(tag) is None:
            trPr.append(OxmlElement("w:" + name))
    order = {qn("w:" + n): i for i, n in enumerate(_TRPR_ORDER)}
    children = sorted(list(trPr), key=lambda el: order.get(el.tag, len(_TRPR_ORDER)))
    for el in list(trPr):
        trPr.remove(el)
    for el in children:
        trPr.append(el)


def _border(side, sz, color="000000", val="single"):
    return '<w:%s w:val="%s" w:sz="%d" w:space="0" w:color="%s"/>' % (side, val, sz, color)


# =====================================================================  文档骨架
def _clone_master_template(template_path, report_title, week_tag, stu, rep):
    """
    真正克隆母版（B06）：保留页面几何、样式表、页脚 PAGE 域，原位改写封面，
    再删除**分页符之后**的示例正文。母版结构不合预期时返回 None，由调用方退回
    程序化新建——绝不"克隆一半"，否则示例正文会残留在正式报告里。
    """
    if not os.path.exists(template_path):
        return None
    doc = Document(template_path)
    body = doc.element.body
    children = list(body)

    # 1) 先定位分页符元素：必须在改封面**之前**取。
    #    改标题会 clear() 段落，若该段正好含分页符，分页符会被一并清掉，
    #    后续"按分页符切分"就会失效——这是克隆模板最常见的静默污染源。
    pb_index = None
    for i, el in enumerate(children):
        if el.tag.split("}")[-1] != "p":
            continue
        for br in el.iter(qn("w:br")):
            if (br.get(qn("w:type")) or "") == "page":
                pb_index = i
                break
        if pb_index is not None:
            break
    if pb_index is None:
        return None

    # 2) 封面标题：替换含 [Replace / 以 Week 开头的那一段
    for p in doc.paragraphs:
        t = p.text.strip()
        if "[Replace" in t or t.startswith("Week "):
            p.clear()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            set_font_tnr(p.add_run(report_title), 18.5, bold=True, color=CHARCOAL)
            break

    # 3) 封面信息表原位填充
    meta_map = {
        "Student Name": "%s (%s)" % (stu["name_en"], stu.get("name_cn", "")),
        "Student ID": stu["student_id"],
        "Class": stu["class_id"],
        "School": "%s (%s)" % (stu.get("school_en", ""), stu.get("school_cn", "")),
        "Instructors": stu.get("instructors", ""),
        "Module": week_tag,
    }
    if doc.tables:
        for row in doc.tables[0].rows:
            if len(row.cells) < 2:
                continue
            key = row.cells[0].text.strip()
            if key in meta_map:
                cell = row.cells[1]
                cell.paragraphs[0].clear()
                set_font_tnr(cell.paragraphs[0].add_run(str(meta_map[key])), 11.5, color=CHARCOAL)

    # 4) 删除分页符之后的示例正文（保留分页符段本身与 sectPr）
    for el in children[pb_index + 1:]:
        if el.tag.split("}")[-1] == "sectPr":
            continue
        body.remove(el)
    return doc


def create_standard_chd_doc(report_title, week_tag, footer_label, profile, template_path=None):
    """
    新建一份 A4 长安大学双语班标准报告（封面 + 页脚 + 正文样式）。

    :param profile: AtsvProfile 实例或等价 dict（需含 student / report_format_policy）。
    :param template_path: 给定时**从母版克隆**（格式单源）；母版缺失或结构不合预期时
                          退回程序化新建，两种路径输出规格一致（同页边距/字号/行距/页脚域）。
    """
    rep = getattr(profile, "report_policy", None) or profile.get("report_format_policy", {})
    stu = getattr(profile, "student", None) or profile["student"]

    margin = float(rep.get("margin_inches", 1.0))
    body_pt = float(rep.get("body_pt", 12))
    ls = float(rep.get("line_spacing", 1.25))
    font = str(rep.get("font_family", "Times New Roman"))

    if template_path:
        cloned = _clone_master_template(template_path, report_title, week_tag, stu, rep)
        if cloned is not None:
            return cloned

    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Inches(margin)
    sec.bottom_margin = Inches(margin)
    sec.left_margin = Inches(margin)
    sec.right_margin = Inches(margin)
    sec.different_first_page_header_footer = True

    normal = doc.styles["Normal"]
    normal.font.name = font
    normal.font.size = Pt(body_pt)
    normal.paragraph_format.line_spacing = ls
    normal.paragraph_format.space_after = Pt(6)

    # ---- 页脚：首页（封面）不显示，正文页显示 标签 | 姓名(学号) | Page N
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font_tnr(fp.add_run("%s  |  %s (%s)  |  Page " % (
        footer_label, stu["name_en"], stu["student_id"])), 9.5, color=MUTED)

    rpg = fp.add_run()
    set_font_tnr(rpg, 9.5, color=MUTED)
    fld1 = OxmlElement("w:fldChar"); fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve"); instr.text = "PAGE"
    fld3 = OxmlElement("w:fldChar"); fld3.set(qn("w:fldCharType"), "separate")
    fld4 = OxmlElement("w:t"); fld4.text = "1"
    fld2 = OxmlElement("w:fldChar"); fld2.set(qn("w:fldCharType"), "end")
    for el in (fld1, instr, fld3, fld4, fld2):
        rpg._r.append(el)

    # ---- 封面
    for text, sz, bold, ital, col, sb, sa in [
        (str(stu["university_en"]).upper(), 18, True, False, NAVY, 30, 4),
        (stu.get("school_en", ""), 13.5, False, False, CHARCOAL, 0, 4),
        (stu.get("program_en", ""), 11.5, False, True, MUTED, 0, 40),
        ("INTEGRATED TRAFFIC DESIGN - COURSE DESIGN REPORT", 13, True, False, NAVY, 0, 10),
        (report_title, 18.5, True, False, CHARCOAL, 6, 10),
        ("Study Site: Hailiang Xinyingli (HXL) Residential Development, Southwestern Xi'an",
         12, False, True, MUTED, 0, 50),
    ]:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(sb)
        p.paragraph_format.space_after = Pt(sa)
        p.paragraph_format.line_spacing = ls
        set_font_tnr(p.add_run(text), sz, bold=bold, italic=ital, color=col)

    meta = [
        ("Student Name", "%s (%s)" % (stu["name_en"], stu.get("name_cn", ""))),
        ("Student ID", stu["student_id"]),
        ("Class", stu["class_id"]),
        ("School", "%s (%s)" % (stu.get("school_en", ""), stu.get("school_cn", ""))),
        ("Instructors", stu.get("instructors", "")),
        ("Module", week_tag),
    ]
    tbl = doc.add_table(rows=len(meta), cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl._tbl.tblPr.append(parse_xml(
        '<w:tblBorders %s>' % nsdecls("w")
        + _border("top", 8, "1B365D") + _border("bottom", 8, "1B365D")
        + _border("insideH", 4, "DDDDDD")
        + _border("left", 0, val="none") + _border("right", 0, val="none")
        + _border("insideV", 0, val="none")
        + '</w:tblBorders>'
    ))
    for i, (k, v) in enumerate(meta):
        row = tbl.rows[i]
        _set_row_flags(row, cant_split=True)
        row.cells[0].width = Inches(1.75)
        row.cells[1].width = Inches(4.45)
        p0 = row.cells[0].paragraphs[0]; p0.paragraph_format.space_after = Pt(0)
        set_font_tnr(p0.add_run(k), 11.5, bold=True, color=NAVY)
        p1 = row.cells[1].paragraphs[0]; p1.paragraph_format.space_after = Pt(0)
        set_font_tnr(p1.add_run(str(v)), 11.5, color=CHARCOAL)

    doc.add_page_break()
    return doc


# =====================================================================  三线表
def add_table_caption(doc, text, size_pt=10.5):
    """
    表题置于表格**上方**（中文科技写作规范），并置 keepNext 使表题不与其表分离。
    """
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.0
    _set_par_keep_next(p, True)
    set_font_tnr(p.add_run(text), size_pt, bold=True, color=CHARCOAL)
    return p


def add_three_line_table(doc, headers, rows, col_widths_in=None, size_pt=10.5,
                         align=None, header_align=WD_ALIGN_PARAGRAPH.CENTER,
                         note=None, note_prefix="注："):
    """
    插入标准学术三线表（white_three_line）：
      - 顶线 1pt、表头下线 0.5pt、底线 1pt，**无竖线**
      - 表头跨页重复（w:tblHeader）+ 行不跨页断开（w:cantSplit）
      - 单元格内无额外段前后距，行高紧凑，避免表体被撑散
    :param headers: 表头文字列表
    :param rows:    二维数据（元素会被 str()）
    :param col_widths_in: 列宽（英寸）列表，缺省按等分推断
    :param align:   每列对齐方式（WD_ALIGN_PARAGRAPH.*），缺省数值列右对齐/文本列左对齐
    :param note:    表注文字。**强烈建议用这个参数而不是事后单独调 add_table_note**，
                    这样“插表 + 绑表注 + 末行 keepNext”在一个原子操作里完成，
                    中间不可能被其他元素插入（PIT-007 的返工就是插表与写表注之间被插图打断）。
    """
    headers = [str(h) for h in headers]
    ncol = len(headers)
    if ncol == 0:
        raise AtsvReportError("三线表至少需要一列")
    for i, r in enumerate(rows):
        if len(r) != ncol:
            raise AtsvReportError("三线表第 %d 行列数与表头不一致" % (i + 1),
                                  expected=ncol, got=len(r))

    tbl = doc.add_table(rows=len(rows) + 1, cols=ncol)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl._tbl.tblPr.append(parse_xml(
        '<w:tblBorders %s>' % nsdecls("w")
        + _border("top", 12) + _border("bottom", 12) + _border("insideH", 0, val="none")
        + _border("left", 0, val="none") + _border("right", 0, val="none")
        + _border("insideV", 0, val="none")
        + '</w:tblBorders>'
    ))

    text_w = 6.27  # A4 21cm - 两侧 1 inch 边距 ≈ 6.27 in
    if not col_widths_in:
        col_widths_in = [text_w / ncol] * ncol
    if len(col_widths_in) != ncol:
        raise AtsvReportError("列宽数量与表头列数不一致",
                              widths=len(col_widths_in), columns=ncol)

    if align is None:
        align = []
        for c in range(ncol):
            numeric = all(_looks_numeric(r[c]) for r in rows) if rows else False
            align.append(WD_ALIGN_PARAGRAPH.RIGHT if numeric else WD_ALIGN_PARAGRAPH.LEFT)

    def _fill(cell, text, bold, al):
        cell.width = Inches(col_widths_in[c_idx])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = al
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.line_spacing = 1.0
        set_font_tnr(p.add_run(text), size_pt, bold=bold, color=CHARCOAL)

    # 表头
    hrow = tbl.rows[0]
    _set_row_flags(hrow, cant_split=True, header=True)
    for c_idx in range(ncol):
        _fill(hrow.cells[c_idx], headers[c_idx], True, header_align)
    # 表头行下边线（0.5pt）
    for cell in hrow.cells:
        tcPr = cell._tc.get_or_add_tcPr()
        tcPr.append(parse_xml('<w:tcBorders %s>%s</w:tcBorders>' % (
            nsdecls("w"), _border("bottom", 6))))

    # 表体
    for r_idx, r in enumerate(rows):
        row = tbl.rows[r_idx + 1]
        _set_row_flags(row, cant_split=True)
        for c_idx in range(ncol):
            _fill(row.cells[c_idx], str(r[c_idx]), False, align[c_idx])

    # 末行段落 keepNext → 与紧随其后的表注绑定
    for cell in tbl.rows[-1].cells:
        for p in cell.paragraphs:
            _set_par_keep_next(p, True)

    if note:
        add_table_note(doc, note, prefix=note_prefix)
    return tbl


def add_table_note(doc, note_text, prefix="注：", size_pt=9):
    """
    表注紧贴表格下方：段前 2pt、段后 8pt、单倍行距、左对齐、无首行缩进。
    必须紧跟 add_three_line_table 之后调用，配合表末行 keepNext 形成物理绑定。
    """
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.first_line_indent = Pt(0)
    p.paragraph_format.left_indent = Pt(0)
    set_font_tnr(p.add_run(prefix + note_text), size_pt, color=MUTED)
    return p


def add_figure(doc, image_path, caption, width_inches=5.6, size_pt=10.5):
    """
    插图 + 图题（图题在图**下方**，中文规范），并置图段 keepNext 保证图题不被挤到下一页。
    """
    if not os.path.exists(image_path):
        raise AtsvReportError("插图文件不存在", path=image_path)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    _set_par_keep_next(p, True)
    p.add_run().add_picture(image_path, width=Inches(width_inches))

    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_before = Pt(2)
    cap.paragraph_format.space_after = Pt(10)
    cap.paragraph_format.line_spacing = 1.0
    set_font_tnr(cap.add_run(caption), size_pt, bold=False, color=CHARCOAL)
    return p, cap


def add_body_paragraph(doc, text, size_pt=12, first_line_indent_in=0.25, align=None):
    """正文段：首行缩进、TNR、行距继承 Normal。"""
    p = doc.add_paragraph()
    p.alignment = align or WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.first_line_indent = Inches(first_line_indent_in)
    set_font_tnr(p.add_run(text), size_pt, color=CHARCOAL)
    return p


def add_heading(doc, text, level=1):
    """标题：一级 14pt / 二级 12pt 加粗，深蓝，段前后距固定。"""
    size = 14 if level == 1 else 12
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(6 if level == 1 else 4)
    p.paragraph_format.line_spacing = 1.25
    _set_par_keep_next(p, True)
    set_font_tnr(p.add_run(text), size, bold=True, color=NAVY)
    return p


def add_page_number_note(doc, text):
    """正文结束处的补充说明（灰字小号）。"""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    set_font_tnr(p.add_run(text), 9, italic=True, color=MUTED)
    return p


# =====================================================================  版面结构校验
_RE_TAB_CAP = re.compile(r"^(表|Table)\s*\d")
_RE_FIG_CAP = re.compile(r"^(图|Figure|Fig\.)\s*\d")
# 编号连续性用：抓首个编号；`表 1-1` 这类分节编号不参与主序列
_RE_TAB_NUM = re.compile(r"^(?:表|Table)\s*(\d+)(?!\s*[-–]\s*\d)")
_RE_FIG_NUM = re.compile(r"^(?:图|Figure|Fig\.?)\s*(\d+)(?!\s*[-–]\s*\d)")
# Windows 反斜杠绝对路径（盘符形式 C:\ 或 UNC 形式 \\host\share）——正文出现即交付瑕疵
_RE_WINPATH = re.compile(r"[A-Za-z]:\\|\\\\[^\s\\]+\\")

DEFAULT_REQUIRED_COVER_FIELDS = ("Student Name", "Student ID", "Class", "School", "Instructors")


def get_table_note_prefixes(profile=None):
    """取表注前缀白名单：优先 profile 的 report_format_policy.table_note_prefixes。"""
    if profile is None:
        return tuple(DEFAULT_TABLE_NOTE_PREFIXES)
    rep = getattr(profile, "report_policy", None) or profile.get("report_format_policy", {}) or {}
    custom = rep.get("table_note_prefixes")
    return tuple(custom) if custom else tuple(DEFAULT_TABLE_NOTE_PREFIXES)


def is_table_note_paragraph(text, prefixes=None):
    """
    判断一段文字是不是表注（B05）。

    旧实现只认 `注：/Note:`，而学术报告最常用的 `资料来源：/数据来源：/Source:` 全部漏判，
    门禁等于对它们失效。现在改为白名单前缀匹配，并要求**带冒号**——
    正文里"来源分析表明…"这类无冒号句子不会被误判成表注。
    """
    t = (text or "").strip()
    if not t:
        return False
    for pfx in (prefixes if prefixes is not None else DEFAULT_TABLE_NOTE_PREFIXES):
        if t.startswith(pfx):
            return True
    return False


def validate_layout(docx_path, profile=None):
    """
    机器校验版面结构。返回
    {"ok": bool, "passed": bool(同 ok，兼容旧调用), "problems": [dict], "errors": [str], ...}。

    检查项：
      1. 每个表注段落的**前一个 body 元素**必须是 w:tbl（表注紧贴其表）；
      2. 表注段不得出现在图题段之前（表注跑到图下方的典型错位）；
      3. 紧随表注的表格，末行段落必须带 keepNext（否则长表跨页时表注会脱离）；
      4. 全文段落不得出现反斜杠路径；
      5. 封面必填字段非空且无 [Replace/[TBD 占位符（B18）；
      6. 页脚存在真实 PAGE 域（B18）；
      7. 图/表编号连续无跳号（B18）。
    """
    doc = Document(docx_path)
    body = doc.element.body
    prefixes = get_table_note_prefixes(profile)
    problems = []

    children = list(body)
    prev_kind = None

    def _para_text(el):
        return "".join(n.text or "" for n in el.iter(qn("w:t"))).strip()

    for idx, ch in enumerate(children):
        tag = ch.tag.split("}")[-1]
        if tag == "p":
            text = _para_text(ch)
            if is_table_note_paragraph(text, prefixes) and prev_kind != "tbl":
                problems.append({
                    "kind": "note_not_bound_to_table",
                    "index": idx,
                    "text": text[:40],
                    "prev": prev_kind,
                })
            # 检测正文里出现 Windows 反斜杠绝对路径（POSIX 门禁只查包内条目，
            # 查不到"正文里写 C:\path\to\software\..."这种更隐蔽的交付瑕疵）
            if _RE_WINPATH.search(text):
                problems.append({"kind": "backslash_in_text", "index": idx,
                                 "text": text[:60]})
            prev_kind = "p"
        elif tag == "tbl":
            # 只有**紧随其后就是表注**的表格才要求末行 keepNext；
            # 封面信息表后面是分页符，不能同样要求（首版在此处误报）。
            nxt = children[idx + 1] if idx + 1 < len(children) else None
            if nxt is not None and nxt.tag.split("}")[-1] == "p" \
                    and is_table_note_paragraph(_para_text(nxt), prefixes):
                trs = ch.findall(qn("w:tr"))
                if trs and not trs[-1].findall(".//" + qn("w:keepNext")):
                    problems.append({"kind": "table_note_unbound", "index": idx,
                                     "table_rows": len(trs),
                                     "next_text": _para_text(nxt)[:40]})
            prev_kind = "tbl"

    # ---- 5. 封面必填字段（B18）
    rep = getattr(profile, "report_policy", None) or (
        profile.get("report_format_policy", {}) if isinstance(profile, dict) else {}) or {}
    required = rep.get("required_cover_fields") or DEFAULT_REQUIRED_COVER_FIELDS
    cover = {}
    if doc.tables:
        for row in doc.tables[0].rows:
            if len(row.cells) >= 2:
                cover[row.cells[0].text.strip()] = row.cells[1].text.strip()
    for field in required:
        val = cover.get(field, "")
        if not val or "[Replace" in val or "[TBD" in val:
            problems.append({"kind": "cover_field_blank", "field": field, "value": val[:40]})

    # ---- 6. 页脚 PAGE 域（B18）
    has_page_field = False
    for sec in doc.sections:
        for ftr in (sec.footer, sec.first_page_footer):
            try:
                xml_txt = ftr._element.xml
            except Exception:
                continue
            if "instrText" in xml_txt and "PAGE" in xml_txt:
                has_page_field = True
                break
        if has_page_field:
            break
    if not has_page_field:
        problems.append({"kind": "footer_page_field_missing"})

    # ---- 7. 图/表编号连续（B18）。只认**居中的**题注段，避免正文"表 1 显示…"被误计。
    fig_nums, tab_nums = [], []
    for p in doc.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        centered = (p.alignment == WD_ALIGN_PARAGRAPH.CENTER)
        if not centered:
            continue
        m = _RE_FIG_NUM.match(t)
        if m:
            fig_nums.append(int(m.group(1)))
            continue
        m = _RE_TAB_NUM.match(t)
        if m:
            tab_nums.append(int(m.group(1)))
    if fig_nums and fig_nums != list(range(1, len(fig_nums) + 1)):
        problems.append({"kind": "figure_numbering", "sequence": fig_nums})
    if tab_nums and tab_nums != list(range(1, len(tab_nums) + 1)):
        problems.append({"kind": "table_numbering", "sequence": tab_nums})

    errors = ["%s%s" % (p["kind"], ": " + str(p.get("text") or p.get("field")
                                             or p.get("sequence") or "") if len(p) > 1 else "")
              for p in problems]
    ok = len(problems) == 0
    return {
        "ok": ok,
        "passed": ok,          # 兼容别名
        "problems": problems,
        "errors": errors,
        "cover_fields": cover,
        "page_field": has_page_field,
        "figure_sequence": fig_nums,
        "table_sequence": tab_nums,
    }


def _looks_numeric(v):
    try:
        float(str(v).replace(",", "").replace("%", "").strip())
        return True
    except (TypeError, ValueError):
        return False


# =====================================================================  POSIX 门禁
def posix_ooxml_gate(docx_path, max_mb=None):
    """
    重打包 DOCX 为严格 ECMA-376 POSIX 正斜杠路径，并校验：
      - 0 个反斜杠条目、0 个目录条目
      - [Content_Types].xml 存在且为第一个条目（Word 强依赖其位置）
      - 体积 ≤ max_mb（缺省 4.4MB）
    失败抛 AtsvPosixGateError / AtsvDocSizeGateError，**不使用 assert**（-O 下会被剥离）。
    """
    docx_path = os.path.abspath(docx_path)
    if not os.path.exists(docx_path):
        raise AtsvPosixGateError("DOCX 不存在，无法过门禁", path=docx_path)

    limit = float(max_mb if max_mb is not None else DEFAULT_MAX_DOCX_MB)
    size_mb = os.path.getsize(docx_path) / (1024.0 * 1024.0)
    if size_mb > limit:
        raise AtsvDocSizeGateError("DOCX 体积超上限", size_mb=round(size_mb, 2), limit_mb=limit)

    tmp = docx_path + ".posix.tmp"
    try:
        entries = []
        dir_entries = 0
        with zipfile.ZipFile(docx_path, "r") as zin:
            for item in zin.infolist():
                clean = item.filename.replace("\\", "/")
                if clean.endswith("/"):
                    dir_entries += 1
                    continue
                entries.append(clean)
        if "[Content_Types].xml" not in entries:
            raise AtsvPosixGateError("DOCX 缺少 [Content_Types].xml，Word 将无法打开",
                                     path=docx_path)
        # Content_Types 必须在首位
        ordered = ["[Content_Types].xml"] + [e for e in entries if e != "[Content_Types].xml"]

        with zipfile.ZipFile(docx_path, "r") as zin, \
                zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for name in ordered:
                zout.writestr(name, zin.read(_resolve_zip_name(zin, name)))

        os.replace(tmp, docx_path)

        # ---- 闭环复检：直接读回**落盘后的成品**，不信任内存中的 entries 列表。
        # （首版只对内存列表做断言，条目在写盘阶段被再次污染就检不出来。）
        with zipfile.ZipFile(docx_path, "r") as zchk:
            final = zchk.namelist()
        bad = [n for n in final if "\\" in n or n.endswith("/")]
        if bad:
            raise AtsvPosixGateError("POSIX 门禁未通过：成品仍含非法条目",
                                     bad=bad[:10], count=len(bad))
        if not final or final[0] != "[Content_Types].xml":
            raise AtsvPosixGateError("POSIX 门禁未通过：[Content_Types].xml 不在首位",
                                     first=(final[0] if final else None))
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

    size_mb = os.path.getsize(docx_path) / (1024.0 * 1024.0)
    return {"ok": True, "entries": len(final), "size_mb": round(size_mb, 2),
            "bad_entries": 0, "dropped_dir_entries": dir_entries,
            "path": docx_path}


# =====================================================================  体积阶梯降采样（B14）
def describe_media(docx_path, top=None):
    """
    列出 DOCX 内嵌媒体（word/media/*）的体积，按大小降序。
    B11/B14 共用：写报告前核对"正文引用了几张图"与"包里到底有几张图"是否一致。
    """
    out = []
    with zipfile.ZipFile(docx_path, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("word/media/"):
                out.append({"name": zi.filename, "bytes": zi.file_size,
                            "kb": round(zi.file_size / 1024.0, 1)})
    out.sort(key=lambda d: d["bytes"], reverse=True)
    return out[:top] if top else out


def shrink_figures_to_fit(docx_path, max_mb=None, dpi_ladder=None, logger=None):
    """
    超体积时按 300→200→150 DPI 阶梯**只重采样插图**，正文不动（B14）。

    设计约束（上一轮踩过的坑）：
      - 不静默降质：每一步都记进返回值与日志，调用方必须能说清实际用了多少 DPI；
      - 每步重打包后**重新打开一次文档**确认没写坏，坏包比体积超标更严重；
      - 用 os.replace 而非 shutil.move（Windows 上 shutil.move 到已存在文件会先复制，风险窗口大）；
      - 降到最低档仍超标 → 抛 AtsvDocSizeGateError 并列出体积 Top5 媒体，绝不"悄悄截断"。

    :return: {"downsampled": bool, "final_mb": float, "dpi_used": int, "steps": [...], "top_media": [...]}
    """
    docx_path = os.path.abspath(docx_path)
    if not os.path.exists(docx_path):
        raise AtsvDocSizeGateError("DOCX 不存在，无法做体积降采样", path=docx_path)
    max_mb = float(max_mb if max_mb is not None else DEFAULT_MAX_DOCX_MB)
    ladder = tuple(dpi_ladder or DEFAULT_DPI_LADDER)
    if not ladder:
        raise AtsvDocSizeGateError("dpi_ladder 为空", path=docx_path)

    def _mb():
        return os.path.getsize(docx_path) / (1024.0 * 1024.0)

    start_mb = _mb()
    if start_mb <= max_mb:
        return {"downsampled": False, "final_mb": round(start_mb, 3),
                "dpi_used": int(ladder[0]), "steps": [], "top_media": describe_media(docx_path, 5)}

    base_dpi = float(ladder[0])
    steps = []
    for target_dpi in ladder[1:]:
        scale = float(target_dpi) / base_dpi
        tmp = docx_path + ".dpi%d.tmp" % int(target_dpi)
        with zipfile.ZipFile(docx_path, "r") as zin, \
                zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                clean = item.filename.replace("\\", "/")
                if clean.endswith("/"):
                    continue
                raw = zin.read(item.filename)
                if clean.startswith("word/media/") and clean.lower().endswith((".png", ".jpg", ".jpeg")):
                    try:
                        from PIL import Image
                        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                        with Image.open(io.BytesIO(raw)) as im:
                            new_w = max(100, int(im.width * scale))
                            new_h = max(100, int(im.height * scale))
                            im_r = im.resize((new_w, new_h), resample)
                            buf = io.BytesIO()
                            if clean.lower().endswith(".png"):
                                im_r.save(buf, format="PNG", optimize=True)
                            else:
                                im_r.convert("RGB").save(buf, format="JPEG", quality=85, optimize=True)
                            raw = buf.getvalue()
                    except Exception as exc:  # 单张图失败不应毁掉整份报告
                        if logger:
                            logger.warning("resample skipped: %s (%s)", clean, exc)
                zout.writestr(clean, raw)
        os.replace(tmp, docx_path)

        # 写完立刻回读，确认 OOXML 仍可解析（坏包比超体积更致命）
        try:
            Document(docx_path)
        except Exception as exc:
            raise AtsvDocSizeGateError(
                "降采样后 DOCX 无法重新打开，已中止（文件可能已损坏）",
                path=docx_path, dpi=target_dpi, error=str(exc))

        cur = _mb()
        steps.append({"dpi": int(target_dpi), "mb": round(cur, 3)})
        if logger:
            logger.warning("downsampled figures to %d dpi -> %.2f MB (limit %.2f)",
                           int(target_dpi), cur, max_mb)
        if cur <= max_mb:
            return {"downsampled": True, "final_mb": round(cur, 3),
                    "dpi_used": int(target_dpi), "steps": steps,
                    "top_media": describe_media(docx_path, 5)}

    top5 = ", ".join("%s (%.0f KB)" % (d["name"], d["kb"])
                     for d in describe_media(docx_path, 5))
    raise AtsvDocSizeGateError(
        "降采样到 %d DPI 后仍超 %.2f MB（当前 %.2f MB）；请减少插图或拆分附录"
        % (int(ladder[-1]), max_mb, _mb()),
        path=docx_path, start_mb=round(start_mb, 3), final_mb=round(_mb(), 3),
        dpi_used=int(ladder[-1]), top_media=top5)


def _resolve_zip_name(zf, clean_name):
    """原包里可能存的是反斜杠名，需反查真实条目名。"""
    if clean_name in zf.namelist():
        return clean_name
    alt = clean_name.replace("/", "\\")
    if alt in zf.namelist():
        return alt
    for n in zf.namelist():
        if n.replace("\\", "/") == clean_name:
            return n
    raise AtsvPosixGateError("重打包时找不到条目", entry=clean_name)


# =====================================================================  PDF 导出
def _list_winword_pids():
    """枚举当前 WINWORD.EXE 进程 PID（不依赖 psutil）。"""
    try:
        import psutil
        return set(p.info["pid"] for p in psutil.process_iter(["pid", "name"])
                   if p.info.get("name") and p.info["name"].lower() == "winword.exe")
    except ImportError:
        pass
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WINWORD.EXE", "/FO", "CSV", "/NH"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        pids = set()
        for line in out.stdout.decode("mbcs", "ignore").splitlines():
            parts = [p.strip('"') for p in line.split(",")]
            if len(parts) >= 2 and parts[1].isdigit():
                pids.add(int(parts[1]))
        return pids
    except (OSError, subprocess.SubprocessError):
        return set()


def _kill_pids(pids):
    if not pids:
        return []
    killed = []
    try:
        import psutil
        for pid in pids:
            try:
                p = psutil.Process(pid)
                p.terminate()
                p.wait(timeout=5)
                killed.append(pid)
            except Exception:
                pass
        return killed
    except ImportError:
        for pid in pids:
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                killed.append(pid)
            except (OSError, subprocess.SubprocessError):
                pass
        return killed


def export_pdf_unified(docx_path, pdf_path, prefer="word"):
    """
    DOCX → PDF。优先级 Word COM（版式最忠实）→ LibreOffice（兜底）。
    无论成功失败，try/finally 保证 Word 实例关闭；并只清理**本次新产生**的 WINWORD 僵尸，
    不会误杀用户自己开着的 Word。
    """
    docx_abs = os.path.abspath(docx_path)
    pdf_abs = os.path.abspath(pdf_path)
    if not os.path.exists(docx_abs):
        raise AtsvPdfExportError("待导出的 DOCX 不存在", path=docx_abs)
    os.makedirs(os.path.dirname(pdf_abs) or ".", exist_ok=True)
    if os.path.exists(pdf_abs):
        try:
            os.remove(pdf_abs)
        except OSError as exc:
            raise AtsvPdfExportError("目标 PDF 被占用，无法覆盖", path=pdf_abs, detail=str(exc))

    errors = []
    if sys.platform.startswith("win") and prefer != "libreoffice":
        before = _list_winword_pids()
        word = None
        doc = None
        try:
            import win32com.client
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
            doc = word.Documents.Open(docx_abs, ReadOnly=True, AddToRecentFiles=False)
            doc.SaveAs(pdf_abs, FileFormat=17)  # 17 = wdFormatPDF
            if os.path.exists(pdf_abs) and os.path.getsize(pdf_abs) > 1024:
                return {"ok": True, "backend": "word_com", "path": pdf_abs,
                        "bytes": os.path.getsize(pdf_abs)}
            errors.append("word_com: produced empty pdf")
        except Exception as exc:
            errors.append("word_com: %s" % exc)
        finally:
            try:
                if doc is not None:
                    doc.Close(False)
            except Exception:
                pass
            try:
                if word is not None:
                    word.Quit()
            except Exception:
                pass
            # 清理本次新起的僵尸 WORD（SaveAs 抛异常时 Quit 常失效）
            leaked = _list_winword_pids() - before
            if leaked:
                _kill_pids(leaked)
                errors.append("cleaned leaked WINWORD pids: %s" % sorted(leaked))

    # ---- LibreOffice 兜底
    exe = shutil.which("soffice") or shutil.which("soffice.exe")
    if not exe:
        for cand in (r"C:\Program Files\LibreOffice\program\soffice.exe",
                     r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
            if os.path.exists(cand):
                exe = cand
                break
    if exe:
        out_dir = os.path.dirname(pdf_abs) or "."
        try:
            subprocess.run([exe, "--headless", "--norestore", "--convert-to", "pdf",
                            "--outdir", out_dir, docx_abs],
                           check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            gen = os.path.join(out_dir, os.path.splitext(os.path.basename(docx_abs))[0] + ".pdf")
            if os.path.abspath(gen) != pdf_abs and os.path.exists(gen):
                shutil.move(gen, pdf_abs)
            if os.path.exists(pdf_abs) and os.path.getsize(pdf_abs) > 1024:
                return {"ok": True, "backend": "libreoffice", "path": pdf_abs,
                        "bytes": os.path.getsize(pdf_abs)}
            errors.append("libreoffice: produced empty pdf")
        except subprocess.CalledProcessError as exc:
            errors.append("libreoffice: exit %s %s" % (
                exc.returncode, (exc.stderr or b"").decode("utf-8", "ignore")[:200]))
        except (OSError, subprocess.SubprocessError) as exc:
            errors.append("libreoffice: %s" % exc)
    else:
        errors.append("libreoffice: soffice not found on PATH")

    raise AtsvPdfExportError("PDF 导出在所有后端均失败", docx=docx_abs, attempts=errors)


# =====================================================================  洁净打包
def _should_exclude_dir(name, extra_patterns=()):
    low = name.lower()
    if low in EXCLUDED_PACK_DIR_NAMES:
        return True
    # 冒烟/调试目录按前缀排除：deploy_smoke_20261125 也能命中（B15）
    if any(low.startswith(p) for p in EXCLUDED_SMOKE_DIR_PREFIXES):
        return True
    if any(low.startswith(str(p).lower()) for p in extra_patterns):
        return True
    return any(low.endswith(sfx) for sfx in EXCLUDED_PACK_DIR_SUFFIX)


def _should_exclude_file(name):
    low = name.lower()
    return any(low.endswith(ext) for ext in EXCLUDED_PACK_EXTS)


def pack_clean_submission_zip(src_dir, out_zip, root_folder_name, required_files=None,
                              expect_nonempty=True, exclude_dirs=None):
    """
    打包提交 ZIP：只走正斜杠、剔除临时/锁/缓存/.hst/.mer 文件，并做交付完整性门禁。

    :param required_files: 相对 src_dir 的必需文件列表（如 TransCAD 的 6 件套）；
                           缺一个就抛 AtsvBundleIncompleteError，不生成半成品包。
    :param expect_nonempty: 必需文件大小为 0 视为缺失（占位文件不算交付）。
    :param exclude_dirs: 额外要排除的目录名前缀（如自定义调试目录）；
                         冒烟目录 unittest_smoke/deploy_smoke* 恒排除，无需列举。
    :return: manifest dict
    """
    src_dir = os.path.abspath(src_dir)
    out_zip = os.path.abspath(out_zip)
    if not os.path.isdir(src_dir):
        raise AtsvPackError("待打包目录不存在", path=src_dir)
    extra = tuple(exclude_dirs or ())

    if required_files:
        missing, empty = [], []
        for rel in required_files:
            full = os.path.join(src_dir, rel.replace("/", os.sep))
            if not os.path.exists(full):
                missing.append(rel)
            elif expect_nonempty and os.path.getsize(full) == 0:
                empty.append(rel)
        if missing or empty:
            raise AtsvBundleIncompleteError(
                "交付包必需文件不完整，已中止打包（不产出半成品）",
                missing=missing, empty=empty, src=src_dir)

    os.makedirs(os.path.dirname(out_zip) or ".", exist_ok=True)
    packed = []
    excluded = []
    self_exclude = os.path.normcase(out_zip)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(src_dir):
            keep = []
            for d in sorted(dirs):
                if _should_exclude_dir(d, extra_patterns=extra):
                    excluded.append(os.path.relpath(os.path.join(root, d), src_dir).replace("\\", "/"))
                else:
                    keep.append(d)
            dirs[:] = keep
            for f in sorted(files):
                if _should_exclude_file(f):
                    excluded.append(os.path.relpath(os.path.join(root, f), src_dir).replace("\\", "/"))
                    continue
                full = os.path.join(root, f)
                if not os.path.exists(full):
                    continue
                # 目标 zip 若落在 src_dir 内，必须在遍历时排除自身，
                # 否则 os.walk 会看到正在写入的 zip，把它自己卷进包里（空源目录也会“有文件”）。
                if os.path.normcase(os.path.abspath(full)) == self_exclude:
                    continue
                rel = os.path.relpath(full, src_dir).replace("\\", "/")
                zf.write(full, "%s/%s" % (root_folder_name.strip("/"), rel))
                packed.append(rel)

    # ---- 门禁：路径必须是 POSIX 且无重复
    with zipfile.ZipFile(out_zip, "r") as zchk:
        names = zchk.namelist()
        bad = [n for n in names if "\\" in n]
        dups = sorted(set(n for n in names if names.count(n) > 1))
    if bad:
        raise AtsvPackError("ZIP 内出现非 POSIX 条目", bad=bad[:10])
    if dups:
        raise AtsvPackError("ZIP 内出现重复条目", dups=dups[:10])
    if not packed:
        raise AtsvPackError("ZIP 为空，源目录没有任何可交付文件", src=src_dir)

    manifest = {
        "ok": True,
        "zip": out_zip,
        "root_folder": root_folder_name,
        "file_count": len(packed),
        "bytes": os.path.getsize(out_zip),
        "files": packed,
        "excluded": excluded,
        "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    return manifest
