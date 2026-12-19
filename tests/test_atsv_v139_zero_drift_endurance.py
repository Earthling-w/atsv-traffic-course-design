# -*- coding: utf-8 -*-
"""
ATSV v1.39 Zero-Drift & Endurance Regression Suite (8 tests, Python 3.8.10 compatible).
"""
from __future__ import annotations

import gc
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from adapters.synchro_adapter.synchro_v139_endurance import (
    _atomic_replace_with_retry,
    get_active_lock_count_v139,
    write_utdf_atomic_v139,
)
from adapters.transcad_adapter.transcad_v139_endurance import (
    clean_corridor_key_v139,
    match_corridors_v139,
    strip_nested_parens_stack_v139,
)
from chaos.endurance_daemon_v139 import (
    _make_utdf,
    run_concurrency_torture_v139,
    run_endurance_loop_v139,
)
from mcp.atsv_mcp_server_v139 import ATSVMCPServerV139
from core.safe_tempdir_v143 import SafeDetachedTempDir


class TestATSVv139ZeroDriftEndurance(unittest.TestCase):
    def test_01_i02a_stack_paren_stripper_20_100_500_levels(self) -> None:
        for depth in (20, 100, 500):
            s = "Legacy Ave." + (" (L" * depth) + (")" * depth)
            self.assertEqual(clean_corridor_key_v139(s), "legacy_ave")
            res = match_corridors_v139({s: 0.65}, {"legacy_ave": 0.64})
            self.assertTrue(res["ok"], res)
        cn = "Xifeng Rd." + ("（北段" * 25) + ("）" * 25)
        self.assertEqual(clean_corridor_key_v139(cn), "xifeng_rd")
        self.assertEqual(strip_nested_parens_stack_v139("A (B (C))) D"), "A  D")

    def test_02_i03_weakref_lock_registry_zero_leak_across_200_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(200):
                r = write_utdf_atomic_v139(_make_utdf("1", "路口_%d" % i), str(root / ("dir_%03d" % i)))
                self.assertTrue(r["ok"])
            gc.collect()
            self.assertEqual(get_active_lock_count_v139(), 0)

    def test_03_i02b_transient_replace_retry_and_32round_4thread_concurrency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "tmp.csv"
            dst = root / "dst.csv"
            src.write_text("ok", encoding="utf-8")
            dst.write_text("old", encoding="utf-8")

            calls = {"n": 0}
            real_replace = os.replace

            def flaky_replace(a: str, b: str) -> None:
                calls["n"] += 1
                if calls["n"] <= 3:
                    raise PermissionError("Simulated transient WinError 32 sharing violation")
                real_replace(a, b)

            with mock.patch("os.replace", side_effect=flaky_replace):
                _atomic_replace_with_retry(src, dst, max_retries=6)
            self.assertEqual(calls["n"], 4)
            self.assertEqual(dst.read_text(encoding="utf-8"), "ok")

            conc = run_concurrency_torture_v139(root, rounds=32, threads=4)
            self.assertTrue(conc["ok"], conc)
            self.assertEqual(conc["mixed_rounds"], 0)
            self.assertEqual(conc["error_rounds"], 0)

    def test_04_i02b_readonly_and_subdir_fail_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "utdf"
            (tdir / "TIMING.csv").mkdir(parents=True)
            r_dir = write_utdf_atomic_v139(_make_utdf("1"), str(tdir))
            self.assertEqual(r_dir["error_code"], "ATSV-SYN-TARGET-NOT-FILE")

            tdir2 = Path(tmp) / "utdf_ro"
            self.assertTrue(write_utdf_atomic_v139(_make_utdf("1"), str(tdir2))["ok"])
            ro = tdir2 / "LAYOUT.csv"
            os.chmod(str(ro), stat.S_IREAD)
            try:
                r_ro = write_utdf_atomic_v139(_make_utdf("2"), str(tdir2))
                self.assertFalse(r_ro["ok"])
                self.assertEqual(r_ro["error_code"], "ATSV-SYN-WRITE-FAILED")
            finally:
                os.chmod(str(ro), stat.S_IREAD | stat.S_IWRITE)

    def test_05_mcp_v139_wires_endurance_and_strict_json(self) -> None:
        mcp = ATSVMCPServerV139()
        nested = "Legacy Ave." + (" (L" * 30) + (")" * 30)
        raw = mcp.handle_json(json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "transcad_match_corridors", "arguments": {"transcad_links": {nested: 0.7}, "fw_links": {"legacy_ave": 0.7}}},
        }))
        obj = json.loads(raw)
        inner = json.loads(obj["result"]["content"][0]["text"])
        self.assertTrue(inner["ok"], inner)
        self.assertNotIn("NaN", raw)

    def test_06_daemon_v139_cycles_zero_and_zero_chaos_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = run_endurance_loop_v139(
                max_minutes=0.05,
                cycles=0,
                sleep_s=0.1,
                sandbox_dir=root / "sb",
                checkpoint_jsonl=root / "ckp.jsonl",
                status_json=root / "st.json",
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["failed_cycles"], 0)
            self.assertEqual(res["chaos_failed"], 0)
            self.assertEqual(res["max_active_utdf_locks"], 0)

    def test_07_daemon_v139_detach_and_graceful_stop(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        daemon_py = repo / "chaos" / "endurance_daemon_v139.py"
        # v1.43：同 v138 test_04，分离进程写盘与 TemporaryDirectory 清理竞争会抛
        # NotADirectoryError: [WinError 267]，改用 SafeDetachedTempDir（清理只返回布尔、不抛）。
        with SafeDetachedTempDir() as tmp:
            root = Path(tmp)
            st, ckp, stop_f, pid_f, log_f = root / "st.json", root / "ckp.jsonl", root / "soak.stop", root / "soak.pid", root / "soak.log"
            proc = subprocess.run(
                [
                    sys.executable, str(daemon_py), "--detach",
                    "--max-minutes", "5", "--cycles", "0", "--sleep-s", "0.3",
                    "--sandbox-dir", str(root / "sb"), "--checkpoint-jsonl", str(ckp),
                    "--status-json", str(st), "--pid-file", str(pid_f),
                    "--stop-file", str(stop_f), "--log-file", str(log_f),
                ],
                cwd=str(repo), capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            deadline = time.time() + 8.0
            seen = False
            while time.time() < deadline:
                if st.exists():
                    try:
                        if json.loads(st.read_text(encoding="utf-8")).get("total_cycles", 0) >= 1:
                            seen = True
                            break
                    except Exception:
                        pass
                time.sleep(0.2)
            self.assertTrue(seen)
            stop_f.write_text("stop\n", encoding="utf-8")
            deadline2 = time.time() + 8.0
            done = False
            while time.time() < deadline2:
                if st.exists():
                    try:
                        if json.loads(st.read_text(encoding="utf-8")).get("state") == "finished":
                            done = True
                            break
                    except Exception:
                        pass
                time.sleep(0.2)
            self.assertTrue(done)

    def test_08_all_v139_scripts_pure_ascii(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        checked = 0
        for ext in ("*.cmd", "*.ps1"):
            for p in repo.glob(ext):
                if "_v139" not in p.name:
                    continue
                checked += 1
                self.assertEqual([b for b in p.read_bytes() if b >= 128], [], p.name)
        self.assertGreaterEqual(checked, 4)


if __name__ == "__main__":
    unittest.main()
