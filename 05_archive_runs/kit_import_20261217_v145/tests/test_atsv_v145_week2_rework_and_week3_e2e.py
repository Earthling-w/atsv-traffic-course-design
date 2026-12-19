# -*- coding: utf-8 -*-
"""ATSV v1.45 Unit Tests: Week-2 Zero-Defect Rework Gate & Week-3 Fresh-VISSIM Coupling (8 tests)."""

import ast
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.transcad_adapter.week2_rework_v145 import (
    compute_cal134_calibration,
    run_week2_complete_rework_v145,
)
from scripts.week3_real_vissim_and_report_v145 import (
    build_ordered_drawing_plan_v145,
    couple_week2_demand_into_inpx,
    load_and_verify_week2_handoff,
    verify_fresh_vissim_sqlite,
)


def _make_defective_network():
    ref = {
        "Xifeng_Rd": [(0.0, 200.0), (800.0, 200.0)],
        "Cross_W": [(200.0, 0.0), (200.0, 400.0)],
        "Cross_E": [(600.0, 0.0), (600.0, 400.0)],
    }
    raw = {
        "meta": {"mode_split_sum_pct": 107.8, "metro_pct": 21.2},
        "nodes": [
            {"id": "N1", "x": 0.0, "y": 200.0, "is_centroid": False},
            {"id": "N2", "x": 400.0, "y": 255.0, "is_centroid": False},  # Sharp kink!
            {"id": "N3", "x": 800.0, "y": 200.0, "is_centroid": False},
            {"id": "N3d", "x": 802.0, "y": 200.5, "is_centroid": False},
            {"id": "N4", "x": 200.0, "y": 0.0, "is_centroid": False},
            {"id": "N5", "x": 200.0, "y": 400.0, "is_centroid": False},
            {"id": "N6", "x": 600.0, "y": 0.0, "is_centroid": False},
            {"id": "N7", "x": 600.0, "y": 400.0, "is_centroid": False},
            {"id": "Z1", "x": 210.0, "y": 110.0, "is_centroid": True},
        ],
        "links": [
            {"id": "L1", "road_name": "Xifeng_Rd", "road_class": "arterial", "from_node": "N1", "to_node": "N2", "lanes_per_dir": 3, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L2", "road_name": "Xifeng_Rd", "road_class": "arterial", "from_node": "N2", "to_node": "N3", "lanes_per_dir": 3, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L2d", "road_name": "Xifeng_Rd", "road_class": "arterial", "from_node": "N2", "to_node": "N3d", "lanes_per_dir": 3, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L3", "road_name": "Cross_W", "road_class": "collector", "from_node": "N4", "to_node": "N5", "lanes_per_dir": 2, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "L4", "road_name": "Cross_E", "road_class": "collector", "from_node": "N6", "to_node": "N7", "lanes_per_dir": 2, "ab_capacity": 0, "ba_capacity": 0},
            {"id": "C1", "road_name": "Conn_Z1", "is_connector": True, "from_node": "Z1", "to_node": "N2", "ab_capacity": 9999, "ba_capacity": 9999},
        ],
    }
    return raw, ref


class TestAtsvV145Week2AndWeek3E2E(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="atsv_v145_ut_"))

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_01_cal134_exact_closure_and_1078_uplift(self):
        c = compute_cal134_calibration()
        self.assertEqual(c["future_metro_pct"], 13.4)
        self.assertEqual(c["future_sum_pct"], 100.0)
        self.assertAlmostEqual(c["demand_scale_vs_old_1078_norm"], 1.078, places=3)

    def test_02_week2_rework_r4_achieves_zero_defects_and_passes_gate(self):
        raw, ref = _make_defective_network()
        out = self.tmp / "w2"
        handoff = run_week2_complete_rework_v145(raw, out, reference_centerlines=ref)
        self.assertEqual(handoff["week2_gate_status"], "WEEK2_GATE_PASS")
        self.assertGreaterEqual(handoff["winner_score"], 95.0)
        wd = handoff["winner_diagnostics"]
        self.assertEqual(wd["unsplit_crossings"], 0)
        self.assertEqual(wd["zero_length_links"], 0)
        self.assertEqual(wd["bad_connectors"], 0)
        self.assertEqual(wd["sharp_kinks"], 0)
        self.assertTrue((out / "week2_transcad_nodes_r4.csv").exists())
        self.assertTrue((out / "week2_transcad_links_r4.csv").exists())

    def test_03_week3_blocks_when_week2_handoff_missing_or_failed(self):
        with self.assertRaises(RuntimeError):
            load_and_verify_week2_handoff(self.tmp / "missing.json")
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({"week2_gate_status": "WEEK2_GATE_FAIL", "gate_failures": ["bad_connectors=7"]}), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            load_and_verify_week2_handoff(bad)

    def test_04_week2_to_week3_demand_coupling_updates_inpx_equally(self):
        src = self.tmp / "old_before.inpx"
        src.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<network><simulation simPeriod="900"/>'
            '<vehicleInputs><vehicleInput no="1" volume="1800"/><vehicleInput no="2" volume="1800"/></vehicleInputs></network>',
            encoding="utf-8",
        )
        dst = self.tmp / "new_before.inpx"
        res = couple_week2_demand_into_inpx(src, dst, scale_factor=1.078, handoff_sha="abc123")
        self.assertEqual(res["old_total_veh_h"], 3600.0)
        self.assertAlmostEqual(res["new_total_veh_h"], 3880.8, places=1)
        self.assertIn('simPeriod="600"', dst.read_text(encoding="utf-8"))

    def test_05_anti_stale_sqlite_gate_blocks_reused_old_files(self):
        sq = self.tmp / "old.sqlite"
        sq.write_text("old", encoding="utf-8")
        launch_t = time.time() + 10.0  # Simulate file older than launch
        g = verify_fresh_vissim_sqlite([sq], launch_epoch_s=launch_t, expected_total_veh_h=3600.0)
        self.assertEqual(g["gate_status"], "STALE_OR_UNRUN_FAIL")
        self.assertIn("DEMAND_STILL_AT_OLD_3600_STALE_VALUE", g["failures"])

    def test_06_anti_stale_sqlite_gate_passes_for_fresh_scaled_sim(self):
        launch_t = time.time() - 2.0
        sq = self.tmp / "fresh_seed42.sqlite"
        sq.write_text("fresh", encoding="utf-8")
        g = verify_fresh_vissim_sqlite([sq], launch_epoch_s=launch_t, expected_total_veh_h=3880.8)
        self.assertEqual(g["gate_status"], "FRESH_SIM_VERIFIED")
        self.assertEqual(g["fresh_sqlite_count"], 1)

    def test_07_drawing_plan_strict_before_then_after_and_distinct_specs(self):
        plan = build_ordered_drawing_plan_v145()
        self.assertEqual(len(plan), 10)
        self.assertEqual(plan[0]["filename"], "0662-DemoStudent-F01-Before.png")
        self.assertEqual(plan[1]["filename"], "0662-DemoStudent-F01-After.png")
        specs = [p["spec"] for p in plan]
        self.assertEqual(len(set(specs)), 10)  # All 10 specs strictly unique!

    def test_08_py38_ascii_and_hygiene_redline_gate(self):
        for pf in (
            REPO_ROOT / "adapters" / "transcad_adapter" / "week2_rework_v145.py",
            REPO_ROOT / "scripts" / "week3_real_vissim_and_report_v145.py",
            REPO_ROOT / "tests" / "test_atsv_v145_week2_rework_and_week3_e2e.py",
        ):
            tree = ast.parse(pf.read_text(encoding="utf-8"), filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in ("removeprefix", "removesuffix"):
                    self.fail("Py3.9+ API in %s" % pf)

        cmd = REPO_ROOT / "RUN_ATSV_v145_WEEK2_AND_WEEK3_LIVE.cmd"
        self.assertEqual([b for b in cmd.read_bytes() if b >= 128], [])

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
        for md in REPO_ROOT.glob("*v145*.md"):
            txt = md.read_text(encoding="utf-8")
            for term in banned:
                self.assertNotIn(term, txt, "Banned hygiene term in %s" % md.name)


if __name__ == "__main__":
    unittest.main()
