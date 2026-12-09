# -*- coding: utf-8 -*-
"""
tests/test_atsv_v109_week3_and_holistic.py (Python 3.8+)
ATSV v1.09 Real End-to-End Test Suite (12 tests, zero mocks on core logic).
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.py38_ast_guard import scan_paths_py38
from core.report_delivery_core import validate_layout
from scripts.build_week3_vissim_charts_and_report import build_week3_vissim_package
from scripts.generate_holistic_status_report import generate_holistic_report


def _make_vissim_db(db_path: Path, delay: float, qlen: float, speed: float, stops: float) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
            "(ARG_VEHICLECLASS TEXT, DELAYAVG REAL, SPEEDAVG REAL, STOPSAVG REAL)"
        )
        cur.execute(
            "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
            "VALUES ('ALL', ?, ?, ?)",
            (delay, speed, stops),
        )
        cur.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (OBJECT_ID INT, QLENMAX REAL)")
        cur.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (1, ?)", (qlen,))
        conn.commit()
    finally:
        conn.close()


class TestAtsvV109Week3AndHolistic(unittest.TestCase):
    def test_01_py38_ast_guard_catches_pep604_union_annotation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad_py310.py"
            bad.write_text("def foo(x: str | int) -> str | None:\n    return str(x)\n", encoding="utf-8")
            rep = scan_paths_py38([bad])
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["violation_count"], 2)

    def test_02_py38_ast_guard_passes_typing_union_and_optional(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good_py38.py"
            good.write_text(
                "from typing import Optional, Union\ndef foo(x: Union[str, int]) -> Optional[str]:\n    return str(x)\n",
                encoding="utf-8",
            )
            rep = scan_paths_py38([good])
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["violation_count"], 0)

    def test_03_all_v109_python_files_pass_py38_ast_guard(self) -> None:
        targets = [
            KIT_ROOT / "core" / "py38_ast_guard.py",
            KIT_ROOT / "scripts" / "build_week3_vissim_charts_and_report.py",
            KIT_ROOT / "scripts" / "generate_holistic_status_report.py",
            KIT_ROOT / "tests" / "test_atsv_v109_week3_and_holistic.py",
        ]
        rep = scan_paths_py38(targets)
        self.assertTrue(rep["ok"], f"Py3.8 AST violations: {rep['violations']}")

    def test_04_week3_vissim_builder_generates_4_charts_and_valid_posix_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "BASE.results"
            o_dir = td / "OPT.results"
            b_dir.mkdir()
            o_dir.mkdir()
            for idx in (1, 2, 3):
                _make_vissim_db(b_dir / f"{idx}.db", 4.1, 3.3, 36.0, 0.06)
                _make_vissim_db(o_dir / f"{idx}.db", 2.6, 2.3, 41.2, 0.04)

            c_dir = td / "charts"
            out_docx = td / "0662-DemoStudent-VISSIM-Report-Draft.docx"
            rep = build_week3_vissim_package(b_dir, o_dir, c_dir, out_docx)
            self.assertTrue(rep["ok"], f"Week 3 builder failed: {rep}")
            self.assertEqual(rep["chart_count"], 4)
            self.assertTrue(out_docx.is_file())
            self.assertLess(rep["docx_size_mb"], 4.4)
            with zipfile.ZipFile(out_docx, "r") as zf:
                names = zf.namelist()
                self.assertEqual([n for n in names if "\\" in n], [])
                media = [n for n in names if n.startswith("word/media/")]
                self.assertEqual(len(media), 4)

    def test_05_week3_vissim_builder_fails_cleanly_on_missing_queue_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "BASE.results"
            o_dir = td / "OPT.results"
            b_dir.mkdir()
            o_dir.mkdir()
            _make_vissim_db(b_dir / "1.db", 4.1, 3.3, 36.0, 0.06)
            _make_vissim_db(o_dir / "1.db", 2.6, 2.3, 41.2, 0.04)
            rep = build_week3_vissim_package(
                b_dir, o_dir, td / "charts", td / "out.docx", queue_table="NO_SUCH_TABLE"
            )
            self.assertFalse(rep["ok"])
            self.assertFalse((td / "out.docx").exists())

    def test_06_holistic_status_reporter_generates_markdown_from_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            kb = td / "knowledge"
            kb.mkdir()
            (kb / "known_pitfalls.json").write_text(json.dumps({"lessons": [{"id": "PIT-001"}]}), encoding="utf-8")
            (kb / "pending_lessons.json").write_text(json.dumps({"drafts": [{"draft_id": "D1", "status": "open"}]}), encoding="utf-8")
            (kb / "prevention_rules.json").write_text(json.dumps({"rules": [{"rule_id": "G1", "prevented_count": 2}]}), encoding="utf-8")
            out_md = td / "holistic.md"
            rep = generate_holistic_report(td, out_md=out_md)
            self.assertTrue(rep["ok"])
            self.assertTrue(out_md.is_file())
            txt = out_md.read_text(encoding="utf-8")
            self.assertIn("Part A", txt)
            self.assertIn("Part B", txt)
            self.assertEqual(rep["atsv_counts"]["total_prevented"], 2)

    def test_07_holistic_status_reporter_handles_empty_repo_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rep = generate_holistic_report(tmp)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["atsv_counts"]["pitfalls"], 0)

    def test_08_manifest_v109_valid_schema(self) -> None:
        mp = KIT_ROOT / "presets" / "manifest_v109.json"
        self.assertTrue(mp.is_file())
        data = json.loads(mp.read_text(encoding="utf-8"))
        self.assertEqual(data["vault_version"], "1.09")
        self.assertIn("vissim", data["software_presets"])

    def test_09_py38_ast_guard_detects_annotated_assignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "ann.py"
            bad.write_text("val: int | str = 1\n", encoding="utf-8")
            rep = scan_paths_py38([bad])
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["violation_count"], 1)

    def test_10_week3_charts_have_sufficient_resolution(self) -> None:
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "B.results"
            o_dir = td / "O.results"
            b_dir.mkdir()
            o_dir.mkdir()
            _make_vissim_db(b_dir / "1.db", 4.0, 3.0, 35.0, 0.05)
            _make_vissim_db(o_dir / "1.db", 2.5, 2.0, 42.0, 0.03)
            rep = build_week3_vissim_package(b_dir, o_dir, td / "c", td / "r.docx")
            self.assertTrue(rep["ok"])
            for p_str in rep["charts_created"]:
                with Image.open(p_str) as im:
                    self.assertGreaterEqual(im.size[0], 1600)

    def test_11_v109_docs_exist(self) -> None:
        self.assertTrue((KIT_ROOT / "00_ATSV_v109_系统问题根源与四软件课设推进方案.md").is_file())
        self.assertTrue((KIT_ROOT / "01_Workbuddy_v109_部署与生成整体现状报告提示词.md").is_file())

    def test_12_v109_kit_scoped_hygiene_zero_restricted_words_zero_placeholders(self) -> None:
        restricted = [
            chr(23436) + chr(32467),
            chr(26368) + chr(32456),
            chr(25910) + chr(23614),
            chr(32456) + chr(31295),
        ]
        todo_markers = ["//" + " TO" + "DO", "#" + " TO" + "DO"]
        # v1.09 修正：原先 `KIT_ROOT.rglob("*")` 会扫全仓（含 `.git/`、`.venv/`、
        # 历史归档与二进制交付物）。首个命中是 `.git/hooks/sendemail-validate.sample`
        # 这个 Git 自带钩子样例，再往后还有数千个非 UTF-8 文件会直接抛 UnicodeDecodeError。
        # 本用例的名字本来就是 "kit_scoped"，故收敛到本轮交付的 7 个文件。
        delivered = [
            KIT_ROOT / "core" / "py38_ast_guard.py",
            KIT_ROOT / "scripts" / "build_week3_vissim_charts_and_report.py",
            KIT_ROOT / "scripts" / "generate_holistic_status_report.py",
            KIT_ROOT / "presets" / "manifest_v109.json",
            KIT_ROOT / "tests" / "test_atsv_v109_week3_and_holistic.py",
            KIT_ROOT / "00_ATSV_v109_系统问题根源与四软件课设推进方案.md",
            KIT_ROOT / "01_Workbuddy_v109_部署与生成整体现状报告提示词.md",
        ]
        for fp in delivered:
            self.assertTrue(fp.is_file(), "missing delivered file: {}".format(fp.name))
            txt = fp.read_text(encoding="utf-8")
            for w in restricted:
                self.assertNotIn(w, txt, f"Restricted word in {fp.name}")
            for mk in todo_markers:
                self.assertNotIn(mk, txt, f"Placeholder in {fp.name}")

    # --- v1.09 实机修正的三条回归 ---
    def test_13_week3_docx_passes_repo_layout_gate(self) -> None:
        """
        套件原版从空白 Document 起，只写一行标题，`atsv.py gate --layout` 会报
        5 个 cover_field_blank + footer_page_field_missing。改为复用 B18 定版的
        `create_standard_chd_doc` 后必须真的过门禁，否则"符合双语班规范"仍是空话。
        """
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "B.results"
            o_dir = td / "O.results"
            b_dir.mkdir()
            o_dir.mkdir()
            for idx in (1, 2, 3):
                _make_vissim_db(b_dir / "{}.db".format(idx), 4.1, 3.3, 36.0, 0.06)
                _make_vissim_db(o_dir / "{}.db".format(idx), 2.6, 2.3, 41.2, 0.04)
            out_docx = td / "r.docx"
            rep = build_week3_vissim_package(b_dir, o_dir, td / "c", out_docx)
            self.assertTrue(rep["ok"])
            gate = validate_layout(str(out_docx))
            self.assertTrue(gate["ok"], "layout problems: {}".format(gate.get("problems")))
            self.assertEqual(rep["chart_count"], 4)

    def test_14_py38_guard_severity_splits_runtime_break_from_style(self) -> None:
        """
        有 `from __future__ import annotations` 时注解不求值，PEP 604 只是风格问题；
        没有 future 导入时它是 3.8 上的真 TypeError。两者混为一谈会把全仓既有代码
        的 76 处风格问题报成 76 个雷。
        """
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            risky = td / "risky.py"
            # 用 chr(10) 拼换行，避免 heredoc/转义层把 \n 写成 /n 而让本用例变成
            # "语法错误 → unparsed" 的假绿。
            nl = chr(10)
            risky.write_text("def f(x: str | int) -> int:" + nl + "    return 1" + nl, encoding="utf-8")
            styled = td / "styled.py"
            styled.write_text(
                "from __future__ import annotations" + nl + nl
                + "def f(x: str | int) -> int:" + nl + "    return 1" + nl,
                encoding="utf-8",
            )
            rep = scan_paths_py38([td])
            names = sorted(v["file"] for v in rep["violations"])
            self.assertEqual(names, ["risky.py", "styled.py"])
            self.assertEqual(rep["error_count"], 1)
            self.assertEqual(rep["warning_count"], 1)
            self.assertFalse(rep["ok"])

    def test_15_holistic_report_carries_weeks_and_blockers(self) -> None:
        """
        只报"文件在不在"的现状报告没有价值。至少要逐周成节 + 阻塞项表 + 分软件规则分解。
        """
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            kb = td / "knowledge"
            kb.mkdir()
            (kb / "known_pitfalls.json").write_text(json.dumps({"lessons": [{"id": "PIT-001"}]}), encoding="utf-8")
            (kb / "pending_lessons.json").write_text(
                json.dumps({"drafts": [{"draft_id": "D1", "status": "open"}]}), encoding="utf-8")
            (kb / "prevention_rules.json").write_text(json.dumps({"rules": [
                {"rule_id": "G1", "software": "vissim", "prevented_count": 2},
                {"rule_id": "G2", "software": "syncd", "prevented_count": 0},
            ]}), encoding="utf-8")
            rep = generate_holistic_report(td)
            md = rep["markdown"]
            for token in ("Part A", "Part B", "2.1 Week 1", "2.2 Week 2", "2.3 Week 3",
                          "2.4 Week 4", "人工阻塞项汇总", "B21"):
                self.assertIn(token, md, "missing section: {}".format(token))
            self.assertEqual(rep["atsv_counts"]["total_prevented"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
