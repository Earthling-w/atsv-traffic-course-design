# -*- coding: utf-8 -*-
from __future__ import annotations


import os
import ast
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))


from docx import Document
from docx.oxml.ns import qn

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.synchro_adapter.synchro_wrapper import Synchro11Wrapper
from adapters.vissim_adapter.vissim_zero_com_wrapper import (
    parse_vissim_sqlite_results,
    patch_inpx_seed_and_period,
    validate_inpx_student_limits,
)
from bridge.gis_to_tcad import prepare_gis_for_transcad
from bridge.tcad_to_utdf import build_utdf_volume_csv
from bridge.vissim_to_gis import evaluate_geh_batch, parse_vissim_att_file
from core.config_loader import load_env_paths
from core.desktop_guard import BaseDesktopDriver, assert_whitelisted
from core.filename_sanitizer import scan_directory_for_corrupted_files, validate_dbf_field_names
from mcp.atsv_mcp_server import handle_jsonrpc_request
from orchestrator.run_atsv_pipeline import run_pipeline


class TestATSVOfflineSuite(unittest.TestCase):
    def test_01_env_paths_and_whitelist(self) -> None:
        env = load_env_paths()
        self.assertIn("ArcGISpython27", env["arcpy_py27_exe"])
        self.assertEqual(env["vissim_mode"], "zero_com_student_gui")
        self.assertEqual(assert_whitelisted("Vissim260.exe"), "vissim260.exe")
        with self.assertRaises(PermissionError):
            BaseDesktopDriver("Trae.exe")
        with self.assertRaises(PermissionError):
            BaseDesktopDriver("chrome.exe")

    def test_02_corrupted_ufffd_filename_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / ("bad_" + "\ufffd" * 4 + ".shp")
            bad.write_text("x", encoding="utf-8")
            scan = scan_directory_for_corrupted_files(Path(td))
            self.assertEqual(scan["corrupted_count"], 1)
            with self.assertRaises(ValueError):
                prepare_gis_for_transcad(Path(td), ["LINK_ID"])

    def test_03_dbf_10char_field_validation(self) -> None:
        ok = validate_dbf_field_names(["TAZ_ID", "LINK_ID", "DELAY_S"])
        self.assertTrue(ok["valid"])
        bad = validate_dbf_field_names(["VERY_LONG_FIELD_NAME"])
        self.assertFalse(bad["valid"])

    def test_04_synchro_simtraffic_submode_cmd(self) -> None:
        w = Synchro11Wrapper()
        cmd = w.build_simtraffic_cmd(LEGACY_ROOT / "Synchro" / "raw_utdf" / "exp1_base.syn")
        self.assertEqual(cmd[1], "SimTraffic")
        self.assertTrue(cmd[0].endswith("Synchro11.exe"))

    def test_05_vissim_student_limits_and_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "base.inpx"
            src.write_text('<network><simulation simPeriod="600" randSeed="42"/></network>', encoding="utf-8")
            val = validate_inpx_student_limits(src, max_sim_sec=600)
            self.assertTrue(val["valid"])

            over = Path(td) / "over.inpx"
            over.write_text('<network><simulation simPeriod="3600" randSeed="42"/></network>', encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_inpx_student_limits(over, max_sim_sec=600)

            patched = patch_inpx_seed_and_period(src, Path(td) / "seed43.inpx", rand_seed=43, sim_period=600)
            self.assertEqual(validate_inpx_student_limits(patched)["rand_seed"], 43)

            db = Path(td) / "run1.db"
            conn = sqlite3.connect(str(db))
            conn.execute("CREATE TABLE NODE_EVAL (ID INT, DELAY REAL)")
            conn.execute("INSERT INTO NODE_EVAL VALUES (1, 28.5)")
            conn.commit()
            conn.close()
            summary = parse_vissim_sqlite_results(db)
            self.assertEqual(summary["row_counts"]["NODE_EVAL"], 1)

    def test_06_vissim_att_parser_and_geh(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            att = Path(td) / "node.att"
            att.write_text(
                "$VISION\n* comment\n$NODE:NO;VEHDELAY(ALL);QLEN(ALL)\n101;31.4;42.5\n102;27.8;36.2\n",
                encoding="utf-8",
            )
            df = parse_vissim_att_file(att)
            self.assertEqual(len(df), 2)
            self.assertIn("NO", df.columns)

        geh = evaluate_geh_batch([
            {"link_id": "L1", "tcad_vol": 1000, "vissim_vol": 985},
            {"link_id": "L2", "tcad_vol": 800, "vissim_vol": 810},
        ])
        self.assertTrue(geh["meets_85pct_standard"])

    def test_07_utdf_csv_builder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = build_utdf_volume_csv([{"INTID": 101, "NBT": 600, "SBT": 550}], Path(td) / "vol.csv")
            txt = out.read_text(encoding="utf-8")
            self.assertIn("[Volume]", txt)
            self.assertIn("RECORDNAME,INTID,NBL", txt)

    def test_08_mcp_jsonrpc_handshake_and_v100_tools(self) -> None:
        init_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        # v1.00 课设套件将 MCP 服务统一命名为 atsv-coursedesign-v1.00-mcp
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "atsv-coursedesign-v1.00-mcp")
        list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        # v1.00 暴露 16 个原子工具（新增 gemini_job_status 与 6 维课设探针工具）
        self.assertEqual(len(list_resp["result"]["tools"]), 16)

    def test_09_python38_and_py27_syntax_compat(self) -> None:
        for py_file in KIT_ROOT.rglob("*.py"):
            if "vendor_imported" in py_file.parts:
                continue
            src = py_file.read_text(encoding="utf-8")
            if py_file.name == "arcpy_worker_py27.py":
                # Ensure no Python 3 f-strings or annotations in Py2.7 worker
                self.assertNotIn("from __future__ import annotations", src)
                self.assertNotIn('f"', src)
                continue
            tree = ast.parse(src, filename=str(py_file))
            # Verify no Python 3.10+ Match statements
            for node in ast.walk(tree):
                self.assertNotEqual(type(node).__name__, "Match", "Found Py3.10+ match in %s" % py_file)

    def test_10_end_to_end_smoke_offline_and_three_line_docx(self) -> None:
        res = run_pipeline(mode="smoke_offline", run_id="unittest_smoke")
        self.assertEqual(res["status"], "COMPLETED")
        docx_info = res["outputs"]["docx"]
        self.assertTrue(docx_info["under_limit"])
        self.assertLess(docx_info["size_mb"], 4.4)

        doc = Document(docx_info["out_docx"])
        self.assertGreaterEqual(len(doc.tables), 2)
        # Verify white background (#FFFFFF) and three-line top border (sz=12) on header cell
        c0 = doc.tables[0].rows[0].cells[0]
        tc_pr = c0._tc.tcPr
        shd = tc_pr.find(qn("w:shd"))
        self.assertEqual(shd.get(qn("w:fill")), "FFFFFF")
        borders = tc_pr.find(qn("w:tcBorders"))
        self.assertEqual(borders.find(qn("w:top")).get(qn("w:sz")), "12")
        self.assertEqual(borders.find(qn("w:bottom")).get(qn("w:sz")), "6")
        self.assertEqual(borders.find(qn("w:left")).get(qn("w:val")), "none")


if __name__ == "__main__":
    unittest.main()
