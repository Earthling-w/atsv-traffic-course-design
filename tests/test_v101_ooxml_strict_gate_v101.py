# -*- coding: utf-8 -*-
"""Regression suite for the v1.01 permanent OOXML gate and academic signature gate."""

import ast
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from docx import Document
from docx.shared import Inches

from submission_v101 import hxl_v101_report_repair as repair
from submission_v101 import hxl_v101_submission_bundler as bundler
from submission_v101 import ooxml_strict_gate as gate
from release_v101 import hxl_v101_release_gate as release_gate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORT = PROJECT_ROOT / "projects" / "hxl_course_design_v1_01" / \
    "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
BUNDLE_REPORT = PROJECT_ROOT / "projects" / "hxl_course_design_v1_01" / \
    "submission_bundle_v1.01" / "HXL_Integrated_Traffic_Design_Report_v1.01.docx"

#: Smallest valid 1x1 PNG, enough to make python-docx emit a ``word/media`` part.
PNG_1PX = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
           b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
           b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


def _docx_with_media(path: Path) -> Path:
    document = Document()
    document.add_paragraph(" ".join(["corridor"] * 4050))
    document.add_picture(io.BytesIO(PNG_1PX), width=Inches(5.8))
    document.save(str(path))
    return path


class TestStrictContainerGate(unittest.TestCase):
    def test_backslash_entries_invisible_to_namelist_are_detected_and_healed(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            clean = _docx_with_media(work / "clean.docx")
            dirty = work / "dirty.docx"
            dirty.write_bytes(clean.read_bytes().replace(b"word/media/", b"word\\media/"))

            with zipfile.ZipFile(str(dirty)) as archive:
                naive_hits = [name for name in archive.namelist() if "\\" in name]

            audit = gate.audit_ooxml_zip_strict(dirty)
            self.assertFalse(audit["passed"])
            # CPython rewrites os.sep inside ZipInfo.__init__ while reading the central
            # directory, so the naive namelist view can be blind to exactly the defect that
            # Windows packaging creates. The raw name survives and must be inspected.
            self.assertEqual(len(audit["backslash_entries"]), 1)
            self.assertTrue(all("\\" in name for name in audit["backslash_entries"]))
            if os.sep == "\\":
                self.assertEqual(naive_hits, [], "namelist() silently flattens os.sep on Windows")
            else:
                self.assertTrue(naive_hits)

            healed = gate.ensure_strict_ooxml(dirty)
            self.assertTrue(healed["repair_applied"])
            self.assertTrue(healed["passed"])
            self.assertEqual(healed["audit"]["backslash_entries"], [])
            self.assertEqual(healed["audit"]["dir_entries"], [])
            self.assertEqual(len(Document(str(dirty)).inline_shapes), 1)

    def test_directory_entries_are_dropped_by_the_posix_repack(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            source = _docx_with_media(work / "source.docx")
            staged = work / "with_dir.docx"
            with zipfile.ZipFile(str(source)) as zin, \
                    zipfile.ZipFile(str(staged), "w", zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    zout.writestr(info, zin.read(info))
                zout.writestr("word/media/", b"")

            audit = gate.audit_ooxml_zip_strict(staged)
            self.assertFalse(audit["passed"])
            self.assertIn("word/media/", audit["dir_entries"])

            repacked = gate.repack_ooxml_posix_clean(staged, work / "repacked.docx")
            self.assertEqual(repacked["dropped_dir_entries"], 1)
            self.assertTrue(gate.audit_ooxml_zip_strict(work / "repacked.docx")["passed"])

    def test_malformed_xml_is_blocking_and_not_masked_by_the_repack(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            source = work / "source.docx"
            document = Document()
            document.add_paragraph(" ".join(["corridor"] * 4050))
            document.save(str(source))

            broken = work / "broken.docx"
            with zipfile.ZipFile(str(source)) as zin, \
                    zipfile.ZipFile(str(broken), "w", zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    payload = zin.read(info)
                    if info.filename == "word/document.xml":
                        payload = payload.replace(b"</w:body>", b"</w:bodX>", 1)
                    zout.writestr(info.filename, payload)

            outcome = gate.ensure_strict_ooxml(broken)
            self.assertFalse(outcome["passed"])
            self.assertFalse(outcome["repair_applied"])
            self.assertTrue(outcome["audit"]["xml_errors"])


class TestV101SubmissionReport(unittest.TestCase):
    @unittest.skipUnless(REPORT.exists(), "v1.01 report missing")
    def test_report_and_bundle_pass_the_strict_gate(self):
        for path in (REPORT, BUNDLE_REPORT):
            if not path.exists():
                continue
            audit = gate.audit_ooxml_zip_strict(path)
            self.assertTrue(audit["passed"], "%s failed: %s" % (path.name, audit))
            self.assertEqual(audit["backslash_entries"], [])
            self.assertEqual(audit["dir_entries"], [])
            self.assertEqual(audit["xml_errors"], [])
            self.assertEqual(audit["missing_embeds"], [])
            self.assertEqual(audit["tables"], 6)
            self.assertEqual(audit["inline_shapes"], 13)
            self.assertLess(audit["size_mb"], 4.4)

    @unittest.skipUnless(REPORT.exists(), "v1.01 report missing")
    def test_report_is_free_of_the_declared_academic_defects(self):
        academic = gate.audit_academic_content(REPORT)
        self.assertTrue(academic["passed"], academic["defects"])
        self.assertEqual(academic["defects"], [])
        self.assertTrue(academic["minus_sign_present"])

        document = Document(str(REPORT))
        cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
        joined = "\n".join(cells) + "\n" + "\n".join(p.text for p in document.paragraphs)
        self.assertIn("\u221287.3%", joined)
        self.assertNotIn("geom_is_WGS84", joined)
        self.assertNotIn("__BASE", joined)
        self.assertNotIn("__OPT", joined)
        self.assertNotIn("Distance-normalised", joined)
        self.assertNotIn(" True", joined)

    def test_bundled_and_project_reports_are_byte_identical(self):
        if not (REPORT.exists() and BUNDLE_REPORT.exists()):
            self.skipTest("v1.01 report missing")
        self.assertEqual(REPORT.read_bytes(), BUNDLE_REPORT.read_bytes())


class TestAcademicDetectorAndRepair(unittest.TestCase):
    def _defective_report(self, path: Path) -> Path:
        document = Document()
        document.add_paragraph("Datum verification of the corridor base network.")
        table = document.add_table(rows=4, cols=4)
        table.cell(0, 0).text = "Datum Verification Verdict"
        table.cell(0, 1).text = "geom_is_WGS84_attr_XY_is_GCJ02"
        table.cell(1, 0).text = "Xibu_Dadao__Current_with_HXL__BASE"
        table.cell(1, 3).text = "True"
        table.cell(2, 0).text = "Synchro 11 HCM 6th control delay (s/veh)"
        table.cell(2, 1).text = "316.4"
        table.cell(2, 3).text = "87.3%"
        table.cell(3, 0).text = "Distance-normalised delay (veh\u00b7s/km)"
        document.save(str(path))
        return path

    def test_detector_flags_every_declared_signature(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._defective_report(Path(td) / "defective.docx")
            academic = gate.audit_academic_content(path)
            self.assertFalse(academic["passed"])
            self.assertEqual(
                set(academic["defect_codes"]),
                {"CODE_ENUM_RESIDUE", "SCENARIO_ID_RESIDUE", "BOOL_LITERAL_RESIDUE",
                 "MINUS_SIGN_MISSING", "BRITISH_SPELLING_RESIDUE"})

    def test_repair_clears_every_signature_and_leaves_a_strict_container(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            source = self._defective_report(work / "defective.docx")
            result = repair.normalize_report(source, work / "normalized.docx")
            self.assertTrue(result["passed"], result["academic"]["defects"])
            self.assertEqual(result["academic"]["defects"], [])
            self.assertTrue(result["audit"]["passed"])
            self.assertEqual(result["edits"]["minus_sign_fixed"], 1)
            self.assertEqual(result["edits"]["code_enum_cleaned"], 1)
            self.assertEqual(result["edits"]["scenario_labels_cleaned"], 1)
            self.assertEqual(result["edits"]["bool_literal_cleaned"], 1)
            self.assertGreaterEqual(result["edits"]["spelling_cleaned"], 1)

    def test_repair_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            source = self._defective_report(work / "defective.docx")
            repair.normalize_report(source, work / "once.docx")
            again = repair.normalize_report(work / "once.docx", work / "twice.docx")
            self.assertTrue(again["passed"])
            self.assertEqual(again["edits"]["minus_sign_fixed"], 0)
            self.assertEqual(again["edits"]["spelling_cleaned"], 0)


class TestBundlerGateIntegration(unittest.TestCase):
    def _report(self, path: Path, filler: str = "corridor") -> Path:
        document = Document()
        heading = document.add_heading("Hailiang Xinyingli Corridor Report (v1.01)", level=1)
        heading.paragraph_format.keep_with_next = True
        document.add_paragraph(" ".join([filler] * 4050))
        document.save(str(path))
        return path

    def test_bundler_heals_a_dirty_container_before_sealing_the_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clean = _docx_with_media(root / "clean.docx")
            dirty = root / "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
            dirty.write_bytes(clean.read_bytes().replace(b"word/media/", b"word\\media/"))

            manifest = bundler.build_v101_submission_bundle(
                dirty, None, None, root / "bundle",
                expected_figures=None, expected_inline_figures=1, expected_models=None)

            self.assertTrue(manifest["ooxml_strict_passed"])
            self.assertTrue(manifest["ooxml"]["repair_applied"])
            self.assertTrue(manifest["ooxml"]["strict_passed"])
            self.assertEqual(manifest["ooxml"]["backslash_entries"], [])
            self.assertTrue(manifest["passed"], manifest["issues"])
            bundled = root / "bundle" / dirty.name
            self.assertTrue(gate.audit_ooxml_zip_strict(bundled)["passed"])

    def test_bundler_blocks_declared_academic_defects(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
            document = Document()
            document.add_paragraph(" ".join(["corridor"] * 4050))
            table = document.add_table(rows=2, cols=2)
            table.cell(0, 0).text = "Xibu_Dadao__Current_with_HXL__BASE"
            table.cell(1, 0).text = "Queue behaviour"
            document.save(str(path))

            manifest = bundler.build_v101_submission_bundle(
                path, None, None, root / "bundle",
                expected_figures=None, expected_inline_figures=None, expected_models=None)

            self.assertFalse(manifest["passed"])
            self.assertFalse(manifest["ooxml"]["academic_passed"])
            codes = {item["code"] for item in manifest["ooxml"]["academic_defects"]}
            self.assertIn("SCENARIO_ID_RESIDUE", codes)
            self.assertIn("BRITISH_SPELLING_RESIDUE", codes)
            self.assertTrue(any(issue.startswith("academic_") for issue in manifest["issues"]))


class TestReleaseGateSignConvention(unittest.TestCase):
    def test_reduction_figures_carry_an_explicit_minus(self):
        self.assertEqual(release_gate._signed_reduction("87.3%"), "\u221287.3%")
        self.assertEqual(release_gate._signed_reduction("-87.3%"), "\u221287.3%")
        self.assertEqual(release_gate._signed_reduction("\u221287.3%"), "\u221287.3%")
        self.assertEqual(release_gate._signed_reduction("+3.2%"), "+3.2%")

    def test_node_table_change_column_is_signed(self):
        rows = release_gate.build_node_table_rows({})
        self.assertEqual(rows[4][3], "\u221287.3%")


class TestStaticConstraints(unittest.TestCase):
    def test_py38_syntax_and_no_forbidden_wording(self):
        forbidden = ["\u5b8c\u7ed3", "\u6700\u7ec8\u7248", "\u6700\u7ec8", "\u6536\u5c3e"]
        todo_marker = "TO" + "DO"
        for path in sorted((PROJECT_ROOT / "submission_v101").rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            for word in forbidden:
                self.assertNotIn(word, text, "%s in %s" % (word, path.name))
            self.assertNotIn(todo_marker, text, "placeholder in %s" % path.name)
            self.assertNotIn("win32com", text)
            tree = ast.parse(text, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                    for side in (node.left, node.right):
                        if isinstance(side, ast.Name) and side.id in (
                                "str", "int", "float", "bool", "dict", "list"):
                            self.fail("Py3.10+ union syntax in %s" % path.name)


if __name__ == "__main__":
    unittest.main()
