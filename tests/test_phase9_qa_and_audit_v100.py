# -*- coding: utf-8 -*-
"""Offline regression for the ATSV v1.00 Phase 9 quality-polish layer.

Covers
------
* permanent lossless `.inpx` sanitizer: three repairs, idempotency, encoding preservation,
  refusal to touch ambiguous connectors, and exact reproduction of the Phase 8 lane repair;
* queue-length unit verification against the real `.db` archives;
* academic report sanitizer: debris removal scoped to Section 4.2, narrative/table build,
  300 DPI raster refresh and the submission pre-flight gate;
* wording guards: no internal work-package labels, no double-percent escapes, no forbidden
  words in this package, and the corrected road name.
"""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for extra in (str(ROOT),):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from report_qa import hxl_academic_report_sanitizer as rep_qa  # noqa: E402
from vissim_qa import vissim2026_inpx_permanent_sanitizer as inpx_qa  # noqa: E402

PROJECT = ROOT / "projects" / "hxl_course_design_v1_00"
ORIGINALS = PROJECT / "vissim_models"
AS_RUN = PROJECT / "vissim_models_phase8b"
REPORT = PROJECT / "HXL_Integrated_Traffic_Design_Report_v1.00.docx"
METRICS = ROOT / "reports_v1_00_sim_real" / "artifacts" / "phase9_vissim_metrics.json"
FIGURE = ROOT / "reports_v1_00_sim_real" / "figures" / "fig_vissim_base_vs_opt_300dpi.png"

FORBIDDEN = ("\u5b8c\u7ed3", "\u6700\u7ec8\u7248", "\u6700\u7ec8", "\u6536\u5c3e")

SYNTHETIC_INPX = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<network version="1403">\n'
    '  <netPara unitLenShort="METERS" unitLenLong="KILOMETERS" unitSpeed="KILOMETERSPERHOUR" />\n'
    '  <links>\n'
    '    <link no="8001">\n'
    '      <lanes>\n'
    '        <lane><fromLanes><objectRef key="1013 1" /></fromLanes>'
    '<toLanes><objectRef key="2001 1" /></toLanes></lane>\n'
    '        <lane><fromLanes><objectRef key="1013 1" /></fromLanes>'
    '<toLanes><objectRef key="2001 1" /></toLanes></lane>\n'
    '        <lane><fromLanes><objectRef key="1013 1" /></fromLanes>'
    '<toLanes><objectRef key="2001 1" /></toLanes></lane>\n'
    '      </lanes>\n'
    '    </link>\n'
    '    <link no="8002">\n'
    '      <lanes>\n'
    '        <lane><fromLanes><objectRef key="3001 1" /></fromLanes>'
    '<toLanes><objectRef key="4001 1" /></toLanes></lane>\n'
    '        <lane><fromLanes><objectRef key="3001 2" /></fromLanes>'
    '<toLanes><objectRef key="4001 3" /></toLanes></lane>\n'
    '      </lanes>\n'
    '    </link>\n'
    '  </links>\n'
    '  <evaluation databaseConnection="" queueMaxLength="500" queueMaxClear="20" '
    'queueBeginSpeed="5" queueEndSpeed="10">\n'
    '    <nodeResults collectData="false" fromTime="0" interval="99999" toTime="99999" />\n'
    '    <vehTravTmRawData fromTime="120" toTime="600" writeDatabase="true" writeFile="false" />\n'
    '    <nodeEval collectData="true" fromTime="120" interval="480" toTime="600" />\n'
    '  </evaluation>\n'
    '</network>\n'
)


class TestInpxPermanentSanitizer(unittest.TestCase):
    def test_three_repairs_and_ambiguous_protection(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "model.inpx"
            out = Path(td) / "model_clean.inpx"
            src.write_text(SYNTHETIC_INPX, encoding="utf-8")
            res = inpx_qa.sanitize_inpx_text_lossless(src, out)

            self.assertEqual(res["connectors_total"], 2)
            self.assertEqual(res["connectors_repaired"], 1)          # only the aliased connector
            self.assertEqual(res["objectref_edits"], 4)              # 2 lanes x (from + to)
            self.assertEqual(res["connectors_ambiguous"], 1)         # 3001 1/2 kept untouched
            self.assertEqual(res["nodeEval_removed"], 1)
            self.assertEqual(res["nodeResults_enabled"], 1)
            self.assertEqual(res["writeDatabase_disabled"], 1)
            self.assertTrue(res["idempotent"])
            self.assertTrue(res["wellformed"])

            text = out.read_text(encoding="utf-8")
            self.assertIn('key="1013 2"', text)
            self.assertIn('key="2001 3"', text)
            self.assertIn('key="3001 1"', text)   # ambiguous connector untouched
            self.assertIn('key="3001 2"', text)
            self.assertNotIn("<nodeEval", text)
            self.assertIn('collectData="true"', text)
            self.assertIn('writeDatabase="false"', text)
            self.assertNotIn("\r\r\n", text)

    def test_idempotent_second_run_makes_no_change(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "m.inpx"
            once = Path(td) / "once.inpx"
            twice = Path(td) / "twice.inpx"
            src.write_text(SYNTHETIC_INPX, encoding="utf-8")
            inpx_qa.sanitize_inpx_text_lossless(src, once)
            again = inpx_qa.sanitize_inpx_text_lossless(once, twice)
            self.assertEqual(again["objectref_edits"], 0)
            self.assertEqual(again["nodeEval_removed"], 0)
            self.assertEqual(again["writeDatabase_disabled"], 0)
            self.assertEqual(inpx_qa.sha256_of(once), inpx_qa.sha256_of(twice))

    @unittest.skipUnless((ORIGINALS / "HXL_Xifeng_BASE.inpx").exists(), "real model missing")
    def test_reproduces_phase8_lane_repair_counts(self):
        with tempfile.TemporaryDirectory() as td:
            expectations = {"BASE": 192, "OPT": 288}
            for tag, expected in expectations.items():
                src = ORIGINALS / ("HXL_Xifeng_%s.inpx" % tag)
                out = Path(td) / ("%s.inpx" % tag)
                res = inpx_qa.sanitize_inpx_text_lossless(src, out)
                self.assertEqual(res["connectors_repaired"], 48)
                self.assertEqual(res["objectref_edits"], expected)
                audit = inpx_qa.audit_inpx_repairs(out)
                self.assertEqual(audit["connectors_with_lane_aliasing"], 0)
                self.assertFalse(audit["nodeEval_present"])
                self.assertEqual(audit["nodeResults_collectData"], "true")
                self.assertEqual(audit["writeDatabase_true_count"], 0)
                # the read-only original must be byte-identical afterwards
                self.assertEqual(
                    inpx_qa.sha256_of(src),
                    inpx_qa.sha256_of(ORIGINALS / ("HXL_Xifeng_%s.inpx" % tag)))

    @unittest.skipUnless((AS_RUN / "HXL_Xifeng_BASE.results" / "1.db").exists(), "db missing")
    def test_queue_unit_is_metres_with_db_evidence(self):
        audit = inpx_qa.verify_vissim_queue_unit(
            AS_RUN / "HXL_Xifeng_BASE.inpx",
            AS_RUN / "HXL_Xifeng_BASE.results" / "1.db")
        self.assertEqual(audit["unitLenShort"], "METERS")
        self.assertEqual(audit["qlen_physical_unit"], "m")
        self.assertEqual(audit["queue_config"]["queueMaxLength"], "500")
        self.assertEqual(audit["db_queue_summary"]["columns"][2:5], ["QLEN", "QLENMAX", "QSTOPS"])
        ceiling = audit["db_queue_summary"]["QLENMAX"]["max"]
        self.assertLess(ceiling, 15.0)          # one car length, not a vehicle count
        self.assertTrue(any("METERS" in e for e in audit["evidence"]))


class TestAcademicReportSanitizer(unittest.TestCase):
    def test_narrative_and_table_carry_verified_unit(self):
        metrics = json.loads(METRICS.read_text(encoding="utf-8"))
        paragraphs = rep_qa.build_academic_section_paragraphs(metrics)
        self.assertGreaterEqual(len(paragraphs), 4)
        joined = " ".join(paragraphs)
        self.assertNotRegex(joined, r"\bPhase[\s\-]*[0-9]+\b")
        self.assertNotRegex(joined, r"%%")
        self.assertIn("unitLenShort = METERS", joined)
        self.assertIn(" veh\u00b7s", joined)
        self.assertIn(" m", joined)

        rows = rep_qa.build_metric_rows(metrics)
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0][0], "Indicator (unit)")
        self.assertTrue(any("QLEN" in r[0] and "(m)" in r[0] for r in rows[1:]))
        self.assertFalse(any("QLEN" in r[0] and "veh" in r[0] for r in rows[1:]))

    @unittest.skipUnless(REPORT.exists() and METRICS.exists(), "report or metrics missing")
    def test_polish_is_idempotent_on_polished_report(self):
        import shutil

        with tempfile.TemporaryDirectory() as td:
            copy = Path(td) / "report.docx"
            shutil.copy(str(REPORT), str(copy))
            first = rep_qa.sanitize_academic_report(copy, METRICS, FIGURE)
            self.assertEqual(first["debris"]["removed_paragraphs"], [])
            audit = rep_qa.audit_course_submission_package(copy, ROOT)
            self.assertTrue(audit["passed"], audit["issues"])
            self.assertEqual(audit["engineering_leaks"], [])
            self.assertEqual(audit["table_count"], 5)

    def test_typographic_fixer_spans_multiple_runs(self):
        from docx import Document

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "r.docx"
            doc = Document()
            paragraph = doc.add_paragraph()
            paragraph.add_run("reduction of 68.3%")
            paragraph.add_run("% to 87.3%% along Xifeng ")
            paragraph.add_run("Rd")
            doc.add_paragraph("filler for word count")
            doc.save(str(path))

            doc = Document(str(path))
            counts = rep_qa.apply_typographic_fixes(doc)
            doc.save(str(path))
            text = "\n".join(p.text for p in Document(str(path)).paragraphs)
            self.assertIn("68.3% to 87.3% along Xifeng Road", text)
            self.assertNotIn("%%", text)
            self.assertEqual(counts["percent_double_escapes_fixed"], 2)
            self.assertEqual(counts["road_name_fixes"], 1)


class TestPhase9PackageGuards(unittest.TestCase):
    def test_no_forbidden_words_or_placeholders_in_package(self):
        placeholder = "TO" + "DO"
        targets = []
        for folder in (ROOT / "vissim_qa", ROOT / "report_qa", ROOT / "orchestrator"):
            targets.extend(sorted(folder.glob("*.py")))
        targets.append(ROOT / "tests" / Path(__file__).name)
        for path in targets:
            text = path.read_text(encoding="utf-8")
            for word in FORBIDDEN:
                self.assertNotIn(word, text, "forbidden word in %s" % path.name)
            self.assertNotIn(placeholder, text, "placeholder in %s" % path.name)
            if path.parent.name in ("vissim_qa", "report_qa"):
                self.assertNotIn("import xml.etree", text)
                self.assertNotIn("win32com", text)
                self.assertNotIn("uiautomation", text)

    def test_metrics_json_uses_metres_and_class_filtered_totals(self):
        metrics = json.loads(METRICS.read_text(encoding="utf-8"))
        self.assertEqual(metrics["queue_unit"], "m")
        self.assertIn("ARG_VEHICLECLASS='ALL'", metrics["aggregation"])
        base = metrics["summary"]["BASE"]
        # class de-duplication keeps the total delay in the 2,000 veh-s band, not 4,000
        self.assertGreater(base["sum_delay_veh_s"], 1500)
        self.assertLess(base["sum_delay_veh_s"], 2500)
        self.assertLess(metrics["summary"]["OPT"]["sum_delay_veh_s"], base["sum_delay_veh_s"])
        network = base["sum_delay_veh_s"]
        self.assertLess(abs(metrics["runs"]["BASE"][0]["network_delay_veh_s"] / network - 1.0), 0.15)

    def test_phase8_reports_use_correct_road_name_and_units(self):
        folder = ROOT / "reports_v1_00_sim_real" / "md_reports_phase8"
        for path in sorted(folder.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u897f\u5cf0\u8def", text, "road typo in %s" % path.name)
            self.assertNotIn("排队 veh", text)


if __name__ == "__main__":
    unittest.main()
