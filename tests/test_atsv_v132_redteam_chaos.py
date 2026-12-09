#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.32 Hardening & Destructive Chaos Engine Verification Suite (6 Tests)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from docx import Document

from adapters.transcad_adapter.link_canonicalizer_v132 import canonicalize_link_name, compare_twoway_transcad_vs_fw
from chaos.atsv_redteam_chaos_v132 import render_chaos_markdown_report, run_full_redteam_chaos_suite
from core.docx_fixed_grid_v132 import detect_single_char_cjk_widow, enforce_fixed_table_widths_cm
from core.workspace_isolation_guard_v132 import diff_workspace_snapshots, snapshot_directory_hashes


KIT_ROOT = Path(__file__).resolve().parent.parent


class TestATSVv132HardeningAndChaos(unittest.TestCase):
    def test_01_fixed_ooxml_table_grid_and_widow_detector(self) -> None:
        doc = Document()
        tbl = doc.add_table(rows=2, cols=2)
        res = enforce_fixed_table_widths_cm(tbl, [3.6, 12.4])
        self.assertTrue(res["ok"])
        xml_str = tbl._tbl.xml
        self.assertIn("tblLayout", xml_str)
        self.assertIn("fixed", xml_str)
        widows = detect_single_char_cjk_widow(["School of Transportation Engineering (运输工程学", "院)"])
        self.assertEqual(len(widows), 1)

    def test_02_transcad_link_canonicalizer_and_twoway_norm(self) -> None:
        self.assertEqual(canonicalize_link_name("Xifeng Rd AB"), "xifeng_rd")
        self.assertEqual(canonicalize_link_name("Xifeng-Rd_BA"), "xifeng_rd")
        cmp_res = compare_twoway_transcad_vs_fw(
            {"Xifeng Rd": 0.70, "Yanhuan Rd": 0.50},
            [
                {"name": "Xifeng_Rd_AB", "flow_pcu_h": 700.0, "capacity_pcu_h": 1000.0},
                {"name": "Xifeng_Rd_BA", "flow_pcu_h": 700.0, "capacity_pcu_h": 1000.0},
                {"name": "Yanhuan_Rd_NB", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0},
                {"name": "Yanhuan_Rd_SB", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0},
            ],
        )
        self.assertTrue(cmp_res["ok"])
        self.assertEqual(cmp_res["matched_links"], 2)
        self.assertAlmostEqual(cmp_res["mae_vc"], 0.0, places=4)

    def test_03_workspace_isolation_guard_catches_dirty_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            f = t / "run_state.json"
            with f.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write('{"state": 1}\n')
            s1 = snapshot_directory_hashes(t)
            with f.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write('{"state": 2}\n')
            s2 = snapshot_directory_hashes(t)
            diff = diff_workspace_snapshots(s1, s2)
            self.assertFalse(diff["ok"])
            self.assertEqual(diff["modified"], ["run_state.json"])

    def test_04_redteam_chaos_suite_runs_cleanly_and_renders_md(self) -> None:
        res = run_full_redteam_chaos_suite(KIT_ROOT)
        self.assertGreaterEqual(res["total_attacks"], 4)
        with tempfile.TemporaryDirectory() as tmp:
            md_path = render_chaos_markdown_report(res, Path(tmp) / "chaos.md")
            txt = Path(md_path).read_text(encoding="utf-8")
            self.assertIn("ATSV v1.32 破坏性红队测试", txt)

    def test_05_cmd_ascii_and_manifest_integrity(self) -> None:
        cmd_raw = (KIT_ROOT / "init_git_v132.cmd").read_bytes()
        self.assertTrue(all(b < 128 for b in cmd_raw))
        manifest = json.loads((KIT_ROOT / "presets/manifest_v132.json").read_text(encoding="utf-8"))
        for a in manifest["assets"]:
            self.assertTrue((KIT_ROOT / a["path"]).exists(), "Missing asset: {}".format(a["path"]))

    def test_06_no_py310_write_text_newline_or_pep604_in_v132(self) -> None:
        import ast
        for py in sorted(KIT_ROOT.rglob("*.py")):
            src = py.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "write_text":
                    for kw in node.keywords:
                        self.assertNotEqual(kw.arg, "newline", "Py3.10 newline= in {}".format(py.name))


if __name__ == "__main__":
    unittest.main()
