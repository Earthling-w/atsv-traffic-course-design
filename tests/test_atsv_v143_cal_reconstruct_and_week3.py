# -*- coding: utf-8 -*-
"""ATSV v1.43 Unit Tests: Cal 13.4% Calibration, TransCAD Multi-Reconstruct & Week 3 CAD (8 tests)."""

import ast
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.transcad_adapter.transcad_network_reconstructor_v143 import (
    build_sample_xifeng_corridor_with_defects,
    compute_ding_mode_split_metrics,
    reconstruct_and_select_optimal_network,
    render_reconstruction_report_md,
)
from scripts.week3_cad_and_submission_v143 import (
    FACILITIES_V143,
    generate_all_10_week3_drawings,
    package_vissim_submission_zip,
)


class TestAtsvV143Week3AndReconstruct(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="atsv_v143_ut_"))

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_01_ding_table1_metro_134_closes_exact_100_pct(self):
        m = compute_ding_mode_split_metrics()
        self.assertEqual(m["future_original_typo_sum_pct"], 107.8)
        self.assertEqual(m["future_metro_corrected_pct"], 13.4)
        self.assertEqual(m["future_corrected_sum_pct"], 100.0)
        self.assertEqual(m["current_sum_pct"], 100.0)
        self.assertTrue(m["is_exact_100_pct"])
        self.assertGreater(m["future_corrected_motorized_pcu_per_person"], m["current_motorized_pcu_per_person"])

    def test_02_transcad_4round_reconstruction_monotonic_improvement(self):
        raw_net, ref_cl = build_sample_xifeng_corridor_with_defects()
        res = reconstruct_and_select_optimal_network(raw_net, reference_centerlines=ref_cl)
        scores = [row["total_score"] for row in res["comparison_table"]]
        self.assertEqual(len(scores), 4)
        self.assertGreater(scores[1], scores[0])
        self.assertGreater(scores[2], scores[1])
        self.assertGreater(scores[3], scores[2])
        self.assertEqual(res["winner_name"], "R3_Full_Topology_Capacity_Cal134")
        self.assertEqual(res["winner_score"], 100.0)

    def test_03_reconstruction_markdown_report_contains_all_rounds(self):
        raw_net, ref_cl = build_sample_xifeng_corridor_with_defects()
        res = reconstruct_and_select_optimal_network(raw_net, reference_centerlines=ref_cl)
        md = render_reconstruction_report_md(res)
        self.assertIn("13.4%", md)
        self.assertIn("R0_Raw_Baseline", md)
        self.assertIn("R3_Full_Topology_Capacity_Cal134", md)

    def test_04_week3_5_facilities_include_mandatory_parking_garage(self):
        self.assertEqual(len(FACILITIES_V143), 5)
        self.assertEqual(FACILITIES_V143[0]["kind"], "parking_garage")

    def test_05_generate_10_framed_dxf_and_10_300dpi_png(self):
        out = self.tmp / "week3_drawings"
        res = generate_all_10_week3_drawings(out, student_prefix="0662-DemoStudent")
        self.assertEqual(res["dxf_count"], 10)
        self.assertEqual(res["png_count"], 10)
        self.assertTrue(Path(res["batch_scr"]).exists())
        # Verify DPI metadata >= 299 DPI on rendered PNGs
        sample_png = out / "images_300dpi_10" / res["png_files"][0]
        with Image.open(str(sample_png)) as im:
            dpi = im.info.get("dpi", (0, 0))
            self.assertGreaterEqual(dpi[0], 299)
            self.assertGreaterEqual(im.width, 2000)

    def test_06_vissim_submission_zip_excludes_mer_files(self):
        src = self.tmp / "vissim_src"
        src.mkdir(parents=True, exist_ok=True)
        (src / "0662-DemoStudent-Before.inpx").write_text("<network/>", encoding="utf-8")
        (src / "0662-DemoStudent-Before.sig").write_text("<sig/>", encoding="utf-8")
        (src / "0662-DemoStudent-Before.mer").write_text("MUST NOT SUBMIT", encoding="utf-8")
        zpath = self.tmp / "0662-DemoStudent-VISSIM.zip"
        res = package_vissim_submission_zip(src, zpath)
        self.assertEqual(len(res["included"]), 2)
        self.assertEqual(res["excluded_mer"], ["0662-DemoStudent-Before.mer"])
        with zipfile.ZipFile(str(zpath), "r") as zf:
            names = zf.namelist()
            self.assertNotIn("0662-DemoStudent-Before.mer", names)

    def test_07_py38_compat_and_hygiene_redline_gate(self):
        for pf in (
            REPO_ROOT / "adapters" / "transcad_adapter" / "transcad_network_reconstructor_v143.py",
            REPO_ROOT / "scripts" / "week3_cad_and_submission_v143.py",
            REPO_ROOT / "tests" / "test_atsv_v143_cal_reconstruct_and_week3.py",
        ):
            tree = ast.parse(pf.read_text(encoding="utf-8"), filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in ("removeprefix", "removesuffix"):
                    self.fail("Py3.9+ API in %s" % pf)

        banned = (
            "\u6536\u5c3e",
            "\u5b8c\u7ed3",
            "\u6700\u7ec8",
            "\u7ec8\u6781",
            "\u6536\u5b98",
            "\u7ec8\u7248",
            "\u5b9a\u7a3f",
            "\u843d\u5e55",
        )
        for md in REPO_ROOT.glob("*v143*.md"):
            txt = md.read_text(encoding="utf-8")
            for term in banned:
                self.assertNotIn(term, txt, "Banned hygiene term in %s" % md.name)

    def test_08_dxf_contains_title_block_and_north_arrow(self):
        out = self.tmp / "dxf_check"
        res = generate_all_10_week3_drawings(out, student_prefix="0662-DemoStudent")
        dxf_txt = (out / "cad_dxf_10" / res["dxf_files"][0]).read_text(encoding="ascii")
        self.assertIn("TITLE_BLOCK", dxf_txt)
        self.assertIn("NORTH_ARROW", dxf_txt)
        self.assertIn("PARKING GARAGE", dxf_txt)


if __name__ == "__main__":
    unittest.main()
