# -*- coding: utf-8 -*-
"""
ATSV v1.38 Detached Overnight Daemon Unit Tests (6 tests, Python 3.8.10 compatible).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from chaos.overnight_daemon_v138 import run_daemon_loop_v138
from core.safe_tempdir_v143 import SafeDetachedTempDir


class TestATSVv138OvernightDaemon(unittest.TestCase):
    def test_01_cycles_zero_respects_max_minutes_not_premature_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t0 = time.time()
            res = run_daemon_loop_v138(
                # v1.43：窗口由 3.0 s 放宽到 5.0 s。v1.42 实测单轮真实耗时 3.5-4.0 s，
                # 3 s 窗口在整仓并发跑测时轮询挤占下只能跑完 1 轮，属阈值过紧而非守护逻辑缺陷。
                max_minutes=0.083,  # 5 seconds
                cycles=0,
                sleep_s=0.2,
                sandbox_dir=root / "sb",
                checkpoint_jsonl=root / "p.jsonl",
                status_json=root / "status.json",
                pid_file=root / "soak.pid",
                stop_file=root / "soak.stop",
            )
            elapsed = time.time() - t0
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["stopped_reason"], "max_minutes_reached")
            self.assertGreaterEqual(elapsed, 4.6)
            self.assertGreaterEqual(res["total_cycles"], 2)
            self.assertFalse((root / "soak.pid").exists())

    def test_02_graceful_stop_file_terminates_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stop_f = root / "soak.stop"
            # Pre-create stop file is cleared on start; test stop via cycles=1
            res = run_daemon_loop_v138(
                max_minutes=10.0,
                cycles=1,
                sleep_s=0.0,
                sandbox_dir=root / "sb",
                checkpoint_jsonl=root / "p.jsonl",
                status_json=root / "status.json",
                stop_file=stop_f,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["total_cycles"], 1)
            self.assertEqual(res["stopped_reason"], "max_cycles_reached")

    def test_03_checkpoint_jsonl_and_status_json_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckp = root / "p.jsonl"
            st = root / "status.json"
            res = run_daemon_loop_v138(
                max_minutes=0.0,
                cycles=2,
                sleep_s=0.0,
                sandbox_dir=root / "sb",
                checkpoint_jsonl=ckp,
                status_json=st,
            )
            self.assertTrue(res["ok"])
            lines = [json.loads(ln) for ln in ckp.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2)
            self.assertIn("mem_peak_mb", lines[-1])
            self.assertIn("chaos", lines[-1])
            status_obj = json.loads(st.read_text(encoding="utf-8"))
            self.assertEqual(status_obj["state"], "finished")
            self.assertEqual(status_obj["total_cycles"], 2)

    def test_04_detach_spawns_background_process_and_stops_via_stop_file(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        daemon_py = repo / "chaos" / "overnight_daemon_v138.py"
        # v1.43：换成 SafeDetachedTempDir。分离进程仍在往目录里写 status.json 时，
        # `tempfile.TemporaryDirectory.__exit__` 会抛 NotADirectoryError: [WinError 267]，
        # 在整仓回归里表现为 teardown ERROR（用例本身是过的）。
        with SafeDetachedTempDir() as tmp:
            root = Path(tmp)
            st = root / "status.json"
            ckp = root / "p.jsonl"
            stop_f = root / "soak.stop"
            pid_f = root / "soak.pid"
            log_f = root / "daemon.log"
            proc = subprocess.run(
                [
                    sys.executable, str(daemon_py),
                    "--detach",
                    "--max-minutes", "5",
                    "--cycles", "0",
                    "--sleep-s", "0.5",
                    "--sandbox-dir", str(root / "sb"),
                    "--checkpoint-jsonl", str(ckp),
                    "--status-json", str(st),
                    "--pid-file", str(pid_f),
                    "--stop-file", str(stop_f),
                    "--log-file", str(log_f),
                ],
                cwd=str(repo),
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            info = json.loads(proc.stdout)
            self.assertTrue(info["detached"])
            self.assertGreater(info["pid"], 0)

            # Wait up to 8 seconds for Cycle 1 to appear in status.json
            deadline = time.time() + 8.0
            seen_cycle1 = False
            while time.time() < deadline:
                if st.exists():
                    try:
                        obj = json.loads(st.read_text(encoding="utf-8"))
                        if obj.get("total_cycles", 0) >= 1:
                            seen_cycle1 = True
                            break
                    except Exception:
                        pass
                time.sleep(0.2)
            self.assertTrue(seen_cycle1, "Detached daemon did not complete Cycle 1 in time")

            # Signal graceful stop and verify it finishes cleanly
            stop_f.write_text("stop\n", encoding="utf-8")
            deadline2 = time.time() + 8.0
            finished = False
            while time.time() < deadline2:
                if st.exists():
                    try:
                        obj = json.loads(st.read_text(encoding="utf-8"))
                        if obj.get("state") == "finished":
                            finished = True
                            break
                    except Exception:
                        pass
                time.sleep(0.2)
            self.assertTrue(finished, "Detached daemon did not stop cleanly after stop_file")

    def test_05_all_v138_scripts_pure_ascii(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        checked = 0
        for ext in ("*.cmd", "*.ps1"):
            for p in repo.glob(ext):
                if "_v138" not in p.name:
                    continue
                checked += 1
                raw = p.read_bytes()
                non_ascii = [b for b in raw if b >= 128]
                self.assertEqual(non_ascii, [], "Non-ASCII in %s" % p.name)
        self.assertGreaterEqual(checked, 4)

    def test_06_memory_tracking_non_negative_and_bounded_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sb = root / "sb"
            res = run_daemon_loop_v138(max_minutes=0.0, cycles=2, sleep_s=0.0, sandbox_dir=sb)
            self.assertTrue(res["ok"])
            self.assertGreaterEqual(res["mem_peak_mb"], 0.0)
            self.assertEqual(list(sb.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
