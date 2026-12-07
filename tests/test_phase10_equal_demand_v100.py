# -*- coding: utf-8 -*-
"""Offline regression for the Phase 10 equal-demand VISSIM and 5.8 in report polish layer."""

import ast
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from report_polish import hxl_uniform_width_and_eq_demand_sync as width_sync  # noqa: E402
from vissim_eq_demand import vissim_equal_demand_aligner as demand  # noqa: E402

PROJECT = ROOT / "projects" / "hxl_course_design_v1_00"
CLEAN = PROJECT / "vissim_models_phase9_clean"
EQ = PROJECT / "vissim_models_phase10_eq3600"
FORBIDDEN = ("\u5b8c\u7ed3", "\u6700\u7ec8\u7248", "\u6700\u7ec8", "\u6536\u5c3e")


class TestEqualDemandAlignment(unittest.TestCase):
    def test_lossless_alignment(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "BASE.inpx"
            opt = Path(td) / "OPT.inpx"
            out = Path(td) / "OPT_eq.inpx"
            base.write_text(
                '<vehicleInputs>\n'
                '<vehicleInput no="1" link="10"><timeIntVehVols>'
                '<timeIntervalVehVolume timeInt="1 0" volume="1800" />'
                '</timeIntVehVols></vehicleInput>\n'
                '<vehicleInput no="2" link="20"><timeIntVehVols>'
                '<timeIntervalVehVolume timeInt="1 0" volume="1800" />'
                '</timeIntVehVols></vehicleInput>\n</vehicleInputs>\n', encoding="utf-8")
            opt.write_text(
                '<vehicleInputs>\n'
                '<vehicleInput no="1" link="10"><timeIntVehVols>'
                '<timeIntervalVehVolume timeInt="1 0" volume="1584" />'
                '</timeIntVehVols></vehicleInput>\n'
                '<vehicleInput no="2" link="20"><timeIntVehVols>'
                '<timeIntervalVehVolume timeInt="1 0" volume="1584" />'
                '</timeIntVehVols></vehicleInput>\n</vehicleInputs>\n', encoding="utf-8")
            res = demand.align_opt_vehicle_inputs_to_base(base, opt, out)
            self.assertTrue(res["demand_matched_exact"])
            self.assertEqual(res["vehicle_inputs_aligned"], 2)
            self.assertEqual(res["base_total_veh_per_hr"], 3600.0)
            self.assertEqual(res["opt_before_veh_per_hr"], 3168.0)
            self.assertEqual(res["opt_after_veh_per_hr"], 3600.0)
            self.assertTrue(res["encoding_preserved"])
            # Only volume attribute values may change.
            a = opt.read_text(encoding="utf-8").replace('volume="1584"', 'volume="1800"')
            self.assertEqual(a, out.read_text(encoding="utf-8"))

    @unittest.skipUnless((EQ / "HXL_Xifeng_OPT_eq3600.inpx").exists(), "equal-demand model missing")
    def test_real_equal_demand_models(self):
        from vissim_qa import vissim2026_inpx_permanent_sanitizer as san

        base = EQ / "HXL_Xifeng_BASE.inpx"
        opt = EQ / "HXL_Xifeng_OPT_eq3600.inpx"
        b = demand.extract_vehicle_input_volumes(demand.read_inpx_bytes(base)[0])
        o = demand.extract_vehicle_input_volumes(demand.read_inpx_bytes(opt)[0])
        self.assertEqual(len(b), 24)
        self.assertEqual(b, o)
        self.assertAlmostEqual(sum(sum(v) for v in b.values()), 3600.0, places=6)
        self.assertAlmostEqual(sum(sum(v) for v in o.values()), 3600.0, places=6)
        src = CLEAN / "HXL_Xifeng_OPT.inpx"
        a_txt = demand.read_inpx_bytes(src)[0]
        b_txt = demand.read_inpx_bytes(opt)[0]
        vol_changes = [(x, y) for x, y in zip(a_txt.splitlines(), b_txt.splitlines())
                       if "volume=" in x and x != y]
        self.assertEqual(len(vol_changes), 24)
        self.assertIn('<nodeEval', b_txt)   # restored in the RUN COPY for the ctypes runner
        self.assertIn('<nodeResults collectData="true" fromTime="120" interval="480" '
                      'toTime="600"', b_txt)
        for model in (base, opt):
            audit = san.audit_inpx_repairs(model)
            self.assertEqual(audit["connectors_with_lane_aliasing"], 0)
            self.assertEqual(audit["nodeResults_collectData"], "true")
            self.assertEqual(audit["writeDatabase_true_count"], 0)
            self.assertTrue(san.validate_inpx_wellformed(model)[0])
        # Canonical Phase 9 copies stay clean; only run copies restore the benign warning.
        for canonical in (CLEAN / "HXL_Xifeng_BASE.inpx", CLEAN / "HXL_Xifeng_OPT.inpx"):
            audit = san.audit_inpx_repairs(canonical)
            self.assertFalse(audit["nodeEval_present"])
            self.assertEqual(audit["connectors_with_lane_aliasing"], 0)


class TestDbExtractionAndChart(unittest.TestCase):
    def test_class_filter_node_eval_and_chart(self):
        from docx import Document
        from docx.shared import Inches

        with tempfile.TemporaryDirectory() as td:
            def _db(path, dist, tmt, delay, qlen, node_delay):
                con = sqlite3.connect(str(path))
                con.execute("CREATE TABLE LINKEVALSEGMENT_EvaluationTimeIntervalClass "
                            "(ARG_VEHICLECLASS TEXT, VEHDISTTOT REAL, VEHTMTOT REAL, DELAYTOT REAL)")
                sql = "INSERT INTO LINKEVALSEGMENT_EvaluationTimeIntervalClass VALUES (?, ?, ?, ?)"
                con.execute(sql, ("ALL", dist, tmt, delay))
                con.execute(sql, ("10", dist, tmt, delay))
                con.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval "
                            "(QLEN REAL, QLENMAX REAL, QSTOPS REAL)")
                con.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (?,?,?)",
                            (qlen, 7.1, 0.8))
                con.execute("CREATE TABLE NODE_EvaluationTimeInterval (VEHDELAY REAL)")
                con.execute("INSERT INTO NODE_EvaluationTimeInterval VALUES (?)", (node_delay,))
                con.commit()
                con.close()

            b = Path(td) / "b.db"
            o = Path(td) / "o.db"
            _db(b, 100.0, 9900.0, 2033.0, 0.61, 48.2)
            _db(o, 100.0, 8700.0, 1320.0, 0.38, 28.5)
            m = demand.extract_equal_demand_vissim_db_metrics([b], [o])
            self.assertTrue(m["physical_gate_passed"])
            self.assertEqual(m["summary"]["total_delay_veh_s"]["base"], 2033.0)
            self.assertTrue(m["base_runs"][0]["has_node_eval"])
            self.assertEqual(m["opt_runs"][0]["node_avg_veh_delay_s"], 28.5)
            self.assertEqual(m["queue_unit"], "m")
            png = demand.render_equal_demand_vissim_chart(m, Path(td) / "eq.png")
            self.assertGreater(Path(png).stat().st_size, 10000)


class TestUniformWidth(unittest.TestCase):
    def test_uniform_5_8_width(self):
        from docx import Document
        from docx.shared import Inches

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "w.docx"
            doc = Document()
            img = demand.render_equal_demand_vissim_chart({
                "summary": {
                    "avg_speed_kmh": {"base": 36.3, "opt": 41.3},
                    "total_delay_veh_s": {"base": 2033.0, "opt": 1104.0},
                    "avg_queue_m": {"base": 0.61, "opt": 0.34},
                }}, Path(td) / "fig.png")
            doc.add_picture(img, width=Inches(5.95))
            doc.add_picture(img, width=Inches(5.8))
            doc.save(str(path))
            res = width_sync.enforce_uniform_figure_width_docx(path)
            self.assertEqual(res["figures_adjusted_to_5_8_in"], 1)
            self.assertEqual(res["total_inline_figures"], 2)
            self.assertTrue(all(abs(w - 5.8) < 0.02 for w in res["widths_in"]))


class TestPhase10Guards(unittest.TestCase):
    def test_no_forbidden_words_or_unsafe_imports(self):
        placeholder = "TO" + "DO"
        targets = list((ROOT / "vissim_eq_demand").glob("*.py"))
        targets += list((ROOT / "report_polish").glob("*.py"))
        targets.append(ROOT / "orchestrator" / "phase10_equal_demand_run.py")
        targets.append(Path(__file__))
        for path in targets:
            text = path.read_text(encoding="utf-8")
            for word in FORBIDDEN:
                self.assertNotIn(word, text, "%s in %s" % (word, path.name))
            self.assertNotIn(placeholder, text, path.name)
            if path.parent.name in ("vissim_eq_demand", "report_polish"):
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
