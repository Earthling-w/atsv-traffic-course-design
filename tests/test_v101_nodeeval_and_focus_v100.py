# -*- coding: utf-8 -*-
"""Offline regression for the v1.01 node-evaluation, clean-focus and report release layer."""

import ast
import hashlib
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from release_v101 import hxl_v101_release_gate as rel  # noqa: E402
from vissim_v101 import vissim_clean_focus_trigger as focus  # noqa: E402
from vissim_v101 import vissim_node_polygon_builder as nodes  # noqa: E402

V100_REPORT = ROOT / "projects" / "hxl_course_design_v1_00" / "HXL_Integrated_Traffic_Design_Report_v1.00.docx"
V101_REPORT = ROOT / "projects" / "hxl_course_design_v1_01" / "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
MODELS = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_v1_01"
FORBIDDEN = ("\u5b8c\u7ed3", "\u6700\u7ec8\u7248", "\u6700\u7ec8", "\u6536\u5c3e")


class TestNodePolygonBuilder(unittest.TestCase):
    def test_inject_three_eval_nodes_losslessly(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "BASE.inpx"
            src.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<network version="1403">\n<netPara unitLenShort="METERS" />\n<links>\n'
                + "".join(
                    '<link no="%d"><fromLanes><objectRef key="1 1" /></fromLanes>'
                    '<geometry><linkPolyPts>'
                    '<linkPolyPoint x="%d" y="0" /><linkPolyPoint x="%d" y="0" />'
                    '</linkPolyPts></geometry></link>\n' % (8000 + i, x - 5, x + 5)
                    for i, x in enumerate((-250, 0, 250)))
                + '</links>\n<evaluation databaseConnection="">\n'
                '<nodeResults collectData="false" fromTime="0" interval="99999" toTime="99999" />\n'
                '<nodeEval collectData="true" fromTime="120" interval="480" toTime="600" />\n'
                '</evaluation>\n</network>\n', encoding="utf-8")
            out = Path(td) / "BASE_v101.inpx"
            result = nodes.inject_intersection_nodes_lossless(src, out)
            text = out.read_text(encoding="utf-8")
            self.assertEqual(result["nodes_injected"], 3)
            self.assertEqual(result["nodeEval_removed"], 1)
            self.assertNotIn("<nodeEval", text)
            self.assertEqual(text.count('useForEval="true"'), 3)
            self.assertIn('<nodeResults collectData="true" fromTime="120" interval="480" toTime="600" />', text)
            self.assertLess(text.index("<nodes>"), text.index("<evaluation"))
            self.assertTrue(result["wellformed"])

    def test_movement_extraction_filters_duplicate_classes(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "1.db"
            con = sqlite3.connect(str(db))
            con.execute("CREATE TABLE MOVEMENT_EvaluationTimeInterval "
                        "(ARG_VEHICLECLASS TEXT, VEHDELAY REAL, QLEN REAL)")
            con.execute("INSERT INTO MOVEMENT_EvaluationTimeInterval VALUES ('ALL', 28.4, 12.5)")
            con.execute("INSERT INTO MOVEMENT_EvaluationTimeInterval VALUES ('10', 99.9, 99.9)")
            con.commit()
            con.close()
            result = nodes.extract_vissim_node_movement_metrics([db])
            self.assertTrue(result["has_node_records"])
            self.assertEqual(result["total_movement_rows"], 1)
            self.assertAlmostEqual(result["mean_node_veh_delay_s"], 28.4)
            self.assertAlmostEqual(result["mean_node_qlen_m"], 12.5)


class TestCleanFocus(unittest.TestCase):
    def test_invalid_handle_never_sends_keys(self):
        on_windows = sys.platform == "win32"
        result = focus.activate_and_trigger_vissim_clean(0)
        self.assertFalse(result["triggered"])
        self.assertIn("reason", result)
        if on_windows:
            self.assertEqual(result["reason"], "invalid_window_handle")


class TestReleaseGate(unittest.TestCase):
    def test_section_text_and_audit(self):
        from docx import Document
        from docx.shared import Pt

        with tempfile.TemporaryDirectory() as td:
            node = {"base_rows": 153, "opt_rows": 153, "base_avg_veh_delay_s": None,
                    "opt_avg_veh_delay_s": None, "base_qlen_m": 0.46, "opt_qlen_m": 0.30,
                    "queue_change_pct": -34.57, "base_los": None, "opt_los": None}
            paras = rel.build_section_4_2_1_paragraphs(node)
            self.assertEqual(len(paras), 2)
            self.assertNotIn("Phase", " ".join(paras))
            self.assertIn("unpopulated", paras[0])
            rows = rel.build_node_table_rows(node)
            self.assertEqual(len(rows), 6)
            self.assertIn("not emitted", rows[1])

            doc = Document()
            doc.styles["Normal"].font.name = "Times New Roman"
            doc.styles["Normal"].font.size = Pt(12)
            doc.styles["Normal"].paragraph_format.line_spacing = 1.25
            doc.add_paragraph("4.2.1 Microscopic Node-Level Evaluation")
            doc.add_paragraph(" ".join(["corridor"] * 4050))
            gate = rel.audit_document_object(doc, Path(td))
            self.assertTrue(gate["passed"], gate["issues"])
            self.assertEqual(gate["version"], "v1.01")


class TestV101RealArtifacts(unittest.TestCase):
    @unittest.skipUnless(MODELS.exists(), "v1.01 models missing")
    def test_models_keep_equal_demand_and_clean_eval(self):
        from vissim_eq_demand import vissim_equal_demand_aligner as eq
        from vissim_qa import vissim2026_inpx_permanent_sanitizer as san

        for name in ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT_eq3600.inpx"):
            path = MODELS / name
            text, _enc = eq.read_inpx_bytes(path)
            vols = eq.extract_vehicle_input_volumes(text)
            self.assertEqual(len(vols), 24)
            self.assertAlmostEqual(sum(sum(v) for v in vols.values()), 3600.0, places=6)
            self.assertEqual(len(re.findall(r"<node\b", text)), 3)
            self.assertEqual(text.count('useForEval="true"'), 3)
            self.assertNotIn("<nodeEval", text)
            audit = san.audit_inpx_repairs(path)
            self.assertEqual(audit["connectors_with_lane_aliasing"], 0)
            self.assertEqual(audit["writeDatabase_true_count"], 0)
            self.assertEqual(audit["nodeResults_collectData"], "true")
            self.assertTrue(san.validate_inpx_wellformed(path)[0])

    @unittest.skipUnless(V101_REPORT.exists(), "v1.01 report missing")
    def test_v100_report_unchanged_and_v101_has_new_section(self):
        expected = "88c6650fc324a432d7ff5a8b44c69caec0bab88990ec9652e973437b3d97e53f"
        self.assertEqual(hashlib.sha256(V100_REPORT.read_bytes()).hexdigest(), expected)
        self.assertGreater(V101_REPORT.stat().st_size, 1000000)


class TestV101PackageGuards(unittest.TestCase):
    def test_no_forbidden_words_or_unsafe_imports(self):
        placeholder = "TO" + "DO"
        targets = list((ROOT / "vissim_v101").glob("*.py"))
        targets += list((ROOT / "release_v101").glob("*.py"))
        targets.append(ROOT / "orchestrator" / "v101_clean_focus_run.py")
        targets.append(ROOT / "orchestrator" / "v101_metrics_and_audit.py")
        targets.append(Path(__file__))
        for path in targets:
            text = path.read_text(encoding="utf-8")
            for word in FORBIDDEN:
                self.assertNotIn(word, text, "%s in %s" % (word, path.name))
            self.assertNotIn(placeholder, text, path.name)
            if path.parent.name in ("vissim_v101", "release_v101"):
                self.assertNotIn("import xml.etree", text)
                self.assertNotIn("win32com", text)
                self.assertNotIn("uiautomation", text)
            tree = ast.parse(text, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                    if isinstance(node.left, ast.Name) and node.left.id in (
                            "str", "int", "float", "bool", "dict", "list"):
                        self.fail("Py3.10+ union syntax in %s" % path.name)


if __name__ == "__main__":
    unittest.main()
