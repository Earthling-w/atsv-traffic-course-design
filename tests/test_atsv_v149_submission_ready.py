# -*- coding: utf-8 -*-
"""ATSV v1.49 Verification Suite: Peak-Saturation Signals, Drawing<->KPI LoS Sync, Tight West Grid & Non-Breaking Tables."""

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.cad_kpi_sync_v149 import (
    build_synced_drawing_subtitles,
    format_nonbreaking_pct,
    verify_drawing_kpi_sync,
)
from scripts.vissim_peak_saturation_v149 import (
    TOTAL_PEAK_DEMAND_VEH_H,
    calibrate_peak_saturation_inpx,
)
from scripts.week2_visual_and_layout_fix_v149 import (
    add_figure_kept_with_caption,
    render_west_grid_tight_bbox,
)


SAMPLE_INPX = """<?xml version="1.0" encoding="UTF-8"?>
<network version="1403" vissimVersion="2026.00-03">
  <signalControllers>
    <signalController no="1" name="K0_FixedTime" cycTm="100" offset="0">
      <sgs>
        <signalGroup no="1" name="SC1_Main" endRed="0" endGreen="52" amber="3" />
        <signalGroup no="2" name="SC1_Cross" endRed="57" endGreen="95" amber="3" />
      </sgs>
    </signalController>
  </signalControllers>
  <links>
    <link no="2102" name="F01_Garage_Out" desSpeedFact="0.48" />
    <link no="2001" name="F02_EB_SegW" desSpeedFact="0.58" />
  </links>
  <vehicleInputs>
    <vehicleInput no="1" link="1001"><timeIntVehVols><timeIntervalVehVolume volume="960.0" /></timeIntVehVols></vehicleInput>
    <vehicleInput no="2" link="4002"><timeIntVehVols><timeIntervalVehVolume volume="920.0" /></timeIntVehVols></vehicleInput>
  </vehicleInputs>
</network>"""


class TestATSVv149SubmissionReady(unittest.TestCase):
    def test_01_peak_saturation_calibration_sets_identical_120s_36s_30s(self):
        with tempfile.TemporaryDirectory() as td:
            b = Path(td) / "Before.inpx"
            a = Path(td) / "After.inpx"
            b.write_text(SAMPLE_INPX, encoding="utf-8")
            a.write_text(SAMPLE_INPX, encoding="utf-8")
            rb = calibrate_peak_saturation_inpx(b, "Before")
            ra = calibrate_peak_saturation_inpx(a, "After")
            self.assertEqual(rb["cycle_time_s"], 120)
            self.assertEqual(rb["sg1_green_s"], 36)
            self.assertEqual(rb["sg2_green_s"], 30)
            self.assertEqual(rb["total_peak_demand_veh_h"], TOTAL_PEAK_DEMAND_VEH_H)
            self.assertEqual(rb["sg1_green_s"], ra["sg1_green_s"])

            root_b = ET.parse(str(b)).getroot()
            vols = [float(tv.attrib["volume"]) for tv in root_b.findall(".//timeIntervalVehVolume")]
            self.assertIn(1420.0, vols)
            self.assertIn(1180.0, vols)

    def test_02_cad_drawing_subtitles_sync_100pct_with_vissim_kpi_los(self):
        mock_kpi = {
            "Before": {
                "F01": {"avg_delay_s": 58.4, "los": "E"},
                "F02": {"avg_delay_s": 61.2, "los": "E"},
                "F03": {"avg_delay_s": 74.5, "los": "E"},
                "F04": {"avg_delay_s": 86.1, "los": "F"},
                "F05": {"avg_delay_s": 92.3, "los": "F"},
            },
            "After": {
                "F01": {"avg_delay_s": 16.2, "los": "B"},
                "F02": {"avg_delay_s": 24.8, "los": "C"},
                "F03": {"avg_delay_s": 28.4, "los": "C"},
                "F04": {"avg_delay_s": 29.1, "los": "C"},
                "F05": {"avg_delay_s": 31.5, "los": "C"},
            },
        }
        subs = build_synced_drawing_subtitles(mock_kpi)
        self.assertEqual(len(subs), 10)
        gate = verify_drawing_kpi_sync(subs, mock_kpi)
        self.assertEqual(gate["gate_status"], "DRAWING_KPI_SYNC_PASS")

        # Tampered subtitle MUST fail gate
        subs["F03_Before"] = "Wrong hardcoded (LoS B)"
        bad = verify_drawing_kpi_sync(subs, mock_kpi)
        self.assertEqual(bad["gate_status"], "DRAWING_KPI_SYNC_FAIL")
        self.assertEqual(format_nonbreaking_pct(-27.4), "\u221227.4%")

    def test_03_west_grid_tight_bbox_and_keep_with_next_caption(self):
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "west.png"
            segs = [[(302800.0, 3783800.0), (303150.0, 3783800.0)], [(302900.0, 3783800.0), (302900.0, 3784550.0)]]
            res = render_west_grid_tight_bbox(segs, segs, [(302900.0, 3783800.0)], png)
            self.assertEqual(res["x_span_m"], 500.0)
            self.assertTrue(png.exists() and png.stat().st_size > 15000)

            from docx import Document
            doc = Document()
            add_figure_kept_with_caption(doc, png, "Figure 1. Tight West Grid Proof")
            self.assertTrue(doc.paragraphs[0].paragraph_format.keep_with_next)
