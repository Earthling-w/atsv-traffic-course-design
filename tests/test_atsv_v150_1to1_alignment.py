# -*- coding: utf-8 -*-
"""ATSV v1.50 Verification Suite: 1-to-1 CAD<->VISSIM Alignment, 5/5 Facility Gate & Text Consistency."""

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.cad_text_consistency_v150 import (
    CONSISTENT_CALLOUT_TEXTS,
    add_paired_facility_page,
    verify_cad_text_self_consistency,
)
from scripts.vissim_1to1_cad_aligned_v150 import (
    upgrade_after_inpx_1to1_cad_aligned,
    verify_all_5_facilities_improved,
)


SAMPLE_AFTER_INPX = """<?xml version="1.0" encoding="UTF-8"?>
<network version="1403" vissimVersion="2026.00-03">
  <links>
    <link no="2002" name="F02_EB_SegE"><geometry><linkPolyPts><linkPolyPoint x="195.0" y="-6.25" /><linkPolyPoint x="332.5" y="-6.25" /></linkPolyPts></geometry><lanes><lane width="3.5" /><lane width="3.5" /><lane width="3.5" /></lanes></link>
    <link no="3001" name="F04_EB_Seg"><geometry><linkPolyPts><linkPolyPoint x="367.5" y="-6.25" /><linkPolyPoint x="530.0" y="-6.25" /></linkPolyPts></geometry><lanes><lane width="3.5" /><lane width="3.5" /><lane width="3.5" /></lanes></link>
    <link no="4001" name="F05_EB_App"><geometry><linkPolyPts><linkPolyPoint x="555.0" y="-4.50" /><linkPolyPoint x="686.0" y="-4.50" /></linkPolyPts></geometry><lanes><lane width="3.5" /><lane width="3.5" /></lanes></link>
    <link no="2102" name="F01_Garage_Out"><geometry><linkPolyPts><linkPolyPoint x="185.0" y="-75.0" /><linkPolyPoint x="185.0" y="-15.5" /></linkPolyPts></geometry><lanes><lane width="3.5" /></lanes></link>
  </links>
  <signalHeads>
    <signalHead no="1" localNo="1" lane="4001 1" name="F05_EB_L1" pos="120" sg="3 1" />
    <signalHead no="2" localNo="2" lane="4001 2" name="F05_EB_L2" pos="120" sg="3 1" />
  </signalHeads>
</network>"""


class TestATSVv150Alignment(unittest.TestCase):
    def test_01_after_upgrade_sets_f01_2ln_f04_4ln_f05_3ln_and_adds_signal_heads(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "After.inpx"
            p.write_text(SAMPLE_AFTER_INPX, encoding="utf-8")
            res = upgrade_after_inpx_1to1_cad_aligned(p)
            self.assertEqual(res["upgraded_links"], 4)
            self.assertEqual(res["added_signal_heads"], 1)

            root = ET.parse(str(p)).getroot()
            lanes_map = {lk.attrib["no"]: len(lk.findall("./lanes/lane")) for lk in root.findall("./links/link")}
            self.assertEqual(lanes_map["2102"], 2)  # F01: 2 lanes
            self.assertEqual(lanes_map["3001"], 4)  # F04: 4 lanes
            self.assertEqual(lanes_map["4001"], 3)  # F05: 3 lanes

            # Check F04 4-lane EB centerline shifted cleanly to -(1.0 + 14.0/2) = -8.000
            p3001 = root.find("./links/link[@no='3001']//linkPolyPoint")
            self.assertAlmostEqual(float(p3001.attrib["y"]), -8.0, places=2)

    def test_02_all_5_facilities_gate_catches_v149_f04_regression_and_passes_5of5(self):
        v149_bad = {
            "Before": {f: {"avg_delay_s": 40.0, "avg_queue_m": 40.0} for f in ("F01", "F02", "F03", "F04", "F05")},
            "After": {
                "F01": {"avg_delay_s": 8.0, "avg_queue_m": 10.0},
                "F02": {"avg_delay_s": 30.0, "avg_queue_m": 30.0},
                "F03": {"avg_delay_s": 22.0, "avg_queue_m": 25.0},
                "F04": {"avg_delay_s": 40.5, "avg_queue_m": 42.0},  # regression!
                "F05": {"avg_delay_s": 24.0, "avg_queue_m": 20.0},
            },
        }
        r_bad = verify_all_5_facilities_improved(v149_bad)
        self.assertEqual(r_bad["gate_status"], "FACILITY_REGRESSION_FAIL")
        self.assertEqual(r_bad["failure_count"], 2)

        v149_bad["After"]["F04"] = {"avg_delay_s": 21.0, "avg_queue_m": 20.0}
        r_ok = verify_all_5_facilities_improved(v149_bad)
        self.assertEqual(r_ok["gate_status"], "ALL_5_FACILITIES_IMPROVED")

    def test_03_cad_text_self_consistency_catches_2lane_vs_3lane_contradiction(self):
        bad_subs = {"F03_Before": "Before: 2-Lane Signalized Approaches"}
        bad_cals = {"F03_Before": "3-Lane Approach No Dedicated Left Bay"}
        r_bad = verify_cad_text_self_consistency(bad_subs, bad_cals)
        self.assertEqual(r_bad["gate_status"], "CAD_TEXT_CONTRADICTION_FAIL")

        good_subs = {
            "F03_Before": "Before: 2-Lane Signalized Approaches",
            "F03_After": "After: 3-Lane Widened Approach + 60 m Left Bay",
            "F04_After": "After: 4-Lane Widened Approach + 65 m Left Bay",
            "F05_After": "After: Symmetric 3-Lane Channelized Approaches",
        }
        r_ok = verify_cad_text_self_consistency(good_subs, CONSISTENT_CALLOUT_TEXTS)
        self.assertEqual(r_ok["gate_status"], "CAD_TEXT_SELF_CONSISTENT_PASS")
