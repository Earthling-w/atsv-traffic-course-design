# -*- coding: utf-8 -*-
"""Unit tests for ATSV v1.52 Independent Re-Run & A/B Audit Kit."""
from __future__ import print_function

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.independent_audit_v152 import audit_drawings_zip, build_ab_scorecard
from scripts.vissim_alt_runner_v152 import set_inpx_seed


class TestATSVv152Independent(unittest.TestCase):
    def test_01_auditor_catches_r12_missing_ltype_and_align_issues(self):
        with tempfile.TemporaryDirectory() as td:
            zp = Path(td) / "bad_drawings.zip"
            bad_dxf = "\n".join([
                "0", "SECTION", "2", "HEADER",
                "9", "$ACADVER", "1", "AC1009",
                "9", "$INSUNITS", "70", "6",
                "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES",
                "0", "LINE", "8", "LANE_MARKING", "10", "0", "20", "0", "11", "10", "21", "0",
                "0", "TEXT", "8", "ANNOTATION", "10", "5", "20", "5", "40", "2", "1", "Hello",
                "0", "ENDSEC", "0", "EOF",
            ])
            with zipfile.ZipFile(str(zp), "w") as zf:
                zf.writestr("0662-DemoStudent-F01-Before.dxf", bad_dxf)
            res = audit_drawings_zip(zp)
            self.assertEqual(res["dxf_count"], 1)
            self.assertFalse(res["dxf_pass"])
            issues = res["dxf_files"][0]["issues"]
            self.assertIn("MISSING_LTYPE_DASHED_TABLE", issues)
            self.assertIn("AC1009_WITH_INSUNITS_CONFLICT", issues)
            self.assertIn("MISSING_TEXT_ALIGN_72", issues)
            self.assertIn("NO_SOLID_OR_HATCH_FILL_IN_DXF", issues)

    def test_02_set_inpx_seed_updates_simulation_seed(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.inpx"
            p.write_text('<?xml version="1.0"?><network><simulation randSeed="42" simPeriod="600"/></network>', encoding="utf-8")
            set_inpx_seed(p, 77)
            self.assertIn('randSeed="77"', p.read_text(encoding="utf-8"))

    def test_03_build_ab_scorecard_writes_md_and_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ka = root / "a.json"
            kb = root / "b.json"
            ka.write_text(json.dumps({"network_after": {"throughput_veh": 981, "avg_delay_s": 51.85, "avg_queue_m": 28.67, "avg_speed_kmh": 17.42}}), encoding="utf-8")
            kb.write_text(json.dumps({"network_after": {"throughput_veh": 970, "avg_delay_s": 53.10, "avg_queue_m": 29.40, "avg_speed_kmh": 17.05}}), encoding="utf-8")
            md = root / "scorecard.md"
            js = root / "scorecard.json"
            build_ab_scorecard(root / "na.zip", root / "nb.zip", root / "va.zip", root / "vb.zip", ka, kb, md, js)
            self.assertTrue(md.exists())
            self.assertTrue(js.exists())
            self.assertIn("avg_delay_s", md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
