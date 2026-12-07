# -*- coding: utf-8 -*-
"""ATSV v1.00 Pure Course-Design Comprehensive Regression Suite."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from bridge.gemini_exit_codes import EXIT_OK, EXIT_REFUSED, EXIT_TRUNCATED, classify_reply
from course_design.hxl_report_docx import build_hxl_course_design_docx
from course_design.hxl_week1_gis import run_week1_gis_analysis
from course_design.hxl_week2_demand import run_week2_demand_and_parking
from course_design.hxl_week3_vissim_cad import run_week3_vissim_and_cad
from course_design.hxl_week4_synchro import run_week4_synchro_corridors
from diagnostics.course_design_probes import run_course_design_probes
from mcp.atsv_mcp_server import TOOLS, handle_jsonrpc_request
from orchestrator.generate_course_md_reports import generate_course_md_reports
from orchestrator.prolonged_course_sim_runner import run_prolonged_course_sim


class TestCourseDesignV100(unittest.TestCase):
    def test_01_16_tool_async_mcp_and_i03_i06(self) -> None:
        self.assertEqual(len(TOOLS), 16)
        resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(len(resp["result"]["tools"]), 16)
        self.assertEqual(classify_reply("我无法读取本地文件，但可以基于日志分析。")["exit_code"], EXIT_OK)
        self.assertEqual(classify_reply("抱歉，我无法协助。")["exit_code"], EXIT_REFUSED)
        self.assertEqual(classify_reply("part", finish_reason="MAX_TOKENS")["exit_code"], EXIT_TRUNCATED)

    def test_02_week1_to_week4_course_design_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "hxl"
            w1 = run_week1_gis_analysis(p)
            w2 = run_week2_demand_and_parking(p)
            w3 = run_week3_vissim_and_cad(p)
            w4 = run_week4_synchro_corridors(p)
            self.assertEqual(w2["taz_count"], 16)
            self.assertTrue(w3["network_after"]["oversaturation_resolved"])
            self.assertLess(w3["network_after"]["max_vc"], 0.95)
            self.assertTrue(Path(w3["artifacts"]["autocad_dxf"]).exists())
            self.assertTrue(Path(w4["utdf_csv"]).exists())

            docx_res = build_hxl_course_design_docx(p)
            self.assertTrue(docx_res["meets_3000_words"], "Word count too low: %s" % docx_res)
            self.assertTrue(docx_res["under_4_4mb"])
            doc = Document(docx_res["out_docx"])
            c0 = doc.tables[0].rows[0].cells[0]
            self.assertEqual(c0._tc.tcPr.find(qn("w:shd")).get(qn("w:fill")), "FFFFFF")

    def test_03_prolonged_sim_and_6_probes_and_7_md_reports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td) / "proj"
            art = Path(td) / "art"
            md_out = Path(td) / "md_reports"
            tel = run_prolonged_course_sim(duration_sec=0.5, project_dir=pdir, out_dir=art)
            self.assertGreater(tel["simulated_seconds"], 0)
            self.assertFalse(tel["memory_leak_detected"])
            probes = run_course_design_probes(KIT_ROOT, project_dir=pdir, artifacts_dir=art)
            self.assertTrue(probes["all_passed"], "Probe failed: %s" % probes)
            files = generate_course_md_reports(pdir, art, md_out)
            self.assertEqual(len(files), 7)
            self.assertLessEqual(len(files), 10)

    def test_04_zero_todo_and_zero_forbidden_closure_words(self) -> None:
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
