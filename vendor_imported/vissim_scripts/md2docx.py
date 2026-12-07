# -*- coding: utf-8 -*-
"""一次性 Markdown -> DOCX 导出（提交用），嵌入全部图片。"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

md_path = Path(sys.argv[1])
out_path = Path(sys.argv[2])
base = md_path.parent
lines = md_path.read_text(encoding="utf-8").splitlines()

doc = Document()
# 页面与默认字体
sec = doc.sections[0]
sec.left_margin = sec.right_margin = Inches(0.8)
style = doc.styles["Normal"]
style.font.name = "宋体"
style.font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
style.paragraph_format.line_spacing = 1.3
style.paragraph_format.space_after = Pt(3)

for lvl, name in [(1, "Heading 1"), (2, "Heading 2"), (3, "Heading 3"), (4, "Heading 4"), (5, "Heading 5")]:
    st = doc.styles[name]
    st.font.name = "黑体"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
    st.font.color.rgb = None
    st.font.size = Pt({1: 18, 2: 15, 3: 13, 4: 11.5, 5: 10.5}[lvl])
    st.font.bold = True


def add_runs(p, text, size=10.5, bold=False, italic=False):
    parts = text.split("**")
    for i, part in enumerate(parts):
        if not part:
            continue
        r = p.add_run(part)
        r.font.size = Pt(size)
        r.bold = bold or (i % 2 == 1)
        r.italic = italic
        r.font.name = "宋体"
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")


def clean(text):
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return text.strip()


i = 0
while i < len(lines):
    line = lines[i].rstrip()
    s = line.strip()
    if not s:
        i += 1
        continue
    # 表格
    if s.startswith("|") and s.endswith("|"):
        rows = []
        while i < len(lines) and lines[i].strip().startswith("|"):
            row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in row if c):
                rows.append(row)
            i += 1
        if rows:
            ncol = max(len(r) for r in rows)
            tbl = doc.add_table(rows=0, cols=ncol)
            tbl.style = "Table Grid"
            tbl.autofit = True
            for ri, row in enumerate(rows):
                cells = tbl.add_row().cells
                for ci in range(ncol):
                    txt = clean(row[ci]) if ci < len(row) else ""
                    cp = cells[ci].paragraphs[0]
                    cp.paragraph_format.space_after = Pt(0)
                    add_runs(cp, txt, size=7.5, bold=(ri == 0))
        continue
    # 图片
    m = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", s)
    if m:
        alt, src = m.group(1), m.group(2)
        img = (base / src).resolve()
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if img.exists():
            try:
                p.add_run().add_picture(str(img), width=Inches(6.0))
            except Exception:
                add_runs(p, f"[图片插入失败: {src}]", size=9)
        else:
            add_runs(p, f"[图片缺失: {src}]", size=9)
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_runs(cap, alt, size=9, italic=True)
        i += 1
        continue
    # 标题
    m = re.match(r"^(#{1,5})\s+(.*)$", s)
    if m:
        lvl = len(m.group(1))
        doc.add_heading(clean(m.group(2)), level=lvl)
        i += 1
        continue
    # 分隔线
    if re.fullmatch(r"[-*_]{3,}", s):
        i += 1
        continue
    # 引用
    if s.startswith(">"):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.25)
        add_runs(p, clean(s.lstrip(">").strip()), size=9.5, italic=True)
        i += 1
        continue
    # 列表
    m = re.match(r"^[-*]\s+(.*)$", s)
    if m:
        p = doc.add_paragraph(style="List Bullet")
        add_runs(p, clean(m.group(1)))
        i += 1
        continue
    m = re.match(r"^(\d+)\.\s+(.*)$", s)
    if m:
        p = doc.add_paragraph(style="List Number")
        add_runs(p, clean(m.group(2)))
        i += 1
        continue
    # 普通段落
    p = doc.add_paragraph()
    add_runs(p, clean(s))
    i += 1

doc.save(out_path)
media = [n for n in __import__("zipfile").ZipFile(out_path).namelist() if n.startswith("word/media/")]
print(f"OK {out_path} size={out_path.stat().st_size} images={len(media)}")
