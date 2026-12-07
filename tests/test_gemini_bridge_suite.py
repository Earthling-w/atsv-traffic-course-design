# -*- coding: utf-8 -*-
"""12-case offline regression suite for ATSV x Gemini Dual-Channel Bridge."""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from bridge.gemini_api_client import ask_gemini_rest
from bridge.gemini_exit_codes import (
    EXIT_ERROR_REPLY,
    EXIT_INPUT,
    EXIT_OK,
    EXIT_QUOTA,
    EXIT_REFUSED,
    EXIT_SEND_OR_AUTH,
    EXIT_TIMEOUT_OR_EMPTY,
    EXIT_TRUNCATED,
    classify_reply,
)


def _load_submit_module():
    spec = importlib.util.spec_from_file_location(
        "gemini_submit_doc_testmod", str(KIT_ROOT / "sandbox_tests" / "gemini_submit_doc.py")
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class _MockResp:
    def __init__(self, payload: dict) -> None:
        self._bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestGeminiBridgeSuite(unittest.TestCase):
    def test_01_import_safe_no_top_level_argv(self) -> None:
        mod = _load_submit_module()
        sc = mod.self_check()
        self.assertFalse(sc["resume_default"])
        self.assertIn(EXIT_REFUSED, sc["exit_codes"])

    def test_02_d1_js_excludes_composer_and_uses_copy_anchor(self) -> None:
        mod = _load_submit_module()
        self.assertIn('[contenteditable="true"]', mod.RESPONSE_PROBE_JS)
        self.assertIn("__COPY_ANCHOR__", mod.RESPONSE_PROBE_JS)
        self.assertNotIn("main > *:last-child", mod.RESPONSE_PROBE_JS)

    def test_03_d5_empty_and_refused(self) -> None:
        self.assertEqual(classify_reply("")["exit_code"], EXIT_TIMEOUT_OR_EMPTY)
        r = classify_reply("抱歉，我无法协助完成该请求。")
        self.assertEqual(r["verdict"], "refused")
        self.assertEqual(r["exit_code"], EXIT_REFUSED)

    def test_04_d5_error_short_vs_long_technical_body_no_false_positive(self) -> None:
        short_err = classify_reply("出现错误，请稍后重试。")
        self.assertEqual(short_err["verdict"], "error")
        self.assertEqual(short_err["exit_code"], EXIT_ERROR_REPLY)

        # Long technical answer mentioning '请重试' in first 400 chars must NOT be misclassified
        long_tech = "1. 针对 429 错误建议指数退避后请重试。" + ("这是详细的工程架构分析说明。" * 40)
        self.assertEqual(classify_reply(long_tech)["verdict"], "ok")
        self.assertEqual(classify_reply(long_tech)["exit_code"], EXIT_OK)

    def test_05_d5_long_doc_quoting_refusal_no_false_positive(self) -> None:
        long_doc = "# 咨询\n" + ("背景说明。" * 300) + "日志里出现：我无法协助。"
        self.assertEqual(classify_reply(long_doc)["verdict"], "ok")

    def test_06_d5_three_signal_truncation(self) -> None:
        r_fence = classify_reply("```python\nprint(1)\n")
        self.assertEqual(r_fence["verdict"], "truncated")
        self.assertIn("unclosed_code_fence", r_fence["matched"])

        r_busy = classify_reply("正在生成部分结论", still_busy=True)
        self.assertEqual(r_busy["verdict"], "truncated")
        self.assertIn("still_busy_at_timeout", r_busy["matched"])

        r_tail = classify_reply("结论说明。" * 500 + "，")
        self.assertEqual(r_tail["verdict"], "truncated")

    def test_07_f4_stage_logger_and_jsonl(self) -> None:
        mod = _load_submit_module()
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            logger = mod.setup_run_logger(d, "test_f4")
            ev_path = d / "run_test_f4.events.jsonl"
            stages = {}
            with open(str(ev_path), "a", encoding="utf-8") as fh:
                with mod.Stage(logger, fh, stages, "goto"):
                    pass
            for h in list(logger.handlers):
                h.close()
                logger.removeHandler(h)
            self.assertIn("goto", stages)
            lines = ev_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[1])["event"], "end")

    def test_08_e7_run_state_atomic_and_default_no_resume(self) -> None:
        mod = _load_submit_module()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "state.json"
            sha = hashlib.sha256(b"hello").hexdigest()
            s = mod.RunState(p, sha, 5, "r1").load(resume=False)
            s.set(stage="SENT", submitted=True, attempts=1)
            # Default resume=False must NOT load previous guest state
            s_no = mod.RunState(p, sha, 5, "r2").load(resume=False)
            self.assertFalse(s_no.data["submitted"])
            # Explicit resume=True loads persisted state and leaves no .tmp
            s_yes = mod.RunState(p, sha, 5, "r2").load(resume=True)
            self.assertTrue(s_yes.data["submitted"])
            self.assertEqual(s_yes.data["attempts"], 1)
            self.assertFalse(list(Path(td).glob("*.tmp")))

    def test_09_rest_client_ok_and_meta(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "reply.md"
            mock_body = {
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": "# OK\n| A | B |\n|---|---|\n| 1 | 2 |"}]}}
                ]
            }
            code, meta = ask_gemini_rest("hello", out, api_key="fake_key", opener=lambda req, timeout=10: _MockResp(mock_body))
            self.assertEqual(code, EXIT_OK)
            self.assertEqual(meta["finish_reason"], "STOP")
            self.assertTrue(out.exists())
            self.assertTrue(out.with_suffix(".meta.json").exists())

    def test_10_rest_client_safety_and_max_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out1 = Path(td) / "r1.md"
            code1, _ = ask_gemini_rest(
                "x", out1, api_key="k",
                opener=lambda req, timeout=10: _MockResp({"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]}),
            )
            self.assertEqual(code1, EXIT_REFUSED)
            self.assertFalse(out1.exists())

            out2 = Path(td) / "r2.md"
            code2, meta2 = ask_gemini_rest(
                "x", out2, api_key="k",
                opener=lambda req, timeout=10: _MockResp({"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "partial"}]}}]}),
            )
            # v1.00 I06: truncated replies get dedicated EXIT_TRUNCATED (16).
            self.assertEqual(code2, EXIT_TRUNCATED)
            self.assertEqual(meta2["advisory"], "suspect_truncated")

    def test_11_rest_client_http_error_code_mapping(self) -> None:
        def _raise_http(code_num: int):
            def _open(req, timeout=10):
                raise urllib.error.HTTPError(req.full_url, code_num, "err", {}, io.BytesIO(b"err"))
            return _open

        with tempfile.TemporaryDirectory() as td:
            c429, _ = ask_gemini_rest("x", Path(td) / "a.md", api_key="k", max_retries=1, opener=_raise_http(429))
            self.assertEqual(c429, EXIT_QUOTA)
            c401, _ = ask_gemini_rest("x", Path(td) / "b.md", api_key="k", max_retries=1, opener=_raise_http(401))
            self.assertEqual(c401, EXIT_SEND_OR_AUTH)
            c400, _ = ask_gemini_rest("x", Path(td) / "c.md", api_key="k", max_retries=1, opener=_raise_http(400))
            self.assertEqual(c400, EXIT_INPUT)

    def test_12_python38_ast_compatibility(self) -> None:
        for py_file in KIT_ROOT.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                self.assertNotEqual(type(node).__name__, "Match", "Found Py3.10+ match in %s" % py_file)


if __name__ == "__main__":
    unittest.main()
