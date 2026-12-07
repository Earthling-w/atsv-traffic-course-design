# -*- coding: utf-8 -*-
"""Regression suite for the v1.01 dual MOVEMENT extractor and submission bundler."""

import ast
import sqlite3
import tempfile
import unittest
from pathlib import Path

from submission_v101 import hxl_v101_submission_bundler as bundler
from vissim_v101 import vissim_dual_movement_table_extractor as dual_ext


def _make_movement_db(path: Path, qlen: float, delay, vehs: float) -> None:
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE MOVEMENT_EvaluationTimeInterval ("
                 "ARG_TIMEINTERVAL INTEGER, OBJECT_ID TEXT, QLEN REAL, QLENMAX REAL)")
    conn.execute("INSERT INTO MOVEMENT_EvaluationTimeInterval VALUES (1, '1-1001-140-1019-25', ?, 7.1)",
                 (qlen,))
    conn.execute("CREATE TABLE MOVEMENT_EvaluationTimeIntervalClass ("
                 "ARG_TIMEINTERVAL INTEGER, ARG_VEHICLECLASS TEXT, OBJECT_ID TEXT, "
                 "VEHS REAL, VEHDELAY REAL, STOPDELAY REAL, STOPS REAL)")
    stop_delay = None if delay is None else 5.0
    stops = None if delay is None else 0.5
    conn.execute("INSERT INTO MOVEMENT_EvaluationTimeIntervalClass VALUES "
                 "(1, 'ALL', '1-1001-140-1019-25', ?, ?, ?, ?)",
                 (vehs, delay, stop_delay, stops))
    conn.execute("INSERT INTO MOVEMENT_EvaluationTimeIntervalClass VALUES "
                 "(1, '10', '1-1001-140-1019-25', 999.0, 999.0, 999.0, 9.0)")
    conn.execute("INSERT INTO MOVEMENT_EvaluationTimeIntervalClass VALUES "
                 "(1, '20', '1-1001-140-1019-25', 0.0, NULL, NULL, NULL)")
    conn.execute("INSERT INTO MOVEMENT_EvaluationTimeIntervalClass VALUES "
                 "(1, '60', '1-1001-140-1019-25', 0.0, NULL, NULL, NULL)")
    conn.commit()
    conn.close()


class TestDualMovementExtractor(unittest.TestCase):
    def test_queries_both_main_and_class_table_and_filters_all_class(self):
        with tempfile.TemporaryDirectory() as td:
            b = Path(td) / "b1.db"
            o = Path(td) / "o1.db"
            _make_movement_db(b, 0.5110, 26.5, 480.0)
            _make_movement_db(o, 0.2558, 16.2, 480.0)

            res = dual_ext.aggregate_dual_movement_runs([b], [o])
            self.assertTrue(res["has_class_vehdelay"])
            self.assertTrue(res["class_table_queried"])
            self.assertAlmostEqual(res["summary"]["node_avg_qlen_m"]["base"], 0.5110, places=4)
            self.assertAlmostEqual(res["summary"]["node_avg_vehdelay_s"]["base"], 26.5, places=3)
            self.assertAlmostEqual(res["summary"]["node_avg_vehdelay_s"]["opt"], 16.2, places=3)
            # The '10' class carries a deliberately absurd 999 and must never leak into ALL.
            self.assertAlmostEqual(res["summary"]["node_total_vehs"]["base"], 480.0, places=3)
            classes = [row["vehicle_class"] for row in res["base_runs"][0]["class_table"]["per_class"]]
            self.assertEqual(classes, ["10", "20", "60", "ALL"])

    def test_class_table_present_but_delay_columns_null_reports_absence(self):
        with tempfile.TemporaryDirectory() as td:
            b = Path(td) / "b1.db"
            o = Path(td) / "o1.db"
            _make_movement_db(b, 0.4380, None, 0.0)
            _make_movement_db(o, 0.3090, None, 0.0)

            res = dual_ext.aggregate_dual_movement_runs([b], [o])
            self.assertFalse(res["has_class_vehdelay"])
            self.assertTrue(res["class_table_queried"])
            self.assertIsNone(res["summary"]["node_avg_vehdelay_s"]["base"])
            self.assertEqual(res["summary"]["node_total_vehs"]["base"], 0.0)
            self.assertAlmostEqual(res["summary"]["node_avg_qlen_m"]["base"], 0.4380, places=4)
            class_table = res["base_runs"][0]["class_table"]
            self.assertEqual(class_table["row_count_all_class"], 1)
            self.assertEqual(class_table["vehdelay_non_null"], 0)
            self.assertEqual(class_table["stopdelay_non_null"], 0)
            self.assertEqual(class_table["stops_non_null"], 0)
            self.assertEqual(class_table["vehs_non_null"], 1)


class TestSubmissionBundler(unittest.TestCase):
    def _report(self, path: Path, filler: str = "traffic") -> None:
        from docx import Document

        doc = Document()
        heading = doc.add_heading("Hailiang Xinyingli Corridor Report (v1.01)", level=1)
        heading.paragraph_format.keep_with_next = True
        doc.add_paragraph(" ".join([filler] * 4050))
        doc.save(str(path))

    def test_bundler_excludes_temp_binaries_and_passes_audit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docx_path = root / "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
            self._report(docx_path)

            figs = root / "figs"
            figs.mkdir()
            (figs / "fig_valid_300dpi.png").write_bytes(b"PNG")
            (figs / "fig_Real_Sim_Pending_300dpi.png").write_bytes(b"PNG")

            mods = root / "mods"
            mods.mkdir()
            (mods / "HXL_Xifeng_BASE.inpx").write_text("<network/>", encoding="utf-8")
            (mods / "scratch.mer").write_text("x", encoding="utf-8")
            (mods / "scratch.hst").write_text("y", encoding="utf-8")
            (mods / "old.bak").write_text("z", encoding="utf-8")

            bundle = root / "submission_bundle_v1.01"
            manifest = bundler.build_v101_submission_bundle(
                docx_path, [figs], mods, bundle,
                expected_figures=1, expected_inline_figures=0, expected_models=1)

            self.assertTrue(manifest["passed"], manifest["issues"])
            self.assertEqual(manifest["copied_figures_count"], 1)
            self.assertEqual(manifest["copied_models_count"], 1)
            self.assertEqual(manifest["excluded_files_found"], [])
            self.assertTrue((bundle / "submission_manifest_v1.01.json").exists())

    def test_bundler_reports_internal_wording_leaks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docx_path = root / "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
            self._report(docx_path, filler="Phase 10 equal demand ledger")

            manifest = bundler.build_v101_submission_bundle(
                docx_path, None, None, root / "bundle",
                expected_figures=None, expected_inline_figures=None, expected_models=None)
            self.assertFalse(manifest["passed"])
            self.assertTrue(any(issue.startswith("leaks_found") for issue in manifest["issues"]))


class TestStaticConstraints(unittest.TestCase):
    def test_py38_syntax_and_no_forbidden_wording(self):
        forbidden = ["\u5b8c\u7ed3", "\u6700\u7ec8\u7248", "\u6700\u7ec8", "\u6536\u5c3e"]
        todo_marker = "TO" + "DO"
        project_root = Path(__file__).resolve().parent.parent
        for folder in ("vissim_v101", "submission_v101"):
            for path in sorted((project_root / folder).rglob("*.py")):
                if "__pycache__" in path.parts:
                    continue
                text = path.read_text(encoding="utf-8")
                for word in forbidden:
                    self.assertNotIn(word, text, "%s in %s" % (word, path.name))
                self.assertNotIn(todo_marker, text, "placeholder in %s" % path.name)
                self.assertNotIn("win32com", text)
                self.assertNotIn("uiautomation", text)
                tree = ast.parse(text, filename=str(path))
                for node in ast.walk(tree):
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                        for side in (node.left, node.right):
                            if isinstance(side, ast.Name) and side.id in (
                                    "str", "int", "float", "bool", "dict", "list"):
                                self.fail("Py3.10+ union syntax in %s" % path.name)


if __name__ == "__main__":
    unittest.main()
