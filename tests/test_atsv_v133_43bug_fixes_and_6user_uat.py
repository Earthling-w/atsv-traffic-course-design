#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 43-Bug Root-Cause Verification & 6-User 4-Software UAT Suite (12 Tests)."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from docx import Document
from PIL import Image

from adapters.arcmap_adapter.arcgis_v133_hardened import audit_shapefiles_v133, split_arcgis_exports_v133
from adapters.synchro_adapter.synchro_v133_hardened import (
    parse_synchro_hcm_report_v133,
    validate_turning_worksheet_v133,
    webster_optimal_timing_v133,
    write_utdf_atomic_v133,
)
from adapters.transcad_adapter.transcad_v133_hardened import (
    inspect_map_projection_strict_v133,
    map_corridor_with_alias_table_v133,
)
from adapters.vissim_adapter.vissim_v133_hardened import (
    format_signed_pct_v133,
    inspect_inpx_safe_v133,
    verify_equal_demand_v133,
    verify_same_source_provenance_v133,
    verify_sqlite_watchdog_v133,
)
from chaos.six_persona_uat_v133 import render_six_persona_report_md, run_six_persona_uat
from core.dag_engine_v133 import DAGEngineV133, DAGStepV133
from core.hygiene_gates_v133 import (
    detect_bilingual_widow_lines_v133,
    enforce_ooxml_fixed_grid_v133,
    gate_docx_strict_v133,
    scan_cmd_ascii_non_vacuous_v133,
    scan_py38_non_vacuous_v133,
)
from mcp.atsv_mcp_server_v133 import TOOLS_CATALOG, handle_jsonrpc_frame


KIT_ROOT = Path(__file__).resolve().parent.parent


class TestATSVv133BugFixesAndSixUserUAT(unittest.TestCase):
    def test_01_non_vacuous_py38_and_cmd_gates(self) -> None:
        self.assertTrue(scan_py38_non_vacuous_v133(KIT_ROOT, suffix_filter="_v133")["ok"])
        self.assertTrue(scan_cmd_ascii_non_vacuous_v133(KIT_ROOT)["ok"])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(scan_py38_non_vacuous_v133(Path(tmp), suffix_filter="_v133")["ok"])
            self.assertFalse(scan_cmd_ascii_non_vacuous_v133(Path(tmp))["ok"])

    def test_02_mcp_foreign_cwd_launch_14_tools_notif_and_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(KIT_ROOT / "mcp" / "atsv_mcp_server_v133.py")],
                input='{"jsonrpc":"2.0","method":"notifications/initialized"}\n[{"jsonrpc":"2.0","id":4,"method":"tools/list"}]\n',
                capture_output=True, text=True, cwd=tmp, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = [l for l in proc.stdout.splitlines() if l.strip()]
            # Notification produced 0 lines; batch produced 1 JSON array line
            self.assertEqual(len(lines), 1)
            batch = json.loads(lines[0])
            self.assertEqual(len(batch[0]["result"]["tools"]), 14)

        unk = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "nope"}})
        self.assertEqual(unk["error"]["code"], -32602)
        self.assertEqual(len(TOOLS_CATALOG), 14)

    def test_03_dag_corrupt_ckpt_drift_timeout_and_dup_step(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            with self.assertRaises(ValueError):
                DAGEngineV133("dup", [DAGStepV133("a", "1"), DAGStepV133("a", "2")], t, t / "s")
            st = t / "st"
            st.mkdir()
            (st / "w_checkpoint.json").write_text('{"workflow_id":"w","completed":[1,2]}', encoding="utf-8")
            eng = DAGEngineV133(
                "w",
                [DAGStepV133("slow", "", command=["{python}", "-c", "import time; time.sleep(2)"], timeout_sec=1, required=False)],
                t, st,
            )
            res = eng.run(resume=True)
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["quarantined_checkpoints"]), 1)
            self.assertEqual(res["steps_evaluated"][0]["returncode"], 124)

    def test_04_arcgis_corrupt_png_tif_idempotent_and_utf16_prj(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "roads.shp").write_bytes(b"x")
            (t / "roads.dbf").write_bytes(b"x")
            (t / "roads.shx").write_bytes(b"x")
            (t / "roads.prj").write_bytes('PROJCS["WGS_1984_UTM_Zone_49N"]'.encode("utf-16"))
            self.assertTrue(audit_shapefiles_v133(t)["ok"])

            exp = t / "exp"
            exp.mkdir()
            self.assertFalse(split_arcgis_exports_v133(exp, t / "pub", t / "ev")["ok"])
            rng = np.random.default_rng(1)
            Image.fromarray(rng.integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(exp / "m.tif"), dpi=(300, 300))
            (exp / "bad.png").write_bytes(b"corrupt")
            r = split_arcgis_exports_v133(exp, t / "pub", t / "ev", dry_run=False)
            self.assertEqual(r["counts"]["publication"], 1)
            self.assertEqual(r["counts"]["rejected"], 1)

    def test_05_transcad_strict_utm49_regex_and_alias_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "z48.map"
            f.write_bytes(b"UTM Zone 48N datum 1949 " * 5)
            self.assertFalse(inspect_map_projection_strict_v133(f)["ok"])
            res = map_corridor_with_alias_table_v133(
                {"Boshi Rd.": 0.55},
                [{"name": "Boshi Rd. / Yishu Dajie", "flow_pcu_h": 540.0, "capacity_pcu_h": 1000.0}],
                {"Boshi Rd.": "boshi", "Boshi Rd. / Yishu Dajie": "boshi"},
            )
            self.assertTrue(res["ok"])
            self.assertAlmostEqual(res["mae_peak_vc"], 0.01, places=3)

    def test_06_vissim_safe_xml_real_watchdog_and_nan_guard(self) -> None:
        with self.assertRaises(ValueError):
            format_signed_pct_v133(float("nan"))
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            bad_xml = t / "bad.inpx"
            bad_xml.write_text("<network><simulation", encoding="utf-8")
            self.assertEqual(inspect_inpx_safe_v133(bad_xml)["error_code"], "ATSV-VIS-XML-PARSE")

            gdir = t / "garbage"
            gdir.mkdir()
            for i in (1, 2, 3):
                (gdir / "{}.db".format(i)).write_bytes(b"\x00" * 5000)
            self.assertFalse(verify_sqlite_watchdog_v133(gdir, expected_seeds=3)["ok"])

            bdir, odir = t / "b", t / "o"
            bdir.mkdir()
            odir.mkdir()
            for d, n in ((bdir, 3), (odir, 1)):
                for i in range(1, n + 1):
                    c = sqlite3.connect(str(d / "{}.db".format(i)))
                    c.execute("CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass (DELAYAVG REAL)")
                    c.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES (4.0)")
                    c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
                    c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (3.0)")
                    c.commit()
                    c.close()
            # 3 vs 1 seed imbalance must fail same_source_ok!
            self.assertFalse(verify_same_source_provenance_v133(bdir, odir)["same_source_ok"])

    def test_07_synchro_safe_parse_coverage_webster_path_and_formula(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            p_bad = t / "bad.csv"
            p_bad.write_text("INTID,EBT,data_source\n101,abc,field\n", encoding="utf-8")
            self.assertFalse(validate_turning_worksheet_v133(p_bad)["ok"])
            p_one = t / "one.csv"
            p_one.write_text("INTID,EBT,data_source\n101,400,field\n", encoding="utf-8")
            self.assertFalse(validate_turning_worksheet_v133(p_one)["ok"])

            self.assertFalse(webster_optimal_timing_v133([-0.2, 0.5])["ok"])
            self.assertFalse(webster_optimal_timing_v133([float("nan"), 0.5])["ok"])

            self.assertFalse(write_utdf_atomic_v133({"../evil.csv": [["x"]]}, t / "out")["ok"])
            tbls = {
                "LAYOUT.csv": [["INTID", "NOTE"], [101, "=cmd|'/c calc'!A1"]],
                "LANES.csv": [["INTID"], [101]],
                "VOLUMES.csv": [["INTID"], [101]],
                "TIMING.csv": [["INTID"], [101]],
                "PHASING.csv": [["INTID"], [101]],
            }
            self.assertTrue(write_utdf_atomic_v133(tbls, t / "out_ok")["ok"])
            self.assertIn("'=cmd", (t / "out_ok" / "LAYOUT.csv").read_text(encoding="utf-8"))

            parsed = parse_synchro_hcm_report_v133("")
            self.assertFalse(parsed["ok"])
            self.assertIsNone(parsed["control_delay_s"])
            self.assertIsNone(parsed["hcm_los"])

    def test_08_docx_strict_gate_ooxml_order_and_bilingual_widows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            txt = Path(tmp) / "fake.txt"
            txt.write_text("plain", encoding="utf-8")
            self.assertEqual(gate_docx_strict_v133(txt)["error_code"], "ATSV-DOCX-NOT-ZIP")

        doc = Document()
        tbl = doc.add_table(rows=2, cols=2)
        self.assertFalse(enforce_ooxml_fixed_grid_v133(tbl, [20.0, 20.0])["ok"])
        self.assertTrue(enforce_ooxml_fixed_grid_v133(tbl, [3.6, 12.4])["ok"])
        widows = detect_bilingual_widow_lines_v133(["Instructor", "s", "运输工程学", "院)"])
        self.assertEqual(len(widows), 2)

    def test_09_six_persona_full_4software_24_runs_uat(self) -> None:
        res = run_six_persona_uat()
        self.assertTrue(res["ok"], json.dumps(res, ensure_ascii=False, indent=2))
        self.assertEqual(res["users_passed"], 6)
        self.assertEqual(res["software_workflow_runs_passed"], 24)
        with tempfile.TemporaryDirectory() as tmp:
            md_p = render_six_persona_report_md(res, Path(tmp) / "uat6.md")
            self.assertIn("24/24", Path(md_p).read_text(encoding="utf-8"))

    def test_10_manifest_and_venv_cmd_check(self) -> None:
        cmd_txt = (KIT_ROOT / "init_git_v133.cmd").read_text(encoding="ascii")
        self.assertIn(".venv\\Scripts\\python.exe", cmd_txt)
        manifest = json.loads((KIT_ROOT / "presets/manifest_v133.json").read_text(encoding="utf-8"))
        for a in manifest["assets"]:
            self.assertTrue((KIT_ROOT / a["path"]).exists(), "Missing asset: {}".format(a["path"]))


if __name__ == "__main__":
    unittest.main()
