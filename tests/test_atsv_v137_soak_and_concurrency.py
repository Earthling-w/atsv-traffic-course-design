# -*- coding: utf-8 -*-
"""
ATSV v1.37 Unit, Concurrency & Overnight Soak Regression Suite (10 tests, Python 3.8.10 compatible).
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from adapters.arcmap_adapter.arcgis_v137_soak_safe import split_arcgis_exports_v137
from adapters.synchro_adapter.synchro_v137_soak_safe import write_utdf_atomic_v137
from adapters.transcad_adapter.transcad_v137_soak_safe import match_corridors_v137
from adapters.vissim_adapter.vissim_v137_soak_safe import inspect_inpx_v137, verify_equal_demand_v137
from chaos.overnight_soak_6user_v137 import (
    LEGACY_ASSIGNMENT_PROFILES,
    _make_inpx,
    _make_png,
    _make_utdf,
    run_concurrency_torture_v137,
    run_overnight_soak_v137,
)
from core.coursework_isolation_guard_v137 import (
    assert_sandbox_writable_v137,
    is_protected_coursework_path_v137,
)
from core.hygiene_gates_v137 import scan_py38_v137, scan_shell_ascii_v137
from mcp.atsv_mcp_server_v137 import ATSVMCPServerV137


class TestATSVv137SoakAndConcurrency(unittest.TestCase):
    def test_01_q01_arcgis_readonly_target_structured_error_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, pub, ev = root / "src", root / "pub", root / "ev"
            _make_png(src / "a_map.png", 2400, 1800, 300)
            _make_png(src / "b_map.png", 2400, 1800, 300)
            r1 = split_arcgis_exports_v137(str(src), str(pub), str(ev))
            self.assertTrue(r1["ok"], r1)
            ro = pub / "b_map.png"
            os.chmod(str(ro), stat.S_IREAD)
            try:
                r2 = split_arcgis_exports_v137(str(src), str(pub), str(ev))
                self.assertFalse(r2["ok"])
                self.assertEqual(r2["error_code"], "ATSV-ARC-TARGET-READONLY")
                self.assertTrue(r2.get("rolled_back"))
            finally:
                os.chmod(str(ro), stat.S_IREAD | stat.S_IWRITE)

    def test_02_q02_nan_inf_rejected_in_transcad_and_vissim(self) -> None:
        self.assertEqual(match_corridors_v137({"A": float("nan")}, {"a": 0.5})["error_code"], "ATSV-TC-NONFINITE")
        self.assertEqual(match_corridors_v137({"A": float("inf")}, {"a": 0.5})["error_code"], "ATSV-TC-NONFINITE")
        self.assertEqual(match_corridors_v137({"A": 1e308}, {"a": 1e308})["error_code"], "ATSV-TC-NONFINITE")
        with tempfile.TemporaryDirectory() as tmp:
            p1, p2 = Path(tmp) / "nan.inpx", Path(tmp) / "inf.inpx"
            _make_inpx(p1, "1 0", "nan")
            _make_inpx(p2, "1 0", "1e308")
            self.assertEqual(inspect_inpx_v137(str(p1))["error_code"], "ATSV-VIS-NONFINITE-VOLUME")
            self.assertEqual(inspect_inpx_v137(str(p2))["error_code"], "ATSV-VIS-NONFINITE-VOLUME")
            self.assertEqual(verify_equal_demand_v137(str(p1), str(p2))["error_code"], "ATSV-VIS-NONFINITE-VOLUME")

    def test_03_q03_utdf_24round_4thread_concurrency_zero_mixing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = run_concurrency_torture_v137(Path(tmp), rounds=24, threads=4)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["mixed_rounds"], 0)
            self.assertEqual(res["error_rounds"], 0)

    def test_04_q04_utdf_utf8_bom_and_encoding_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "utdf_bom"
            res = write_utdf_atomic_v137(_make_utdf("1", "历史作业中文路口"), str(tdir))
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["encoding"], "utf-8-sig")
            self.assertTrue(res["has_bom"])
            raw = (tdir / "LAYOUT.csv").read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            self.assertIn("历史作业中文路口", raw.decode("utf-8-sig"))

    def test_05_coursework_isolation_guard_blocks_current_assignment_writes(self) -> None:
        self.assertTrue(is_protected_coursework_path_v137("/tmp/0662-DemoStudent-VISSIM-Report-v131.docx")["protected"])
        self.assertTrue(is_protected_coursework_path_v137("/tmp/verified_data/All_Scenarios.csv")["protected"])
        self.assertTrue(is_protected_coursework_path_v137("/tmp/05_archive_runs/unittest_smoke")["protected"])
        with tempfile.TemporaryDirectory() as tmp:
            sroot = Path(tmp) / "soak_sandbox"
            sroot.mkdir()
            self.assertTrue(assert_sandbox_writable_v137(str(sroot / "cycle_001"), str(sroot))["ok"])
            self.assertEqual(
                assert_sandbox_writable_v137(str(Path(tmp) / "outside_dir"), str(sroot))["error_code"],
                "ATSV-ISO-OUTSIDE-SANDBOX",
            )

    def test_06_hygiene_exclude_prefixes_and_py38_ascii_gates(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        py_res = scan_py38_v137(str(repo), suffix_filter="_v137")
        self.assertTrue(py_res["ok"], py_res)
        self.assertGreater(py_res["scanned_files"], 0)

        sh_res = scan_shell_ascii_v137(str(repo))
        self.assertTrue(sh_res["ok"], sh_res)
        self.assertGreater(sh_res["scanned_total"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.cmd").write_text("@echo off\n", encoding="utf-8")
            (root / "output" / "tmp_fixture").mkdir(parents=True)
            (root / "output" / "tmp_fixture" / "bad.ps1").write_text("# 中文夹具\n", encoding="utf-8")
            self.assertFalse(scan_shell_ascii_v137(str(root))["ok"])
            self.assertTrue(scan_shell_ascii_v137(str(root), exclude_prefixes=["output/tmp_fixture"])["ok"])

    def test_07_mcp_v137_strict_json_allow_nan_false(self) -> None:
        mcp = ATSVMCPServerV137()
        raw = mcp.handle_json(json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "transcad_match_corridors", "arguments": {"transcad_links": {"A": 0.5}, "fw_links": {"a": 0.5}, "max_mae": 0.15}},
        }))
        parsed = json.loads(raw)
        self.assertIn("result", parsed)
        self.assertNotIn("NaN", raw)
        # Reject unknown param
        bad = json.loads(mcp.handle_json(json.dumps({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "transcad_match_corridors", "arguments": {"transcad_links": {"A": 0.5}, "fw_links": {"a": 0.5}, "bogus": 1}},
        })))
        self.assertEqual(bad["error"]["code"], -32602)

    def test_08_legacy_fixture_profiles_isolated_from_current_coursework(self) -> None:
        self.assertGreaterEqual(len(LEGACY_ASSIGNMENT_PROFILES), 3)
        for prof in LEGACY_ASSIGNMENT_PROFILES:
            self.assertTrue(prof["assignment_id"].startswith("LEGACY_HW"))
            self.assertNotIn("0662", prof["assignment_id"])

    def test_09_overnight_soak_engine_2_cycles_48_runs_with_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sroot = Path(tmp) / "soak_box"
            ckp = Path(tmp) / "soak_progress.jsonl"
            res = run_overnight_soak_v137(cycles=2, sandbox_root=sroot, checkpoint_jsonl=ckp)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["total_cycles"], 2)
            self.assertEqual(res["passed_cycles"], 2)
            self.assertEqual(res["total_software_runs_passed"], 48)
            lines = [ln for ln in ckp.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2)
            # Bounded disk: cycle_001 and cycle_002 cleaned up
            self.assertEqual(list(sroot.iterdir()), [])

    def test_10_six_persona_24_runs_single_cycle_pass(self) -> None:
        res = run_overnight_soak_v137(cycles=1)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["total_software_runs_passed"], 24)


if __name__ == "__main__":
    unittest.main()
