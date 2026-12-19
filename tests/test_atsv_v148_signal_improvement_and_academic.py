# -*- coding: utf-8 -*-
"""ATSV v1.48 Verification Suite: Realistic 52s/38s Signal Timing, Improvement Gate, Clean Slide-5 Zip & Academic Cleanliness."""

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.academic_cleanliness_gate_v148 import audit_docx_academic_cleanliness
from scripts.vissim_signal_and_improvement_v148 import (
    build_clean_slide5_vissim_zip,
    patch_realistic_identical_signals_and_speeds,
    verify_true_optimization_improvement,
)


SAMPLE_INPX = """<?xml version="1.0" encoding="UTF-8"?>
<network version="1403" vissimVersion="2026.00-03" atsvVersion="v147" atsvWeek2HandoffSha="pending">
  <signalControllers>
    <signalController no="1" name="K0_FixedTime" cycTm="120" offset="0">
      <sgs>
        <signalGroup no="1" name="K0_SG1" endRed="0" endGreen="14" amber="3" />
        <signalGroup no="2" name="K0_SG2" endRed="18" endGreen="46" amber="3" />
      </sgs>
    </signalController>
  </signalControllers>
  <links>
    <link no="2102" name="F01_Garage_Out" desSpeedFact="0.60" />
    <link no="2001" name="F02_EB_SegW" desSpeedFact="0.72" />
  </links>
</network>"""


class TestATSVv148SignalAndAcademic(unittest.TestCase):
    def test_01_signal_patch_sets_identical_100s_52s_38s_and_strips_dev_attrs(self):
        with tempfile.TemporaryDirectory() as td:
            b_path = Path(td) / "Before.inpx"
            a_path = Path(td) / "After.inpx"
            b_path.write_text(SAMPLE_INPX, encoding="utf-8")
            a_path.write_text(SAMPLE_INPX, encoding="utf-8")

            rb = patch_realistic_identical_signals_and_speeds(b_path, "Before")
            ra = patch_realistic_identical_signals_and_speeds(a_path, "After")
            self.assertEqual(rb["cycle_time_s"], 100)
            self.assertEqual(rb["sg1_green_s"], 52)
            self.assertEqual(rb["sg2_green_s"], 38)
            self.assertEqual(rb["g_eff_ratio_main"], ra["g_eff_ratio_main"])

            root_b = ET.parse(str(b_path)).getroot()
            self.assertNotIn("atsvVersion", root_b.attrib)
            self.assertNotIn("atsvWeek2HandoffSha", root_b.attrib)

            zres = build_clean_slide5_vissim_zip(b_path, a_path, Path(td) / "0662-DemoStudent-VISSIM.zip")
            self.assertEqual(len(zres["entries"]), 3)
            self.assertEqual(zres["mer_count"], 0)

    def test_02_improvement_gate_blocks_v147_regression_and_passes_real_gain(self):
        # v1.47 regression (delay got WORSE 83.88 -> 89.26) MUST fail!
        v147_bad = verify_true_optimization_improvement(
            {"avg_delay_s": 83.88, "avg_queue_m": 46.54, "avg_travel_time_s": 105.11, "avg_speed_kmh": 10.30, "throughput_veh": 477},
            {"avg_delay_s": 89.26, "avg_queue_m": 38.09, "avg_travel_time_s": 113.74, "avg_speed_kmh": 10.96, "throughput_veh": 574},
        )
        self.assertEqual(v147_bad["gate_status"], "IMPROVEMENT_FAIL")

        # True improvement MUST pass!
        good = verify_true_optimization_improvement(
            {"avg_delay_s": 58.2, "avg_queue_m": 42.1, "avg_travel_time_s": 84.5, "avg_speed_kmh": 18.4, "throughput_veh": 540},
            {"avg_delay_s": 24.6, "avg_queue_m": 16.8, "avg_travel_time_s": 51.2, "avg_speed_kmh": 31.7, "throughput_veh": 612},
        )
        self.assertEqual(good["gate_status"], "IMPROVEMENT_VERIFIED")

    def test_03_academic_cleanliness_gate_catches_dev_jargon_and_passes_clean_doc(self):
        from docx import Document
        with tempfile.TemporaryDirectory() as td:
            dirty = Path(td) / "dirty.docx"
            d1 = Document()
            d1.add_paragraph("Week 2 Rework Report (v1.47) with SHA-256 prefix and WEEK2_GATE_PASS.")
            d1.save(str(dirty))
            r1 = audit_docx_academic_cleanliness(dirty)
            self.assertEqual(r1["gate_status"], "ACADEMIC_DIRTY_FAIL")
            self.assertGreaterEqual(r1["violation_count"], 3)

            clean = Path(td) / "clean.docx"
            d2 = Document()
            d2.add_paragraph("Week 3 Traffic Design Report for Hailiang Xinyingli Residential Development.")
            d2.save(str(clean))
            r2 = audit_docx_academic_cleanliness(clean)
            self.assertEqual(r2["gate_status"], "ACADEMIC_CLEAN_PASS")
