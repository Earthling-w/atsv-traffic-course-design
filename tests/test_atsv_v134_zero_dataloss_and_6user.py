#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Zero-Data-Loss, 14-Bug Eradication & 6-User 24-Run Regression Suite (8 Tests)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from PIL import Image

from adapters.arcmap_adapter.arcgis_v134_safe import split_arcgis_exports_v134
from adapters.synchro_adapter.synchro_v134_safe import write_utdf_atomic_v134
from adapters.transcad_adapter.transcad_v134_safe import map_corridor_casefold_v134
from adapters.vissim_adapter.vissim_v134_safe import NET_TABLE, verify_equal_demand_v134, verify_sqlite_watchdog_strict_v134
from chaos.six_persona_uat_v134 import run_six_persona_uat_v134
from core.dag_engine_v134 import DAGEngineV134, DAGStepV134
from core.hygiene_gates_v134 import (
    CT_TBLPR_ORDER,
    enforce_ecma376_fixed_grid_v134,
    gate_docx_v134,
    scan_py38_v134,
    scan_shell_ascii_v134,
)
from mcp.atsv_mcp_server_v134 import handle_jsonrpc_frame


KIT_ROOT = Path(__file__).resolve().parent.parent


class TestATSVv134ZeroDataLossAndSixUsers(unittest.TestCase):
    def test_01_py38_quoted_pep604_and_cmd_bat_ascii(self) -> None:
        self.assertTrue(scan_py38_v134(KIT_ROOT, suffix_filter="_v134")["ok"])
        self.assertTrue(scan_shell_ascii_v134(KIT_ROOT)["ok"])
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "q_v134.py").write_text("def f(x: 'int | None'):\n    return x\n", encoding="utf-8")
            self.assertFalse(scan_py38_v134(t, suffix_filter="_v134")["ok"])
            (t / "bad.bat").write_bytes("echo 中文\r\n".encode("utf-8"))
            self.assertFalse(scan_shell_ascii_v134(t)["ok"])

    def test_02_s0_09_overlap_refusal_and_s1_20_wide_strip_reject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            proj = t / "proj"
            ex = proj / "exports"
            ex.mkdir(parents=True)
            (proj / "README.txt").write_text("SAFE", encoding="utf-8")
            Image.fromarray(np.random.default_rng(3).integers(20, 230, (800, 3500, 3), dtype=np.uint8)).save(str(ex / "wide.png"))
            r_ov = split_arcgis_exports_v134(ex, proj, t / "ev", dry_run=False)
            self.assertEqual(r_ov["error_code"], "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE")
            self.assertTrue((proj / "README.txt").exists())
            r_wide = split_arcgis_exports_v134(ex, t / "pub", t / "ev", dry_run=False)
            self.assertEqual(r_wide["counts"]["publication"], 0)
            self.assertEqual(r_wide["counts"]["evidence"], 1)

    def test_03_s1_19_flipped_intervals_and_s1_21_stale_4db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "b.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="3600"/><timeIntervalVehVolume timeInt="300 600" volume="0"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
            (t / "o.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="0"/><timeIntervalVehVolume timeInt="300 600" volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
            self.assertEqual(verify_equal_demand_v134(t / "b.inpx", t / "o.inpx")["error_code"], "ATSV-VIS-DEMAND-PROFILE-MISMATCH")

            rdir = t / "res"
            rdir.mkdir()
            for i in (1, 2, 3, 4):
                c = sqlite3.connect(str(rdir / "{}.db".format(i)))
                c.execute("CREATE TABLE {} (DELAYAVG REAL)".format(NET_TABLE))
                c.execute("INSERT INTO {} VALUES (3.0)".format(NET_TABLE))
                c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
                c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (2.0)")
                c.commit()
                c.close()
            wd = verify_sqlite_watchdog_strict_v134(rdir, expected_seeds=3)
            self.assertEqual(wd["error_code"], "ATSV-VIS-SEED-COUNT-MISMATCH")

    def test_04_s2_08_missing_footer_s3_15_zh_heading_and_s3_03_ecma376_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            d = Document()
            d.add_paragraph("3.2 信号配时方法")
            tbl = d.add_table(rows=2, cols=2)
            tbl.style = "Table Grid"
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            ord_res = enforce_ecma376_fixed_grid_v134(tbl, [3.6, 12.4])
            self.assertTrue(ord_res["ok"])
            ranks = [CT_TBLPR_ORDER.index(n) for n in ord_res["tblPr_child_order"] if n in CT_TBLPR_ORDER]
            self.assertEqual(ranks, sorted(ranks))
            dp = t / "t.docx"
            d.save(str(dp))
            g = gate_docx_v134(dp)
            kinds = {i["kind"] for i in g["issues"]}
            self.assertIn("footer_missing", kinds)
            self.assertIn("orphan_heading_risk", kinds)

    def test_05_s2_10_dir_cache_invalidation_and_s2_09_target_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            d = t / "in_dir"
            d.mkdir()
            (d / "a.json").write_text("1", encoding="utf-8")
            eng = DAGEngineV134("dc", [DAGStepV134("s1", "", cache_inputs=["in_dir"])], t, t / "st", handlers={"s1": lambda s: {}})
            self.assertFalse(eng.run(use_cache=True)["steps_evaluated"][0]["cached"])
            self.assertTrue(eng.run(use_cache=True)["steps_evaluated"][0]["cached"])
            (d / "a.json").write_text("2", encoding="utf-8")
            self.assertFalse(eng.run(use_cache=True)["steps_evaluated"][0]["cached"])

            f = t / "occupied.txt"
            f.write_text("x", encoding="utf-8")
            u = write_utdf_atomic_v134({"LAYOUT.csv": [[1]], "LANES.csv": [[1]], "VOLUMES.csv": [[1]], "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, f)
            self.assertEqual(u["error_code"], "ATSV-SYN-TARGET-NOT-DIR")

    def test_06_s2_11_mcp_write_default_s3_11_array_s3_14_missing_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            exp = t / "exp"
            exp.mkdir()
            Image.fromarray(np.random.default_rng(8).integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(exp / "p.png"), dpi=(300, 300))
            r_write = handle_jsonrpc_frame({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "arcgis_split_exports", "arguments": {"src_dir": str(exp), "pub_dir": str(t / "pub"), "evidence_dir": str(t / "ev")}},
            })
            payload = json.loads(r_write["result"]["content"][0]["text"])
            self.assertFalse(payload["dry_run"])
            self.assertEqual(payload["wrote_files"], 1)
            self.assertTrue((t / "pub" / "p.png").exists())

            r_pos = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": ["atsv_py38_guard", {"root": str(KIT_ROOT)}]})
            self.assertIn("result", r_pos)
            r_miss = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "atsv_docx_gate"}})
            self.assertEqual(r_miss["error"]["code"], -32602)

    def test_07_s3_12_casefold_alias_and_manifest(self) -> None:
        r = map_corridor_casefold_v134({"Boshi Rd.": 0.5}, [{"name": "BOSHI RD.", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0}], {"boshi rd.": "boshi"})
        self.assertTrue(r["ok"])
        manifest = json.loads((KIT_ROOT / "presets/manifest_v134.json").read_text(encoding="utf-8"))
        for a in manifest["assets"]:
            self.assertTrue((KIT_ROOT / a["path"]).exists())

    def test_08_six_persona_full_24_runs_uat_v134(self) -> None:
        res = run_six_persona_uat_v134()
        self.assertTrue(res["ok"], json.dumps(res, ensure_ascii=False, indent=2))
        self.assertEqual(res["users_passed"], 6)
        self.assertEqual(res["software_runs_passed"], 24)


if __name__ == "__main__":
    unittest.main()
