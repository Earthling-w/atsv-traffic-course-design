# -*- coding: utf-8 -*-
"""Unit tests for ATSV v1.51 Pro-CAD Engineering Drawings Engine."""
from __future__ import print_function

import json
import tempfile
import unittest
from pathlib import Path

from scripts.cad_pro_engine_v151 import generate_all_10_procad_drawings


class TestATSVv151ProCAD(unittest.TestCase):
    def test_01_generates_10_rich_dxf_and_png_passing_quality_gate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            kpi_path = root / "kpi.json"
            kpi_path.write_text(json.dumps({
                "per_facility": {
                    "Before": {
                        "F01": {"avg_delay_s": 14.36, "los": "B"},
                        "F02": {"avg_delay_s": 51.55, "los": "D"},
                        "F03": {"avg_delay_s": 36.24, "los": "D"},
                        "F04": {"avg_delay_s": 25.39, "los": "C"},
                        "F05": {"avg_delay_s": 46.99, "los": "D"},
                    },
                    "After": {
                        "F01": {"avg_delay_s": 2.12, "los": "A"},
                        "F02": {"avg_delay_s": 31.93, "los": "C"},
                        "F03": {"avg_delay_s": 24.14, "los": "C"},
                        "F04": {"avg_delay_s": 22.94, "los": "C"},
                        "F05": {"avg_delay_s": 33.93, "los": "C"},
                    },
                }
            }), encoding="utf-8")
            res = generate_all_10_procad_drawings(root / "drawings_10", kpi_path)
            self.assertEqual(res["gate_status"], "PROCAD_10_DRAWINGS_PASS", res["failures"])
            self.assertEqual(res["drawing_count"], 10)
            for item in res["items"]:
                self.assertGreaterEqual(item["entities"], 80)
                dxf_txt = Path(item["dxf"]).read_text(encoding="utf-8")
                self.assertIn("ROAD_CURB", dxf_txt)
                self.assertIn("ARROW", dxf_txt)
                self.assertIn("LEGEND", dxf_txt)
                self.assertIn("TITLEBLOCK", dxf_txt)

    def test_02_f04_before_and_after_use_china_rht_wb_left_turn_pocket(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            kpi_path = root / "kpi.json"
            kpi_path.write_text(json.dumps({
                "per_facility": {
                    "Before": {f: {"avg_delay_s": 25.4, "los": "C"} for f in ("F01", "F02", "F03", "F04", "F05")},
                    "After":  {f: {"avg_delay_s": 22.9, "los": "C"} for f in ("F01", "F02", "F03", "F04", "F05")},
                }
            }), encoding="utf-8")
            generate_all_10_procad_drawings(root / "drawings_10", kpi_path)
            f04_b = (root / "drawings_10" / "01_CAD_DXF" / "0662-DemoStudent-F04-Before.dxf").read_text(encoding="utf-8")
            f04_a = (root / "drawings_10" / "01_CAD_DXF" / "0662-DemoStudent-F04-After.dxf").read_text(encoding="utf-8")
            self.assertIn("25 m Short WB Left Pocket", f04_b)
            self.assertIn("65 m WB Left-Turn Storage Bay", f04_a)


if __name__ == "__main__":
    unittest.main()
