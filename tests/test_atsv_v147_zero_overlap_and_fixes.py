# -*- coding: utf-8 -*-
"""ATSV v1.47 Unit & Geometric Audit Gate Tests (Python 3.8.10 compatible)."""

import tempfile
import unittest
from pathlib import Path

from scripts.per_facility_kpi_and_report_v147 import (
    add_formal_changan_cover,
    extract_per_facility_fzp_kpis,
)
from scripts.vissim_zero_overlap_builder_v147 import (
    TOTAL_COUPLED_DEMAND,
    build_zero_overlap_inpx_from_template,
    check_vissim_link_overlap,
    render_vissim_geometry_proof,
)
from scripts.week2_heatmap_and_grid_fix_v147 import render_complete_vc_heatmap_no_na


MINIMAL_VISSIM_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<network version="1403" vissimVersion="2026.00-03">
  <evaluation evalOutDir="."><nodeEval collectData="true" /></evaluation>
  <links />
  <signalControllers />
  <signalHeads />
  <queueCounters />
  <vehicleInputs />
  <conflictAreas />
  <simulation numRuns="3" simPeriod="600" />
</network>"""


class TestATSVv147ZeroOverlapAndFixes(unittest.TestCase):
    def test_01_before_and_after_vissim_have_zero_link_overlap_and_exact_demand(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl = root / "tpl.inpx"
            tpl.write_text(MINIMAL_VISSIM_TEMPLATE, encoding="utf-8")

            for scen in ("Before", "After"):
                dst = root / "0662-DemoStudent-{}.inpx".format(scen)
                info = build_zero_overlap_inpx_from_template(tpl, dst, scen, "sha147test")
                self.assertAlmostEqual(info["total_demand_veh_h"], 3880.80, places=2)
                self.assertEqual(info["queue_counters"], 8)

                audit = check_vissim_link_overlap(dst)
                self.assertEqual(audit["gate_status"], "OVERLAP_PASS_ZERO", msg=str(audit["overlaps"]))
                self.assertEqual(audit["overlap_count"], 0)

                png = render_vissim_geometry_proof(dst, root / "proof_{}.png".format(scen), "Proof " + scen)
                self.assertTrue(png.exists() and png.stat().st_size > 15000)

    def test_02_week2_vc_heatmap_rejects_na_and_passes_complete_matrix(self):
        bad_rows = [{"name": "Xibu Dadao", "vc_base": None, "vc_without": 1.803, "vc_with": 1.834}]
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                render_complete_vc_heatmap_no_na(bad_rows, Path(td) / "bad.png")

            good_rows = [
                {"name": "Xifeng Rd. (Core North)", "vc_base": 1.517, "vc_without": 2.035, "vc_with": 2.065},
                {"name": "Zhangba Si Rd. / Jinye San", "vc_base": 1.395, "vc_without": 1.930, "vc_with": 1.913},
                {"name": "Yinghua Er Rd. / Wenyuan Bei", "vc_base": 1.542, "vc_without": 1.900, "vc_with": 1.922},
                {"name": "Xibu Dadao (West-Central)", "vc_base": 1.284, "vc_without": 1.803, "vc_with": 1.834},
                {"name": "Zhangba San Rd. (West)", "vc_base": 1.302, "vc_without": 1.788, "vc_with": 1.830},
                {"name": "Yanhuan Rd.", "vc_base": 1.310, "vc_without": 1.624, "vc_with": 1.651},
            ]
            res = render_complete_vc_heatmap_no_na(good_rows, Path(td) / "good.png")
            self.assertEqual(res["na_cells"], 0)
            self.assertEqual(res["corridors"], 6)

    def test_03_per_facility_fzp_extractor_and_formal_cover(self):
        fzp_lines = [
            "* VISSIM 2026 FZP",
            "$VEHICLE:SIMSEC;NO;LANE\\LINK\\NO;LANE\\INDEX;POS;SPEED",
            "121.00;1;2102;1;10.00;4.00",
            "122.00;1;2102;1;12.00;6.00",
            "121.00;2;1001;1;20.00;3.00",
            "122.00;2;1001;1;25.00;18.00",
            "121.00;3;4001;1;15.00;2.00",
            "122.00;3;4001;1;17.00;8.00",
        ]
        with tempfile.TemporaryDirectory() as td:
            fzp = Path(td) / "test.fzp"
            fzp.write_text("\n".join(fzp_lines), encoding="utf-8")
            fac = extract_per_facility_fzp_kpis(fzp)
            self.assertEqual(fac["F01"]["veh_count"], 1)
            self.assertEqual(fac["F03"]["veh_count"], 1)
            self.assertEqual(fac["F05"]["veh_count"], 1)

            from docx import Document
            doc = Document()
            add_formal_changan_cover(doc, "Test Title", "Week 3 - Traffic Design", "Instructor One; Instructor Three; Instructor Four")
            out_docx = Path(td) / "cover.docx"
            doc.save(str(out_docx))
            self.assertTrue(out_docx.exists() and out_docx.stat().st_size > 20000)
