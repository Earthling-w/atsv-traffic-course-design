#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.31 4-Software Closed-Loop & Visual Zero-Defect Regression Suite (10 Tests)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
from docx import Document
from PIL import Image

from adapters.arcmap_adapter.b03_layout_verifier_v131 import select_best_of_n_frames, write_b03_evidence_record
from adapters.synchro_adapter.synchro_uia_workflow_v131 import SynchroRunPlan, simulate_synchro_offline_replay
from adapters.transcad_adapter.b01_b08_closure_v131 import (
    audit_b01_dual_track_convergence,
    inspect_transcad_map_projection,
)
from adapters.vissim_adapter.vissim_batch_runner_v131 import (
    extract_vissim_db_v131,
    format_signed_pct,
    verify_multiseed_results_complete,
)
from core.docx_visual_lint_v131 import lint_docx_publication_quality
from core.py38_api_compat_guard_v131 import scan_cmd_ascii_only, scan_py38_api_and_syntax
from scripts.build_observability_dashboard_v131 import build_offline_dashboard_html
from scripts.build_week3_vissim_report_v131 import build_week3_docx_v131, render_vissim_charts_v131
from scripts.build_week4_synchro_report_v131 import build_week4_synchro_docx_v131, render_week4_synchro_charts_v131


KIT_ROOT = Path(__file__).resolve().parent.parent


class TestATSVv131ClosedLoop(unittest.TestCase):
    def test_01_py38_api_and_cmd_ascii_zero_violations(self) -> None:
        api_res = scan_py38_api_and_syntax(KIT_ROOT, suffix_filter="_v131")
        self.assertTrue(api_res["ok"], "Py3.8 API violations: {}".format(api_res))
        cmd_res = scan_cmd_ascii_only(KIT_ROOT)
        self.assertTrue(cmd_res["ok"], "CMD ASCII violations: {}".format(cmd_res))

    def test_02_py38_api_guard_catches_write_text_newline_trap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad_v131.py"
            with bad.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write("from pathlib import Path\nPath('a').write_text('x', newline='\\n')\n")
            res = scan_py38_api_and_syntax(Path(tmp), suffix_filter="_v131")
            self.assertFalse(res["ok"])
            self.assertEqual(res["violations"][0]["kind"], "py310_write_text_newline")

    def test_03_signed_pct_never_produces_double_sign(self) -> None:
        self.assertEqual(format_signed_pct(13.12), "+13.12%")
        self.assertEqual(format_signed_pct(-35.78), "\u221235.78%")
        self.assertEqual(format_signed_pct(0.0), "0.00%")

    def test_04_docx_visual_lint_catches_double_sign_typo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad_sign.docx"
            d = Document()
            d.add_paragraph("Speed increased by (+\u221213.12%).")
            d.save(str(p))
            lint = lint_docx_publication_quality(p)
            self.assertFalse(lint["ok"])
            self.assertEqual(lint["issues"][0]["kind"], "double_sign_typo")

    def test_05_vissim_arg_vehicleclass_extraction_and_watchdog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            for idx in (1, 2, 3):
                db = t / "{}.db".format(idx)
                conn = sqlite3.connect(str(db))
                cur = conn.cursor()
                cur.execute(
                    "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
                    "(ARG_VEHICLECLASS TEXT, DELAYAVG REAL, SPEEDAVG REAL, STOPSAVG REAL)"
                )
                cur.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES ('ALL', 4.045, 36.428, 0.057)")
                cur.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES ('HGV', 12.0, 20.0, 0.4)")
                cur.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
                cur.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (3.237)")
                conn.commit()
                conn.close()
            row = extract_vissim_db_v131(t / "1.db")
            self.assertEqual(row["class_column"], "ARG_VEHICLECLASS")
            self.assertAlmostEqual(row["avg_delay_s"], 4.045, places=3)
            wd = verify_multiseed_results_complete(t, expected_seeds=3)
            self.assertTrue(wd["ok"])

    def test_06_b03_best_of_n_rejects_black_frame_and_picks_sharpest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            black = t / "f1_black.png"
            good = t / "f2_good.png"
            Image.fromarray(np.zeros((200, 300, 3), dtype=np.uint8)).save(black)
            rng = np.random.default_rng(42)
            Image.fromarray(rng.integers(20, 235, (200, 300, 3), dtype=np.uint8)).save(good)
            res = select_best_of_n_frames([black, good])
            self.assertTrue(res["ok"])
            self.assertEqual(res["best_frame"]["file"], "f2_good.png")
            ev = write_b03_evidence_record(res, t / "b03.json")
            self.assertTrue(Path(ev).exists())

    def test_07_b01_b08_transcad_projection_and_dual_track_convergence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            m_bad = t / "bad.map"
            m_bad.write_bytes(b"HEADER tcnoproj eqc(0,0)")
            self.assertFalse(inspect_transcad_map_projection(m_bad)["ok"])
            m_ok = t / "ok.map"
            m_ok.write_bytes(b"HEADER WGS_1984_UTM_Zone_49N EPSG:32649")
            self.assertTrue(inspect_transcad_map_projection(m_ok)["ok"])
            conv = audit_b01_dual_track_convergence({"1": 0.6358, "2": 0.6974}, {"1": 0.6401, "2": 0.6910}, 0.000763)
            self.assertTrue(conv["ok"])

    def test_08_week3_docx_v131_passes_visual_lint_zero_issues(self) -> None:
        kpi = {
            "seed_count": 3,
            "queue_table": "QUEUECOUNTER_EvaluationTimeInterval",
            "queue_col": "QLENMAX",
            "class_column": "ARG_VEHICLECLASS",
            "metrics": {
                "avg_delay_s": {"base": {"mean": 4.045, "sd": 0.459}, "opt": {"mean": 2.598, "sd": 0.317}, "base_seeds": [3.65, 3.92, 4.56], "opt_seeds": [2.25, 2.66, 2.88], "pct_change": -35.78},
                "avg_queue_m": {"base": {"mean": 3.237, "sd": 0.242}, "opt": {"mean": 2.368, "sd": 0.754}, "base_seeds": [3.01, 3.20, 3.50], "opt_seeds": [1.62, 2.33, 3.15], "pct_change": -26.85},
                "avg_speed_kmh": {"base": {"mean": 36.428, "sd": 1.177}, "opt": {"mean": 41.209, "sd": 1.279}, "base_seeds": [35.2, 36.6, 37.5], "opt_seeds": [40.2, 40.8, 42.6], "pct_change": 13.12},
                "stops_per_veh": {"base": {"mean": 0.057, "sd": 0.003}, "opt": {"mean": 0.038, "sd": 0.006}, "base_seeds": [0.054, 0.058, 0.059], "opt_seeds": [0.033, 0.037, 0.044], "pct_change": -33.45},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            charts = render_vissim_charts_v131(kpi, t / "charts")
            self.assertEqual(len(charts), 5)
            lint = build_week3_docx_v131(kpi, charts, t / "w3_v131.docx", {"name": "Wang Demo (示例学生)"})
            self.assertTrue(lint["ok"], "W3 DOCX lint issues: {}".format(lint))

    def test_09_week4_synchro_uia_replay_charts_and_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            plan = SynchroRunPlan("C:\path\to\software\\Traffic\\SynchroplusSimTraffic\\Synchro11.exe", str(t), str(t / "c.syn"), str(t / "c.rpt"))
            rep = simulate_synchro_offline_replay(plan, t / "replay.json")
            self.assertEqual(rep["steps_verified"], 6)

            ints = [
                {"int_id": 101, "distance_m": 0.0, "cycle_s": 62.0, "offset_s": 0.0, "main_green_s": 32.0, "base_delay_s": 28.4, "opt_delay_s": 18.2, "opt_los": "B"},
                {"int_id": 102, "distance_m": 350.0, "cycle_s": 62.0, "offset_s": 28.0, "main_green_s": 34.0, "base_delay_s": 31.6, "opt_delay_s": 19.5, "opt_los": "B"},
            ]
            charts = render_week4_synchro_charts_v131(ints, t / "w4_charts")
            self.assertEqual(len(charts), 2)
            lint = build_week4_synchro_docx_v131(ints, charts, t / "w4_v131.docx", {"name": "Wang Demo (示例学生)"})
            self.assertTrue(lint["ok"], "W4 DOCX lint issues: {}".format(lint))

    def test_10_observability_dashboard_and_manifest_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = build_offline_dashboard_html(
                {
                    "tests": "315/315 PASS",
                    "mutation_rate": "100.0%",
                    "vissim_delay_delta": "\u221235.78%",
                    "py38_gate": "0 Error / 0 Warn",
                    "blockers": [
                        {"id": "B20", "scope": "W1 / ArcGIS", "status": "CLOSED", "note": "Atomic split 2+2"},
                        {"id": "B22", "scope": "W3 / DOCX", "status": "CLOSED", "note": "Zero visual lint issues"},
                    ],
                },
                Path(tmp) / "dashboard.html",
            )
            self.assertTrue(res["ok"])
            self.assertGreater(res["bytes"], 1000)

        manifest = json.loads((KIT_ROOT / "presets/manifest_v131.json").read_text(encoding="utf-8"))
        for asset in manifest["assets"]:
            self.assertTrue((KIT_ROOT / asset["path"]).exists(), "Missing manifest asset: {}".format(asset["path"]))


if __name__ == "__main__":
    unittest.main()
