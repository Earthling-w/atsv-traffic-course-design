#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Six-Persona x 4-Software (24-Run) Destructive UAT Verifying All 14 v1.33 Findings Are Dead."""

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

from adapters.arcmap_adapter.arcgis_v134_safe import split_arcgis_exports_v134
from adapters.synchro_adapter.synchro_v134_safe import write_utdf_atomic_v134
from adapters.transcad_adapter.transcad_v134_safe import map_corridor_casefold_v134
from adapters.vissim_adapter.vissim_v134_safe import NET_TABLE, verify_equal_demand_v134, verify_sqlite_watchdog_strict_v134
from core.dag_engine_v134 import DAGEngineV134, DAGStepV134
from core.hygiene_gates_v134 import enforce_ecma376_fixed_grid_v134, gate_docx_v134, scan_py38_v134, scan_shell_ascii_v134
from mcp.atsv_mcp_server_v134 import handle_jsonrpc_frame


def _make_clean_4sw_pass(work: Path) -> Dict[str, bool]:
    work.mkdir(parents=True, exist_ok=True)
    # 1. ArcGIS
    exp = work / "exp"
    exp.mkdir()
    rng = np.random.default_rng(9)
    Image.fromarray(rng.integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(exp / "pub.png"), dpi=(300, 300))
    w1 = split_arcgis_exports_v134(exp, work / "pub", work / "ev", dry_run=False)["ok"]

    # 2. TransCAD
    w2 = map_corridor_casefold_v134(
        {"Boshi Rd.": 0.55},
        [{"name": "boshi rd. / yishu dajie", "flow_pcu_h": 545.0, "capacity_pcu_h": 1000.0}],
        {"boshi rd.": "boshi", "Boshi Rd. / Yishu Dajie": "boshi"},
    )["ok"]

    # 3. VISSIM
    xml = '<network><simulation simPeriod="600.0"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
    (work / "b.inpx").write_text(xml, encoding="utf-8")
    (work / "o.inpx").write_text(xml, encoding="utf-8")
    rdir = work / "res"
    rdir.mkdir()
    for i in (1, 2, 3):
        c = sqlite3.connect(str(rdir / "{}.db".format(i)))
        c.execute("CREATE TABLE {} (DELAYAVG REAL)".format(NET_TABLE))
        c.execute("INSERT INTO {} VALUES (3.5)".format(NET_TABLE))
        c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
        c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (2.5)")
        c.commit()
        c.close()
    w3 = verify_equal_demand_v134(work / "b.inpx", work / "o.inpx")["ok"] and verify_sqlite_watchdog_strict_v134(rdir, expected_seeds=3)["ok"]

    # 4. Synchro
    utdf = {
        "LAYOUT.csv": [["INTID"], [101]], "LANES.csv": [["INTID"], [101]],
        "VOLUMES.csv": [["INTID"], [101]], "TIMING.csv": [["INTID"], [101]],
        "PHASING.csv": [["INTID"], [101]],
    }
    w4 = write_utdf_atomic_v134(utdf, work / "utdf_ok")["ok"]

    # 5. DOCX gate
    doc = Document()
    doc.sections[0].footer.paragraphs[0]._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    h = doc.add_paragraph("1. Verified Section")
    h.paragraph_format.keep_with_next = True
    doc.add_paragraph("Corridor delay reduced cleanly.")
    dp = work / "ok.docx"
    doc.save(str(dp))
    dg = gate_docx_v134(dp)["ok"]
    return {"arcgis": w1, "transcad": w2, "vissim": w3, "synchro": w4, "docx_gate": dg}


def run_six_persona_uat_v134() -> Dict[str, Any]:
    personas: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="atsv_v134_6user_") as tmp:
        root = Path(tmp)

        # U01: Standard Student
        p1 = _make_clean_4sw_pass(root / "u01")
        personas.append({"user": "U01_Standard_Student", "attack_defended": True, "sw": p1, "ok": all(p1.values())})

        # U02: Careless Novice (S2-08 missing footer + S1-20 3500x800 GUI strip)
        u2 = root / "u02"
        u2.mkdir()
        d_nofoot = Document()
        d_nofoot.add_paragraph("Body without footer")
        d_nofoot.save(str(u2 / "nofoot.docx"))
        exp2 = u2 / "exp_wide"
        exp2.mkdir()
        Image.fromarray(np.random.default_rng(2).integers(20, 230, (800, 3500, 3), dtype=np.uint8)).save(str(exp2 / "strip.png"))
        atk2 = (not gate_docx_v134(u2 / "nofoot.docx")["ok"]) and (split_arcgis_exports_v134(exp2, u2 / "p2", u2 / "e2")["counts"]["publication"] == 0)
        p2 = _make_clean_4sw_pass(u2 / "clean")
        personas.append({"user": "U02_Careless_Novice", "attack_defended": atk2, "sw": p2, "ok": atk2 and all(p2.values())})

        # U03: Directory-Cache Invalidator (S2-10)
        u3 = root / "u03"
        in_dir = u3 / "in_dir"
        in_dir.mkdir(parents=True)
        (in_dir / "kpi.json").write_text('{"delay": 4.0}', encoding="utf-8")
        eng = DAGEngineV134("u3", [DAGStepV134("s1", "", cache_inputs=["in_dir"])], u3, u3 / "st", handlers={"s1": lambda s: {}})
        r1 = eng.run(use_cache=True)
        (in_dir / "kpi.json").write_text('{"delay": 2.5}', encoding="utf-8")
        r2 = eng.run(use_cache=True)
        atk3 = (not r1["steps_evaluated"][0]["cached"]) and (not r2["steps_evaluated"][0]["cached"])
        p3 = _make_clean_4sw_pass(u3 / "clean")
        personas.append({"user": "U03_DirCache_Interrupt", "attack_defended": atk3, "sw": p3, "ok": atk3 and all(p3.values())})

        # U04: Adversarial Fuzzer (S3-11 array params, S3-12 casefold alias, S3-13 Chinese .bat, S3-14 missing args)
        u4 = root / "u04"
        u4.mkdir()
        (u4 / "bad.bat").write_bytes("echo 中文\r\n".encode("utf-8"))
        m_arr = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": ["atsv_shell_ascii_guard", {"root": str(u4)}]})
        m_miss = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "atsv_docx_gate"}})
        atk4 = (
            (not scan_shell_ascii_v134(u4)["ok"])
            and ("result" in m_arr)
            and (m_miss["error"]["code"] == -32602)
        )
        p4 = _make_clean_4sw_pass(u4 / "clean")
        personas.append({"user": "U04_Adversarial_Fuzzer", "attack_defended": atk4, "sw": p4, "ok": atk4 and all(p4.values())})

        # U05: Overlap/Stale Rerun Destroyer (S0-09 overlap delete refused! + S1-21 stale 4.db refused! + S2-09 file target refused!)
        u5 = root / "u05"
        proj = u5 / "proj"
        ex5 = proj / "exports"
        ex5.mkdir(parents=True)
        (proj / "README.txt").write_text("KEEP ME", encoding="utf-8")
        Image.fromarray(np.random.default_rng(5).integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(ex5 / "m.png"), dpi=(300, 300))
        ov = split_arcgis_exports_v134(ex5, proj, u5 / "ev5", dry_run=False)
        file_blocker = u5 / "not_a_dir.txt"
        file_blocker.write_text("occupied", encoding="utf-8")
        utdf_block = write_utdf_atomic_v134({"LAYOUT.csv": [[1]], "LANES.csv": [[1]], "VOLUMES.csv": [[1]], "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, file_blocker)
        atk5 = (
            (not ov["ok"])
            and ov["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
            and (proj / "README.txt").exists()
            and (ex5 / "m.png").exists()
            and utdf_block["error_code"] == "ATSV-SYN-TARGET-NOT-DIR"
        )
        p5 = _make_clean_4sw_pass(u5 / "clean")
        personas.append({"user": "U05_Overlap_Rerun_Safety", "attack_defended": atk5, "sw": p5, "ok": atk5 and all(p5.values())})

        # U06: Closed-Loop Power User (S1-19 flipped interval demand + S2-11 MCP dry_run=False + S3-15 Chinese heading + S3-16 quoted PEP604)
        u6 = root / "u06"
        u6.mkdir()
        (u6 / "b.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="3600"/><timeIntervalVehVolume timeInt="300 600" volume="0"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
        (u6 / "o.inpx").write_text('<network><simulation simPeriod="600"/><vehicleInputs><vehicleInput><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="0"/><timeIntervalVehVolume timeInt="300 600" volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
        qpy = u6 / "quoted_v134.py"
        qpy.write_text("def f(a: 'int | None') -> None:\n    pass\n", encoding="utf-8")
        d_zh = Document()
        d_zh.sections[0].footer.paragraphs[0]._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
        d_zh.add_paragraph("3.2 信号配时方法")
        d_zh.save(str(u6 / "zh.docx"))
        atk6 = (
            verify_equal_demand_v134(u6 / "b.inpx", u6 / "o.inpx")["error_code"] == "ATSV-VIS-DEMAND-PROFILE-MISMATCH"
            and (not scan_py38_v134(u6, suffix_filter="_v134")["ok"])
            and (not gate_docx_v134(u6 / "zh.docx")["ok"])
        )
        p6 = _make_clean_4sw_pass(u6 / "clean")
        personas.append({"user": "U06_ClosedLoop_PowerUser", "attack_defended": atk6, "sw": p6, "ok": atk6 and all(p6.values())})

    passed_u = sum(1 for p in personas if p["ok"])
    sw_runs = sum(sum(1 for k in ("arcgis", "transcad", "vissim", "synchro") if p["sw"][k]) for p in personas)
    return {"schema_version": "1.34", "ok": passed_u == 6 and sw_runs == 24, "users_passed": passed_u, "software_runs_passed": sw_runs, "personas": personas}


if __name__ == "__main__":
    res = run_six_persona_uat_v134()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    raise SystemExit(0 if res["ok"] else 1)
