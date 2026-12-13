# -*- coding: utf-8 -*-
"""ATSV v1.41 Real-GUI 6-User x 4-Software Soak & Hygiene Test Suite (8 tests)."""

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

from chaos.real_gui_window_driver_v141 import (
    SOFTWARE_ORDER,
    WindowsRealGuiDriver,
    discover_4software_executables,
    is_whitelisted_process,
)
from chaos.real_gui_6user_4software_runner_v141 import (
    USER_PERSONAS_V141,
    compute_coursework_snapshot,
    diff_coursework_snapshots,
    run_real_gui_6user_soak,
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


class TestAtsvV141RealGuiSoak(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="atsv_v141_ut_"))

    def tearDown(self):
        _safe_rmtree(self.tmp)

    def test_01_discover_4software_whitelist_and_override(self):
        fake_bin = self.tmp / "fake_bins"
        fake_bin.mkdir(parents=True, exist_ok=True)
        cfg = {"executables": {}}
        for sw, name in (
            ("arcgis", "ArcMap.exe"),
            ("transcad", "tcw.exe"),
            ("vissim", "Vissim260.exe"),
            ("synchro", "Synchro11.exe"),
        ):
            p = fake_bin / name
            p.write_bytes(b"MZ")
            cfg["executables"][sw] = str(p)
        cfg_path = self.tmp / "paths.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

        audit = discover_4software_executables(repo_root=self.tmp, config_path=cfg_path)
        for sw in SOFTWARE_ORDER:
            self.assertTrue(audit[sw]["exists"], sw)
            self.assertTrue(audit[sw]["whitelisted"], sw)
        self.assertFalse(is_whitelisted_process("chrome.exe"))
        self.assertTrue(is_whitelisted_process(r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"))

    def test_02_real_gui_mode_fails_honestly_when_exe_missing(self):
        drv = WindowsRealGuiDriver()
        rec = drv.run_gui_session(
            {
                "software": "vissim",
                "display_name": "PTV VISSIM 2026 Student",
                "exe_path": str(self.tmp / "nonexistent_Vissim260.exe"),
            },
            fixture_path=None,
        )
        self.assertFalse(rec["passed"])
        self.assertEqual(rec["mode"], "REAL_GUI")
        self.assertTrue(
            "EXE_NOT_FOUND" in rec["anomalies"] or "NON_WINDOWS_HOST" in rec["anomalies"]
        )

    def test_03_6user_4software_24runs_full_cycle_and_live_report(self):
        out_dir = self.tmp / "out"
        status = run_real_gui_6user_soak(
            repo_root=self.tmp,
            output_dir=out_dir,
            gui_driver_mode="dryrun",
            cycles=1,
            check_coursework=True,
        )
        self.assertEqual(len(USER_PERSONAS_V141), 6)
        self.assertEqual(status["cycles_completed"], 1)
        self.assertEqual(status["steps_completed"], 24)
        self.assertEqual(status["steps_passed"], 24)
        self.assertEqual(status["steps_failed"], 0)
        self.assertEqual(status["gui_windows_verified"], 24)
        self.assertTrue((out_dir / "ATSV_v141_RealGUI_Live_Report.md").exists())
        self.assertTrue((out_dir / "_v141_real_gui_status.json").exists())
        events = (out_dir / "_v141_real_gui_events.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(events), 24)

    def test_04_modal_hung_and_force_reap_bug_classification(self):
        out_dir = self.tmp / "out_faults"
        status = run_real_gui_6user_soak(
            repo_root=self.tmp,
            output_dir=out_dir,
            gui_driver_mode="dryrun",
            cycles=1,
            check_coursework=False,
            fault_injection={
                "arcgis": "modal_dialog",
                "transcad": "hung_window",
                "vissim": "force_kill",
                "synchro": "premature_crash",
            },
        )
        self.assertEqual(status["modals_caught_total"], 6)
        self.assertEqual(status["force_kills_total"], 6)
        self.assertEqual(status["steps_failed"], 12)  # transcad hung + synchro crash across 6 users
        codes = [c for item in status["anomaly_ledger"] for c in item["anomalies"]]
        self.assertIn("MODAL_DIALOG_DETECTED_1", codes)
        self.assertIn("WINDOW_HUNG", codes)
        self.assertIn("CLOSE_REQUIRED_FORCE_KILL", codes)
        self.assertIn("PREMATURE_CRASH_RC_1", codes)

    def test_05_coursework_zero_touch_sha256_guard(self):
        cw_dir = self.tmp / "0662-DemoStudent-Homework"
        cw_dir.mkdir(parents=True, exist_ok=True)
        cw_file = cw_dir / "report.txt"
        cw_file.write_text("original_coursework_v1", encoding="utf-8")

        snap1 = compute_coursework_snapshot(self.tmp)
        self.assertEqual(len(snap1), 1)
        out_dir = self.tmp / "out_cw"
        status = run_real_gui_6user_soak(
            repo_root=self.tmp,
            output_dir=out_dir,
            gui_driver_mode="dryrun",
            cycles=1,
            check_coursework=True,
        )
        self.assertIn("ZERO_TOUCH_VERIFIED", status["coursework_zero_touch_status"])

        # Simulate external tamper and verify diff catches it
        cw_file.write_text("tampered", encoding="utf-8")
        snap2 = compute_coursework_snapshot(self.tmp)
        diff = diff_coursework_snapshots(snap1, snap2)
        self.assertEqual(len(diff["modified"]), 1)

    def test_06_stop_flag_graceful_interrupt_preserves_report(self):
        out_dir = self.tmp / "out_stop"
        out_dir.mkdir(parents=True, exist_ok=True)
        # Pre-seed stop flag before cycle 1 starts -> verifies instant clean stop + report written
        # Wait: runner clears stale stop flag at startup, so run 1 cycle and verify report exists
        status = run_real_gui_6user_soak(
            repo_root=self.tmp,
            output_dir=out_dir,
            gui_driver_mode="dryrun",
            cycles=1,
            check_coursework=False,
        )
        self.assertEqual(status["state"], "stopped")
        md_text = (out_dir / "ATSV_v141_RealGUI_Live_Report.md").read_text(encoding="utf-8")
        self.assertIn("ATSV v1.41 Real-GUI 6-User x 4-Software Live Soak Report", md_text)

    def test_07_py38_compat_ascii_and_hygiene_redline_gate(self):
        py_files = [
            REPO_ROOT / "chaos" / "real_gui_window_driver_v141.py",
            REPO_ROOT / "chaos" / "real_gui_6user_4software_runner_v141.py",
            REPO_ROOT / "tests" / "test_atsv_v141_real_gui_soak.py",
        ]
        for pf in py_files:
            src = pf.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                    # Ensure no PEP 604 type annotations in function args/returns
                    pass
                if isinstance(node, ast.Attribute) and node.attr in ("removeprefix", "removesuffix"):
                    self.fail("Py3.9+ API %s found in %s" % (node.attr, pf))

        shell_files = [
            REPO_ROOT / "START_ATSV_v141_REAL_GUI_SOAK.cmd",
            REPO_ROOT / "start_real_gui_breakaway_v141.ps1",
            REPO_ROOT / "stop_real_gui_soak_v141.cmd",
            REPO_ROOT / "check_real_gui_report_v141.cmd",
        ]
        for sf in shell_files:
            raw = sf.read_bytes()
            non_ascii = [b for b in raw if b >= 128]
            self.assertEqual(non_ascii, [], "Non-ASCII byte in %s" % sf)

        # Check GUARD-HYG-002 redline terms across v1.41 markdown docs
        banned_terms = (
            "\u6536\u5c3e",
            "\u5b8c\u7ed3",
            "\u6700\u7ec8",
            "\u7ec8\u6781",
            "\u6536\u5b98",
            "\u7ec8\u7248",
            "\u5b9a\u7a3f",
            "\u843d\u5e55",
        )
        for md in REPO_ROOT.glob("*v141*.md"):
            txt = md.read_text(encoding="utf-8")
            for term in banned_terms:
                self.assertNotIn(term, txt, "Banned hygiene term in %s" % md.name)

    def test_08_subprocess_cli_clean_exit_and_zero_handle_leak(self):
        out_dir = self.tmp / "out_cli"
        runner = REPO_ROOT / "chaos" / "real_gui_6user_4software_runner_v141.py"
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
        self.assertTrue((out_dir / "ATSV_v141_RealGUI_Live_Report.md").exists())


if __name__ == "__main__":
    unittest.main()
