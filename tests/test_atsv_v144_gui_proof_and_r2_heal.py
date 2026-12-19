# -*- coding: utf-8 -*-
"""ATSV v1.44 Unit Tests: Real-GUI Screenshot Proof Gate & R2 Topology Healer (6 tests)."""

import ast
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.transcad_adapter.transcad_r2_topology_healer_v144 import (
    heal_post_snap_topology,
    order_week3_drawings_before_then_after,
)
from chaos.real_gui_visual_proof_v144 import (
    VERIFIED_PATHS_V144,
    render_proof_report_md,
    verify_proof_manifest,
)


class TestAtsvV144GuiProofAndR2Heal(unittest.TestCase):
    def test_01_r2_healer_eliminates_crossings_and_zero_len_links(self):
        broken_net = {
            "nodes": [
                {"id": "A1", "x": 0.0, "y": 50.0, "is_centroid": False},
                {"id": "A2", "x": 100.0, "y": 50.0, "is_centroid": False},
                {"id": "A2_near", "x": 102.0, "y": 50.5, "is_centroid": False},
                {"id": "B1", "x": 50.0, "y": 0.0, "is_centroid": False},
                {"id": "B2", "x": 50.0, "y": 100.0, "is_centroid": False},
            ],
            "links": [
                {"id": "L1", "from_node": "A1", "to_node": "A2"},
                {"id": "L1_zero", "from_node": "A2", "to_node": "A2_near"},
                {"id": "L2", "from_node": "B1", "to_node": "B2"},
            ],
        }
        healed, stats = heal_post_snap_topology(broken_net, snap_tol_m=6.0)
        self.assertEqual(stats["nodes_merged"], 1)
        self.assertEqual(stats["zero_len_removed"], 1)
        self.assertEqual(stats["crossings_split"], 1)
        self.assertEqual(len(healed["links"]), 4)
        self.assertTrue(healed["meta"]["r2_topology_healed"])

    def test_02_proof_gate_rejects_missing_or_blank_screenshot(self):
        bad_entries = [
            {"label": "01_ArcMap", "mode": "DRYRUN", "window_appeared": True, "screenshot": {"captured": True, "non_blank": True}},
            {"label": "02_VISSIM", "mode": "REAL_GUI", "window_appeared": True, "screenshot": {"captured": True, "non_blank": False}},
        ]
        gate = verify_proof_manifest(bad_entries)
        self.assertEqual(gate["gate_status"], "PROOF_FAIL")
        self.assertEqual(gate["failure_count"], 2)

    def test_03_proof_gate_passes_only_real_gui_with_non_blank_png(self):
        good_entries = [
            {"label": "01_ArcMap", "software": "arcgis", "mode": "REAL_GUI", "pid": 1234, "window_appeared": True, "main_window_title": "Untitled - ArcMap", "screenshot": {"captured": True, "non_blank": True, "size_bytes": 182400}, "elapsed_s": 18.2},
            {"label": "02_VISSIM_Before", "software": "vissim", "mode": "REAL_GUI", "pid": 2345, "window_appeared": True, "main_window_title": "PTV Vissim 2026 (SP 03)", "screenshot": {"captured": True, "non_blank": True, "size_bytes": 210500}, "elapsed_s": 12.1},
        ]
        gate = verify_proof_manifest(good_entries)
        self.assertEqual(gate["gate_status"], "PROOF_PASS")
        md = render_proof_report_md(good_entries, gate)
        self.assertIn("PROOF_PASS", md)
        self.assertIn("PTV Vissim 2026", md)

    def test_04_before_precedes_after_drawing_sort(self):
        raw = [
            "0662-DemoStudent-F01-After.png",
            "0662-DemoStudent-F01-Before.png",
            "0662-DemoStudent-F02-After.png",
            "0662-DemoStudent-F02-Before.png",
        ]
        ordered = order_week3_drawings_before_then_after(raw)
        self.assertEqual(ordered, [
            "0662-DemoStudent-F01-Before.png",
            "0662-DemoStudent-F01-After.png",
            "0662-DemoStudent-F02-Before.png",
            "0662-DemoStudent-F02-After.png",
        ])

    def test_05_verified_paths_present(self):
        for sw in ("arcgis", "transcad", "vissim", "synchro"):
            self.assertIn(sw, VERIFIED_PATHS_V144)

    def test_06_py38_ascii_and_hygiene_redline_gate(self):
        for pf in (
            REPO_ROOT / "chaos" / "real_gui_visual_proof_v144.py",
            REPO_ROOT / "adapters" / "transcad_adapter" / "transcad_r2_topology_healer_v144.py",
            REPO_ROOT / "tests" / "test_atsv_v144_gui_proof_and_r2_heal.py",
        ):
            tree = ast.parse(pf.read_text(encoding="utf-8"), filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in ("removeprefix", "removesuffix"):
                    self.fail("Py3.9+ API in %s" % pf)

        cmd_file = REPO_ROOT / "RUN_ATSV_v144_REAL_GUI_PROOF.cmd"
        self.assertEqual([b for b in cmd_file.read_bytes() if b >= 128], [])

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
        for md in REPO_ROOT.glob("*v144*.md"):
            txt = md.read_text(encoding="utf-8")
            for term in banned:
                self.assertNotIn(term, txt, "Banned hygiene term in %s" % md.name)


if __name__ == "__main__":
    unittest.main()
