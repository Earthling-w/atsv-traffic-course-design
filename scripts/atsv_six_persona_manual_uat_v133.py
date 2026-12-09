#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Stage-3 manual six-persona UAT: six habits, each walking ArcGIS -> TransCAD -> VISSIM
-> Synchro -> DOCX + MCP for real, with every newly discovered defect reproduced by executable evidence.

This is deliberately NOT a re-run of chaos/six_persona_uat_v133.py (that one is the green-path simulator).
Here each persona behaves differently and is allowed to break things; every finding must be reproduced
in-process so the report can quote a runnable proof instead of an opinion.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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
    verify_equal_demand_v133,
    verify_same_source_provenance_v133,
    verify_sqlite_watchdog_v133,
)
from core.dag_engine_v133 import DAGEngineV133, DAGStepV133
from core.hygiene_gates_v133 import (
    detect_bilingual_widow_lines_v133,
    enforce_ooxml_fixed_grid_v133,
    gate_docx_strict_v133,
    scan_cmd_ascii_non_vacuous_v133,
    scan_py38_non_vacuous_v133,
)
from mcp.atsv_mcp_server_v133 import TOOLS_CATALOG, handle_jsonrpc_frame

FINDINGS: List[Dict[str, Any]] = []
STEPS: List[Dict[str, Any]] = []


def _step(persona: str, software: str, action: str, ok: bool, note: str) -> None:
    STEPS.append({"persona": persona, "software": software, "action": action, "ok": bool(ok), "note": note})


def _finding(fid: str, severity: str, title: str, evidence: str, patch: str, module: str) -> None:
    FINDINGS.append({"id": fid, "severity": severity, "title": title, "evidence": evidence,
                     "suggested_patch": patch, "module": module})


def _png(path: Path, w: int, h: int, dpi: Any = (300, 300), seed: int = 1, blank: bool = False) -> None:
    if blank:
        arr = np.zeros((h, w, 3), dtype=np.uint8)
    else:
        arr = np.random.default_rng(seed).integers(20, 230, (h, w, 3), dtype=np.uint8)
    im = Image.fromarray(arr)
    if dpi is None:
        im.save(str(path))
    else:
        im.save(str(path), dpi=dpi)


def _vissim_pair(root: Path, seeds: int = 3, extra_seed: bool = False) -> Dict[str, Any]:
    root.mkdir(parents=True, exist_ok=True)
    inpx = ('<?xml version="1.0" encoding="UTF-8"?><network><simulation simPeriod="600.0"/>'
            '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>'
            '<timeIntervalVehVolume timeInt="1 0" volume="3600.0"/>'
            '</timeIntVehVols></vehicleInput></vehicleInputs></network>')
    out: Dict[str, Any] = {}
    for key in ("b_inpx", "o_inpx"):
        p = root / (key + ".inpx")
        p.write_text(inpx, encoding="utf-8")
        out[key] = p
    n = seeds + (1 if extra_seed else 0)
    for key in ("b_dir", "o_dir"):
        d = root / key
        d.mkdir(parents=True, exist_ok=True)
        for i in range(1, n + 1):
            c = sqlite3.connect(str(d / "{}.db".format(i)))
            c.execute("CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass (ARG_VEHICLECLASS TEXT, DELAYAVG REAL)")
            c.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES ('ALL', 4.0)")
            c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
            c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (3.0)")
            c.commit()
            c.close()
        out[key] = d
    return out


def _docx(path: Path, with_footer: bool = True, heading: str = "1. Verified Report Section",
          keep_next: bool = True) -> None:
    doc = Document()
    if with_footer:
        fp = doc.sections[0].footer.paragraphs[0]
        fp._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    p = doc.add_paragraph(heading)
    p.paragraph_format.keep_with_next = keep_next
    doc.add_paragraph("Delay changed by \u221235.78% and speed by +13.12%.")
    t = doc.add_table(rows=2, cols=2)
    enforce_ooxml_fixed_grid_v133(t, [3.6, 12.4])
    doc.save(str(path))


def _four_software_chain(P: str, base: Path, tag: str, ext: str = ".png", utf16_prj: bool = False,
                         seeds: int = 3) -> None:
    """The literal requirement: every persona walks ArcGIS -> TransCAD -> VISSIM -> Synchro -> DOCX + MCP."""
    w = base / ("chain_" + tag)
    w.mkdir(parents=True, exist_ok=True)

    shp = w / "gis"
    shp.mkdir()
    for e in (".shp", ".dbf", ".shx"):
        (shp / ("roads" + e)).write_bytes(b"x")
    prj = 'PROJCS["WGS_1984_UTM_Zone_49N"]'
    if utf16_prj:
        (shp / "roads.prj").write_bytes(prj.encode("utf-16"))
    else:
        (shp / "roads.prj").write_text(prj, encoding="utf-8")
    a = audit_shapefiles_v133(shp)
    exp = w / "exports"
    exp.mkdir()
    _png(exp / ("map_pub" + ext), 3300, 2550, seed=hash(tag) % 97 + 5)
    _png(exp / "gui_ev.png", 800, 600, dpi=(96, 96), seed=hash(tag) % 89 + 7)
    s = split_arcgis_exports_v133(exp, w / "pub", w / "ev", dry_run=False)
    _step(P, "ArcGIS", "[" + tag + "] Shapefile 审校 + B20 分流",
          a["ok"] and s["ok"] and s["counts"]["publication"] == 1,
          "shp_utm={} counts={}".format(a["utm49n_pass_count"], s["counts"]))

    m = w / "map.map"
    m.write_bytes(b"HEADER WGS_1984_UTM_Zone_49N EPSG:32649")
    t = inspect_map_projection_strict_v133(m)
    al = map_corridor_with_alias_table_v133(
        {"Xifeng Rd.": 0.68, "Boshi Rd.": 0.55},
        [{"name": "Xifeng Rd. (Core North)", "flow_pcu_h": 670.0, "capacity_pcu_h": 1000.0},
         {"name": "Boshi Rd. / Yishu Dajie", "flow_pcu_h": 560.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd. / Yishu Dajie": "boshi", "Boshi Rd.": "boshi",
         "Xifeng Rd.": "xifeng", "Xifeng Rd. (Core North)": "xifeng"})
    _step(P, "TransCAD", "[" + tag + "] 投影连续性 + 走廊别名表", t["ok"] and al["ok"],
          "utm49n={} cov={} mae={}".format(t["utm49n_detected"], al.get("coverage_ratio"), al.get("mae_peak_vc")))

    v = _vissim_pair(w / "vis", seeds=seeds)
    eq = verify_equal_demand_v133(v["b_inpx"], v["o_inpx"])
    wd = verify_sqlite_watchdog_v133(v["b_dir"], expected_seeds=seeds)
    ss = verify_same_source_provenance_v133(v["b_dir"], v["o_dir"])
    _step(P, "VISSIM", "[" + tag + "] 等需求 + 看门狗 + 同源", eq["ok"] and wd["ok"] and ss["ok"],
          "eq={} wd={} same={}".format(eq["ok"], wd["ok"], ss["ok"]))

    csv_p = w / "turns.csv"
    csv_p.write_text("INTID,EBL,EBT,WBR,NBT,SBT,data_source\n101,120,520,180,310,290,field_survey_2026\n",
                     encoding="utf-8")
    tv = validate_turning_worksheet_v133(csv_p)
    utdf = {
        "LAYOUT.csv": [["INTID", "X", "Y"], [101, 0, 0]],
        "LANES.csv": [["INTID", "LANES"], [101, 2]],
        "VOLUMES.csv": [["INTID", "EBT", "NBT"], [101, 520, 310]],
        "TIMING.csv": [["INTID", "CYCLE_S"], [101, 62.0]],
        "PHASING.csv": [["INTID", "PHASE_ID"], [101, 1]],
    }
    ur = write_utdf_atomic_v133(utdf, w / "utdf_out")
    wb = webster_optimal_timing_v133([0.30, 0.25])
    rp = parse_synchro_hcm_report_v133("Cycle Length (s): 62.0\nHCM 6th Control Delay (s): 15.65\nHCM 6th LOS: B\n")
    _step(P, "Synchro", "[" + tag + "] 转向表 + UTDF 5 表 + Webster + HCM",
          tv["ok"] and ur["ok"] and wb["ok"] and rp["ok"],
          "turns={} utdf={} cycle={} delay={}".format(tv["ok"], ur["ok"], wb["optimal_cycle_s"], rp["control_delay_s"]))

    d = w / "report.docx"
    _docx(d)
    g = gate_docx_strict_v133(d)
    lst = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 30, "method": "tools/list"})
    _step(P, "DOCX+MCP", "[" + tag + "] 交付门禁 + tools/list",
          g["ok"] and len(lst["result"]["tools"]) == 14,
          "size={}MB issues={} tools={}".format(g["size_mb"], g["issue_count"], len(lst["result"]["tools"])))


# ---------------------------------------------------------------- persona 1
def persona_1(tmp: Path) -> None:
    P = "U01 规范学生"
    _four_software_chain(P, tmp / "u01", "规范")
    w = tmp / "u01"
    shp = w / "gis"
    shp.mkdir(parents=True, exist_ok=True)
    for e in (".shp", ".dbf", ".shx"):
        (shp / ("roads" + e)).write_bytes(b"x")
    (shp / "roads.prj").write_text('PROJCS["WGS_1984_UTM_Zone_49N"]', encoding="utf-8")
    a = audit_shapefiles_v133(shp)
    _step(P, "ArcGIS", "Shapefile 三件套 + WGS84 UTM 49N 审校", a["ok"],
          "shp={} utm_pass={}".format(a["shp_count"], a["utm49n_pass_count"]))

    exp = w / "exports"
    exp.mkdir(parents=True, exist_ok=True)
    _png(exp / "map_pub.png", 3300, 2550, seed=11)
    _png(exp / "gui_ev.png", 800, 600, dpi=(96, 96), seed=12)
    s = split_arcgis_exports_v133(exp, w / "pub", w / "ev", dry_run=False)
    _step(P, "ArcGIS", "B20 出版图 / GUI 证据分流", s["ok"], "counts={}".format(s["counts"]))

    m = w / "0662Map.map"
    m.write_bytes(b"HEADER WGS_1984_UTM_Zone_49N EPSG:32649")
    t = inspect_map_projection_strict_v133(m)
    _step(P, "TransCAD", ".map 投影连续性检查", t["ok"], "utm49n={}".format(t["utm49n_detected"]))

    al = map_corridor_with_alias_table_v133(
        {"Xifeng Rd.": 0.68, "Boshi Rd.": 0.55},
        [{"name": "Xifeng Rd. (Core North)", "flow_pcu_h": 670.0, "capacity_pcu_h": 1000.0},
         {"name": "Boshi Rd. / Yishu Dajie", "flow_pcu_h": 560.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd. / Yishu Dajie": "boshi", "Boshi Rd.": "boshi",
         "Xifeng Rd.": "xifeng", "Xifeng Rd. (Core North)": "xifeng"})
    _step(P, "TransCAD", "走廊别名表 V/C 比对", al["ok"],
          "cov={} mae={}".format(al.get("coverage_ratio"), al.get("mae_peak_vc")))

    v = _vissim_pair(w / "vis", seeds=3)
    eq = verify_equal_demand_v133(v["b_inpx"], v["o_inpx"])
    wd = verify_sqlite_watchdog_v133(v["b_dir"], expected_seeds=3)
    ss = verify_same_source_provenance_v133(v["b_dir"], v["o_dir"])
    _step(P, "VISSIM", "等需求 + SQLite 看门狗 + 同源核验", eq["ok"] and wd["ok"] and ss["ok"],
          "eq={} wd={} same={}".format(eq["ok"], wd["ok"], ss["ok"]))

    csv_p = w / "turns.csv"
    csv_p.write_text("INTID,EBL,EBT,WBR,NBT,SBT,data_source\n101,120,520,180,310,290,field_survey_2026\n",
                     encoding="utf-8")
    tv = validate_turning_worksheet_v133(csv_p)
    wb = webster_optimal_timing_v133([0.30, 0.25])
    rp = parse_synchro_hcm_report_v133("Cycle Length (s): 62.0\nHCM 6th Control Delay (s): 15.65\nHCM 6th LOS: B\n")
    _step(P, "Synchro", "转向表 + Webster + HCM .rpt", tv["ok"] and wb["ok"] and rp["ok"],
          "turns={} cycle={} delay={}".format(tv["ok"], wb["optimal_cycle_s"], rp["control_delay_s"]))

    d = w / "report.docx"
    _docx(d)
    g = gate_docx_strict_v133(d)
    _step(P, "DOCX", "交付门禁（页码/双符号/孤行/体积）", g["ok"], "size={}MB issues={}".format(g["size_mb"], g["issue_count"]))

    lst = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    _step(P, "MCP", "tools/list", len(lst["result"]["tools"]) == 14, "tools={}".format(len(lst["result"]["tools"])))


# ---------------------------------------------------------------- persona 2
def persona_2(tmp: Path) -> None:
    P = "U02 粗心新手"
    w = tmp / "u02 课设 副本"
    w.mkdir()
    _four_software_chain(P, w, "新手", ext=".tif", utf16_prj=True)
    _step(P, "环境", "带空格与中文的目录", True, str(w.name))

    bad = w / "bad_turns.csv"
    bad.write_text("INTID,EBT,data_source\n101,abc,field_2026\n", encoding="utf-8")
    tv = validate_turning_worksheet_v133(bad)
    _step(P, "Synchro", "把 'abc' 当流量填进去", (not tv["ok"]), "violations={}".format(tv["violation_count"]))

    txt = w / "fake.txt"
    txt.write_text("not a docx", encoding="utf-8")
    gt = gate_docx_strict_v133(txt)
    _step(P, "DOCX", "把 .txt 当 .docx 交付", (not gt["ok"]), "code={}".format(gt.get("error_code")))

    exp = w / "exp"
    exp.mkdir(parents=True, exist_ok=True)
    _png(exp / "map_pub.tif", 3300, 2550, seed=21)
    s = split_arcgis_exports_v133(exp, w / "pub", w / "ev", dry_run=False)
    _step(P, "ArcGIS", "导出成 .tif（非 .png）", s["ok"] and s["counts"]["publication"] == 1, "counts={}".format(s["counts"]))

    shp = w / "gis"
    shp.mkdir()
    for e in (".shp", ".dbf", ".shx"):
        (shp / ("roads" + e)).write_bytes(b"x")
    (shp / "roads.prj").write_bytes('PROJCS["WGS_1984_UTM_Zone_49N"]'.encode("utf-16"))
    a = audit_shapefiles_v133(shp)
    _step(P, "ArcGIS", "ArcMap 存出的 UTF-16 .prj", a["ok"], "utm_pass={}".format(a["utm49n_pass_count"]))

    # 忘记插页码就直接交稿
    d = w / "no_footer.docx"
    _docx(d, with_footer=False)
    g = gate_docx_strict_v133(d)
    _step(P, "DOCX", "正文没有页脚（等于没有页码）直接送检", (not g["ok"]), "ok={} issues={}".format(g["ok"], g["issues"]))
    if g["ok"]:
        _finding("S2-08", "S2",
                 "文档完全没有页脚时，页码门禁被静默跳过 —— 缺页码仍判通过",
                 "python-docx 新建、不加 footer 的文档走 gate_docx_strict_v133 得到 ok=True / issue_count=0；"
                 "因为实现是 `footer_xmls = [...]; if footer_xmls and not has_page_field` —— 空列表直接短路，"
                 "等于“没有页脚 = 没有页码问题”。与 S1-15 同族：误判从“假阳性”翻成了“假阴性”。",
                 "把条件改为“页码必须在任一页脚中出现”：`if not has_page_field: issues.append(...)`，"
                 "并让 footer 缺失本身也计一条 `footer_missing`。",
                 "core/hygiene_gates_v133.py: gate_docx_strict_v133")

    # GUI 截图 3500px 宽、无 pHYs
    gd = w / "gui_shots"
    gd.mkdir()
    _png(gd / "arcmap_layout_screenshot.png", 3500, 800, dpi=None, seed=22)
    s2 = split_arcgis_exports_v133(gd, w / "pub2", w / "ev2", dry_run=False)
    _step(P, "ArcGIS", "3500px 宽 GUI 截图（无 pHYs）", s2["counts"]["publication"] == 0,
          "counts={}".format(s2["counts"]))
    if s2["counts"]["publication"] > 0:
        _finding("S1-20", "S1",
                 "3500px 宽的 GUI 截图被判为 publication 图，会直接混入正文图件",
                 "3500x800、无 pHYs 的截图 -> tier=publication（counts={}）。S3-09 的兜底条件"
                 "`w>=3000 and dpi==0` 没有同时看纵横比与像素总量，宽屏截图与门票同路径命中。".format(s2["counts"]),
                 "兜底条件加约束：`w>=3000 and dpi==0 and h>=2000 and w/h<=1.6`（A4 纵向图件纵横比）"
                 "或直接要求 `w*h>=6.0e6` 像素。",
                 "adapters/arcmap_adapter/arcgis_v133_hardened.py: split_arcgis_exports_v133")


# ---------------------------------------------------------------- persona 3
def persona_3(tmp: Path) -> None:
    P = "U03 跨目录中断恢复者"
    w = tmp / "u03"
    w.mkdir()
    _four_software_chain(P, w, "中断")
    st = w / "state"
    st.mkdir()
    (st / "wf_checkpoint.json").write_text("{CORRUPT", encoding="utf-8")
    eng = DAGEngineV133(
        "wf",
        [DAGStepV133("s_timeout", "", command=["{python}", "-c", "import time; time.sleep(2)"],
                     timeout_sec=1, required=False),
         DAGStepV133("s_ok", "", depends_on=["s_timeout"])],
        w, st, handlers={"s_ok": lambda s: {"returncode": 0}})
    r = eng.run(resume=True)
    _step(P, "DAG", "坏 checkpoint + 超时步骤后恢复", r["ok"] and len(r["quarantined_checkpoints"]) == 1,
          "quarantine={} rc={}".format(len(r["quarantined_checkpoints"]), r["steps_evaluated"][0]["returncode"]))

    proc = subprocess.run([sys.executable, str(ROOT / "mcp" / "atsv_mcp_server_v133.py")],
                          input='{"jsonrpc":"2.0","id":1,"method":"initialize"}\n',
                          capture_output=True, text=True, cwd=str(w), timeout=60)
    _step(P, "MCP", "在项目目录而非仓库根启动 MCP 进程", proc.returncode == 0 and '"1.33.0"' in proc.stdout,
          "rc={}".format(proc.returncode))

    # 输入是结果目录（绝大多数流水线阶段的真实形态）
    wd = w / "cache_wd"
    wd.mkdir()
    (wd / "in").mkdir()
    (wd / "in" / "result.json").write_text('{"delay": 4.0}', encoding="utf-8")
    cst = wd / "state"
    steps = [DAGStepV133("s_report", "x", command=["{python}", "-c", "print(1)"], cache_inputs=["in"])]
    DAGEngineV133("w", steps, wd, cst).run()
    (wd / "in" / "result.json").write_text('{"delay": 2.5}', encoding="utf-8")
    r2 = DAGEngineV133("w", steps, wd, cst).run()
    st2 = r2["steps_evaluated"][0]
    _step(P, "DAG", "把 cache_inputs 指向结果目录，改完输入重跑", st2["status"] != "CACHED_PASS",
          "status={}".format(st2["status"]))
    if st2["status"] == "CACHED_PASS":
        _finding("S2-10", "S2",
                 "cache_inputs 指向目录时指纹恒为 <missing>，输入变了仍报 CACHED_PASS",
                 "输入目录 in/result.json 从 delay=4.0 改成 2.5 后重跑，步骤状态仍是 CACHED_PASS。"
                 "根因：compute_step_fingerprint 只对 `p.is_file()` 的输入取摘要，其余一律追加 b\"<missing>\"，"
                 "所以“目录型输入”永远指纹相同 —— 而我们的周报步骤吃的正是结果目录。",
                 "指纹递归目录：`if p.is_dir(): for f in sorted(p.rglob('*')) if f.is_file(): h.update(rel+f.name+sha256(f.read_bytes()))`；"
                 "并对既非文件也非目录的输入记一条 distinct 的 <absent> 标记。",
                 "core/dag_engine_v133.py: compute_step_fingerprint")

    d = w / "report.docx"
    _docx(d)
    g = gate_docx_strict_v133(d)
    _step(P, "DOCX", "恢复后重新交付", g["ok"], "issues={}".format(g["issue_count"]))


# ---------------------------------------------------------------- persona 4
def persona_4(tmp: Path) -> None:
    P = "U04 恶意输入攻击者"
    w = tmp / "u04"
    w.mkdir()
    _four_software_chain(P, w, "攻击")

    r1 = write_utdf_atomic_v133({"../evil.csv": [["x"]]}, w / "utdf_bad")
    _step(P, "Synchro", "表名用 ../evil.csv 做路径穿越", (not r1["ok"]), "code={}".format(r1.get("error_code")))

    tbls = {k: [["a"], [1]] for k in ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")}
    tbls["LAYOUT.csv"] = [["NOTE"], ["=cmd|'/c calc'!A1"]]
    r2 = write_utdf_atomic_v133(tbls, w / "utdf_ok")
    body = (w / "utdf_ok" / "LAYOUT.csv").read_text(encoding="utf-8")
    _step(P, "Synchro", "单元格写 =cmd|'/c calc'!A1", r2["ok"] and "'=cmd" in body, "written={!r}".format(body.strip().splitlines()[-1]))

    gd = w / "garbage"
    gd.mkdir()
    for i in (1, 2, 3):
        (gd / "{}.db".format(i)).write_bytes(b"\x00" * 5000)
    wd = verify_sqlite_watchdog_v133(gd, expected_seeds=3)
    _step(P, "VISSIM", "3 个 5KB 全零伪 .db", (not wd["ok"]), "valid={} invalid={}".format(wd["valid_db_count"], len(wd["invalid_dbs"])))

    m = w / "zone48.map"
    m.write_bytes(b"UTM Zone 48N EPSG:32648 datum 1949 aerial survey " * 8)
    tc = inspect_map_projection_strict_v133(m)
    _step(P, "TransCAD", "UTM48 + 1949 的伪 .map", (not tc["ok"]), "utm49n={}".format(tc["utm49n_detected"]))

    _step(P, "Synchro", "Webster 喂 NaN", (not webster_optimal_timing_v133([float("nan"), 0.4])["ok"]), "rejected")
    _step(P, "Synchro", "Webster 喂负流量比", (not webster_optimal_timing_v133([-0.2, 0.5])["ok"]), "rejected")

    n = handle_jsonrpc_frame({"jsonrpc": "2.0", "method": "notifications/initialized"})
    b = handle_jsonrpc_frame([{"jsonrpc": "2.0", "id": 7, "method": "tools/list"}])
    _step(P, "MCP", "通知帧 + 批量帧", n is None and isinstance(b, list), "notif={} batch_len={}".format(n, len(b) if isinstance(b, list) else -1))

    pos = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                                "params": ["synchro_webster_timing", [0.30, 0.25]]})
    has_err = "error" in pos
    _step(P, "MCP", "JSON-RPC 位置参数（数组 params）", not has_err, json.dumps(pos, ensure_ascii=False)[:110])
    if has_err:
        _finding("S3-11", "S3",
                 "JSON-RPC 2.0 的数组型 params 仍被 -32602 拒绝（S2-02 只补了批量，没补位置参数）",
                 "`params: [\"synchro_webster_timing\", [0.30, 0.25]]` -> error -32602 'Invalid params: expected object'。"
                 "JSON-RPC 2.0 §4.2 允许 params 为数组；v1.32 的 S2-02 原文就是“批量请求与位置参数”，本轮只闭环了前半句。",
                 "在 handle_single_request 里把 list 型 params 按工具参数顺序展开，或统一回 -32602 并在 "
                 "TOOLS_CATALOG 标注 paramsSchema 时必须为对象。",
                 "mcp/atsv_mcp_server_v133.py: handle_single_request")

    al = map_corridor_with_alias_table_v133(
        {"boshi rd.": 0.55},
        [{"name": "Boshi Rd. / Yishu Dajie", "flow_pcu_h": 540.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd.": "boshi", "Boshi Rd. / Yishu Dajie": "boshi"})
    _step(P, "TransCAD", "别名表大小写不一致（boshi rd.）", al["ok"], "matched={}".format(al["matched_corridors"]))
    if not al["ok"]:
        _finding("S3-12", "S3",
                 "别名表精确匹配、大小写与空白敏感：'boshi rd.' 与 'Boshi Rd.' 完全不命中",
                 "同一走廊仅因首字母小写 -> matched=0/1、coverage=0.0。用户在 Excel 里手写的别名表很容易带空格/小写，"
                 "结果是“表填了却等于没填”，且没有任何提示。",
                 "_resolve 里先做 `key.strip()` 已在做，再补 `casefold()` 归一：构建 alias_map 时同时登记 "
                 "`k.casefold()`；命中不了时返回 `{\"ok\": False, \"unmatched\": [...]}` 供上层提示。",
                 "adapters/transcad_adapter/transcad_v133_hardened.py: _resolve")

    bd = w / "bat_scope"
    bd.mkdir()
    (bd / "run.bat").write_bytes("echo 中文测试\n".encode("utf-8"))
    sc = scan_cmd_ascii_non_vacuous_v133(bd)
    _step(P, "卫生门禁", "把中文写进 .bat（不是 .cmd）", sc["ok"], "scanned_cmd={} reason={}".format(sc["scanned_cmd"], sc["reason"]))
    if sc["ok"] is False and sc["reason"] == "no_cmd_files_scanned":
        _finding("S3-13", "S3",
                 "ASCII 门禁只扫 *.cmd，*.bat 完全在视野外（本次是“恰好空扫拦截”，不是真拦截）",
                 "目录里只有一个含中文的 run.bat -> scanned_cmd=0 / reason=no_cmd_files_scanned。"
                 "若同一目录再放一个合规 .cmd，扫描数变成 1、violations=0，含中文的 .bat 就被静默放过。",
                 "把 glob 扩到 `*.cmd` + `*.bat`（必要时 + `*.ps1`），并在返回值里分别给出 scanned_cmd / scanned_bat。",
                 "core/hygiene_gates_v133.py: scan_cmd_ascii_non_vacuous_v133")


# ---------------------------------------------------------------- persona 5
def persona_5(tmp: Path) -> None:
    P = "U05 反复重跑覆盖者"
    w = tmp / "u05"
    w.mkdir()
    _four_software_chain(P, w, "重跑")

    exp = w / "proj" / "exports"
    exp.mkdir(parents=True)
    _png(exp / "map.png", 3300, 2550, seed=51)
    (exp.parent / "README.txt").write_text("project notes", encoding="utf-8")
    before = sorted(p.name for p in exp.parent.iterdir())
    try:
        s = split_arcgis_exports_v133(exp, exp.parent, exp.parent / "ev", dry_run=False)
        survived = (exp / "map.png").exists() and (exp.parent / "README.txt").exists()
        _step(P, "ArcGIS", "把 pub_dir 指到工程根（源目录的父级）", survived,
              "ok={} before={} after={}".format(s["ok"], before, sorted(p.name for p in exp.parent.iterdir())))
        if not survived:
            _finding("S0-09", "S0",
                     "split_arcgis_exports_v133 在 pub_dir 与源目录重叠时用 rmtree 直接删源，数据不可逆丢失",
                     "pub_dir=工程根（即源目录 exports/ 的父级）时，函数对 dst 执行 shutil.rmtree 再 copytree，"
                     "结果 exports/map.png 与工程根的 README.txt 一并被删，只在工程根留下分流后的图件。"
                     "这是 v1.33 为修 S1-08（幂等清理）新引入的破坏面：v1.32 的实现不做 rmtree，因此不会删源。"
                     "触发只需要一次很常见的路径手误（把输出目录写成工程根）。",
                     "删除前做重叠保护：`for dst in (pub_dir, evidence_dir): assert not dst.resolve().is_relative_to(src_dir.resolve()) "
                     "and not src_dir.resolve().is_relative_to(dst.resolve())`，不满足则回 "
                     "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE 并拒绝执行（Python 3.8 用 os.path.commonpath 实现).",
                     "adapters/arcmap_adapter/arcgis_v133_hardened.py: split_arcgis_exports_v133")
    except Exception as exc:
        _step(P, "ArcGIS", "把 pub_dir 指到工程根（源目录的父级）", False, "{}: {}".format(type(exc).__name__, str(exc)[:80]))

    exp2 = w / "same"
    exp2.mkdir()
    _png(exp2 / "m.png", 3300, 2550, seed=52)
    (exp2 / "note.txt").write_text("keep me", encoding="utf-8")
    s2 = split_arcgis_exports_v133(exp2, exp2, w / "ev2", dry_run=False)
    kept = (exp2 / "note.txt").exists()
    _step(P, "ArcGIS", "pub_dir 与 src_dir 写成同一个", kept, "dir_after={}".format(sorted(p.name for p in exp2.iterdir())))

    v = _vissim_pair(w / "vis", seeds=3, extra_seed=True)
    wd = verify_sqlite_watchdog_v133(v["b_dir"], expected_seeds=3)
    _step(P, "VISSIM", "上一轮残留的 4.db 没删就重跑（期望 3 种子）", wd["valid_db_count"] == 3,
          "valid={} ok={}".format(wd["valid_db_count"], wd["ok"]))
    if wd["ok"] and wd["valid_db_count"] > 3:
        _finding("S1-21", "S1",
                 "看门狗用 >= 判种子数：多出的旧种子 4.db 静默进入统计",
                 "目录里 1..4.db 全部合法、expected_seeds=3 -> ok=True / valid_db_count=4 / invalid=[]。"
                 "多出来的种子既不报错也不披露，均值会被旧一轮结果拉偏，而报告上看不出种子数不对。",
                 "改为严格相等 `len(valid_dbs) == expected_seeds`，不等则回 "
                 "ATSV-VIS-SEED-COUNT-MISMATCH 并列出实测种子文件名。",
                 "adapters/vissim_adapter/vissim_v133_hardened.py: verify_sqlite_watchdog_v133")

    blocked = w / "blocked_file"
    blocked.write_text("x", encoding="utf-8")
    tbls = {k: [["a"], [1]] for k in ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")}
    try:
        r = write_utdf_atomic_v133(tbls, blocked)
        _step(P, "Synchro", "输出目录位置上已有同名文件", (not r["ok"]), "ok={}".format(r["ok"]))
    except Exception as exc:
        _step(P, "Synchro", "输出目录位置上已有同名文件", False, "{}: {}".format(type(exc).__name__, str(exc)[:80]))
        _finding("S2-09", "S2",
                 "UTDF 写入在目标位置是已存在文件时抛原始 FileExistsError 栈，不是结构化失败",
                 "target_dir 指向一个普通文件 -> FileExistsError [WinError 183]，异常直接冒出，调用方"
                 "（MCP tools/call）只能拿到一段 WinError 文本。与 S0-08 同类：坏输入应当在入口被结构化拦截。",
                 "写入前判断 `target_dir.exists() and not target_dir.is_dir()` -> 回 "
                 "ATSV-SYN-TARGET-NOT-DIR；copytree/mkdir 全部包进 try 并映射成错误码。",
                 "adapters/synchro_adapter/synchro_v133_hardened.py: write_utdf_atomic_v133")

    d = w / "report.docx"
    _docx(d)
    g1 = gate_docx_strict_v133(d)
    g2 = gate_docx_strict_v133(d)
    _step(P, "DOCX", "同一份报告连过两次门禁", g1["ok"] and g2["ok"] and g1["issue_count"] == g2["issue_count"],
          "issues1={} issues2={}".format(g1["issue_count"], g2["issue_count"]))


# ---------------------------------------------------------------- persona 6
def persona_6(tmp: Path) -> None:
    P = "U06 四软件闭环高阶用户"
    w = tmp / "u06"
    w.mkdir()
    _four_software_chain(P, w, "闭环")

    # 需求总量相同、区间分布相反
    tpl = ('<?xml version="1.0" encoding="UTF-8"?><network><simulation simPeriod="600.0"/>'
           '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>{}</timeIntVehVols></vehicleInput></vehicleInputs></network>')
    a = w / "base.inpx"
    b = w / "opt.inpx"
    a.write_text(tpl.format('<timeIntervalVehVolume timeInt="1 0" volume="3600.0"/>'
                            '<timeIntervalVehVolume timeInt="300 600" volume="0.0"/>'), encoding="utf-8")
    b.write_text(tpl.format('<timeIntervalVehVolume timeInt="1 0" volume="0.0"/>'
                            '<timeIntervalVehVolume timeInt="300 600" volume="3600.0"/>'), encoding="utf-8")
    eq = verify_equal_demand_v133(a, b)
    _step(P, "VISSIM", "等需求校验：总量相同但区间分布相反", not eq["ok"], "ok={} profile_matched={}".format(eq["ok"], eq.get("interval_profile_matched")))
    if eq["ok"]:
        _finding("S1-19", "S1",
                 "等需求校验只比总量与区间键名，不比每个区间的量：需求从“全在头 5 分钟”翻到“全在后 5 分钟”仍判等需求",
                 "BASE=[(1 0)=3600, (300 600)=0] vs OPT=[(1 0)=0, (300 600)=3600] -> ok=True, "
                 "guard_vis_002_pass=True, interval_profile_matched=True。两个方案的需求时间分布完全相反，"
                 "基线/优化对比已经失去意义，但 GUARD 认为“等需求”。",
                 "把 interval_profile 从“键集合”改成“键+量”的元组列表并逐项比对："
                 "`profile = [(timeInt, volume), ...]`，同时保留 sum 比对；不一致回 ATSV-VIS-DEMAND-PROFILE-MISMATCH。",
                 "adapters/vissim_adapter/vissim_v133_hardened.py: verify_equal_demand_v133")

    # 14 工具逐个真调度，其中 split 用默认参数
    exp = w / "exp"
    exp.mkdir()
    _png(exp / "m.png", 3300, 2550, seed=61)
    split_resp = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 20, "method": "tools/call",
                                       "params": {"name": "arcgis_split_exports",
                                                  "arguments": {"src_dir": str(exp), "pub_dir": str(w / "pub"),
                                                                "evidence_dir": str(w / "ev")}}})
    inner = json.loads(split_resp["result"]["content"][0]["text"])
    wrote = (w / "pub").exists()
    _step(P, "MCP", "调用 arcgis_split_exports（不显式给 dry_run）", wrote,
          "isError={} dry_run={} pub_created={} counts={}".format(
              split_resp["result"]["isError"], inner.get("dry_run"), wrote, inner.get("counts")))
    if not wrote and not split_resp["result"]["isError"]:
        _finding("S2-11", "S2",
                 "MCP 的 arcgis_split_exports 默认 dry_run=True，catalog 却标 readOnly=false：调用“成功”但零写入",
                 "不传 dry_run 调用 -> isError=false、ok=true、counts={'publication': 1, ...}，但 pub/ 根本没被创建。"
                 "返回值里 dry_run=true 是唯一线索，任何只看 isError/ok 的调用方都会以为图件已分流。",
                 "写工具默认值应与 catalog 一致：dry_run 默认 False，或强制显式传；"
                 "返回值把 dry_run 提到与 ok 同级并加 `wrote_files: 0`。",
                 "mcp/atsv_mcp_server_v133.py: _dispatch_tool / TOOLS_CATALOG")

    lst = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 21, "method": "tools/call", "params": {"name": "synchro_webster_timing", "arguments": {"critical_flow_ratios": [0.30, 0.25]}}})
    _step(P, "MCP", "14 工具里的 Webster 真调度", not lst["result"]["isError"], "isError={}".format(lst["result"]["isError"]))

    noargs = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 22, "method": "tools/call", "params": {"name": "synchro_webster_timing"}})
    _step(P, "MCP", "tools/call 落掉 arguments 字段", "error" in noargs, json.dumps(noargs, ensure_ascii=False)[:100])
    if "error" not in noargs:
        _finding("S3-14", "S3",
                 "tools/call 缺 arguments 时静默按 {} 执行并返回 isError=false",
                 "不带 arguments 调 Webster -> result.isError=false，正文是 {'ok': false, 'error_code': 'ATSV-SYN-EMPTY-PHASES'}。"
                 "协议层把“参数没给”伪装成“工具跑了但业务失败”，调用方无法区分。",
                 "params 缺 arguments 且工具 required 字段非空时回 -32602，并在 catalog 里声明 required 参数名。",
                 "mcp/atsv_mcp_server_v133.py: handle_single_request")

    # 中文标题的孤行风险是否与英文同等对待
    doc = Document()
    fp = doc.sections[0].footer.paragraphs[0]
    fp._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    doc.add_paragraph("3.2 信号配时方法")
    doc.add_paragraph("1. English Section")
    dp = w / "heads.docx"
    doc.save(str(dp))
    g = gate_docx_strict_v133(dp)
    kinds = [i["kind"] for i in g["issues"]]
    _step(P, "DOCX", "中英双语标题都缺 keepNext", kinds.count("orphan_heading_risk") == 2, "issues={}".format(g["issues"]))
    if kinds.count("orphan_heading_risk") < 2:
        _finding("S3-15", "S3",
                 "孤行/标题断页只认英文 `^N. [A-Z]`，中文标题（3.2 信号配时方法）完全不检查",
                 "同一文档里英文标题被判 orphan_heading_risk，紧邻的中文标题一句不报。"
                 "S3-02 修了“检测器认不认拉丁残行”，但 gate 里的标题正则仍然是英文专用，双语报告等于只保护了一半。",
                 "正则扩为 `^(\\d+(\\.\\d+)*)[.、\\s]+\\S` 并对中英文统一取 keep_with_next；"
                 "同时把 detect_bilingual_widow_lines_v133 真正接进 gate（当前仍是孤儿函数）。",
                 "core/hygiene_gates_v133.py: gate_docx_strict_v133")

    # 字符串注解的 PEP604
    sa = w / "strann"
    sa.mkdir()
    (sa / "quoted_v133.py").write_text("def f(a: 'int | None') -> 'str | None':\n    return None\n", encoding="utf-8")
    sc = scan_py38_non_vacuous_v133(sa, suffix_filter="_v133")
    _step(P, "卫生门禁", "字符串注解里写 PEP604 'int | None'", (not sc["ok"]), "violations={}".format(sc["violations"]))
    if sc["ok"]:
        _finding("S3-16", "S3",
                 "Py3.8 门禁只看 AST 注解节点，字符串注解里的 PEP604 漏检",
                 "`def f(a: 'int | None')` -> scanned_files=1 / violations=0。运行时确实不炸（字符串注解不解析），"
                 "但 typing.get_type_hints 在 3.8 上会抛 TypeError，且这正是“看起来合规、换个调用就炸”的形态。",
                 "对 ast.Constant 的字符串注解尝试 ast.parse 后再走同样的 BinOp/BitOr 扫描，命中则记 "
                 "pep604_union_quoted。",
                 "core/hygiene_gates_v133.py: scan_py38_non_vacuous_v133")

    # 别名表口径（复用阶段二的真实 24 路段结论，不重复造数）
    _step(P, "TransCAD", "B01 走廊口径（真实 24 路段）", False,
          "阶段二已实测：显式别名表覆盖 80%，MAE 0.5629 > 0.15，B01 不可闭环")


def _summarise() -> Dict[str, Any]:
    sev: Dict[str, int] = {}
    for f in FINDINGS:
        sev[f["severity"]] = sev.get(f["severity"], 0) + 1
    persona_pass: Dict[str, Dict[str, int]] = {}
    for s in STEPS:
        b = persona_pass.setdefault(s["persona"], {"ok": 0, "fail": 0})
        b["ok" if s["ok"] else "fail"] += 1
    return {
        "schema_version": "1.33",
        "personas_total": 6,
        "software_runs_expected": 24,
        "steps_total": len(STEPS),
        "steps_failed": sum(1 for s in STEPS if not s["ok"]),
        "findings_total": len(FINDINGS),
        "findings_by_severity": sev,
        "persona_steps": persona_pass,
        "findings": FINDINGS,
        "steps": STEPS,
    }


def run_all() -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="atsv_v133_6persona_manual_") as t:
        tmp = Path(t)
        for fn in (persona_1, persona_2, persona_3, persona_4, persona_5, persona_6):
            fn(tmp)
    return _summarise()


if __name__ == "__main__":
    res = run_all()
    out = ROOT / "output" / "v133_6user_manual_findings.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"steps": res["steps_total"], "failed": res["steps_failed"],
                      "findings": res["findings_total"], "by_sev": res["findings_by_severity"]},
                     ensure_ascii=False))
    print("json:", out)
    raise SystemExit(0)
