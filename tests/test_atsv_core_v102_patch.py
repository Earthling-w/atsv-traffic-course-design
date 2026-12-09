# -*- coding: utf-8 -*-
"""
tests/test_atsv_core_v102_patch.py

v1.02.1 补丁测试（吸收 Gemini 反馈后重写）。

与 Gemini 原版的差别，都是被实际接口逼出来的：
  - 断言 `validate_layout()[ok]` 而不是 `[passed]`（后者只是兼容别名）；
  - 打包器返回 manifest dict 而不是文件个数（我方还带必需文件门禁与 excluded 清单）；
  - 体积门禁断言 `AtsvDocSizeGateError` 的 **context**（含 top_media），不依赖某句英文文案；
  - 表注识别从 profile 读取前缀，不再硬编码白名单。
全部用例真实读写 docx/zip，不 mock。
"""
import json
import os
import shutil
import tempfile
import unittest
import zipfile

from PIL import Image
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from core import atsv_config as C
from core import atsv_errors as E
from core import report_delivery_core as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MASTER = os.path.join(ROOT, "templates", "CHD_Report_Master_Template.docx")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="atsv_v1021_")
        self.profile = C.load_profile()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _p(self, *parts):
        path = os.path.join(self.tmp, *parts)
        d = os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        return path


class TestB05NoteWhitelist(_Base):
    def test_all_common_cn_en_note_prefixes_recognized(self):
        prefixes = R.get_table_note_prefixes(self.profile)
        for text in ("注：数据来源为2024年调查。",
                     "资料来源：西安市交警支队。",
                     "数据来源：课程提供。",
                     "来源：实地调查。",
                     "Source: field survey.",
                     "Note: all values in PCU/h.",
                     "Data source: ArcMap 10.8."):
            self.assertTrue(R.is_table_note_paragraph(text, prefixes), "应识别：" + text)

    def test_prose_starting_with_source_without_colon_not_flagged(self):
        """负例：正文里"来源分析表明…"不能被当表注，否则每份报告都假报错。"""
        prefixes = R.get_table_note_prefixes(self.profile)
        for text in ("来源分析表明该路段拥堵主要由过境交通引起。",
                     "Regular body paragraph.",
                     "数据来源于多个部门，需交叉核对。",
                     ""):
            self.assertFalse(R.is_table_note_paragraph(text, prefixes), "不该识别：" + text)

    def test_gate_detects_previously_missed_prefix(self):
        """回归：旧正则只认 注：/Note:，资料来源 会漏判。这里必须被抓到。"""
        doc = R.create_standard_chd_doc("Note Gate Probe", "Week 2", "ITD", self.profile)
        R.add_body_paragraph(doc, "Body text before the orphan note.")
        doc.add_paragraph("资料来源：这张表的表注悬空，前面没有表。")
        path = self._p("orphan.docx")
        doc.save(path)
        res = R.validate_layout(path, self.profile)
        kinds = [p["kind"] for p in res["problems"]]
        self.assertFalse(res["ok"])
        self.assertIn("note_not_bound_to_table", kinds)


class TestB06TemplateClone(_Base):
    def test_clone_real_master_keeps_spec_and_strips_placeholder(self):
        self.assertTrue(os.path.exists(MASTER), "母版不存在，测试前提不成立")
        master = Document(MASTER)
        doc = R.create_standard_chd_doc(
            "Week 2: Travel Demand Forecasting", "Week 2 — TransCAD",
            "INTEGRATED TRAFFIC DESIGN", self.profile, template_path=MASTER)

        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Week 2: Travel Demand Forecasting", text)
        self.assertNotIn("[Replace", text, "封面仍有 [Replace 占位符未替换")
        self.assertNotIn("Replace this placeholder section", text,
                         "母版示例正文残留在正式报告里")

        # 规格必须与母版逐项相等（这才是"锁死母版"的意义）
        a, b = master.sections[0], doc.sections[0]
        for attr in ("page_width", "page_height", "left_margin", "right_margin",
                     "top_margin", "bottom_margin"):
            self.assertEqual(getattr(a, attr), getattr(b, attr), "%s 与母版不一致" % attr)
        self.assertEqual(a.different_first_page_header_footer,
                         b.different_first_page_header_footer)
        self.assertEqual(master.styles["Normal"].font.size, doc.styles["Normal"].font.size)
        self.assertEqual(master.styles["Normal"].paragraph_format.line_spacing,
                         doc.styles["Normal"].paragraph_format.line_spacing)

        out = self._p("cloned.docx")
        doc.save(out)
        res = R.validate_layout(out, self.profile)
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(res["page_field"], "克隆后页脚 PAGE 域丢失")

    def test_clone_updates_cover_fields_from_profile(self):
        doc = R.create_standard_chd_doc("Week 2 Report", "Week 2 — TransCAD",
                                        "ITD", self.profile, template_path=MASTER)
        cover = {}
        for row in doc.tables[0].rows:
            cover[row.cells[0].text.strip()] = row.cells[1].text.strip()
        self.assertEqual(cover["Student ID"], self.profile.student["student_id"])
        self.assertIn("TransCAD", cover["Module"])

    def test_missing_template_falls_back_without_crash(self):
        doc = R.create_standard_chd_doc("Fallback", "Week 2", "ITD", self.profile,
                                        template_path=self._p("no_such_template.docx"))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Fallback", text)

    def test_template_without_page_break_falls_back_instead_of_leaking(self):
        """没有分页符的母版：必须整体退回程序化新建，而不是把示例正文带进正式报告。"""
        bad = Document()
        bad.add_paragraph("STALE SAMPLE BODY THAT MUST NOT LEAK")
        bad_path = self._p("nopb_template.docx")
        bad.save(bad_path)
        doc = R.create_standard_chd_doc("Probe", "Week 2", "ITD", self.profile,
                                        template_path=bad_path)
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertNotIn("STALE SAMPLE BODY", text)
        self.assertIn("Probe", text)


class TestB18LayoutGate(_Base):
    def test_blank_cover_field_and_broken_numbering_detected(self):
        doc = R.create_standard_chd_doc("Gate Probe", "Week 2", "ITD", self.profile,
                                        template_path=MASTER)
        doc.tables[0].rows[1].cells[1].paragraphs[0].clear()   # 清空 Student ID
        c1 = doc.add_paragraph("Figure 1. First chart.")
        c1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        c3 = doc.add_paragraph("Figure 3. Skipped second chart.")
        c3.alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.add_paragraph("Source: orphaned note not following any table.")
        path = self._p("broken.docx")
        doc.save(path)

        res = R.validate_layout(path, self.profile)
        self.assertFalse(res["ok"])
        kinds = [p["kind"] for p in res["problems"]]
        self.assertIn("cover_field_blank", kinds)
        self.assertIn("figure_numbering", kinds)
        self.assertIn("note_not_bound_to_table", kinds)
        self.assertEqual(res["figure_sequence"], [1, 3])
        # 兼容别名必须与主键一致
        self.assertEqual(res["ok"], res["passed"])

    def test_sequential_captions_and_page_field_pass(self):
        doc = R.create_standard_chd_doc("Clean Report", "Week 2", "ITD", self.profile,
                                        template_path=MASTER)
        R.add_table_caption(doc, "Table 1  Base-year PA totals by scenario")
        R.add_three_line_table(doc, ["Scenario", "Total PA"],
                               [["Base", "30,210.00"], ["Target", "38,696.00"]],
                               note="资料来源：课程提供实测调查数据。")
        R.add_table_caption(doc, "Table 2  Target-year comparison")
        R.add_three_line_table(doc, ["Scenario", "Growth"], [["Base", "1.0000"]],
                               note="Note: growth factors from doubly-constrained Fratar.")
        path = self._p("clean.docx")
        doc.save(path)
        res = R.validate_layout(path, self.profile)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["table_sequence"], [1, 2])
        self.assertTrue(res["page_field"])

    def test_blank_document_flags_missing_cover_and_page_field(self):
        """从零 Document() 建的文档必须被抓：没有封面表、没有 PAGE 域。"""
        d = Document()
        d.add_paragraph("plain text")
        path = self._p("blank.docx")
        d.save(path)
        res = R.validate_layout(path, self.profile)
        kinds = [p["kind"] for p in res["problems"]]
        self.assertIn("cover_field_blank", kinds)
        self.assertIn("footer_page_field_missing", kinds)


class TestB14SteppedDownsample(_Base):
    def _big_doc(self):
        img = self._p("noisy.png")
        Image.frombytes("RGB", (900, 900), os.urandom(900 * 900 * 3)).save(img, "PNG")
        doc = R.create_standard_chd_doc("Size Probe", "Week 2", "ITD", self.profile)
        doc.add_paragraph().add_run().add_picture(img, width=Inches(5.0))
        out = self._p("big.docx")
        doc.save(out)
        return out

    def test_steps_down_and_reports_dpi(self):
        out = self._big_doc()
        before = os.path.getsize(out) / (1024.0 * 1024.0)
        self.assertGreater(before, 1.0, "测试前提：图片应该够大")
        res = R.shrink_figures_to_fit(out, max_mb=0.6, dpi_ladder=(300, 200, 150))
        self.assertTrue(res["downsampled"])
        self.assertLessEqual(res["final_mb"], 0.6)
        self.assertLess(res["dpi_used"], 300)
        self.assertTrue(res["steps"])
        # 降采样后文档必须仍可打开
        Document(out)

    def test_noop_when_under_limit(self):
        out = self._big_doc()
        res = R.shrink_figures_to_fit(out, max_mb=50.0)
        self.assertFalse(res["downsampled"])
        self.assertEqual(res["dpi_used"], 300)

    def test_impossible_ceiling_raises_with_top_media(self):
        out = self._big_doc()
        with self.assertRaises(E.AtsvDocSizeGateError) as cm:
            R.shrink_figures_to_fit(out, max_mb=0.02, dpi_ladder=(300, 200, 150))
        self.assertEqual(cm.exception.code, "ATSV-3003")
        self.assertIn("top_media", cm.exception.context)
        self.assertIn("word/media/", cm.exception.context["top_media"])
        Document(out)   # 失败路径也不能把文件写坏


class TestB15PackExclusions(_Base):
    def _src(self):
        src = self._p("src")
        for d, f, payload in (("unittest_smoke", "junk.txt", "x"),
                              ("deploy_smoke_20261125", "junk2.txt", "x"),
                              ("_scratch", "tmp.txt", "x"),
                              ("valid_data", "keep.csv", "a,b\n1,2\n"),
                              ("Area.gdb", "a.xml", "g"),
                              ("Area.gdb_backup", "keep.txt", "k")):
            os.makedirs(os.path.join(src, d), exist_ok=True)
            with open(os.path.join(src, d, f), "w") as fh:
                fh.write(payload)
        with open(os.path.join(src, "valid_data", "bad.hst"), "w") as fh:
            fh.write("cache")
        return src

    def test_smoke_dirs_and_cache_excluded_backup_kept(self):
        src = self._src()
        out = self._p("out.zip")
        m = R.pack_clean_submission_zip(src, out, "0662-Test")
        self.assertTrue(m["ok"])
        files = sorted(m["files"])
        self.assertEqual(files, ["Area.gdb_backup/keep.txt", "valid_data/keep.csv"])
        with zipfile.ZipFile(out) as z:
            self.assertEqual(sorted(z.namelist()),
                             ["0662-Test/Area.gdb_backup/keep.txt",
                              "0662-Test/valid_data/keep.csv"])
        # 冒烟目录必须进 excluded 清单，便于交付时交代"为什么少文件"
        joined = " | ".join(m["excluded"])
        self.assertIn("unittest_smoke", joined)
        self.assertIn("deploy_smoke_20261125", joined)

    def test_required_files_gate_still_blocks(self):
        src = self._src()
        with self.assertRaises(E.AtsvBundleIncompleteError):
            R.pack_clean_submission_zip(src, self._p("bad.zip"), "0662-Test",
                                        required_files=["valid_data/keep.csv",
                                                        "valid_data/missing.dvw"])

    def test_custom_exclude_dirs(self):
        src = self._src()
        os.makedirs(os.path.join(src, "my_debug"), exist_ok=True)
        with open(os.path.join(src, "my_debug", "x.txt"), "w") as fh:
            fh.write("d")
        m = R.pack_clean_submission_zip(src, self._p("o2.zip"), "R", exclude_dirs=("my_debug",))
        self.assertNotIn("my_debug/x.txt", m["files"])


class TestB07WatchdogContract(unittest.TestCase):
    def test_exceptions_are_in_atsv_hierarchy(self):
        """看门狗异常必须带错误码，否则 pipeline/CLI 的退出码映射会漏。"""
        from core import transcad_com_watchdog as W
        self.assertTrue(issubclass(W.AtsvAutomationError, E.AtsvError))
        self.assertTrue(issubclass(W.AtsvAutomationModalError, W.AtsvAutomationError))
        self.assertTrue(issubclass(W.AtsvAutomationTimeoutError, W.AtsvAutomationError))
        self.assertEqual(W.DEFAULT_PROGID, "TransCAD.AutomationServer")

    def test_profile_exposes_com_params(self):
        p = C.load_profile()
        self.assertEqual(p.transcad_com_progid, "TransCAD.AutomationServer")
        self.assertGreater(p.transcad_com_timeout_s, 0)

    def test_launch_rejects_missing_exe(self):
        from core import transcad_com_watchdog as W
        with self.assertRaises(E.AtsvAutomationError):
            W.launch_visible_transcad_for_capture("Z:\\no\\such\\tcw.exe")


if __name__ == "__main__":
    unittest.main()
