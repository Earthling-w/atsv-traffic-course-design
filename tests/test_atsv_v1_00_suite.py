# -*- coding: utf-8 -*-
"""ATSV v1.00 Comprehensive Regression Suite (I01-I12, Dedup/Fit, 5 Probes, Long-Run HXL, 6 MD Reports)."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from analytics.calibration_fitter import run_full_calibration_study
from bridge.gemini_api_client import ask_gemini_rest
from bridge.gemini_exit_codes import (
    EXIT_INPUT,
    EXIT_OK,
    EXIT_REFUSED,
    EXIT_SEND_OR_AUTH,
    EXIT_TIMEOUT_OR_EMPTY,
    EXIT_TRUNCATED,
    classify_reply,
)
from diagnostics.root_cause_probes import run_all_probes
from mcp.atsv_mcp_server import TOOLS, handle_jsonrpc_request
from orchestrator.generate_structured_reports import generate_six_md_reports
from orchestrator.long_run_sim_harness import run_long_simulation


def _load_submit_mod():
    spec = importlib.util.spec_from_file_location("gemini_submit_v100", str(KIT_ROOT / "sandbox_tests" / "gemini_submit_doc.py"))
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class TestATSVv100Suite(unittest.TestCase):
    def test_01_i03_pivot_refusal_and_i06_truncation_code(self) -> None:
        # Must NOT misclassify helpful pivot openings as refusal
        pivot_msg = "我无法直接读取你本地的文件，但可以基于你粘贴的日志帮你定位根因。"
        self.assertEqual(classify_reply(pivot_msg)["exit_code"], EXIT_OK)
        # True short refusal still blocked
        self.assertEqual(classify_reply("抱歉，我无法协助完成该请求。")["exit_code"], EXIT_REFUSED)
        # I06: MAX_TOKENS gets dedicated EXIT_TRUNCATED (16)
        self.assertEqual(classify_reply("partial", finish_reason="MAX_TOKENS")["exit_code"], EXIT_TRUNCATED)

    def test_02_i02_i04_i05_i07_rest_client_fixes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # I02: missing key -> 12
            c_key, meta_key = ask_gemini_rest("hi", Path(td) / "a.md", api_key="")
            self.assertEqual(c_key, EXIT_SEND_OR_AUTH)
            self.assertEqual(meta_key["status"], "missing_api_key")

            # I04: HTTP 404 -> EXIT_INPUT (11)
            def _open_404(req, timeout=10):
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b"bad model"))

            c_404, meta_404 = ask_gemini_rest("hi", Path(td) / "b.md", api_key="k", max_retries=1, opener=_open_404)
            self.assertEqual(c_404, EXIT_INPUT)
            self.assertIn("attempt_elapsed_sec", meta_404)
            self.assertIn("total_elapsed_sec", meta_404)

            # I07: empty candidates without blockReason -> 13
            class _EmptyResp:
                def read(self):
                    return b'{"candidates": []}'
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return False

            c_emp, _ = ask_gemini_rest("hi", Path(td) / "c.md", api_key="k", opener=lambda r, timeout=10: _EmptyResp())
            self.assertEqual(c_emp, EXIT_TIMEOUT_OR_EMPTY)

    def test_03_i08_i09_i10_submitter_fixes(self) -> None:
        mod = _load_submit_mod()
        self.assertIn("hasUserTurn", mod.RESPONSE_PROBE_JS)
        self.assertIn("[class*='toast']", mod.QUOTA_BANNER_SELECTORS)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "state_abc.json"
            st = mod.RunState(p, "sha", 10, "r1", enabled=False).load()
            st.set(stage="SENT", submitted=True)
            self.assertFalse(p.exists())

    def test_04_i01_i11_async_mcp_non_blocking_and_dual_aliases(self) -> None:
        names = {t["name"] for t in TOOLS}
        self.assertIn("gemini_consult_doc", names)
        self.assertIn("gemini_ask_doc", names)
        self.assertIn("gemini_job_status", names)

        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "q.md"
            doc.write_text("test prompt", encoding="utf-8")
            t0 = time.time()
            resp = handle_jsonrpc_request({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "gemini_consult_doc", "arguments": {"doc_path": str(doc), "out_path": str(Path(td) / "r.md")}},
            })
            self.assertLess(time.time() - t0, 1.0)
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertEqual(payload["status"], "accepted_async")
            job_id = payload["job_id"]
            time.sleep(0.2)
            st_resp = handle_jsonrpc_request({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "gemini_job_status", "arguments": {"job_id": job_id}},
            })
            st_payload = json.loads(st_resp["result"]["content"][0]["text"])
            self.assertIn(st_payload["status"], ("running", "finished_with_code", "completed"))

    def test_05_deduplication_and_eliminate_overfit_underfit(self) -> None:
        res = run_full_calibration_study(seed=42)
        self.assertGreater(res["deduplication"]["removed_count"], 20)
        under = res["models"]["underfit_linear_1f"]
        over = res["models"]["overfit_poly7_unreg"]
        bal = res["models"]["balanced_ridge_cv"]
        self.assertLess(under["val_r2"], bal["val_r2"])
        self.assertGreater(over["gap"], bal["overfit_gap"])
        self.assertTrue(bal["fit_healthy"])
        self.assertGreaterEqual(bal["val_r2"], 0.88)
        self.assertLess(bal["overfit_gap"], 0.05)

    def test_06_five_root_cause_probes_pass(self) -> None:
        rep = run_all_probes(KIT_ROOT)
        self.assertTrue(rep["all_passed"], "Probe failed: %s" % rep)

    def test_07_long_run_hxl_simulation_and_six_md_reports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            art = Path(td) / "artifacts"
            md_out = Path(td) / "md_reports"
            sim = run_long_simulation(cycles=12, max_duration_sec=30.0, out_dir=art)
            self.assertEqual(sim["cycles_completed"], 12)
            self.assertEqual(len(sim["worst_5_facilities"]), 5)
            files = generate_six_md_reports(art, md_out)
            self.assertEqual(len(files), 6)
            self.assertLessEqual(len(files), 10)

    def test_08_zero_todo_and_zero_forbidden_closure_words(self) -> None:
        forbidden = ("完结", "最终版", "最终", "收尾")
        # v1.00 用词红线仅约束本次套件交付物；第三方依赖、历史归档与暂存目录不纳入。
        allowed_roots = {
            "01_WORKBUDDY_TRAE_ONE_SHOT_PROMPT.md",
            "02_HXL_WEEK1_TO_WEEK4_SOP.md",
            "03_COURSE_DESIGN_ROOT_CAUSE_PROBES.md",
            "bridge", "course_design", "diagnostics", "mcp",
            "orchestrator", "sandbox_tests", "tests",
        }
        for f in KIT_ROOT.rglob("*"):
            if not f.is_file() or f.suffix not in (".py", ".md"):
                continue
            if f.relative_to(KIT_ROOT).parts[0] not in allowed_roots:
                continue
            if f.name in (
                "test_atsv_v1_00_suite.py", "test_course_design_v1_00.py",
                "gemini_reply_全量自查_20261125.md",
            ):
                continue
            txt = f.read_text(encoding="utf-8")
            self.assertNotIn("TODO", txt, "Found TODO in %s" % f)
            for w in forbidden:
                self.assertNotIn(w, txt, "Found forbidden word '%s' in %s" % (w, f))


if __name__ == "__main__":
    unittest.main()
