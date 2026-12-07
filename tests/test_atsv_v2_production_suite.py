# -*- coding: utf-8 -*-
from __future__ import annotations

import ast
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.bridge_py3 import TRANSIENT_RC, inspect_shapefiles_pure_py3
from adapters.transcad_adapter.tcad_driver import solve_four_step_bpr_fallback, verify_exported_link_csv
from adapters.vissim_adapter.vissim_zero_com_wrapper import validate_inpx_student_limits
from bridge.vissim_to_gis import evaluate_geh_batch
from core.config_loader import load_env_paths
from core.desktop_guard import BaseDesktopDriver
from core.filename_sanitizer import scan_directory_for_corrupted_files
from mcp.atsv_mcp_server import handle_jsonrpc_request
from orchestrator.brief_parser_and_scaffolder import scaffold_project_from_brief
from orchestrator.register_trae_mcp import register_atsv_in_mcp_json
from orchestrator.run_atsv_pipeline import run_pipeline


class TestATSVv2ProductionSuite(unittest.TestCase):
    def test_01_locked_production_channels_and_whitelist(self) -> None:
        env = load_env_paths()
        self.assertEqual(env["transcad_preferred_channel"], "com")
        self.assertEqual(env["arcpy_preferred_mode"], "daemon")
        self.assertIn("Desktop10.8\\bin", env["arcgis_bin_dir"])
        self.assertIn(3221226505, TRANSIENT_RC)
        self.assertIn(3221225477, TRANSIENT_RC)
        with self.assertRaises(PermissionError):
            BaseDesktopDriver("Trae.exe")

    def test_02_pure_py3_shapefile_inspector(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # Minimal valid .shp header (100 bytes, shapeType=3 Polyline at offset 32)
            shp_hdr = bytearray(100)
            struct.pack_into("<i", shp_hdr, 32, 3)
            (d / "roads.shp").write_bytes(bytes(shp_hdr))
            # Minimal valid .dbf header (32 bytes + 1 field 'LINK_ID' + 0x0D terminator, 76 records)
            dbf = bytearray(32 + 32 + 1)
            struct.pack_into("<I", dbf, 4, 76)
            struct.pack_into("<H", dbf, 8, 65)
            dbf[32:39] = b"LINK_ID"
            dbf[64] = 0x0D
            (d / "roads.dbf").write_bytes(bytes(dbf))
            (d / "roads.prj").write_text('PROJCS["CGCS2000_3_Degree_GK_CM_114E"]', encoding="utf-8")

            res = inspect_shapefiles_pure_py3(str(d))
            self.assertEqual(res["layer_count"], 1)
            self.assertEqual(res["layers"][0]["shape_type"], "Polyline")
            self.assertEqual(res["layers"][0]["feature_count"], 76)
            self.assertEqual(res["layers"][0]["crs_name"], "CGCS2000_3_Degree_GK_CM_114E")
            self.assertTrue(res["layers"][0]["dbf_10char_ok"])

    def test_03_transcad_csv_garbage_detector_and_bpr_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good.csv"
            good.write_text("ID,CAP,LEN\n1,1800,1.2\n2,2000,0.8\n", encoding="utf-8")
            self.assertTrue(verify_exported_link_csv(good)["data_integrity_ok"])

            bad = Path(td) / "bad.csv"
            bad.write_text("ID,CAP,LEN\n1,3.1e31,1.2\n", encoding="utf-8")
            self.assertFalse(verify_exported_link_csv(bad)["data_integrity_ok"])

        fb = solve_four_step_bpr_fallback([1000, 1200], [1100, 1100], [[2, 10], [10, 2]])
        self.assertLess(fb["balance_error"], 0.005)
        self.assertEqual(fb["zones"], 2)

    def test_04_zero_human_trae_mcp_registration_with_backup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mcp_file = Path(td) / "mcp.json"
            mcp_file.write_text(json.dumps({"mcpServers": {"existing-github": {"command": "npx", "token": "keep_me"}}}), encoding="utf-8")
            res = register_atsv_in_mcp_json(target_mcp_json=mcp_file)
            self.assertEqual(res["status"], "added")
            self.assertTrue(Path(res["backup_path"]).exists())
            merged = json.loads(mcp_file.read_text(encoding="utf-8"))
            self.assertIn("existing-github", merged["mcpServers"])
            self.assertEqual(merged["mcpServers"]["existing-github"]["token"], "keep_me")
            self.assertIn("atsv-5in1-suite", merged["mcpServers"])

    def test_05_course_brief_auto_scaffolder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            brief = KIT_ROOT / "sandbox_tests" / "sample_course_brief.md"
            out = scaffold_project_from_brief(brief, Path(td) / "demo_auto")
            m = out["manifest"]
            self.assertEqual(m["crs_epsg"], 4547)
            self.assertEqual(m["simulation"]["vissim_period_sec"], 600)
            self.assertEqual(m["scenarios"][0]["cycle_sec"], 120)
            self.assertEqual(m["scenarios"][1]["cycle_sec"], 100)
            self.assertTrue(Path(out["manifest_path"]).exists())

    def test_06_mcp_v100_tools_and_syntax_checks(self) -> None:
        list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = [t["name"] for t in list_resp["result"]["tools"]]
        # v1.00 将工具数由 15 升级为 16（I01 异步任务状态 + I11 双别名）
        self.assertEqual(len(names), 16)
        self.assertIn("gemini_consult_doc", names)

        py27_src = (KIT_ROOT / "adapters" / "arcmap_adapter" / "arcpy_worker_py27.py").read_text(encoding="utf-8")
        self.assertIn('os.fdopen(sys.stdin.fileno(), "rb", 0)', py27_src)
        self.assertIn("os.write(out_fd", py27_src)
        self.assertNotIn("from __future__ import annotations", py27_src)

        for py_file in KIT_ROOT.rglob("*.py"):
            if py_file.name == "arcpy_worker_py27.py" or "vendor_imported" in py_file.parts:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                self.assertNotEqual(type(node).__name__, "Match")

    def test_07_vissim_student_guard_and_ufffd_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            over = Path(td) / "over.inpx"
            over.write_text('<network><simulation simPeriod="1800" randSeed="42"/></network>', encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_inpx_student_limits(over, max_sim_sec=600)

            bad_shp = Path(td) / ("x_" + "\ufffd" * 3 + ".shp")
            bad_shp.write_text("0", encoding="utf-8")
            self.assertEqual(scan_directory_for_corrupted_files(Path(td))["corrupted_count"], 1)

    def test_08_end_to_end_v2_pipeline_and_white_three_line_docx(self) -> None:
        res = run_pipeline(mode="smoke_offline", run_id="v2_unittest_smoke")
        self.assertEqual(res["status"], "COMPLETED")
        docx_info = res["outputs"]["docx"]
        self.assertTrue(docx_info["under_limit"])
        self.assertLess(docx_info["size_mb"], 4.4)
        doc = Document(docx_info["out_docx"])
        c0 = doc.tables[0].rows[0].cells[0]
        self.assertEqual(c0._tc.tcPr.find(qn("w:shd")).get(qn("w:fill")), "FFFFFF")
        self.assertEqual(c0._tc.tcPr.find(qn("w:tcBorders")).find(qn("w:top")).get(qn("w:sz")), "12")


    def test_09_gemini_rest_client_offline_and_mcp_dispatch(self) -> None:
        from unittest.mock import patch

        from bridge.gemini_api_client import ask_gemini_rest

        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "consult.md"
            doc.write_text("# 问题\n请给出方案。", encoding="utf-8")
            out = Path(td) / "reply.md"
            with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
                code, meta = ask_gemini_rest(doc.read_text(encoding="utf-8"), out)
            self.assertEqual(code, 12)
            self.assertEqual(meta["status"], "missing_api_key")
            self.assertFalse(out.exists())
            # v1.00 I01: gemini_consult_doc is async non-blocking; use out_path.
            resp = handle_jsonrpc_request({
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "gemini_consult_doc",
                           "arguments": {"doc_path": str(doc), "out_path": str(out)}},
            })
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertEqual(payload["status"], "accepted_async")
            self.assertTrue(payload["job_id"])
            self.assertEqual(payload["poll_tool"], "gemini_job_status")

    def test_11_gemini_rest_offline_opener_and_exit_codes(self) -> None:
        from bridge.gemini_api_client import _map_http_code_to_exit, ask_gemini_rest

        self.assertEqual(_map_http_code_to_exit(400), 11)
        self.assertEqual(_map_http_code_to_exit(401), 12)
        self.assertEqual(_map_http_code_to_exit(403), 12)
        self.assertEqual(_map_http_code_to_exit(429), 20)
        self.assertEqual(_map_http_code_to_exit(503), 10)

        class _FakeResp(object):
            def __init__(self, body):
                self._raw = json.dumps(body).encode("utf-8")

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def _opener_for(body):
            return lambda req, timeout=0: _FakeResp(body)

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "reply.md"
            ok_body = {"candidates": [{"finishReason": "STOP",
                                       "content": {"parts": [{"text": "结论"}]}}]}
            code, meta = ask_gemini_rest("问题", out, api_key="k",
                                         opener=_opener_for(ok_body))
            self.assertEqual((code, meta["verdict"]), (0, "ok"))
            self.assertEqual(out.read_text(encoding="utf-8"), "结论")
            self.assertTrue((Path(td) / "reply.meta.json").exists())

            trunc = {"candidates": [{"finishReason": "MAX_TOKENS",
                                     "content": {"parts": [{"text": "半篇"}]}}]}
            code, meta = ask_gemini_rest("问题", out, api_key="k",
                                         opener=_opener_for(trunc))
            # v1.00 I06: MAX_TOKENS uses dedicated exit code 16.
            self.assertEqual((code, meta["verdict"]), (16, "truncated"))

            safety = {"candidates": [{"finishReason": "SAFETY",
                                      "content": {"parts": []}}]}
            code, _ = ask_gemini_rest("问题", Path(td) / "s.md", api_key="k",
                                      opener=_opener_for(safety))
            self.assertEqual(code, 14)

            blocked = {"promptFeedback": {"blockReason": "SAFETY"}, "candidates": []}
            code, meta = ask_gemini_rest("问题", Path(td) / "b.md", api_key="k",
                                         opener=_opener_for(blocked))
            self.assertEqual((code, meta["block_reason"]), (14, "SAFETY"))


    def test_10_gemini_reply_classifier_and_run_state(self) -> None:
        import hashlib
        import importlib.util

        # sandbox_tests 无 __init__.py，用 spec 直接加载（模块级不得解析 argv）
        spec = importlib.util.spec_from_file_location(
            "gemini_submit_doc", KIT_ROOT / "sandbox_tests" / "gemini_submit_doc.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        classify_reply, RunState = mod.classify_reply, mod.RunState

        self.assertEqual(classify_reply("")["verdict"], "empty")
        self.assertEqual(classify_reply("抱歉，我无法协助完成该请求。")["verdict"], "refused")
        self.assertEqual(classify_reply("出现错误，请稍后重试。")["verdict"], "error")
        self.assertEqual(classify_reply("# 结论\n1. 使用 insert_text。")["verdict"], "ok")
        # 关键回归：正文中段引用“我无法协助”不得误判
        long_doc = "# 咨询\n" + "背景说明。" * 300 + "日志里出现：我无法协助。"
        self.assertEqual(classify_reply(long_doc)["verdict"], "ok")
        # 未闭合代码围栏 → 截断告警
        self.assertEqual(classify_reply("# 结论\n```python\nprint(1)\n")["verdict"], "truncated")

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "state.json"
            sha = hashlib.sha256(b"x").hexdigest()
            s = RunState(p, sha, 1, "r1").load(resume=True)
            s.set(stage="SENT", submitted=True, attempts=1)
            s2 = RunState(p, sha, 1, "r1").load(resume=True)
            self.assertTrue(s2.data["submitted"])
            self.assertEqual(s2.data["attempts"], 1)
            self.assertFalse(list(Path(td).glob("*.tmp")))


if __name__ == "__main__":
    unittest.main()
