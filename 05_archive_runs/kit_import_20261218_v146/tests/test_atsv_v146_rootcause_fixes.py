# -*- coding: utf-8 -*-
"""ATSV v1.46 Root-Cause Verification Suite (Python 3.8.10 compatible)."""

import ast
import os
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from adapters.transcad_adapter.week2_rework_v146 import (
    compute_cal134_calibration,
    evaluate_network_v146,
    generate_week2_academic_docx,
    smooth_polylines_adaptive,
)
from scripts.cad_engineering_drawings_v146 import generate_all_10_distinct_drawings
from scripts.vissim_xml_and_kpi_v146 import (
    parse_vissim_fzp_kpis,
    sanitize_and_enable_native_outputs_inpx,
    verify_fresh_vissim_output,
)
from scripts.week3_academic_report_v146 import (
    generate_kpi_comparison_chart,
    generate_week3_academic_docx,
)


class TestATSVv146RootCauseFixes(unittest.TestCase):
    def test_01_week2_adaptive_kink_smoothing_lifts_score_above_95(self):
        raw_links = [
            {"id": "L1", "u": "N1", "v": "N2", "coords": [(0.0, 0.0), (20.0, 0.0), (22.0, 12.0), (26.0, 0.0), (50.0, 0.0)]},
            {"id": "L2", "u": "N2", "v": "N3", "coords": [(50.0, 0.0), (70.0, 0.0), (73.0, -11.0), (76.0, 0.0), (100.0, 0.0)]},
            {"id": "C1", "u": "Z1", "v": "N1", "coords": [(0.0, -10.0), (0.0, 0.0)], "is_connector": True},
        ]
        before = evaluate_network_v146(raw_links, raw_links, 100.0, 13.4)
        smoothed, stats = smooth_polylines_adaptive(raw_links)
        after = evaluate_network_v146(smoothed, raw_links, 100.0, 13.4)
        self.assertGreater(stats["kinks_before"], 0)
        self.assertEqual(stats["kinks_after"], 0)
        self.assertGreater(after["diagnostics"]["mean_centerline_dev_m"], 0.0)
        self.assertEqual(after["smoothness"], 100.0)
        self.assertGreaterEqual(after["total_score"], 95.0)
        self.assertGreater(after["total_score"], before["total_score"])

    def test_02_vissim_inpx_sanitizer_removes_nodeEval_and_enables_fzp(self):
        sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
<network version="1403" vissimVersion="2026.00-03">
  <evaluation evalOutDir=".">
    <nodeEval collectData="true" fromTime="120" interval="480" toTime="600" />
    <vehRec filterType="ALL" fromTime="0" resolution="1" toTime="99999" writeFile="false">
      <selectedAttributes>
        <attributeSelection attributeID="SIMSEC" decimals="2" format="SECONDS" showUnits="false" />
        <attributeSelection attributeID="NO" decimals="0" format="DEFAULT" showUnits="false" />
      </selectedAttributes>
    </vehRec>
  </evaluation>
  <simulation numRuns="3" simPeriod="600" />
  <vehicleInputs>
    <vehicleInput no="1"><timeIntVehVols><timeIntervalVehVolume volume="1800.0" /></timeIntVehVols></vehicleInput>
    <vehicleInput no="2"><timeIntVehVols><timeIntervalVehVolume volume="1800.0" /></timeIntVehVols></vehicleInput>
  </vehicleInputs>
</network>"""
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "old.inpx"
            dst = Path(td) / "new.inpx"
            src.write_text(sample_xml, encoding="utf-8")
            res = sanitize_and_enable_native_outputs_inpx(src, dst, 1.078, "abc123")
            self.assertEqual(res["removed_invalid_nodeEval"], 1)
            self.assertEqual(res["updated_inputs"], 2)
            self.assertAlmostEqual(res["total_volume_after"], 3880.8, places=1)
            root = ET.parse(str(dst)).getroot()
            self.assertIsNone(root.find("./evaluation/nodeEval"))
            vr = root.find("./evaluation/vehRec")
            self.assertEqual(vr.attrib["writeFile"], "true")
            attr_ids = [a.attrib["attributeID"] for a in vr.findall("./selectedAttributes/attributeSelection")]
            self.assertIn("SPEED", attr_ids)
            self.assertIn("LANE\\LINK\\NO", attr_ids)

    def test_03_native_fzp_parser_and_anti_stale_gate(self):
        fzp_text = "\n".join([
            "* PTV VISSIM 2026 Vehicle Record",
            "$VEHICLE:SIMSEC;NO;LANE\\LINK\\NO;LANE\\INDEX;POS;SPEED",
            "121.00;1;1001;1;10.00;4.00",
            "122.00;1;1001;1;11.00;3.00",
            "123.00;1;1001;1;20.00;35.00",
            "121.00;2;1001;1;18.00;2.00",
            "122.00;2;1001;1;19.50;4.50",
            "123.00;2;1001;1;30.00;40.00",
        ])
        with tempfile.TemporaryDirectory() as td:
            launch_t = time.time() - 5.0
            fzp = Path(td) / "0662-DemoStudent-Before_001.fzp"
            fzp.write_text(fzp_text, encoding="utf-8")
            gate = verify_fresh_vissim_output(Path(td), "0662-DemoStudent-Before", launch_t, 3880.8)
            self.assertEqual(gate["gate_status"], "FRESH_SIM_VERIFIED")
            self.assertEqual(gate["kpis"]["throughput_veh"], 2)
            self.assertGreater(gate["kpis"]["avg_delay_s"], 0.0)
            self.assertGreater(gate["kpis"]["avg_queue_m"], 0.0)

            # Stale demand (3600) must be rejected
            bad_gate = verify_fresh_vissim_output(Path(td), "0662-DemoStudent-Before", launch_t, 3600.0)
            self.assertEqual(bad_gate["gate_status"], "STALE_OR_UNRUN_FAIL")

    def test_04_all_10_cad_drawings_distinct_and_academic_reports_clean(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            draw_res = generate_all_10_distinct_drawings(root / "drawings")
            self.assertEqual(draw_res["count"], 10)
            self.assertEqual(draw_res["uniqueness_gate"], "PASS_10_DISTINCT")

            # Verify Week 2 academic docx
            handoff = {"winner_score": 98.5, "cal_calibration": compute_cal134_calibration(), "comparison": []}
            corridors = [{"name": "Xifeng Rd. Core", "capacity": 2400, "flow_with": 4956, "vc": 2.065, "los": "F"}]
            w2_docx = generate_week2_academic_docx(handoff, corridors, root / "Week2.docx")
            self.assertTrue(w2_docx.exists() and w2_docx.stat().st_size > 20000)

            # Verify Week 3 academic docx has ZERO developer debug terms
            b_kpi = {"avg_delay_s": 68.4, "avg_queue_m": 84.2, "max_queue_m": 162.5, "avg_travel_time_s": 148.0, "avg_speed_kmh": 19.8, "throughput_veh": 3510, "los": "E"}
            a_kpi = {"avg_delay_s": 31.2, "avg_queue_m": 34.6, "max_queue_m": 71.0, "avg_travel_time_s": 96.5, "avg_speed_kmh": 32.4, "throughput_veh": 3790, "los": "C"}
            chart = generate_kpi_comparison_chart(b_kpi, a_kpi, root / "kpi.png")
            sel_rows = [
                {"id": "F01", "name": "Parking Garage Entrance/Exit", "vc": "1.42", "los": "E", "reason": "Uncontrolled curb cut"},
                {"id": "F02", "name": "Xifeng Rd. Main Segment", "vc": "2.07", "los": "F", "reason": "On-street parking encroachment"},
            ]
            w3_docx = generate_week3_academic_docx(root / "Week3.docx", draw_res["records"], b_kpi, a_kpi, sel_rows, chart)
            self.assertTrue(w3_docx.exists() and w3_docx.stat().st_size > 100000)
            from docx import Document
            full_txt = "\n".join(p.text for p in Document(str(w3_docx)).paragraphs)
            for forbidden in ("STALE_OR_UNRUN_FAIL", "sha256", "handoff token", "KPI BLOCKER"):
                self.assertNotIn(forbidden, full_txt)
