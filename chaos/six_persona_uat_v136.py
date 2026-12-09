# -*- coding: utf-8 -*-
"""
ATSV v1.36 Six-Persona x Four-Software (24-Run) Destructive UAT Simulator.
Python 3.8.10 compatible.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List

try:
    from PIL import Image  # type: ignore
except Exception:
    Image = None  # type: ignore

try:
    from docx import Document  # type: ignore
    from docx.oxml import OxmlElement  # type: ignore
    from docx.oxml.ns import qn  # type: ignore
except Exception:
    Document = None  # type: ignore

# Allow standalone execution from repo root
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from adapters.arcmap_adapter.arcgis_v136_precision import split_arcgis_exports_v136
from adapters.synchro_adapter.synchro_v136_precision import write_utdf_atomic_v136
from adapters.transcad_adapter.transcad_v136_precision import match_corridors_v136
from adapters.vissim_adapter.vissim_v136_precision import (
    verify_equal_demand_v136,
    verify_vissim_seeds_v136,
)
from core.hygiene_gates_v136 import gate_docx_v136, scan_shell_ascii_v136
from mcp.atsv_mcp_server_v136 import ATSVMCPServerV136


def _make_png(path: Path, w: int, h: int, dpi: int = 300) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if Image is not None:
        im = Image.new("RGB", (w, h), (220, 235, 245))
        im.save(str(path), dpi=(dpi, dpi))
    else:
        path.write_bytes(b"\x89PNG\r\n\x1a\n")


def _make_seed_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS metrics(id INTEGER PRIMARY KEY, delay REAL);")
        conn.execute("INSERT INTO metrics(delay) VALUES (12.5);")
        conn.commit()
    finally:
        conn.close()


def _make_inpx(path: Path, ti_str: str = "1 0", vol: float = 1200.0) -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<network><simulation simPeriod="3600"/>'
        '<vehicleInputs><vehicleInput no="1" link="10">'
        '<timeIntVehVols><timeIntVehVolume timeInt="%s" volume="%s"/></timeIntVehVols>'
        '</vehicleInput></vehicleInputs></network>'
    ) % (ti_str, str(vol))
    with open(str(path), "w", encoding="utf-8", newline="\n") as f:
        f.write(xml)


def _make_utdf_tables() -> Dict[str, List[List[str]]]:
    return {
        "LAYOUT.csv": [["INTID", "X", "Y"], ["1", "100", "200"]],
        "LANES.csv": [["INTID", "NBLANES"], ["1", "2"]],
        "VOLUMES.csv": [["INTID", "NBVOL"], ["1", "850"]],
        "TIMING.csv": [["INTID", "CYCLE"], ["1", "110"]],
        "PHASING.csv": [["INTID", "PHASE"], ["1", "2"]],
    }


def _make_valid_docx(path: Path, page_in_header: bool = False) -> None:
    doc = Document()
    h = doc.add_heading("1.2 交通仿真分析", level=1)
    h.paragraph_format.keep_with_next = True
    doc.add_paragraph("2026.12.09 外业调查复核完成。")
    doc.add_paragraph("2.5 s 延误下降 35.78%，1.5倍载客率提升，3.0% 的增长率稳定。")
    doc.add_paragraph("图")
    sec = doc.sections[0]
    target = sec.header if page_in_header else sec.footer
    p = target.paragraphs[0]
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    p._p.append(fld)
    doc.save(str(path))


def _run_4sw_baseline(work: Path) -> Dict[str, bool]:
    src = work / "arc_src"
    pub = work / "arc_pub"
    ev = work / "arc_ev"
    _make_png(src / "fig_map.png", 2400, 1800, 300)
    _make_png(src / "preview.png", 800, 600, 96)
    arc = split_arcgis_exports_v136(str(src), str(pub), str(ev))

    tc = match_corridors_v136(
        {"Boshi Rd. (North)": 0.82, "Xifeng Rd. (North (old))": 0.74, "Ziwu Ave.": 0.65},
        {"boshi_rd": 0.81, "xifeng_rd": 0.75, "ziwu_ave": 0.66},
        aliases={"Boshi Rd.": "boshi_rd"},
    )

    b_inpx = work / "base.inpx"
    o_inpx = work / "opt.inpx"
    _make_inpx(b_inpx, "1 0", 1200.0)
    _make_inpx(o_inpx, "1.0 0.0", 1200.0)
    eq = verify_equal_demand_v136(str(b_inpx), str(o_inpx))
    sdir = work / "seeds"
    for i in (1, 2, 3):
        _make_seed_db(sdir / ("%d.db" % i))
    wd = verify_vissim_seeds_v136(str(sdir), expected_seeds=3)

    utdf = write_utdf_atomic_v136(_make_utdf_tables(), str(work / "utdf"))

    docp = work / "report.docx"
    _make_valid_docx(docp, page_in_header=False)
    dg = gate_docx_v136(str(docp))

    return {
        "arcgis": bool(arc["ok"]),
        "transcad": bool(tc["ok"]),
        "vissim": bool(eq["ok"] and wd["ok"]),
        "synchro": bool(utdf["ok"]),
        "docx_gate": bool(dg["ok"]),
    }


def run_six_persona_uat_v136() -> Dict[str, Any]:
    mcp = ATSVMCPServerV136()
    personas_out: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="atsv_v136_uat_") as tmp:
        root = Path(tmp)

        # U01: Standard Student (P-01 numeric-unit sentences + P-10 header PAGE)
        w1 = root / "u01"
        sw1 = _run_4sw_baseline(w1)
        hdr_doc = w1 / "hdr_report.docx"
        _make_valid_docx(hdr_doc, page_in_header=True)
        g_hdr = gate_docx_v136(str(hdr_doc))
        atk1 = bool(g_hdr["ok"] and g_hdr["page_field_location"] == "header")
        personas_out.append({"user": "U01_Standard_Student", "sw": sw1, "attack_defended": atk1, "ok": all(sw1.values()) and atk1})

        # U02: Careless Novice (P-02 dir named .docx + truncated zip)
        w2 = root / "u02"
        sw2 = _run_4sw_baseline(w2)
        fake_dir_docx = w2 / "fake_dir.docx"
        fake_dir_docx.mkdir(parents=True, exist_ok=True)
        g_dir = gate_docx_v136(str(fake_dir_docx))
        trunc_zip = w2 / "trunc.docx"
        with zipfile.ZipFile(str(trunc_zip), "w") as zf:
            zf.writestr("dummy.txt", "hello")
        g_trunc = gate_docx_v136(str(trunc_zip))
        atk2 = (g_dir["error_code"] == "ATSV-DOCX-INVALID-OOXML") and (g_trunc["error_code"] == "ATSV-DOCX-INVALID-OOXML")
        personas_out.append({"user": "U02_Careless_Novice", "sw": sw2, "attack_defended": atk2, "ok": all(sw2.values()) and atk2})

        # U03: Cross-Dir Recovery (P-03 lost ledger stale cleanup + P-04 missing src_dir + bool expected_seeds)
        w3 = root / "u03"
        sw3 = _run_4sw_baseline(w3)
        # Preserve user file, delete both ledgers, downgrade fig_map.png -> 9000x3000 banner
        (w3 / "arc_pub" / "week3_report.docx").write_text("user", encoding="utf-8")
        for lf in (".atsv_managed_files.json", ".atsv_managed_files.bak.json"):
            lp = w3 / "arc_pub" / lf
            if lp.exists():
                lp.unlink()
        _make_png(w3 / "arc_src" / "fig_map.png", 9000, 3000, 300)
        res_p03 = split_arcgis_exports_v136(str(w3 / "arc_src"), str(w3 / "arc_pub"), str(w3 / "arc_ev"))
        res_p04 = split_arcgis_exports_v136(str(w3 / "nonexistent_src"), str(w3 / "p4"), str(w3 / "e4"))
        res_bool = verify_vissim_seeds_v136(str(w3 / "seeds"), expected_seeds=True)
        atk3 = (
            (not (w3 / "arc_pub" / "fig_map.png").exists())
            and (w3 / "arc_pub" / "week3_report.docx").exists()
            and ("fig_map.png" in res_p03["removed_stale"])
            and (res_p04["error_code"] == "ATSV-ARC-SOURCE-MISSING")
            and (res_bool["error_code"] == "ATSV-VIS-SEED-EXPECTATION-INVALID")
        )
        personas_out.append({"user": "U03_Recovery_Student", "sw": sw3, "attack_defended": atk3, "ok": all(sw3.values()) and atk3})

        # U04: Adversarial Fuzzer (P-05 UTDF subdir trap + N-05 MCP unknown key + N-11 non-numeric timeInt)
        w4 = root / "u04"
        sw4 = _run_4sw_baseline(w4)
        trap_dir = w4 / "utdf_trap"
        (trap_dir / "TIMING.csv").mkdir(parents=True, exist_ok=True)
        res_p05 = write_utdf_atomic_v136(_make_utdf_tables(), str(trap_dir))
        mcp_extra = json.loads(mcp.handle_json(json.dumps({
            "jsonrpc": "2.0", "id": 99, "method": "tools/call",
            "params": {"name": "docx_quality_gate", "arguments": {"docx_path": str(w4 / "report.docx"), "typo_param": 1}},
        })))
        bad_ti_a = w4 / "bad_a.inpx"
        bad_ti_b = w4 / "bad_b.inpx"
        _make_inpx(bad_ti_a, "a b", 100.0)
        _make_inpx(bad_ti_b, "x y", 100.0)
        res_ti = verify_equal_demand_v136(str(bad_ti_a), str(bad_ti_b))
        atk4 = (
            (res_p05["error_code"] == "ATSV-SYN-TARGET-NOT-FILE")
            and (mcp_extra.get("error", {}).get("code") == -32602)
            and (res_ti["error_code"] == "ATSV-VIS-INVALID-TIMEINT")
        )
        personas_out.append({"user": "U04_Adversarial_Fuzzer", "sw": sw4, "attack_defended": atk4, "ok": all(sw4.values()) and atk4})

        # U05: Rerun Overwriter (P-06, P-07, P-12 empty paths must not touch CWD)
        w5 = root / "u05"
        sw5 = _run_4sw_baseline(w5)
        cwd_guard = w5 / "isolated_cwd"
        cwd_guard.mkdir(parents=True, exist_ok=True)
        old_cwd = os.getcwd()
        try:
            os.chdir(str(cwd_guard))
            r_p06 = split_arcgis_exports_v136(str(w5 / "arc_src"), "", str(w5 / "ev5"))
            r_p12 = split_arcgis_exports_v136("", str(w5 / "pub5"), str(w5 / "ev5"))
            r_p07 = write_utdf_atomic_v136(_make_utdf_tables(), "")
            cwd_files = list(cwd_guard.iterdir())
        finally:
            os.chdir(old_cwd)
        atk5 = (
            (r_p06["error_code"] == "ATSV-ARC-EMPTY-PATH")
            and (r_p12["error_code"] == "ATSV-ARC-EMPTY-PATH")
            and (r_p07["error_code"] == "ATSV-SYN-EMPTY-TARGET")
            and (len(cwd_files) == 0)
        )
        personas_out.append({"user": "U05_Rerun_Safety", "sw": sw5, "attack_defended": atk5, "ok": all(sw5.values()) and atk5})

        # U06: Closed-Loop Power User (P-08 raw coverage denominator + P-09 \\?\ overlap + P-11 .psm1 ASCII)
        w6 = root / "u06"
        sw6 = _run_4sw_baseline(w6)
        r_p08 = match_corridors_v136(
            {"Rd A (N)": 0.5, "Rd A (S)": 0.5, "Rd B": 0.6, "Rd Missing": 0.7},
            {"rd_a": 0.5, "rd_b": 0.6},
            aliases={"Rd A (N)": "rd_a", "Rd A (S)": "rd_a"},
            min_coverage=0.80,
        )
        dev_src = "\\\\?\\" + str(w6 / "arc_src")
        r_p09 = split_arcgis_exports_v136(str(w6 / "arc_src"), dev_src, str(w6 / "ev6"))
        sh_dir = w6 / "scripts_ascii"
        sh_dir.mkdir(parents=True, exist_ok=True)
        (sh_dir / "ok.cmd").write_text("@echo off\n", encoding="utf-8")
        (sh_dir / "bad.psm1").write_text("# 中文模块\n", encoding="utf-8")
        r_p11 = scan_shell_ascii_v136(str(sh_dir))
        atk6 = (
            (r_p08["raw_corridor_count"] == 4)
            and (r_p08["coverage_ratio_raw"] == 0.75)
            and (not r_p08["corridor_coverage_ok"])
            and (r_p09["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE")
            and (not r_p11["ok"])
            and (r_p11["counts_by_ext"][".psm1"] == 1)
        )
        personas_out.append({"user": "U06_ClosedLoop_PowerUser", "sw": sw6, "attack_defended": atk6, "ok": all(sw6.values()) and atk6})

    users_passed = sum(1 for p in personas_out if p["ok"])
    sw_passed = sum(
        sum(1 for k in ("arcgis", "transcad", "vissim", "synchro") if p["sw"][k])
        for p in personas_out
    )
    return {
        "schema_version": "1.36",
        "ok": (users_passed == 6 and sw_passed == 24),
        "users_passed": users_passed,
        "software_runs_passed": sw_passed,
        "personas": personas_out,
    }


if __name__ == "__main__":
    print(json.dumps(run_six_persona_uat_v136(), ensure_ascii=False, indent=2))
