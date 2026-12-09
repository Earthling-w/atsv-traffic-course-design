#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Precision Hardening & 6-User 24-Run Verification Suite (8 Tests)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image

from adapters.arcmap_adapter.arcgis_v135_precision import split_arcgis_exports_v135
from adapters.synchro_adapter.synchro_v135_precision import write_utdf_atomic_v135
from adapters.transcad_adapter.transcad_v135_precision import map_corridor_v135
from adapters.vissim_adapter.vissim_v135_precision import NET_TABLE, verify_equal_demand_v135, verify_sqlite_watchdog_v135
from chaos.six_persona_uat_v135 import run_six_persona_uat_v135
from core.hygiene_gates_v135 import gate_docx_v135, scan_py38_v135, scan_shell_ascii_v135
from mcp.atsv_mcp_server_v135 import handle_jsonrpc_frame


KIT_ROOT = Path(__file__).resolve().parent.parent


class TestATSVv135PrecisionAndSixUsers(unittest.TestCase):
    def test_01_py38_and_shell_cmd_bat_ps1_ascii(self) -> None:
        self.assertTrue(scan_py38_v135(KIT_ROOT, suffix_filter="_v135")["ok"])
        self.assertTrue(scan_shell_ascii_v135(KIT_ROOT)["ok"])
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "ok.cmd").write_bytes(b"echo ok\r\n")
            (t / "bad.ps1").write_bytes("Write-Host 中文\r\n".encode("utf-8"))
            r = scan_shell_ascii_v135(t)
            self.assertFalse(r["ok"])
            self.assertEqual(r["scanned_ps1"], 1)

    def test_02_n02_n08_preserves_user_files_and_s1_20_blocks_300dpi_banner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            ex, pub, ev = t / "ex", t / "pub", t / "ev"
            ex.mkdir()
            pub.mkdir()
            (pub / "week3_report.docx").write_text("KEEP", encoding="utf-8")
            Image.fromarray(np.random.default_rng(1).integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(ex / "m1.png"), dpi=(300, 300))
            r1 = split_arcgis_exports_v135(ex, pub, ev, dry_run=False)
            self.assertTrue(r1["ok"])
            self.assertTrue((pub / "week3_report.docx").exists())
            (pub / "handnote.txt").write_text("NOTE", encoding="utf-8")
            # Replace m1.png with 9000x3000 300dpi banner (aspect 3.0 -> demoted, stale m1.png purged, user files kept!)
            Image.fromarray(np.random.default_rng(2).integers(20, 230, (3000, 9000, 3), dtype=np.uint8)).save(str(ex / "m1.png"), dpi=(300, 300))
            r2 = split_arcgis_exports_v135(ex, pub, ev, dry_run=False)
            self.assertEqual(r2["counts"]["publication"], 0)
            self.assertFalse((pub / "m1.png").exists())
            self.assertTrue((pub / "week3_report.docx").exists())
            self.assertTrue((pub / "handnote.txt").exists())

    def test_03_n03_blocks_numpages_spoof_and_n01_allows_date_and_caption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            d_bad = Document()
            fp = d_bad.sections[0].footer.paragraphs[0]
            fp.add_run("PAGE ")
            fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
            d_bad.save(str(t / "spoof.docx"))
            self.assertFalse(gate_docx_v135(t / "spoof.docx")["ok"])

            d_ok = Document()
            d_ok.sections[0].footer.paragraphs[0]._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
            d_ok.add_paragraph("2026.12.09 外业调查复核完成。")
            d_ok.add_paragraph("图")
            d_ok.save(str(t / "ok.docx"))
            self.assertTrue(gate_docx_v135(t / "ok.docx")["ok"])

    def test_04_n04_n11_s1_21_vissim_precision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            self.assertEqual(verify_sqlite_watchdog_v135(t, expected_seeds=0)["error_code"], "ATSV-VIS-SEED-EXPECTATION-INVALID")
            (t / "b.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
            (t / "o.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1.0 0.0" volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
            self.assertTrue(verify_equal_demand_v135(t / "b.inpx", t / "o.inpx")["ok"])

    def test_05_n07_utdf_bad_row_shape_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            r = write_utdf_atomic_v135({"LAYOUT.csv": "INTID,NBLANES", "LANES.csv": [[1]], "VOLUMES.csv": [[1]], "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, Path(tmp) / "out")
            self.assertEqual(r["error_code"], "ATSV-SYN-BAD-ROW-SHAPE")

    def test_06_n05_mcp_bad_arg_types_return_32602_no_crash(self) -> None:
        for req in [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "atsv_docx_gate", "arguments": {"docx_path": ["bad"]}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "vissim_sqlite_watchdog", "arguments": {"results_dir": ".", "expected_seeds": "abc"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "transcad_corridor_alias_audit", "arguments": {"transcad_links": None, "fw_links": [], "alias_map": {}}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "synchro_write_utdf_atomic", "arguments": {"utdf_tables": {}, "target_dir": 123}}},
        ]:
            resp = handle_jsonrpc_frame(req)
            self.assertEqual(resp["error"]["code"], -32602)

    def test_07_s3_12_cleaned_alias_and_manifest(self) -> None:
        r = map_corridor_v135({"Boshi Rd. (North)": 0.5}, [{"name": "Boshi Rd.", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0}], {"Boshi Rd.": "boshi"})
        self.assertTrue(r["ok"])
        manifest = json.loads((KIT_ROOT / "presets/manifest_v135.json").read_text(encoding="utf-8"))
        for a in manifest["assets"]:
            self.assertTrue((KIT_ROOT / a["path"]).exists())

    def test_08_six_persona_full_24_runs_uat_v135(self) -> None:
        res = run_six_persona_uat_v135()
        self.assertTrue(res["ok"], json.dumps(res, ensure_ascii=False, indent=2))
        self.assertEqual(res["users_passed"], 6)
        self.assertEqual(res["software_runs_passed"], 24)


if __name__ == "__main__":
    unittest.main()
