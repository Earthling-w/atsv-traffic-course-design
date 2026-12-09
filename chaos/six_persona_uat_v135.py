#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Six-Persona x 4-Software (24-Run) Destructive UAT Verifying All 10 v1.34 Findings Are Dead."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.arcgis_v135_precision import split_arcgis_exports_v135
from adapters.synchro_adapter.synchro_v135_precision import write_utdf_atomic_v135
from adapters.transcad_adapter.transcad_v135_precision import map_corridor_v135
from adapters.vissim_adapter.vissim_v135_precision import NET_TABLE, verify_equal_demand_v135, verify_sqlite_watchdog_v135
from core.hygiene_gates_v135 import gate_docx_v135, scan_shell_ascii_v135
from mcp.atsv_mcp_server_v135 import handle_jsonrpc_frame


def _make_clean_4sw_pass(work: Path) -> Dict[str, bool]:
    work.mkdir(parents=True, exist_ok=True)
    exp = work / "exp"
    exp.mkdir()
    Image.fromarray(np.random.default_rng(1).integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(exp / "pub.png"), dpi=(300, 300))
    w1 = split_arcgis_exports_v135(exp, work / "pub", work / "ev", dry_run=False)["ok"]

    w2 = map_corridor_v135(
        {"Boshi Rd. (North)": 0.55},
        [{"name": "Boshi Rd.", "flow_pcu_h": 550.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd.": "boshi_corridor"},
    )["ok"]

    (work / "b.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
    (work / "o.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1.0 0.0" volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
    rdir = work / "res"
    rdir.mkdir()
    for i in (1, 2, 3):
        c = sqlite3.connect(str(rdir / "{}.db".format(i)))
        c.execute("CREATE TABLE {} (DELAYAVG REAL)".format(NET_TABLE))
        c.execute("INSERT INTO {} VALUES (3.2)".format(NET_TABLE))
        c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
        c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (2.1)")
        c.commit()
        c.close()
    w3 = verify_equal_demand_v135(work / "b.inpx", work / "o.inpx")["ok"] and verify_sqlite_watchdog_v135(rdir, expected_seeds=3)["ok"]

    utdf = {
        "LAYOUT.csv": [["INTID"], [101]], "LANES.csv": [["INTID"], [101]],
        "VOLUMES.csv": [["INTID"], [101]], "TIMING.csv": [["INTID"], [101]],
        "PHASING.csv": [["INTID"], [101]],
    }
    w4 = write_utdf_atomic_v135(utdf, work / "utdf_ok")["ok"]

    doc = Document()
    doc.sections[0].footer.paragraphs[0]._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    h = doc.add_paragraph("1. Verified Section")
    h.paragraph_format.keep_with_next = True
    doc.add_paragraph("2026.12.09 外业调查复核完成，覆盖 24 条走廊。")
    doc.add_paragraph("图")
    dp = work / "ok.docx"
    doc.save(str(dp))
    dg = gate_docx_v135(dp)["ok"]
    return {"arcgis": w1, "transcad": w2, "vissim": w3, "synchro": w4, "docx_gate": dg}


def run_six_persona_uat_v135() -> Dict[str, Any]:
    personas: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="atsv_v135_6user_") as tmp:
        root = Path(tmp)

        # U01: Standard Student (verifies N-01 date line + caption '图' do NOT false-trigger!)
        p1 = _make_clean_4sw_pass(root / "u01")
        personas.append({"user": "U01_Standard_Student", "attack_defended": True, "sw": p1, "ok": all(p1.values())})

        # U02: Careless Novice (N-03 NUMPAGES spoof blocked! + N-02 week3_report.docx preserved!)
        u2 = root / "u02"
        u2.mkdir()
        d_spoof = Document()
        fp = d_spoof.sections[0].footer.paragraphs[0]
        fp.add_run("PAGE ")
        fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
        d_spoof.save(str(u2 / "spoof.docx"))
        pub2 = u2 / "pub2"
        pub2.mkdir()
        (pub2 / "week3_report.docx").write_text("KEEP USER REPORT", encoding="utf-8")
        ex2 = u2 / "ex2"
        ex2.mkdir()
        Image.fromarray(np.random.default_rng(2).integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(ex2 / "a.png"), dpi=(300, 300))
        sp2 = split_arcgis_exports_v135(ex2, pub2, u2 / "ev2", dry_run=False)
        atk2 = (not gate_docx_v135(u2 / "spoof.docx")["ok"]) and sp2["ok"] and (pub2 / "week3_report.docx").exists()
        p2 = _make_clean_4sw_pass(u2 / "clean")
        personas.append({"user": "U02_Careless_Novice", "attack_defended": atk2, "sw": p2, "ok": atk2 and all(p2.values())})

        # U03: Empty/Gap Watchdog Tester (N-04 expected_seeds=0 rejected + S1-21 1/2/4.db gap rejected!)
        u3 = root / "u03"
        u3.mkdir()
        e3 = u3 / "empty"
        e3.mkdir()
        g3 = u3 / "gap"
        g3.mkdir()
        for idx in (1, 2, 4):
            c = sqlite3.connect(str(g3 / "{}.db".format(idx)))
            c.execute("CREATE TABLE {} (DELAYAVG REAL)".format(NET_TABLE))
            c.execute("INSERT INTO {} VALUES (3.0)".format(NET_TABLE))
            c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
            c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (2.0)")
            c.commit()
            c.close()
        atk3 = (
            verify_sqlite_watchdog_v135(e3, expected_seeds=0)["error_code"] == "ATSV-VIS-SEED-EXPECTATION-INVALID"
            and verify_sqlite_watchdog_v135(g3, expected_seeds=3)["error_code"] == "ATSV-VIS-SEED-SEQUENCE-GAP"
        )
        p3 = _make_clean_4sw_pass(u3 / "clean")
        personas.append({"user": "U03_Watchdog_Integrity", "attack_defended": atk3, "sw": p3, "ok": atk3 and all(p3.values())})

        # U04: Adversarial Fuzzer (N-05 MCP bad arg types -> -32602, N-06 .ps1 Chinese caught, N-07 UTDF string row rejected!)
        u4 = root / "u04"
        u4.mkdir()
        (u4 / "ok.cmd").write_bytes(b"echo ok\r\n")
        (u4 / "bad.ps1").write_bytes("Write-Host 中文\r\n".encode("utf-8"))
        m1 = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "atsv_docx_gate", "arguments": {"docx_path": ["bad"]}}})
        m2 = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "vissim_sqlite_watchdog", "arguments": {"results_dir": str(u4), "expected_seeds": "abc"}}})
        u_bad = write_utdf_atomic_v135({"LAYOUT.csv": "INTID,NBLANES", "LANES.csv": [[1]], "VOLUMES.csv": [[1]], "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, u4 / "utdf_bad")
        atk4 = (
            m1["error"]["code"] == -32602
            and m2["error"]["code"] == -32602
            and (not scan_shell_ascii_v135(u4)["ok"])
            and u_bad["error_code"] == "ATSV-SYN-BAD-ROW-SHAPE"
        )
        p4 = _make_clean_4sw_pass(u4 / "clean")
        personas.append({"user": "U04_Adversarial_Fuzzer", "attack_defended": atk4, "sw": p4, "ok": atk4 and all(p4.values())})

        # U05: Rerun Preserver (N-08 handnote.txt survives rerun while stale ATSV PNG is cleaned + S1-20 9000x3000 @300DPI banner rejected!)
        u5 = root / "u05"
        ex5 = u5 / "ex5"
        ex5.mkdir(parents=True)
        pub5 = u5 / "pub5"
        Image.fromarray(np.random.default_rng(5).integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(ex5 / "f1.png"), dpi=(300, 300))
        split_arcgis_exports_v135(ex5, pub5, u5 / "ev5", dry_run=False)
        (pub5 / "handnote.txt").write_text("USER NOTE", encoding="utf-8")
        # Turn f1.png into a 9000x3000 300dpi banner (aspect 3.0 -> must demote to evidence & remove stale pub f1.png, keeping handnote.txt!)
        Image.fromarray(np.random.default_rng(6).integers(20, 230, (3000, 9000, 3), dtype=np.uint8)).save(str(ex5 / "f1.png"), dpi=(300, 300))
        sp5 = split_arcgis_exports_v135(ex5, pub5, u5 / "ev5", dry_run=False)
        atk5 = (sp5["counts"]["publication"] == 0) and (not (pub5 / "f1.png").exists()) and (pub5 / "handnote.txt").exists()
        p5 = _make_clean_4sw_pass(u5 / "clean")
        personas.append({"user": "U05_Rerun_UserFile_Safety", "attack_defended": atk5, "sw": p5, "ok": atk5 and all(p5.values())})

        # U06: Closed-Loop Power User (N-11 '1 0' == '1.0 0.0' + S3-12 cleaned alias + N-10 honest dimensionality flag)
        u6 = root / "u06"
        p6 = _make_clean_4sw_pass(u6)
        b01_diag = map_corridor_v135(
            {"Boshi Rd. (North)": 0.55},
            [{"name": "Boshi Rd.", "flow_pcu_h": 900.0, "capacity_pcu_h": 1000.0}],
            {"Boshi Rd.": "boshi"},
            same_dimensionality=False,
        )
        atk6 = b01_diag["corridor_coverage_ok"] and (not b01_diag["ok"]) and bool(b01_diag["disclosure"])
        personas.append({"user": "U06_ClosedLoop_PowerUser", "attack_defended": atk6, "sw": p6, "ok": atk6 and all(p6.values())})

    passed_u = sum(1 for p in personas if p["ok"])
    sw_runs = sum(sum(1 for k in ("arcgis", "transcad", "vissim", "synchro") if p["sw"][k]) for p in personas)
    return {"schema_version": "1.35", "ok": passed_u == 6 and sw_runs == 24, "users_passed": passed_u, "software_runs_passed": sw_runs, "personas": personas}


if __name__ == "__main__":
    res = run_six_persona_uat_v135()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    raise SystemExit(0 if res["ok"] else 1)
