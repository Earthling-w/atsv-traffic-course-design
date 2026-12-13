# -*- coding: utf-8 -*-
"""ATSV v1.42 Hardened Real-GUI 6-User x 4-Software Test Suite (8 tests)."""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from chaos.real_gui_window_driver_v142 import (
    SOFTWARE_ORDER,
    WindowsRealGuiDriverV142,
    discover_4software_executables,
    select_true_main_window,
    should_pass_fixture_on_cli,
)
from chaos.real_gui_6user_4software_runner_v142 import (
    USER_PERSONAS_V142,
    compute_coursework_snapshot,
    diff_coursework_snapshots,
    run_real_gui_6user_soak_v142,
)


def _safe_rmtree(path):
    # type: (Path) -> None
    def _onerror(func, p, _exc):
        try:
            os.chmod(p, 0o777)
            func(p)
        except Exception:
            pass
    for _ in range(5):
        if not path.exists():
            return
        try:
            shutil.rmtree(str(path), onerror=_onerror)
            return
        except OSError:
            import time
            time.sleep(0.1)


class TestAtsvV142RealGuiHardened(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="atsv_v142_ut_"))

    def tearDown(self):
        _safe_rmtree(self.tmp)

    def test_01_splash_and_arcmap_toc_filtered_out(self):
        synchro_wins = [
            {"hwnd": 1, "title": "Splash", "width": 500, "height": 320, "is_modal_dialog": False},
            {"hwnd": 2, "title": "Synchro 11 - [Untitled]", "width": 1280, "height": 800, "is_modal_dialog": False},
        ]
        chosen_syn = select_true_main_window("synchro", synchro_wins)
        self.assertIsNotNone(chosen_syn)
        self.assertEqual(chosen_syn["hwnd"], 2)

        only_splash = [{"hwnd": 1, "title": "Splash", "width": 500, "height": 320, "is_modal_dialog": False}]
        self.assertIsNone(select_true_main_window("synchro", only_splash))

        arc_wins = [
            {"hwnd": 10, "title": "Table Of Contents", "width": 380, "height": 600, "is_modal_dialog": False},
            {"hwnd": 11, "title": "ArcMap - Getting Started", "width": 600, "height": 420, "is_modal_dialog": True},
            {"hwnd": 12, "title": "Untitled - ArcMap", "width": 1366, "height": 768, "is_modal_dialog": False},
        ]
        chosen_arc = select_true_main_window("arcgis", arc_wins)
        self.assertIsNotNone(chosen_arc)
        self.assertEqual(chosen_arc["hwnd"], 12)

    def test_02_native_cli_extension_policy(self):
        csv_f = self.tmp / "legacy.csv"
        inpx_f = self.tmp / "legacy.inpx"
        csv_f.write_text("a,b\n1,2\n", encoding="utf-8")
        inpx_f.write_text("<network/>", encoding="utf-8")

        self.assertFalse(should_pass_fixture_on_cli("arcgis", csv_f, force_destructive_cli=False))
        self.assertFalse(should_pass_fixture_on_cli("transcad", csv_f, force_destructive_cli=False))
        self.assertFalse(should_pass_fixture_on_cli("synchro", csv_f, force_destructive_cli=False))
        self.assertTrue(should_pass_fixture_on_cli("vissim", inpx_f, force_destructive_cli=False))
        # U04 destructive CLI explicitly passes even non-native CSV to test error handling
        self.assertTrue(should_pass_fixture_on_cli("arcgis", csv_f, force_destructive_cli=True))

    def test_03_verified_paths_config_loaded(self):
        cfg = REPO_ROOT / "presets" / "real_gui_paths_v142.json"
        raw = json.loads(cfg.read_text(encoding="utf-8"))
        self.assertIn("ArcGIS\\ArcGIS\\Desktop10.8", raw["executables"]["arcgis"])
        self.assertIn("SynchroplusSimTraffic\\Synchro11.exe", raw["executables"]["synchro"])

    def test_04_real_gui_mode_honest_failure_when_missing(self):
        drv = WindowsRealGuiDriverV142()
        rec = drv.run_gui_session(
            {"software": "transcad", "display_name": "TransCAD 6.0", "exe_path": str(self.tmp / "missing_tcw.exe")},
            fixture_path=None,
        )
        self.assertFalse(rec["passed"])
        self.assertEqual(rec["mode"], "REAL_GUI")

    def test_05_6user_4software_24runs_live_report_and_u04_cli(self):
        out_dir = self.tmp / "out"
        status = run_real_gui_6user_soak_v142(
            repo_root=self.tmp,
            output_dir=out_dir,
            gui_driver_mode="dryrun",
            cycles=1,
            check_coursework=True,
        )
        self.assertEqual(len(USER_PERSONAS_V142), 6)
        self.assertEqual(status["cycles_completed"], 1)
        self.assertEqual(status["steps_completed"], 24)
        self.assertEqual(status["steps_passed"], 24)
        self.assertEqual(status["steps_failed"], 0)
        events = [
            json.loads(line)
            for line in (out_dir / "_v142_real_gui_events.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(len(events), 24)
        u01_arc = [e for e in events if e["user_id"] == "U01" and e["software"] == "arcgis"][0]
        u04_arc = [e for e in events if e["user_id"] == "U04" and e["software"] == "arcgis"][0]
        self.assertFalse(u01_arc["cli_fixture_passed"])
        self.assertTrue(u04_arc["cli_fixture_passed"])

    def test_06_coursework_zero_touch_sha256_guard(self):
        cw_dir = self.tmp / "0662-DemoStudent-Homework"
        cw_dir.mkdir(parents=True, exist_ok=True)
        cw_file = cw_dir / "data.txt"
        cw_file.write_text("safe_v1", encoding="utf-8")

        snap1 = compute_coursework_snapshot(self.tmp)
        status = run_real_gui_6user_soak_v142(
            repo_root=self.tmp,
            output_dir=self.tmp / "out_cw",
            gui_driver_mode="dryrun",
            cycles=1,
            check_coursework=True,
        )
        self.assertIn("ZERO_TOUCH_VERIFIED", status["coursework_zero_touch_status"])
        cw_file.write_text("changed", encoding="utf-8")
        diff = diff_coursework_snapshots(snap1, compute_coursework_snapshot(self.tmp))
        self.assertEqual(len(diff["modified"]), 1)

    def test_07_py38_ascii_and_hygiene_redline_gate(self):
        for pf in (
            REPO_ROOT / "chaos" / "real_gui_window_driver_v142.py",
            REPO_ROOT / "chaos" / "real_gui_6user_4software_runner_v142.py",
            REPO_ROOT / "tests" / "test_atsv_v142_real_gui_hardened.py",
        ):
            tree = ast.parse(pf.read_text(encoding="utf-8"), filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in ("removeprefix", "removesuffix"):
                    self.fail("Py3.9+ API in %s" % pf)

        for sf in (
            REPO_ROOT / "START_ATSV_v142_REAL_GUI_SOAK.cmd",
            REPO_ROOT / "start_real_gui_breakaway_v142.ps1",
            REPO_ROOT / "stop_real_gui_soak_v142.cmd",
            REPO_ROOT / "check_real_gui_report_v142.cmd",
        ):
            self.assertEqual([b for b in sf.read_bytes() if b >= 128], [], "Non-ASCII in %s" % sf)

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
        for md in REPO_ROOT.glob("*v142*.md"):
            txt = md.read_text(encoding="utf-8")
            for term in banned:
                self.assertNotIn(term, txt, "Banned hygiene term in %s" % md.name)

    def test_08_subprocess_cli_clean_exit(self):
        out_dir = self.tmp / "out_cli"
        runner = REPO_ROOT / "chaos" / "real_gui_6user_4software_runner_v142.py"
        proc = subprocess.run(
            [
                sys.executable,
                str(runner),
                "--repo-root",
                str(self.tmp),
                "--output-dir",
                str(out_dir),
                "--gui-driver",
                "dryrun",
                "--cycles",
                "1",
                "--check-coursework",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("cycles=1 steps=24 passed=24 failed=0", proc.stdout)
        self.assertTrue((out_dir / "ATSV_v142_RealGUI_Live_Report.md").exists())


if __name__ == "__main__":
    unittest.main()
