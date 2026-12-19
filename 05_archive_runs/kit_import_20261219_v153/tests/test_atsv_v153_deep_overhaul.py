# -*- coding: utf-8 -*-
"""Unit tests for ATSV v1.53 Deep Overhaul Kit."""
from __future__ import print_function

import json
import tempfile
import unittest
from pathlib import Path

from scripts.cad_r2000_engine_v153 import generate_all_10_r2000_drawings, repack_drawings_zip
from scripts.vissim_deep_opt_v153 import aggregate_multiseed_kpis, optimize_after_connector_sorting


class TestATSVv153DeepOverhaul(unittest.TestCase):
    def test_01_r2000_dxf_has_zero_standard_issues(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            kpi_p = root / "kpi.json"
            kpi_p.write_text(json.dumps({
                "per_facility": {
                    "Before": {f: {"avg_delay_s": 30.0, "los": "C"} for f in ("F01", "F02", "F03", "F04", "F05")},
                    "After":  {f: {"avg_delay_s": 20.0, "los": "B"} for f in ("F01", "F02", "F03", "F04", "F05")},
                }
            }), encoding="utf-8")
            res = generate_all_10_r2000_drawings(root / "drawings_10", kpi_p)
            self.assertEqual(res["drawing_count"], 10)
            zp = root / "0662-DemoStudent-Drawings.zip"
            n = repack_drawings_zip(root / "drawings_10", zp)
            self.assertEqual(n, 22)
            # Verify R2000 standards directly on every generated DXF
            for item in res["items"]:
                txt = Path(item["dxf"]).read_text(encoding="utf-8")
                self.assertIn("AC1015", txt)
                self.assertIn("LTYPE", txt)
                self.assertIn("DASHED", txt)
                self.assertIn("\nSOLID\n", txt)
                self.assertIn("\nDIMENSION\n", txt)
                self.assertIn("\n72\n", txt)
                self.assertGreater(item["solids"], 0)
                self.assertGreater(item["dimensions"], 0)

    def test_02_connector_sorting_and_multiseed_aggregation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inpx = root / "After.inpx"
            inpx.write_text(
                '<?xml version="1.0"?><network><links>'
                '<link no="1" name="Main"/>'
                '<link no="100" name="F04_Conn"><fromLinkEndPt link="1" pos="10"/></link>'
                '<link no="101" name="F01_Garage_Conn"><fromLinkEndPt link="1" pos="20"/></link>'
                '</links></network>',
                encoding="utf-8",
            )
            u = optimize_after_connector_sorting(inpx)
            self.assertEqual(u["connectors_updated"], 2)
            xml_txt = inpx.read_text(encoding="utf-8")
            self.assertIn('lnChgDist="120.0"', xml_txt)
            self.assertIn('lnChgDist="45.0"', xml_txt)

            s1 = root / "s42.json"
            s2 = root / "s77.json"
            for sp, seed, d_after in ((s1, 42, 49.5), (s2, 77, 51.5)):
                sp.write_text(json.dumps({
                    "seed": seed,
                    "network_before": {"throughput_veh": 850, "avg_delay_s": 70.0, "avg_queue_m": 50.0, "avg_travel_time_s": 95.0, "avg_speed_kmh": 13.3},
                    "network_after":  {"throughput_veh": 980, "avg_delay_s": d_after, "avg_queue_m": 28.0, "avg_travel_time_s": 78.0, "avg_speed_kmh": 17.5},
                    "per_facility": {
                        "Before": {f: {"veh_count": 300, "avg_delay_s": 35.0, "avg_queue_m": 45.0, "avg_tt_s": 50.0, "avg_speed_kmh": 12.0} for f in ("F01", "F02", "F03", "F04", "F05")},
                        "After":  {f: {"veh_count": 400, "avg_delay_s": 22.0, "avg_queue_m": 25.0, "avg_tt_s": 34.0, "avg_speed_kmh": 17.0} for f in ("F01", "F02", "F03", "F04", "F05")},
                    },
                }), encoding="utf-8")
            agg = aggregate_multiseed_kpis([s1, s2])
            self.assertEqual(agg["gate_status"], "MULTISEED_5OF5_AND_LOS_D_PASS")
            self.assertAlmostEqual(agg["network"]["network_after"]["avg_delay_s"]["mean"], 50.5, places=2)


if __name__ == "__main__":
    unittest.main()
