# -*- coding: utf-8 -*-
"""
tests/test_atsv_core_v102.py

ATSV v1.02 核心套件：离线可跑（不依赖 ArcGIS / TransCAD / VISSIM / Word）。
覆盖四层：基础设施（config/errors/log）→ 三大 core → 集成管线 → CLI 契约。

运行：
    .venv/Scripts/python.exe -m unittest tests.test_atsv_core_v102 -v
    .venv/Scripts/python.exe atsv.py selftest
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import atsv_config as C
from core import atsv_errors as E
from core import atsv_log as L
from core import report_delivery_core as R
from core import self_learning_core as K
from core import window_capture_core as W
from core.atsv_pipeline import AtsvPipeline

IS_WIN = sys.platform.startswith("win")
TMP_ROOT = tempfile.mkdtemp(prefix="atsv_test_")


def tearDownModule():
    shutil.rmtree(TMP_ROOT, ignore_errors=True)


def _tmp(name):
    p = os.path.join(TMP_ROOT, name)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    return p


def _profile():
    return C.load_profile(os.path.join(ROOT, "config", "machine_env_profile.json"))


# =====================================================================  配置层
class TestConfig(unittest.TestCase):
    def test_load_ok(self):
        p = _profile()
        self.assertEqual(p.epsg, 32649)
        self.assertEqual(p.report_policy["page_size"], "A4")
        self.assertAlmostEqual(p.max_docx_mb, 4.4, places=2)
        self.assertEqual(len(p.bbox), 4)
        self.assertIn("Wang", p.name_en)

    def test_missing_file(self):
        with self.assertRaises(E.AtsvConfigError):
            C.load_profile(_tmp("nope/profile.json"))

    def test_bad_json(self):
        p = _tmp("badjson/profile.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write("{not json")
        with self.assertRaises(E.AtsvConfigError):
            C.load_profile(p)

    def _mutated(self, mutate, name):
        data = json.loads(json.dumps(_profile().data))
        mutate(data)
        p = _tmp("%s/profile.json" % name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return p

    def test_missing_top_key(self):
        def mut(d):
            del d["spatial_standards"]
        with self.assertRaises(E.AtsvProfileSchemaError) as cm:
            C.load_profile(self._mutated(mut, "m1"))
        self.assertIn("spatial_standards", str(cm.exception))

    def test_bad_epsg(self):
        def mut(d):
            d["spatial_standards"]["epsg"] = -1
        with self.assertRaises(E.AtsvProfileSchemaError):
            C.load_profile(self._mutated(mut, "m2"))

    def test_bbox_inverted(self):
        def mut(d):
            d["spatial_standards"]["hxl_bbox_utm49n"] = [10.0, 20.0, 5.0, 30.0]
        with self.assertRaises(E.AtsvProfileSchemaError) as cm:
            C.load_profile(self._mutated(mut, "m3"))
        self.assertIn("bbox", str(cm.exception))

    def test_area_exceeds_bbox(self):
        def mut(d):
            sp = d["spatial_standards"]
            sp["hxl_bbox_utm49n"] = [0.0, 0.0, 10.0, 10.0]   # 100 m2
            sp["hxl_area_m2"] = 500.0
        with self.assertRaises(E.AtsvProfileSchemaError):
            C.load_profile(self._mutated(mut, "m4"))

    def test_student_id_tail_mismatch(self):
        def mut(d):
            d["student"]["id_tail_2digit"] = "99"
        with self.assertRaises(E.AtsvProfileSchemaError):
            C.load_profile(self._mutated(mut, "m5"))

    def test_file_prefix_must_contain_tail(self):
        def mut(d):
            d["student"]["file_prefix"] = "9999-NoTail"
        with self.assertRaises(E.AtsvProfileSchemaError) as cm:
            C.load_profile(self._mutated(mut, "m6"))
        self.assertIn("file_prefix", str(cm.exception))

    def test_bad_report_policy(self):
        def mut(d):
            d["report_format_policy"]["line_spacing"] = 5.0
        with self.assertRaises(E.AtsvProfileSchemaError):
            C.load_profile(self._mutated(mut, "m7"))

    def test_probe_distinguishes_command_from_spaced_path(self):
        """
        回归 v1.02 修复的假绿 bug：带空格的 .exe 路径曾被当成命令行且 exists=True。

        注意：这必须用**临时构造**的 profile 来测。v1.02.1 的正式配置已把
        `py -3.8` 这类命令行条目换成 venv_python 真路径，若继续断言生产配置里
        存在 command 条目，测试就绑死在某个具体配置上了。
        """
        def _with_command(d):
            d["machine_paths"]["python3_cmd"] = "py -3.8"
            d["machine_paths"]["spaced_exe"] = "C:\\Program Files\\No Such Software\\app.exe"
        p = C.load_profile(self._mutated(_with_command, "probe_cmd"))
        probe = p.probe_paths()
        self.assertEqual(probe["python3_cmd"]["kind"], "command")
        # 关键断言：带空格的 .exe 必须走真实存在性探测，不能因为"含空格"就被当成命令
        self.assertFalse(probe["spaced_exe"]["exists"])
        self.assertEqual(probe["spaced_exe"]["kind"], "missing")
        for key in ("arcgis_exe", "transcad_exe", "vissim_exe", "synchro_exe"):
            self.assertIn(probe[key]["kind"], ("file", "missing"), key)
            self.assertEqual(probe[key]["kind"] == "missing", not probe[key]["exists"])

    def test_resolve_provenance(self):
        p = _profile()
        res = p.resolve_paths()
        self.assertEqual(res["arcgis_exe"]["provenance"], "profile")
        for key in ("transcad_exe", "vissim_exe", "synchro_exe"):
            self.assertIn(res[key]["provenance"], ("profile", "legacy_fallback", "missing"))

    def test_conflict_detection_no_false_positive_on_non_exe(self):
        """回归：v1.01 思路会把 'transcad_preferred_channel':'com' 误判成路径冲突。"""
        p = _profile()
        conf = p.check_env_paths_conflict() or {}
        self.assertNotIn("arcgis_preferred_mode", conf)
        for key, v in conf.items():
            self.assertTrue(v["legacy"].lower().endswith(".exe"), key)
            self.assertTrue(v["profile"].lower().endswith(".exe"), key)

    def test_default_paths(self):
        d = C.default_paths()
        for key in ("config", "template", "knowledge_db", "output"):
            self.assertIn(key, d)
            self.assertTrue(os.path.isabs(d[key]))


# =====================================================================  异常层
class TestErrors(unittest.TestCase):
    def test_code_and_stage(self):
        exc = E.AtsvPosixGateError("bad", count=2)
        self.assertEqual(exc.code, "ATSV-3002")
        self.assertEqual(exc.stage, "gate")
        d = exc.to_dict()
        self.assertEqual(d["context"]["count"], 2)
        self.assertIn("ATSV-3002", str(exc))

    def test_hierarchy(self):
        self.assertTrue(issubclass(E.AtsvBlankFrameError, E.AtsvCaptureError))
        self.assertTrue(issubclass(E.AtsvBlankFrameError, E.AtsvError))
        self.assertTrue(issubclass(E.AtsvBundleIncompleteError, E.AtsvPackError))
        self.assertTrue(issubclass(E.AtsvKnowledgeCorruptError, E.AtsvKnowledgeError))


# =====================================================================  日志层
class TestLog(unittest.TestCase):
    def test_run_id_format(self):
        rid = L.new_run_id()
        self.assertTrue(rid.startswith("RUN-"))
        self.assertEqual(len(rid.split("-")), 4)

    def test_jsonl_written(self):
        log_dir = _tmp("logs")
        rid = L.new_run_id("T")
        lg = L.get_logger("test.jsonl.%s" % rid, run_id=rid, log_dir=log_dir)
        lg.info("hello", extra={"stage": "unit"})
        L.close_logger(lg)
        path = os.path.join(log_dir, "run-%s.jsonl" % rid)
        self.assertTrue(os.path.exists(path))
        with open(path, "r", encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()]
        self.assertEqual(lines[0]["msg"], "hello")
        self.assertEqual(lines[0]["run_id"], rid)
        self.assertEqual(lines[0]["stage"], "unit")

    def test_logger_not_duplicated(self):
        lg = L.get_logger("test.dup", log_dir=_tmp("logs2"))
        n = len(lg.handlers)
        lg2 = L.get_logger("test.dup", log_dir=_tmp("logs2"))
        self.assertEqual(len(lg2.handlers), n)
        L.close_logger(lg)


# =====================================================================  知识库
class TestKnowledge(unittest.TestCase):
    def setUp(self):
        self.db = _tmp("kp/base.json")
        shutil.copy(os.path.join(ROOT, "knowledge", "known_pitfalls.json"), self.db)
        # 不硬编码条目数：知识库会随自学习增长，测试应随之自适应
        self.base = K.load_db(self.db)
        self.base_n = len(self.base["lessons"])
        self.base_max_id = K._next_id(self.base["lessons"])

    def test_load_missing_returns_empty(self):
        db = K.load_db(_tmp("kp/none.json"))
        self.assertEqual(db["lessons"], [])

    def test_record_and_next_id(self):
        lesson = K.record(self.db, "DOCX", "新坑 A", "s", "r", "c", "f")
        self.assertEqual(lesson["id"], self.base_max_id)
        nxt = "PIT-%03d" % (int(self.base_max_id.split("-")[1]) + 1)
        lesson2 = K.record(self.db, "DOCX", "新坑 B", "s", "r", "c", "f")
        self.assertEqual(lesson2["id"], nxt)

    def test_next_id_after_gap(self):
        """回归：v1.01 用 len+1，删过条目后会撞号。"""
        data = K.load_db(self.db)
        data["lessons"] = [l for l in data["lessons"] if l["id"] != "PIT-003"]
        K.save_db(self.db, data)
        lesson = K.record(self.db, "DOCX", "新坑 C", "s", "r", "c", "f")
        self.assertEqual(lesson["id"], self.base_max_id)   # max+1，而不是 len(少了1)+1
        self.assertNotEqual(lesson["id"], "PIT-%03d" % (self.base_n - 1 + 1))

    def test_duplicate_rejected(self):
        K.record(self.db, "DOCX", "唯一标题", "s", "r", "c", "f")
        with self.assertRaises(E.AtsvKnowledgeError) as cm:
            K.record(self.db, "DOCX", "唯一标题", "s", "r", "c", "f")
        self.assertIn("hit", str(cm.exception))

    def test_duplicate_force_ok(self):
        K.record(self.db, "DOCX", "重复标题", "s", "r", "c", "f")
        lesson = K.record(self.db, "DOCX", "重复标题", "s2", "r2", "c2", "f2", force=True)
        expect = "PIT-%03d" % (int(self.base_max_id.split("-")[1]) + 1)
        self.assertEqual(lesson["id"], expect)

    def test_empty_field_rejected(self):
        with self.assertRaises(E.AtsvKnowledgeError) as cm:
            K.record(self.db, "DOCX", "有标题", "", "r", "c", "f")
        self.assertIn("symptom", cm.exception.context["empty"])

    def test_atomic_write_leaves_no_tmp(self):
        K.record(self.db, "DOCX", "原子写测试", "s", "r", "c", "f")
        leftovers = [f for f in os.listdir(os.path.dirname(self.db))
                     if f.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_corrupt_backup_and_recover(self):
        with open(self.db, "w", encoding="utf-8") as f:
            f.write('{"lessons": [ {"id": "PIT-0')
        db = K.load_db(self.db)
        self.assertEqual(db["lessons"], [])
        backups = [f for f in os.listdir(os.path.dirname(self.db))
                   if ".corrupt-" in f]
        self.assertTrue(backups, "损坏文件必须被备份，不能静默丢弃")

    def test_corrupt_raises_when_repair_disabled(self):
        with open(self.db, "w", encoding="utf-8") as f:
            f.write("not json at all")
        with self.assertRaises(E.AtsvKnowledgeCorruptError):
            K.load_db(self.db, repair=False)

    def test_quarantine_malformed(self):
        with open(self.db, "w", encoding="utf-8") as f:
            json.dump({"version": "1.01", "lessons": [
                {"id": "PIT-001"},
                {"id": "BADID", "software": "x"},
                {"id": "PIT-002", "software": "x", "title": "t", "symptom": "s",
                 "reasoning_process": "r", "root_cause": "c", "verified_fix": "f"},
            ]}, f)
        db = K.load_db(self.db)
        self.assertEqual(len(db["lessons"]), 1)
        self.assertEqual(len(db["_quarantine"]), 2)

    def test_recall_filters(self):
        self.assertGreaterEqual(len(K.recall(self.db, "TransCAD")), 1)
        self.assertEqual(K.recall(self.db, "TransCAD", tag="107.8")[0]["id"], "PIT-010")
        self.assertEqual(len(K.recall(self.db, "TransCAD", keyword="Fratar")), 1)
        self.assertEqual(len(K.recall(self.db, "TransCAD", limit=1)), 1)
        self.assertEqual(len(K.recall(self.db, "all")), self.base_n)
        self.assertEqual(K.recall(self.db, "NoSuchSoftware"), [])

    def test_recall_sorted_by_hits(self):
        hits = [l["hit_count"] for l in K.recall(self.db, "all")]
        self.assertEqual(hits, sorted(hits, reverse=True))

    def test_hit_and_render(self):
        md = _tmp("kp/KNOWN.md")
        r = K.hit(self.db, "PIT-009", md_out=md)
        self.assertEqual(r["hit_count"], 3)
        self.assertTrue(os.path.exists(md))
        with open(md, "r", encoding="utf-8") as f:
            text = f.read()
        self.assertIn("PIT-009", text)
        self.assertIn("已复用", text)

    def test_hit_unknown_id(self):
        with self.assertRaises(E.AtsvKnowledgeError):
            K.hit(self.db, "PIT-999")

    def test_cli_recall_json(self):
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "core", "self_learning_core.py"),
                               "--db", self.db, "recall", "--software", "TransCAD", "--json"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=ROOT, timeout=60)
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout.decode("utf-8").strip().splitlines()[-1]
                             if False else proc.stdout.decode("utf-8"))
        self.assertGreaterEqual(payload["count"], 1)

    def test_cli_empty_recall_exit1(self):
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "core", "self_learning_core.py"),
                               "--db", self.db, "recall", "--software", "NoSuchSW"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=ROOT, timeout=60)
        self.assertEqual(proc.returncode, 1)


# =====================================================================  报告交付
class TestReportDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = _profile()
        cls.img = _tmp("assets/figure.png")
        from PIL import Image
        Image.new("RGB", (900, 600), (235, 238, 244)).save(cls.img)

    def _build(self, name, with_note=True, with_figure=True):
        doc = R.create_standard_chd_doc("Week-2 Travel Demand Forecast", "WEEK 2", "ATSV",
                                        self.profile)
        R.add_heading(doc, "1 Introduction", 1)
        R.add_body_paragraph(doc, "Body paragraph for structural validation.")
        R.add_table_caption(doc, "Table 1  Base-year PA totals")
        R.add_three_line_table(doc, ["Scenario", "PA (pcu/h)", "Growth"],
                               [["Base", "30,210.00", "1.0000"],
                                ["Target WITHOUT", "38,696.00", "1.2811"],
                                ["Target WITH HXL", "39,512.07", "1.3080"]])
        if with_note:
            R.add_table_note(doc, "Values in motorized PCU/h, Fratar tol < 1e-6.")
        if with_figure:
            R.add_figure(doc, self.img, "Figure 1  HXL location", width_inches=4.0)
        out = _tmp("report/%s.docx" % name)
        doc.save(out)
        return out

    def test_three_line_table_structure(self):
        from docx import Document
        from docx.oxml.ns import qn
        p = self._build("t1")
        doc = Document(p)
        self.assertGreaterEqual(len(doc.tables), 2)      # 封面表 + 三线表
        tbl = doc.tables[-1]
        self.assertEqual(len(tbl.rows), 4)
        xml = tbl._tbl.xml
        self.assertNotIn('w:val="none"/><w:right', xml)  # 占位断言，真实校验见下
        borders = tbl._tbl.tblPr.find(qn("w:tblBorders"))
        self.assertIsNotNone(borders)
        self.assertIsNotNone(borders.find(qn("w:insideV")))
        # 表头跨页重复 + 行不断开
        trs = tbl._tbl.findall(qn("w:tr"))
        self.assertIsNotNone(trs[0].find(".//" + qn("w:tblHeader")))
        self.assertIsNotNone(trs[-1].find(".//" + qn("w:cantSplit")))

    def test_layout_validate_pass(self):
        v = R.validate_layout(self._build("t2"))
        self.assertTrue(v["ok"], v["problems"])

    def test_layout_detect_floating_note(self):
        from docx import Document
        p = _tmp("report/floating.docx")
        d = Document()
        d.add_paragraph("Some text")
        d.add_paragraph("注：这张表根本不存在。")
        d.save(p)
        v = R.validate_layout(p)
        self.assertFalse(v["ok"])
        self.assertIn("note_not_bound_to_table", [x["kind"] for x in v["problems"]])

    def test_layout_detect_unbound_table(self):
        """表格末行缺 keepNext 时必须报 table_note_unbound。"""
        from docx import Document
        from docx.oxml.ns import qn
        p = self._build("t3")
        d = Document(p)
        tbl = d.tables[-1]
        for tr in tbl._tbl.findall(qn("w:tr")):
            for kn in tr.findall(".//" + qn("w:keepNext")):
                kn.getparent().remove(kn)
        broken = _tmp("report/unbound.docx")
        d.save(broken)
        v = R.validate_layout(broken)
        self.assertFalse(v["ok"])
        self.assertIn("table_note_unbound", [x["kind"] for x in v["problems"]])

    def test_layout_detect_backslash_text(self):
        p = self._build("t4")
        with zipfile.ZipFile(p) as zi:
            xml = zi.read("word/document.xml").decode("utf-8")
        self.assertIn("Body paragraph", xml)
        injected = _tmp("report/bs.docx")
        with zipfile.ZipFile(p) as zi, zipfile.ZipFile(injected, "w", zipfile.ZIP_DEFLATED) as zo:
            for it in zi.infolist():
                data = zi.read(it.filename)
                if it.filename == "word/document.xml":
                    data = xml.replace("Body paragraph",
                                       "Output " + "F:" + chr(92) + "Study" + chr(92) + "x.dvw"
                                       ).encode("utf-8")
                zo.writestr(it.filename, data)
        v = R.validate_layout(injected)
        self.assertFalse(v["ok"])
        self.assertIn("backslash_in_text", [x["kind"] for x in v["problems"]])

    def test_posix_gate_pass_and_content_types_first(self):
        p = self._build("t5")
        res = R.posix_ooxml_gate(p)
        self.assertTrue(res["ok"])
        self.assertEqual(res["bad_entries"], 0)
        with zipfile.ZipFile(p) as z:
            self.assertEqual(z.namelist()[0], "[Content_Types].xml")
            self.assertFalse([n for n in z.namelist() if "\\" in n])

    def test_posix_gate_drops_dir_entries(self):
        """
        目录条目（以 "/" 结尾）是严格 OOXML 消费方的真实雷点，且可被构造出来。
        注：Python zipfile 在 Windows 上会强制把条目名里的 \\ 换成 /，
        因此“反斜杠条目”无法用 Python 造负例（真实反斜杠 zip 来自 .NET/旧工具）。
        这里验证可构造的那一半：目录条目必须被丢弃，且成品常温复检通过。
        """
        p = self._build("t6")
        bad = _tmp("report/direntry.docx")
        with zipfile.ZipFile(p) as zi:
            with zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zo:
                for it in zi.infolist():
                    zo.writestr(it.filename, zi.read(it.filename))
                zi_dir = zipfile.ZipInfo("word/")
                zo.writestr(zi_dir, b"")
        with zipfile.ZipFile(bad) as z:
            self.assertTrue([n for n in z.namelist() if n.endswith("/")],
                            "负例构造失败：没有造出目录条目")
        res = R.posix_ooxml_gate(bad)
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["dropped_dir_entries"], 1)
        with zipfile.ZipFile(bad) as z:
            names = z.namelist()
        self.assertFalse([n for n in names if n.endswith("/")])
        self.assertFalse([n for n in names if chr(92) in n])
        self.assertEqual(names[0], "[Content_Types].xml")

    def test_posix_gate_idempotent(self):
        p = self._build("t6b")
        first = R.posix_ooxml_gate(p)
        second = R.posix_ooxml_gate(p)
        self.assertEqual(first["entries"], second["entries"])
        self.assertEqual(second["bad_entries"], 0)

    def test_doc_size_gate(self):
        p = self._build("t7")
        with self.assertRaises(E.AtsvDocSizeGateError):
            R.posix_ooxml_gate(p, max_mb=0.0001)

    def test_posix_gate_missing_file(self):
        with self.assertRaises(E.AtsvPosixGateError):
            R.posix_ooxml_gate(_tmp("report/none.docx"))

    def test_three_line_table_rejects_ragged_rows(self):
        doc = R.create_standard_chd_doc("T", "W", "F", self.profile)
        with self.assertRaises(E.AtsvReportError):
            R.add_three_line_table(doc, ["a", "b"], [["1", "2", "3"]])

    def test_note_kwarg_binds_atomically(self):
        """PIT-007 的约定：表注应通过 note= 参数随表一起写入，避免插表与写注之间被打断。"""
        doc = R.create_standard_chd_doc("T", "W", "F", self.profile)
        R.add_three_line_table(doc, ["Scenario", "PA"],
                               [["Base", "30,210.00"]],
                               note="Values in motorized PCU/h.")
        out = _tmp("report/notekw.docx")
        doc.save(out)
        v = R.validate_layout(out)
        self.assertTrue(v["ok"], v["problems"])
        from docx import Document
        texts = [p.text for p in Document(out).paragraphs]
        self.assertTrue(any(t.startswith("注：") for t in texts))

    def test_pack_required_files_gate(self):
        src = _tmp("packsrc")
        os.makedirs(src, exist_ok=True)
        for name, payload in (("Roads.dbd", b"x" * 64), ("Area.dbd", b"y"),
                              ("empty.dvw", b"")):
            with open(os.path.join(src, name), "wb") as f:
                f.write(payload)
        out = _tmp("packsrc/out.zip")
        with self.assertRaises(E.AtsvBundleIncompleteError) as cm:
            R.pack_clean_submission_zip(src, out, "0662-T",
                                        required_files=["Roads.dbd", "Area.dbd", "empty.dvw"])
        self.assertIn("empty.dvw", cm.exception.context["empty"])
        self.assertFalse(os.path.exists(out), "门禁失败时不得产出半成品 zip")

    def test_pack_excludes_and_keeps(self):
        src = _tmp("packsrc2")
        os.makedirs(os.path.join(src, "Model.gdb"), exist_ok=True)
        os.makedirs(os.path.join(src, "Model.gdb_backup"), exist_ok=True)
        os.makedirs(os.path.join(src, "__pycache__"), exist_ok=True)
        with open(os.path.join(src, "Model.gdb", "a.xml"), "w") as f:
            f.write("a")
        with open(os.path.join(src, "Model.gdb_backup", "keep.txt"), "w") as f:
            f.write("k")
        with open(os.path.join(src, "__pycache__", "m.pyc"), "wb") as f:
            f.write(b"x")
        with open(os.path.join(src, "roads.hst"), "w") as f:
            f.write("h")
        with open(os.path.join(src, "roads.dbd"), "wb") as f:
            f.write(b"d" * 32)
        out = _tmp("packsrc2/out.zip")
        m = R.pack_clean_submission_zip(src, out, "0662-T")
        self.assertIn("roads.dbd", m["files"])
        self.assertIn("Model.gdb_backup/keep.txt", m["files"])
        self.assertNotIn("roads.hst", m["files"])
        self.assertFalse(any(f.startswith("Model.gdb/") for f in m["files"]))
        self.assertFalse(any("__pycache__" in f for f in m["files"]))
        with zipfile.ZipFile(out) as z:
            self.assertFalse([n for n in z.namelist() if "\\" in n])

    def test_pack_empty_source(self):
        src = _tmp("empty_src")
        os.makedirs(src, exist_ok=True)
        with self.assertRaises(E.AtsvPackError):
            R.pack_clean_submission_zip(src, _tmp("empty_src/o.zip"), "T")

    def test_export_pdf_guards_missing_docx(self):
        with self.assertRaises(E.AtsvPdfExportError):
            R.export_pdf_unified(_tmp("report/none2.docx"), _tmp("report/none2.pdf"))

    def test_cover_uses_profile_identity(self):
        """封面身份信息在段落 + 元数据表 + 页脚三处，必须取自 profile 而非硬编码。"""
        from docx import Document
        p = self._build("t8", with_figure=False)
        doc = Document(p)
        parts = [x.text for x in doc.paragraphs]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.extend(c.text for c in row.cells)
        for sec in doc.sections:
            parts.extend(x.text for x in sec.footer.paragraphs)
            parts.extend(x.text for x in sec.first_page_footer.paragraphs)
        text = "\n".join(parts)
        self.assertIn(self.profile.name_en, text)
        self.assertIn(self.profile.student_id, text)
        self.assertIn("INTEGRATED TRAFFIC DESIGN", text)


# =====================================================================  截图链路
class TestCapture(unittest.TestCase):
    def test_ink_ratio_synthetic(self):
        from PIL import Image
        white = Image.new("RGB", (100, 100), (255, 255, 255))
        self.assertAlmostEqual(W.compute_ink_ratio(white), 0.0, places=4)
        black = Image.new("RGB", (100, 100), (0, 0, 0))
        self.assertAlmostEqual(W.compute_ink_ratio(black), 1.0, places=4)

    def test_uniform_frame_detection(self):
        """回归：全黑废帧的 ink_ratio 接近 1.0，只靠“非白占比”会把它当成内容饱满。"""
        from PIL import Image
        black = Image.new("RGB", (200, 200), (0, 0, 0))
        white = Image.new("RGB", (200, 200), (255, 255, 255))
        self.assertGreater(W.compute_ink_ratio(black), 0.99)
        self.assertTrue(W.is_uniform_frame(black))
        self.assertTrue(W.is_uniform_frame(white))
        stats = W.frame_stats(black)
        self.assertLess(stats["stddev"], 1.0)

    def test_assert_no_blank_rejects_all_black(self):
        from PIL import Image
        p = _tmp("cap/black.png")
        Image.new("RGB", (200, 150), (0, 0, 0)).save(p)
        with self.assertRaises(E.AtsvBlankFrameError) as cm:
            W.assert_no_blank(p)
        self.assertIn("纯色", str(cm.exception))

    def test_assert_no_blank_rejects_white(self):
        from PIL import Image
        p = _tmp("cap/white.png")
        Image.new("RGB", (200, 150), (255, 255, 255)).save(p)
        with self.assertRaises(E.AtsvBlankFrameError):
            W.assert_no_blank(p)

    def test_assert_no_blank_accepts_content(self):
        from PIL import Image, ImageDraw
        p = _tmp("cap/content.png")
        im = Image.new("RGB", (400, 300), (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.rectangle([20, 20, 380, 280], outline=(0, 0, 0), width=3)
        d.text((30, 30), "traffic model", fill=(0, 0, 0))
        im.save(p)
        r = W.assert_no_blank(p)
        self.assertTrue(r["ok"])
        self.assertGreater(r["ink_ratio"], 0.001)

    def test_window_not_found(self):
        with self.assertRaises(E.AtsvWindowNotFoundError):
            W.capture_clean_window("DefinitelyNoSuchWindow-ATSV-9999",
                                   _tmp("cap/x.png"), settle=0)

    def test_list_candidates_returns_dataclasses(self):
        cands = W.list_candidate_windows("")
        if not cands:
            self.skipTest("桌面无可见窗口")
        self.assertTrue(hasattr(cands[0], "hwnd"))
        self.assertTrue(hasattr(cands[0], "area"))

    @unittest.skipUnless(IS_WIN, "GDI 计数仅在 Windows 有效")
    def test_no_gdi_leak_over_repeated_capture(self):
        """回归 v1.02 的 GDI finally 修复：反复截图后 GDI 句柄数不得显著增长。"""
        cands = [c for c in W.list_candidate_windows("") if c.visible and c.area > 50000]
        if not cands:
            self.skipTest("无合适窗口可测")
        hwnd = max(cands, key=lambda c: c.area).hwnd
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32

        def gdi_count():
            return user32.GetGuiResources(kernel32.GetCurrentProcess(), 0)

        before = gdi_count()
        for i in range(6):
            try:
                W._raw_printwindow(hwnd)
            except E.AtsvCaptureError:
                self.skipTest("该窗口 PrintWindow 不可用")
        after = gdi_count()
        self.assertLessEqual(after - before, 3,
                             "GDI 句柄增长 %d，说明截图链路仍在泄漏" % (after - before))


# =====================================================================  集成管线
class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = _profile()
        cls.img = _tmp("assets/figure2.png")
        from PIL import Image
        Image.new("RGB", (800, 500), (236, 240, 246)).save(cls.img)

    def _good_docx(self, name):
        doc = R.create_standard_chd_doc("Pipeline Report", "WEEK 2", "ATSV", self.profile)
        R.add_table_caption(doc, "Table 1  Scenario totals")
        R.add_three_line_table(doc, ["Scenario", "PA"], [["Base", "30,210.00"],
                                                        ["WITH HXL", "39,512.07"]])
        R.add_table_note(doc, "Fratar balanced, tol < 1e-6.")
        out = _tmp("pipe/%s.docx" % name)
        doc.save(out)
        return out

    def test_preflight_and_manifest(self):
        run_dir = _tmp("pipe/run1")
        with AtsvPipeline(run_dir=run_dir) as pipe:
            rep = pipe.preflight(software="TransCAD")
        self.assertTrue(rep["ok"])
        mf = os.path.join(run_dir, "manifest.json")
        self.assertTrue(os.path.exists(mf))
        with open(mf, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["version"], "1.02")
        names = [s["name"] for s in data["stages"]]
        self.assertIn("preflight", names)
        self.assertIn(data["status"], ("ok", "warn"))

    def test_deliver_chain_registers_artifacts(self):
        run_dir = _tmp("pipe/run2")
        docx = self._good_docx("deliver")
        with AtsvPipeline(run_dir=run_dir) as pipe:
            detail = pipe.deliver(docx, pdf=False)
        self.assertTrue(detail["layout"]["ok"])
        self.assertTrue(detail["posix_gate"]["ok"])
        with open(os.path.join(run_dir, "manifest.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        kinds = [a["kind"] for a in data["artifacts"]]
        self.assertIn("docx", kinds)
        self.assertEqual(data["status"], "ok")

    def test_deliver_burnout_records_error(self):
        run_dir = _tmp("pipe/run3")
        with self.assertRaises(E.AtsvReportError):
            # reflect_on_failure=False：本用例断言的是 manifest 错误码与熔断状态，
            # 不该顺手往真实 knowledge/pending_lessons.json 里塞一条测试伪造的草稿。
            # 自学习钩子本身由 tests.test_atsv_v103_four_software 在 tmp 目录里覆盖。
            with AtsvPipeline(run_dir=run_dir, reflect_on_failure=False) as pipe:
                bad = _tmp("pipe/bad.docx")
                from docx import Document
                d = Document()
                d.add_paragraph("注：悬空表注")
                d.save(bad)
                pipe.deliver(bad, pdf=False)
        with open(os.path.join(run_dir, "manifest.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["errors"][0]["code"], "ATSV-3001")
        self.assertEqual([s for s in data["stages"] if s["status"] == "failed"][0]["name"],
                         "deliver")

    def test_recall_stage(self):
        run_dir = _tmp("pipe/run4")
        with AtsvPipeline(run_dir=run_dir) as pipe:
            lessons = pipe.recall("TransCAD")
        self.assertGreaterEqual(len(lessons), 1)
        self.assertTrue(os.path.exists(os.path.join(run_dir, "recall_TransCAD.json")))

    def test_record_lesson_stage(self):
        run_dir = _tmp("pipe/run5")
        with AtsvPipeline(run_dir=run_dir) as pipe:
            pipe.paths["knowledge_db"] = _tmp("pipe/kp.json")
            shutil.copy(os.path.join(ROOT, "knowledge", "known_pitfalls.json"),
                        pipe.paths["knowledge_db"])
            pipe.paths["knowledge_md"] = _tmp("pipe/KNOWN.md")
            r = pipe.record_lesson("DOCX", "管线沉淀测试", "s", "r", "c", "f")
        from core import self_learning_core as _K
        base_max = _K._next_id(_K.load_db(os.path.join(ROOT, "knowledge", "known_pitfalls.json"))["lessons"])
        self.assertEqual(r["id"], base_max)
        self.assertTrue(os.path.exists(_tmp("pipe/KNOWN.md")))

    def test_preflight_fatal_when_profile_broken(self):
        bad = _tmp("pipe/badprofile.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{}")
        with self.assertRaises(E.AtsvPreflightError):
            with AtsvPipeline(run_dir=_tmp("pipe/run6"), profile_path=bad,
                              reflect_on_failure=False) as pipe:
                pipe.preflight()


# =====================================================================  CLI 契约
class TestCli(unittest.TestCase):
    def _run(self, *argv):
        return subprocess.run([sys.executable, os.path.join(ROOT, "atsv.py")] + list(argv),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=ROOT, timeout=180)

    def test_config(self):
        p = self._run("config")
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "ignore"))
        self.assertIn(b"EPSG 32649", p.stdout)

    def test_gate_pass(self):
        docx = _tmp("cli/ok.docx")
        doc = R.create_standard_chd_doc("CLI", "W", "F", _profile())
        doc.save(docx)
        p = self._run("gate", "--docx", docx, "--layout", "--posix")
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "ignore"))

    def test_gate_fail_exit3(self):
        from docx import Document
        bad = _tmp("cli/bad.docx")
        d = Document()
        d.add_paragraph("注：悬空")
        d.save(bad)
        p = self._run("gate", "--docx", bad, "--layout")
        self.assertEqual(p.returncode, 3)

    def test_recall_exit_codes(self):
        self.assertEqual(self._run("recall", "--software", "TransCAD").returncode, 0)
        self.assertEqual(self._run("recall", "--software", "NoSuchSW").returncode, 1)

    def test_help(self):
        self.assertEqual(self._run("--help").returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
