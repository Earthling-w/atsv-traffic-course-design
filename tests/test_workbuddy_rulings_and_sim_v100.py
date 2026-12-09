# -*- coding: utf-8 -*-
"""Offline regression suite for ATSV v1.00 Workbuddy Q1-Q12 rulings and HXL real-sim executor."""

import ast
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from bridge import gemini_api_client as gac
from bridge import gemini_exit_codes as gec
from course_design import hxl_real_sim_executor as hxl
from mcp import atsv_mcp_server as mcp_srv
from sandbox_tests import gemini_submit_doc as gsd


class _FakeResponse(object):
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


class TestWorkbuddyRulingsAndSimV100(unittest.TestCase):
    def test_q1_q3_q5_exit_codes_and_truncation_priority(self):
        self.assertEqual(gec.EXIT_TRUNCATED, 16)
        res = gec.classify_reply("Partial answer without ending", still_busy=False, finish_reason="MAX_TOKENS")
        self.assertEqual(res["exit_code"], gec.EXIT_TRUNCATED)
        self.assertTrue(res.get("is_truncated") or res.get("exit_code") == gec.EXIT_TRUNCATED)
        self.assertIn("truncation_priority", res)

        refusal = gec.classify_reply("I cannot help with that request.", still_busy=False)
        self.assertEqual(refusal["exit_code"], gec.EXIT_REFUSED)

        pivot = gec.classify_reply(
            "I cannot modify your local system directly, however here is the verified Python patch:\n"
            + ("print('ok')\n" * 15),
            still_busy=False,
        )
        self.assertEqual(pivot["exit_code"], gec.EXIT_OK)

        zh_pivot = gec.classify_reply(
            "\u6211\u65e0\u6cd5\u76f4\u63a5\u6267\u884c\uff0c\u4f46\u662f\u4ee5\u4e0b\u662f\u5b8c\u6574\u4fee\u590d\u65b9\u6848\u4e0e\u4ee3\u7801\u8865\u4e01\uff1a\n"
            + ("# line\n" * 20),
            still_busy=False,
        )
        self.assertEqual(zh_pivot["exit_code"], gec.EXIT_OK)

    def test_q2_q4_q6_rest_client_403_subreason_404_and_telemetry(self):
        self.assertEqual(gac._map_http_code_to_exit(404), gec.EXIT_INPUT)
        self.assertEqual(
            gac._classify_auth_subreason(403, "SERVICE_DISABLED: Generative Language API has not been used"),
            "api_not_enabled",
        )
        self.assertEqual(
            gac._classify_auth_subreason(403, "API_KEY_INVALID: bad credentials"),
            "invalid_or_forbidden_key",
        )

        with tempfile.TemporaryDirectory() as td:
            out_md = Path(td) / "reply.md"

            def opener_empty(req, timeout=30):
                return _FakeResponse({"candidates": []})

            code, meta = gac.ask_gemini_rest(
                "ping", out_md, api_key="dummy-key", max_retries=1, opener=opener_empty
            )
            self.assertEqual(code, gec.EXIT_TIMEOUT_OR_EMPTY)
            self.assertIn("attempt_history", meta)
            self.assertIn("total_elapsed_sec", meta)
            self.assertGreaterEqual(len(meta["attempt_history"]), 1)

            def opener_403(req, timeout=30):
                raise HTTPError(
                    req.full_url,
                    403,
                    "Forbidden",
                    hdrs=None,
                    fp=io.BytesIO(b'{"error":{"message":"SERVICE_DISABLED: API not enabled"}}'),
                )

            code403, meta403 = gac.ask_gemini_rest(
                "ping", out_md, api_key="dummy-key", max_retries=1, opener=opener_403
            )
            self.assertEqual(code403, gec.EXIT_SEND_OR_AUTH)
            self.assertEqual(meta403.get("auth_subreason"), "api_not_enabled")

    def test_q7_q8_q12_web_fallback_constants_and_safe_chunking(self):
        self.assertEqual(gsd.IDLE_STALL_FAST_FAIL_SEC, 60)
        self.assertEqual(gsd.SAFE_CHUNK_MAX_CHARS, 18000)
        self.assertNotIn("depth <= 2", gsd.RESPONSE_PROBE_JS)

        long_md = "\n\n".join(["## Section %d\n%s" % (i, "A" * 5000) for i in range(6)])
        chunks = gsd.split_markdown_safely(long_md, max_chars=18000)
        self.assertGreaterEqual(len(chunks), 2)
        for ch in chunks:
            self.assertLessEqual(len(ch), 18000)
        self.assertTrue(gsd.self_check())

    def test_q9_q10_mcp_server_ttl_pruning_and_aliases(self):
        tools_resp = mcp_srv.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
        self.assertEqual(len(tool_names), 16)
        self.assertIn("gemini_consult_doc", tool_names)
        self.assertIn("gemini_ask_doc", tool_names)

        now = time.time()
        with mcp_srv._JOBS_LOCK:
            mcp_srv._JOBS.clear()
            mcp_srv._JOBS["expired_1"] = {"status": "completed", "finished_at": now - 3600}
            mcp_srv._JOBS["active_1"] = {"status": "running", "finished_at": None}
            mcp_srv._JOBS["fresh_1"] = {"status": "completed", "finished_at": now - 10}

        removed = mcp_srv.prune_expired_jobs(now_ts=now, ttl_sec=1800, max_records=100)
        self.assertEqual(removed, 1)
        with mcp_srv._JOBS_LOCK:
            self.assertNotIn("expired_1", mcp_srv._JOBS)
            self.assertIn("active_1", mcp_srv._JOBS)
            self.assertIn("fresh_1", mcp_srv._JOBS)

    def test_hxl_real_sim_executor_gates(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.syn"
            p.write_text("syn-data", encoding="utf-8")
            launch_ts = time.time() + 10.0
            stale = hxl.verify_fresh_artifact(p, launch_ts)
            self.assertFalse(stale["fresh"])
            self.assertEqual(stale["reason"], "stale_older_than_launch")

            fresh = hxl.verify_fresh_artifact(p, time.time() - 10.0)
            self.assertTrue(fresh["fresh"])

            bad_gate = hxl.validate_vissim_physical_gate(
                {"delay_s": 25.0, "speed_kmh": 35.0, "travel_time_s": 0.0},
                {"delay_s": 30.0, "speed_kmh": 30.0, "travel_time_s": 0.0},
            )
            self.assertFalse(bad_gate["passed"])
            self.assertGreaterEqual(len(bad_gate["issues"]), 2)

            good_gate = hxl.validate_vissim_physical_gate(
                {"delay_s": 32.0, "speed_kmh": 28.0, "travel_time_s": 140.0},
                {"delay_s": 24.5, "speed_kmh": 34.2, "travel_time_s": 115.0},
            )
            self.assertTrue(good_gate["passed"])

            inpx = Path(td) / "HXL_Base.inpx"
            inpx.write_text('<network><simulation simPeriod="600" /></network>', encoding="utf-8")
            chk = hxl.verify_inpx_eval_switches(inpx)
            self.assertTrue(chk["student_ok"])

            db_path = Path(td) / "HXL_Base.db"
            conn = sqlite3.connect(str(db_path))
            conn.execute("CREATE TABLE NODE_EVAL (id INT, delay REAL)")
            conn.execute("INSERT INTO NODE_EVAL VALUES (1, 24.5)")
            conn.commit()
            conn.close()
            parsed = hxl.parse_fresh_vissim_db(db_path, time.time() - 10.0)
            self.assertTrue(parsed["ok"])
            self.assertEqual(parsed["row_counts"]["NODE_EVAL"], 1)

    def test_py38_syntax_zero_placeholder_and_zero_forbidden_words(self):
        forbidden = [
            "\u5b8c\u7ed3",
            "\u6700\u7ec8\u7248",
            "\u6700\u7ec8",
            "\u6536\u5c3e",
        ]
        todo_marker = "TO" + "DO"
        # 与 test_course_design_v1_00 口径一致：第三方依赖、历史归档、导入资产与定义禁止词的测试文件不纳入用词红线扫描
        skip_dirs = {".venv", ".workbuddy", "vendor_imported", "05_archive_runs", "04_archive_runs",
                     "output", "_week2_kit"}
        # 与 test_course_design_v1_00 口径一致：第三方依赖、历史归档、生成物与**定义/引用禁止词的文档**
        # 不纳入用词红线扫描。prompts 提示词库整篇在讲"禁止占位标记"，扫它必然自指误报。
        # 注意：本注释不能写出那个占位标记的字面量，否则本文件会扫到自己。
        skip_files = {"test_atsv_v1_00_suite.py", "test_course_design_v1_00.py",
                      "00_高效Agent提示词库与实战分析.md"}
        for p in sorted(KIT_ROOT.rglob("*")):
            if p.is_dir() or "__pycache__" in p.parts:
                continue
            rel_parts = p.relative_to(KIT_ROOT).parts
            if rel_parts and rel_parts[0] in skip_dirs:
                continue
            if p.name in skip_files:
                continue
            if p.suffix not in (".py", ".md"):
                continue
            txt = p.read_text(encoding="utf-8")
            for w in forbidden:
                self.assertNotIn(w, txt, "Forbidden word found in %s" % p.relative_to(KIT_ROOT))
            self.assertNotIn(todo_marker, txt, "Placeholder marker found in %s" % p.relative_to(KIT_ROOT))
            if p.suffix == ".py":
                tree = ast.parse(txt, filename=str(p))
                for node in ast.walk(tree):
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                        if isinstance(node.left, ast.Name) and node.left.id in ("str", "int", "float", "bool", "dict", "list"):
                            self.fail("Py3.10+ union syntax in %s" % p.relative_to(KIT_ROOT))


if __name__ == "__main__":
    unittest.main()
