# -*- coding: utf-8 -*-
"""Offline regression for the v1.01 visual layout polish and the permanent layout gate.

The page-level review of the 22 rendered pages produced four findings: a corridor
schematic whose footnote still advertised the superseded 100 s optimized cycle, two
tables whose rows were cut in half by page breaks, twelve section-6 figures without
numbered captions, and two English grammar/sign details. The gate added to
:mod:`submission_v101.ooxml_strict_gate` makes the first three defects blocking, and
:mod:`submission_v101.hxl_v101_layout_polish` restores them after any re-export.
"""

import hashlib
import io
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from submission_v101 import hxl_v101_layout_polish as polish
from submission_v101 import ooxml_strict_gate as gate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORT = PROJECT_ROOT / "projects" / "hxl_course_design_v1_01" / \
    "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
BUNDLE = PROJECT_ROOT / "projects" / "hxl_course_design_v1_01" / "submission_bundle_v1.01"
ARCHIVE = PROJECT_ROOT / "projects" / "hxl_course_design_v1_01" / \
    "_archive_pre_visual_polish" / \
    "HXL_Integrated_Traffic_Design_Report_v1.01_pre_visual_polish.docx"

PNG_1PX = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
           b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
           b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _parts(path: Path):
    with zipfile.ZipFile(str(path)) as archive:
        return {name: hashlib.sha256(archive.read(name)).hexdigest()
                for name in archive.namelist() if not name.endswith("/")}


class TestDeliveredReportLayout(unittest.TestCase):
    """The report that ships in the bundle must already carry every layout guard."""

    def test_layout_gate_passes_on_the_delivered_report(self):
        self.assertTrue(REPORT.exists(), "delivered report is missing")
        audit = gate.audit_layout_hygiene(REPORT)
        self.assertTrue(audit["passed"], audit["defects"])
        self.assertEqual(audit["table_count"], 6)
        self.assertEqual(audit["table_rows"], 43)
        self.assertEqual(audit["splittable_rows"], 0)
        self.assertEqual(audit["headers_not_repeating"], 0)
        self.assertEqual(audit["headings_not_pinned"], 0)
        self.assertEqual(audit["figures_in_section6"], 12)
        self.assertEqual(audit["caption_count"], 12)
        self.assertEqual(audit["stale_cycle_mentions"], [])

    def test_container_academic_and_layout_gates_agree(self):
        verdict = gate.audit_submission_report(REPORT)
        self.assertTrue(verdict["passed"], verdict["issues"])
        self.assertTrue(verdict["container"]["passed"])
        self.assertTrue(verdict["academic"]["passed"])
        self.assertTrue(verdict["layout"]["passed"])

    def test_every_row_is_unsplittable_and_every_header_repeats(self):
        from docx.oxml.ns import qn

        document = Document(str(REPORT))
        for index, table in enumerate(document.tables):
            header = table.rows[0]._tr.trPr
            self.assertIsNotNone(header.find(qn("w:tblHeader")), "table %d header" % index)
            for row_index, row in enumerate(table.rows):
                self.assertIsNotNone(row._tr.trPr.find(qn("w:cantSplit")),
                                     "table %d row %d" % (index, row_index))

    def test_captions_are_frozen_centered_italic_ten_point_five(self):
        document = Document(str(REPORT))
        captions = [p for p in document.paragraphs if p.text.startswith("Figure 6.")]
        self.assertEqual([c.text for c in captions], list(polish.SECTION6_CAPTIONS))
        for caption in captions:
            self.assertEqual(caption.alignment, WD_ALIGN_PARAGRAPH.CENTER)
            self.assertEqual(caption.paragraph_format.space_after.pt, 10.0)
            run = caption.runs[0]
            self.assertTrue(run.italic)
            self.assertEqual(run.font.name, "Times New Roman")
            self.assertEqual(run.font.size.pt, 10.5)

    def test_no_caption_or_body_text_quotes_the_superseded_100s_cycle(self):
        document = Document(str(REPORT))
        body = "\n".join(paragraph.text for paragraph in document.paragraphs)
        self.assertNotIn("100 s", body)
        self.assertNotIn("100-second", body)
        self.assertIn("130-150 s", body)


class TestArchivedReportIsBlocked(unittest.TestCase):
    """The pre-polish report is the negative fixture: it must be refused."""

    @unittest.skipUnless(ARCHIVE.exists(), "pre-polish archive not retained")
    def test_pre_polish_report_fails_the_layout_gate(self):
        audit = gate.audit_layout_hygiene(ARCHIVE)
        self.assertFalse(audit["passed"])
        self.assertGreaterEqual(audit["splittable_rows"], 35)
        self.assertEqual(audit["headers_not_repeating"], 6)
        self.assertEqual(audit["caption_count"], 0)
        codes = set(audit["defect_codes"])
        self.assertIn("TABLE_ROW_SPLITTABLE", codes)
        self.assertIn("TABLE_HEADER_NOT_REPEATING", codes)
        self.assertIn("FIGURE_CAPTION_MISSING", codes)


class TestLayoutPolishIsIdempotent(unittest.TestCase):
    def test_second_pass_changes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            first = work / "first.docx"
            shutil.copy2(str(REPORT), str(first))
            result = polish.polish_layout(first, work / "second.docx")

            self.assertEqual(result["cantSplit_rows_added"], 0)
            self.assertEqual(result["tblHeader_rows_added"], 0)
            self.assertEqual(result["captions_added"], [])
            self.assertEqual(result["captions_already_present"], 12)
            self.assertTrue(result["layout_passed"], result["layout_defects"])
            # Idempotent at the part level: a re-save necessarily rewrites ZIP timestamps,
            # but no WordprocessingML part may change its content.
            self.assertEqual(_parts(work / "second.docx"), _parts(first))


class TestLayoutPolishRepairsABareReport(unittest.TestCase):
    def _bare_report(self, path: Path) -> Path:
        document = Document()
        document.add_heading("V1.01 Corridor Report", level=1)
        document.add_paragraph("Body text that precedes the figure chapter.")
        document.add_heading("6. Publication-Grade 300 DPI Figures", level=1)
        for _ in range(12):
            document.add_paragraph().add_run().add_picture(io.BytesIO(PNG_1PX),
                                                           width=Inches(5.8))
        document.add_heading("Appendix A: Audit", level=1)
        table = document.add_table(rows=3, cols=2)
        for row in table.rows:
            row.cells[0].text = "label"
            row.cells[1].text = "value"
        path = path / "bare.docx"
        document.save(str(path))

        stripped = path.with_name("bare_unsaved.docx")
        with zipfile.ZipFile(str(path)) as source:
            document_xml = source.read("word/document.xml")
            infos = [(info, source.read(info)) for info in source.infolist()
                     if not info.is_dir()]
        with zipfile.ZipFile(str(stripped), "w", zipfile.ZIP_DEFLATED) as target:
            for info, data in infos:
                if info.filename == "word/document.xml":
                    data = data.replace(b"<w:tblHeader", b"<w:tblHeadeX") \
                               .replace(b"<w:cantSplit", b"<w:cantSpliX")
                target.writestr(zipfile.ZipInfo(info.filename), data)
        shutil.move(str(stripped), str(path))
        return path

    def test_polish_restores_captions_headers_and_row_guards(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            bare = self._bare_report(work)

            broken = gate.audit_layout_hygiene(bare)
            self.assertFalse(broken["passed"])
            self.assertEqual(broken["caption_count"], 0)
            self.assertEqual(broken["headers_not_repeating"], 1)
            self.assertEqual(broken["splittable_rows"], 3)

            result = polish.polish_layout(bare, work / "polished.docx")
            self.assertEqual(len(result["captions_added"]), 12)
            self.assertEqual(result["cantSplit_rows_added"], 3)
            self.assertEqual(result["tblHeader_rows_added"], 1)
            self.assertTrue(result["layout_passed"], result["layout_defects"])

            healed = gate.audit_layout_hygiene(work / "polished.docx")
            self.assertTrue(healed["passed"], healed["defects"])
            self.assertEqual(healed["captions"],
                             list(polish.SECTION6_CAPTIONS))


class TestStaleCycleAndHeadingDetection(unittest.TestCase):
    def test_superseded_cycle_wording_is_blocking(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "stale.docx"
            document = Document()
            document.add_paragraph("The optimized plan runs a 100 s cycle.")
            document.save(str(path))
            audit = gate.audit_layout_hygiene(path)
            self.assertFalse(audit["passed"])
            self.assertIn("STALE_CYCLE_NOTE", audit["defect_codes"])
            self.assertEqual(audit["stale_cycle_mentions"], ["100 s"])

    def test_twelve_figures_without_the_chapter_heading_are_blocking(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "headless.docx"
            document = Document()
            document.add_paragraph("Body.")
            for _ in range(12):
                document.add_paragraph().add_run().add_picture(io.BytesIO(PNG_1PX),
                                                              width=Inches(5.8))
            document.save(str(path))
            audit = gate.audit_layout_hygiene(path)
            self.assertFalse(audit["passed"])
            self.assertIn("SECTION6_HEADING_MISSING", audit["defect_codes"])


class TestRedrawnFiguresShipInTheBundle(unittest.TestCase):
    """The two re-rendered 300 DPI figures must reach the bundle, not the v1.00 originals."""

    def test_schematic_and_queue_chart_match_the_v101_redraws(self):
        approved = PROJECT_ROOT / "projects" / "hxl_course_design_v1_01" / "figures"
        bundled = BUNDLE / "figures_300dpi"
        legacy = {
            "08_Xifeng_Corridor_Schematic_300dpi.png":
                PROJECT_ROOT / "projects" / "hxl_course_design_v1_00" / "figures",
            "fig_simtraffic_8scenarios_queue_300dpi.png":
                PROJECT_ROOT / "reports_v1_00_sim_real" / "figures",
        }
        for name, legacy_dir in legacy.items():
            self.assertEqual(_sha(bundled / name), _sha(approved / name),
                             "%s was not replaced in the bundle" % name)
            self.assertNotEqual(_sha(bundled / name), _sha(legacy_dir / name),
                                "%s still carries the pre-polish artwork" % name)


if __name__ == "__main__":
    unittest.main()
