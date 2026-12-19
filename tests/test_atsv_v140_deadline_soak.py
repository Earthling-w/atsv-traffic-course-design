# -*- coding: utf-8 -*-
"""
ATSV v1.40 10:00 AM Deadline Daemon & 12-Probe Chaos Unit Tests (8 tests, Python 3.8.10).
"""
from __future__ import annotations

import datetime
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from chaos.deadline_overnight_daemon_v140 import (
    CHAOS_PROBES_V140,
    LEGACY_PROFILES_V140,
    compute_deadline_epoch_v140,
    diff_coursework_snapshots_v140,
    run_deadline_daemon_v140,
    snapshot_coursework_sha256_v140,
)
from core.safe_tempdir_v143 import SafeDetachedTempDir


class TestATSVv140DeadlineSoak(unittest.TestCase):
    def test_01_compute_deadline_stop_at_same_day_and_next_day(self) -> None:
        dt_early = datetime.datetime(2026, 12, 11, 2, 25, 0)
        ep1, loc1 = compute_deadline_epoch_v140(stop_at_hhmm="09:50", now_dt=dt_early)
        self.assertIsNotNone(ep1)
        self.assertEqual(loc1, "2026-12-11 09:50:00")

        dt_late = datetime.datetime(2026, 12, 11, 23, 15, 0)
        ep2, loc2 = compute_deadline_epoch_v140(stop_at_hhmm="09:50", now_dt=dt_late)
        self.assertIsNotNone(ep2)
        self.assertEqual(loc2, "2026-12-12 09:50:00")

    def test_02_six_legacy_profiles_isolated_from_0662_coursework(self) -> None:
        self.assertEqual(len(LEGACY_PROFILES_V140), 6)
        for p in LEGACY_PROFILES_V140:
            self.assertTrue(p["assignment_id"].startswith("LEGACY_HW"))
            self.assertNotIn("0662", p["assignment_id"])

    def test_03_twelve_chaos_probes_registered(self) -> None:
        self.assertEqual(len(CHAOS_PROBES_V140), 12)
        self.assertIn("utdf_csv_injection_bom", CHAOS_PROBES_V140)
        self.assertIn("vissim_corrupt_and_gap_seeds", CHAOS_PROBES_V140)
        self.assertIn("docx_adversarial_corpus", CHAOS_PROBES_V140)
        self.assertIn("arcgis_device_prefix_and_dual_corrupt_ledger", CHAOS_PROBES_V140)

    def test_04_coursework_sha256_snapshot_and_zero_drift_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "verified_data").mkdir()
            (root / "verified_data" / "test.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            (root / "0662-DemoStudent-VISSIM-Report.docx").write_bytes(b"fake")
            s1 = snapshot_coursework_sha256_v140(root)
            s2 = snapshot_coursework_sha256_v140(root)
            d_clean = diff_coursework_snapshots_v140(s1, s2)
            self.assertTrue(d_clean["zero_drift"])
            self.assertEqual(d_clean["pre_files"], 2)

            (root / "verified_data" / "test.csv").write_text("modified\n", encoding="utf-8")
            s3 = snapshot_coursework_sha256_v140(root)
            d_dirty = diff_coursework_snapshots_v140(s1, s3)
            self.assertFalse(d_dirty["zero_drift"])
            self.assertEqual(d_dirty["changed"], ["verified_data/test.csv"])

    def test_05_auto_morning_report_md_and_status_json_generated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            st = root / "st.json"
            md = root / "morning.md"
            ckp = root / "ckp.jsonl"
            res = run_deadline_daemon_v140(
                stop_at_hhmm="",
                max_minutes=0.0,
                cycles=3,
                sleep_s=0.0,
                sandbox_dir=root / "sb",
                checkpoint_jsonl=ckp,
                status_json=st,
                report_md=md,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["total_cycles"], 3)
            self.assertEqual(res["total_software_runs_passed"], 72)
            self.assertTrue(st.exists())
            self.assertTrue(md.exists())
            md_txt = md.read_text(encoding="utf-8")
            self.assertIn("ATSV v1.40", md_txt)
            self.assertIn("72 遍", md_txt)

    def test_06_time_cap_runs_until_deadline_reached(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = run_deadline_daemon_v140(
                stop_at_hhmm="",
                # v1.43：2.4 s → 5.0 s。同 v138 test_01，单轮真实耗时 3.5-4.0 s，
                # 2.4 s 窗口在并发回归下只能跑完 1 轮，属阈值过紧。
                max_minutes=0.083,
                cycles=0,
                sleep_s=0.1,
                sandbox_dir=root / "sb",
                checkpoint_jsonl=root / "ckp.jsonl",
                status_json=root / "st.json",
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["stopped_reason"], "deadline_reached")
            self.assertGreaterEqual(res["total_cycles"], 2)

    def test_07_detach_with_25s_load_resilient_budget_and_graceful_stop(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        daemon_py = repo / "chaos" / "deadline_overnight_daemon_v140.py"
        # v1.43：分离进程退出后 soak.log 已被替换/删除，`tempfile.TemporaryDirectory` 的
        # onerror 会拿一个**文件路径**再进 _rmtree，直接抛 NotADirectoryError: [WinError 267]。
        # 换 SafeDetachedTempDir：清理只返回布尔、不抛。
        with SafeDetachedTempDir() as tmp:
            root = Path(tmp)
            st, md, ckp = root / "st.json", root / "m.md", root / "ckp.jsonl"
            stop_f, pid_f, log_f = root / "soak.stop", root / "soak.pid", root / "soak.log"
            proc = subprocess.run(
                [
                    sys.executable, str(daemon_py), "--detach",
                    "--stop-at", "", "--max-minutes", "5", "--cycles", "0", "--sleep-s", "0.3",
                    "--sandbox-dir", str(root / "sb"), "--checkpoint-jsonl", str(ckp),
                    "--status-json", str(st), "--report-md", str(md),
                    "--pid-file", str(pid_f), "--stop-file", str(stop_f), "--log-file", str(log_f),
                ],
                cwd=str(repo), capture_output=True, text=True, timeout=25,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            deadline = time.time() + 25.0
            seen = False
            while time.time() < deadline:
                if st.exists():
                    try:
                        if json.loads(st.read_text(encoding="utf-8")).get("total_cycles", 0) >= 1:
                            seen = True
                            break
                    except Exception:
                        pass
                time.sleep(0.15)
            self.assertTrue(seen, "Detached daemon did not complete Cycle 1 within 25s")

            stop_f.write_text("stop\n", encoding="utf-8")
            deadline2 = time.time() + 25.0
            done = False
            while time.time() < deadline2:
                if st.exists():
                    try:
                        if json.loads(st.read_text(encoding="utf-8")).get("state") == "finished":
                            done = True
                            break
                    except Exception:
                        pass
                time.sleep(0.15)
            self.assertTrue(done, "Detached daemon did not finish within 25s after stop_file")
            self.assertTrue(md.exists())

    def test_08_all_v140_scripts_pure_ascii(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        checked = 0
        for ext in ("*.cmd", "*.ps1"):
            for p in repo.glob(ext):
                if "_v140" not in p.name:
                    continue
                checked += 1
                self.assertEqual([b for b in p.read_bytes() if b >= 128], [], p.name)
        self.assertGreaterEqual(checked, 4)


if __name__ == "__main__":
    unittest.main()
