# -*- coding: utf-8 -*-
"""
ATSV v1.36 Unit & Destructive Regression Suite (10 tests, Python 3.8.10 compatible).
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from adapters.arcmap_adapter.arcgis_v136_precision import (
    paths_overlap_v136,
    split_arcgis_exports_v136,
)
from adapters.synchro_adapter.synchro_v136_precision import write_utdf_atomic_v136
from adapters.transcad_adapter.transcad_v136_precision import (
    clean_corridor_key_v136,
    match_corridors_v136,
)
from adapters.vissim_adapter.vissim_v136_precision import (
    inspect_inpx_v136,
    verify_equal_demand_v136,
    verify_vissim_seeds_v136,
)
from chaos.six_persona_uat_v136 import (
    _make_inpx,
    _make_png,
    _make_seed_db,
    _make_utdf_tables,
    _make_valid_docx,
    run_six_persona_uat_v136,
)
from core.hygiene_gates_v136 import (
    gate_docx_v136,
    is_section_heading_v136,
    scan_py38_v136,
    scan_shell_ascii_v136,
)
from mcp.atsv_mcp_server_v136 import ATSVMCPServerV136


class TestATSVv136ZeroLeakAnd6User(unittest.TestCase):
    def test_01_p01_numeric_measure_not_heading_and_p10_header_page(self) -> None:
        self.assertFalse(is_section_heading_v136("1.5倍载客率提升"))
        self.assertFalse(is_section_heading_v136("2.5 s 延误下降 35.78%"))
        self.assertFalse(is_section_heading_v136("3.0% 的增长率"))
        self.assertFalse(is_section_heading_v136("2026.12.09 外业调查"))
        self.assertTrue(is_section_heading_v136("3.2 信号配时方法"))
        self.assertTrue(is_section_heading_v136("1.2.3 三级标题"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "hdr.docx"
            _make_valid_docx(p, page_in_header=True)
            res = gate_docx_v136(str(p))
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["page_field_location"], "header")

    def test_02_p02_docx_gate_no_bare_exception_on_dir_or_corrupt_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "fake.docx"
            d.mkdir()
            r1 = gate_docx_v136(str(d))
            self.assertFalse(r1["ok"])
            self.assertEqual(r1["error_code"], "ATSV-DOCX-INVALID-OOXML")

            z = Path(tmp) / "truncated.docx"
            with zipfile.ZipFile(str(z), "w") as zf:
                zf.writestr("word/document.xml", "")
            r2 = gate_docx_v136(str(z))
            self.assertFalse(r2["ok"])
            self.assertEqual(r2["error_code"], "ATSV-DOCX-INVALID-OOXML")

    def test_03_p03_p04_arcgis_lost_ledger_cleanup_and_missing_source_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, pub, ev = root / "src", root / "pub", root / "ev"
            _make_png(src / "map1.png", 2400, 1800, 300)
            r1 = split_arcgis_exports_v136(str(src), str(pub), str(ev))
            self.assertTrue(r1["ok"])
            (pub / "handnote.txt").write_text("keep me", encoding="utf-8")
            for lf in (".atsv_managed_files.json", ".atsv_managed_files.bak.json"):
                if (pub / lf).exists():
                    (pub / lf).unlink()
            _make_png(src / "map1.png", 9000, 3000, 300)
            r2 = split_arcgis_exports_v136(str(src), str(pub), str(ev))
            self.assertFalse((pub / "map1.png").exists())
            self.assertTrue((pub / "handnote.txt").exists())
            self.assertIn("map1.png", r2["removed_stale"])

            r_miss = split_arcgis_exports_v136(str(root / "no_such_dir"), str(pub), str(ev))
            self.assertEqual(r_miss["error_code"], "ATSV-ARC-SOURCE-MISSING")

    def test_04_p06_p07_p12_empty_paths_never_pollute_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cwd_iso = root / "cwd_iso"
            cwd_iso.mkdir()
            src = root / "src"
            _make_png(src / "m.png", 2400, 1800, 300)
            old_cwd = os.getcwd()
            try:
                os.chdir(str(cwd_iso))
                self.assertEqual(
                    split_arcgis_exports_v136(str(src), "", str(root / "ev"))["error_code"],
                    "ATSV-ARC-EMPTY-PATH",
                )
                self.assertEqual(
                    split_arcgis_exports_v136("", str(root / "pub"), str(root / "ev"))["error_code"],
                    "ATSV-ARC-EMPTY-PATH",
                )
                self.assertEqual(
                    write_utdf_atomic_v136(_make_utdf_tables(), "")["error_code"],
                    "ATSV-SYN-EMPTY-TARGET",
                )
                self.assertEqual(list(cwd_iso.iterdir()), [])
            finally:
                os.chdir(old_cwd)

    def test_05_p05_utdf_rejects_same_name_subdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "utdf"
            (tdir / "TIMING.csv").mkdir(parents=True)
            res = write_utdf_atomic_v136(_make_utdf_tables(), str(tdir))
            self.assertFalse(res["ok"])
            self.assertEqual(res["error_code"], "ATSV-SYN-TARGET-NOT-FILE")
            self.assertEqual(list((tdir / "TIMING.csv").iterdir()), [])

    def test_06_p09_windows_device_prefix_overlap_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            _make_png(src / "m.png", 2400, 1800, 300)
            dev_path = "\\\\?\\" + str(src)
            self.assertTrue(paths_overlap_v136(str(src), dev_path))
            res = split_arcgis_exports_v136(str(src), dev_path, str(Path(tmp) / "ev"))
            self.assertFalse(res["ok"])
            self.assertEqual(res["error_code"], "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE")

    def test_07_p08_raw_denominator_and_nested_parens(self) -> None:
        self.assertEqual(clean_corridor_key_v136("Xifeng Rd. (North (old))"), "xifeng_rd")
        res = match_corridors_v136(
            {"A (N)": 0.5, "A (S)": 0.5, "B": 0.6, "Missing": 0.7},
            {"a": 0.5, "b": 0.6},
            aliases={"A (N)": "a", "A (S)": "a"},
            min_coverage=0.80,
        )
        self.assertEqual(res["raw_corridor_count"], 4)
        self.assertEqual(res["coverage_ratio_raw"], 0.75)
        self.assertEqual(res["grouped_corridor_count"], 3)
        self.assertAlmostEqual(res["coverage_ratio_grouped"], 0.6667, places=3)
        self.assertFalse(res["corridor_coverage_ok"])
        self.assertIn("a", res["merge_map"])

    def test_08_vissim_bool_seed_and_non_numeric_timeint_and_mcp_unknown_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sdir = root / "seeds"
            _make_seed_db(sdir / "1.db")
            self.assertEqual(
                verify_vissim_seeds_v136(str(sdir), expected_seeds=True)["error_code"],
                "ATSV-VIS-SEED-EXPECTATION-INVALID",
            )
            p1, p2 = root / "a.inpx", root / "b.inpx"
            _make_inpx(p1, "a b", 100.0)
            _make_inpx(p2, "x y", 100.0)
            self.assertEqual(inspect_inpx_v136(str(p1))["error_code"], "ATSV-VIS-INVALID-TIMEINT")
            self.assertEqual(verify_equal_demand_v136(str(p1), str(p2))["error_code"], "ATSV-VIS-INVALID-TIMEINT")

            mcp = ATSVMCPServerV136()
            resp = json.loads(mcp.handle_json(json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "vissim_verify_seeds", "arguments": {"results_dir": str(sdir), "extra_typo": 5}},
            })))
            self.assertEqual(resp["error"]["code"], -32602)

    def test_09_p11_shell_ascii_and_py38_gates_nonempty(self) -> None:
        repo = Path(__file__).resolve().parent.parent
        py_res = scan_py38_v136(str(repo), suffix_filter="_v136")
        self.assertTrue(py_res["ok"], py_res)
        self.assertGreater(py_res["scanned_files"], 0)

        sh_res = scan_shell_ascii_v136(str(repo))
        self.assertTrue(sh_res["ok"], sh_res)
        self.assertGreater(sh_res["scanned_total"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "mod.psm1").write_text("# 非ASCII模块\n", encoding="utf-8")
            bad = scan_shell_ascii_v136(tmp)
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["counts_by_ext"][".psm1"], 1)

    def test_10_six_persona_24_runs_uat_pass(self) -> None:
        res = run_six_persona_uat_v136()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["users_passed"], 6)
        self.assertEqual(res["software_runs_passed"], 24)


if __name__ == "__main__":
    unittest.main()
