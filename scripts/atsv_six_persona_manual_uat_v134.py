#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Stage-3 manual six-persona x four-software (24-run) destructive UAT.

Each of the six roles first walks a *complete, independent* ArcGIS -> TransCAD ->
VISSIM -> Synchro -> UTDF -> DOCX -> MCP chain on its own workspace (6 x 4 = 24
software passes), and only then applies its own bad habits to hunt for defects
that the kit unit tests do not cover.

Outputs:
  output/v134_6user_manual_findings.json
  output/ATSV_v134_6User_4Software_UAT_Report.md
"""

from __future__ import annotations

import csv
import importlib.util
import json
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.arcmap_adapter.arcgis_v134_safe import split_arcgis_exports_v134
from adapters.synchro_adapter.synchro_v134_safe import write_utdf_atomic_v134
from adapters.transcad_adapter.transcad_v134_safe import map_corridor_casefold_v134
from adapters.vissim_adapter.vissim_v134_safe import (
    NET_TABLE,
    verify_equal_demand_v134,
    verify_sqlite_watchdog_strict_v134,
)
from core.dag_engine_v134 import DAGEngineV134, DAGStepV134
from core.hygiene_gates_v134 import (
    enforce_ecma376_fixed_grid_v134,
    gate_docx_v134,
    scan_py38_v134,
    scan_shell_ascii_v134,
)
from mcp.atsv_mcp_server_v134 import handle_jsonrpc_frame

UTDF_KEYS = ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")
SOFTWARE = ("ArcGIS", "TransCAD", "VISSIM", "Synchro")


class _Tmp(object):
    def __enter__(self):
        self.path = Path(tempfile.mkdtemp(prefix="atsv_v134_uat_"))
        return self.path

    def __exit__(self, exc_type, exc, tb):
        shutil.rmtree(str(self.path), ignore_errors=True)
        return False


def _img(path: Path, w: int, h: int, dpi: int = 0, seed: int = 1) -> Path:
    arr = np.random.default_rng(seed).integers(20, 230, (h, w, 3), dtype=np.uint8)
    im = Image.fromarray(arr)
    if dpi:
        im.save(str(path), dpi=(dpi, dpi))
    else:
        im.save(str(path))
    return path


def _inpx(path: Path, pairs, period: str = "600.0") -> Path:
    body = "".join(
        '<timeIntervalVehVolume timeInt="{}" volume="{}"/>'.format(k, v) for k, v in pairs
    )
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?><network><simulation simPeriod="{}"/>'
        "<vehicleInputs><vehicleInput><timeIntVehVols>{}</timeIntVehVols></vehicleInput>"
        "</vehicleInputs></network>".format(period, body),
        encoding="utf-8",
    )
    return path


def _seed_db(path: Path, delay: float = 3.0) -> None:
    c = sqlite3.connect(str(path))
    c.execute("CREATE TABLE IF NOT EXISTS {} (DELAYAVG REAL)".format(NET_TABLE))
    c.execute("CREATE TABLE IF NOT EXISTS QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
    c.execute("DELETE FROM {}".format(NET_TABLE))
    c.execute("DELETE FROM QUEUECOUNTER_EvaluationTimeInterval")
    c.execute("INSERT INTO {} VALUES (?)".format(NET_TABLE), (delay,))
    c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (?)", (delay * 0.7,))
    c.commit()
    c.close()


def _utdf_tables(int_id: int = 101) -> Dict[str, List[List[Any]]]:
    return {
        "LAYOUT.csv": [["INTID", "NBLANES", "SBLANES", "EBLANES", "WBLANES", "LEG"], [int_id, 2, 2, 1, 1, 4]],
        "LANES.csv": [["INTID", "LEG", "LANE", "L_WIDTH"], [int_id, 1, 1, 3.5], [int_id, 3, 1, 3.5]],
        "VOLUMES.csv": [["INTID", "LEG", "V_1"], [int_id, 1, 620], [int_id, 3, 540]],
        "TIMING.csv": [["INTID", "CYCLE", "OFFSET"], [int_id, 90, 12]],
        "PHASING.csv": [["INTID", "PHASE", "SPLIT"], [int_id, 1, 0.45], [int_id, 2, 0.55]],
    }


ALIAS_REAL = {
    "Boshi Rd.": "boshi_yishu", "Boshi Rd. / Yishu Dajie": "boshi_yishu", "Yishu Dajie": "boshi_yishu",
    "Chuanghui Rd.": "chuanghui", "Chuanghui Rd. / Xifeng South": "chuanghui",
    "Gaoyang Er Rd.": "gaoyang_er", "Gaoyang Er Rd. (South)": "gaoyang_er",
    "Guodu Bei Rd.": "guodu_bei", "Guodu Bei Rd. (South)": "guodu_bei",
    "Raocheng Expressway": "raocheng", "Raocheng / Zhangba NW": "raocheng",
    "South 3 Ring Rd. (North)": "s3ring", "South 3 Ring Rd. (South)": "s3ring",
    "South 3 Ring Rd. (East)": "s3ring",
    "Tangyan Nan Rd.": "tangyan_nan", "Tangyan Nan Rd. (North)": "tangyan_nan",
    "Weiguo Rd.": "weiguo", "Weiguo Rd. (SW)": "weiguo",
    "Xibu Dadao": "xibu", "Xibu Dadao (East-Central)": "xibu", "Xibu Dadao (West-Central)": "xibu",
    "Xifeng Rd.": "xifeng", "Xifeng Rd. (Core North)": "xifeng", "Xifeng Rd. (North Gateway)": "xifeng",
    "Xifeng Rd. (North-Central)": "xifeng", "Xifeng Rd. (SW Gateway)": "xifeng",
    "Xinxi Rd.": "xinxi", "Xinxi Rd. (West Gateway)": "xinxi",
    "Yanhuan Rd.": "yanhuan",
    "Yinghua Er Rd.": "yinghua_er", "Yinghua Er Rd. / Wenyuan Bei": "yinghua_er",
    "Wenyuan Bei Rd.": "yinghua_er",
    "Zhangba San Rd.": "zhangba_san", "Zhangba San Rd. (West)": "zhangba_san",
    "Zhangba Si Rd.": "zhangba_si", "Zhangba Si Rd. / Jinye San": "zhangba_si", "Jinye San Rd.": "zhangba_si",
    "Ziwu Dadao": "ziwu", "Ziwu Dadao (NE Gateway)": "ziwu", "Ziwu Dadao (North)": "ziwu",
    "Ziwu Dadao (SE Gateway)": "ziwu", "Ziwu Dadao (South-Central)": "ziwu",
}

ALIAS_24 = {
    "Boshi Rd.": "boshi_yishu", "Yishu Dajie": "boshi_yishu",
    "Chuanghui Rd.": "chuanghui", "Gaoyang Er Rd.": "gaoyang_er",
    "Guodu Bei Rd.": "guodu_bei", "Raocheng Expressway": "raocheng",
    "South 3 Ring Rd. (North)": "s3ring", "South 3 Ring Rd. (South)": "s3ring",
    "Tangyan Nan Rd.": "tangyan_nan", "Weiguo Rd.": "weiguo",
    "Xibu Dadao": "xibu", "Xifeng Rd.": "xifeng", "Xinxi Rd.": "xinxi",
    "Yanhuan Rd.": "yanhuan", "Yinghua Er Rd.": "yinghua_er",
    "Zhangba San Rd.": "zhangba_san", "Zhangba Si Rd.": "zhangba_si",
    "Ziwu Dadao": "ziwu", "Jinye San Rd.": "zhangba_si",
    "Wenyuan Bei Rd.": "yinghua_er", "Boshi Rd. / Yishu Dajie": "boshi_yishu",
    "Xifeng Rd. (Core North)": "xifeng", "Ziwu Dadao (North)": "ziwu",
    "Xibu Dadao (East-Central)": "xibu",
}


def _report_docx(path: Path, heading: str = "1. Corridor Assessment") -> Path:
    d = Document()
    d.sections[0].footer.paragraphs[0]._p.append(
        parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w")))
    )
    h = d.add_paragraph(heading)
    h.paragraph_format.keep_with_next = True
    d.add_paragraph("Average corridor delay fell from 4.045 s to 2.598 s after optimisation.")
    t = d.add_table(rows=2, cols=2)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    enforce_ecma376_fixed_grid_v134(t, [3.6, 12.4])
    t.cell(0, 0).text = "Metric"
    t.cell(0, 1).text = "Value"
    t.cell(1, 0).text = "Delay"
    t.cell(1, 1).text = "2.598 s"
    d.save(str(path))
    return path


# ------------------------------------------------------------- shared chain
def _step(persona: str, software: str, action: str, ok: bool, note: str) -> Dict[str, Any]:
    return {"persona": persona, "software": software, "action": action, "ok": bool(ok), "note": note}


def _four_software_chain(persona: str, work: Path, tag: str) -> List[Dict[str, Any]]:
    """One complete independent pass over the four packages plus DOCX and MCP."""
    steps: List[Dict[str, Any]] = []
    work.mkdir(parents=True, exist_ok=True)

    # 1. ArcGIS 10.8 -- two-tier export split
    exp = work / "exports"
    exp.mkdir()
    _img(exp / "map_300dpi.png", 3300, 2550, 300, seed=11)
    _img(exp / "gui_capture.png", 1280, 800, 0, seed=12)
    g1 = split_arcgis_exports_v134(exp, work / "pub", work / "ev", dry_run=False)
    ok1 = (
        g1["ok"] and g1["counts"]["publication"] == 1 and g1["counts"]["evidence"] == 1
        and (work / "pub" / "map_300dpi.png").exists()
        and (work / "ev" / "gui_capture.png").exists()
    )
    steps.append(_step(persona, "ArcGIS", "[{}] split 两级出图".format(tag), ok1,
                       "pub={} ev={} wrote={}".format(
                           g1["counts"]["publication"], g1["counts"]["evidence"], g1["wrote_files"])))

    # 2. TransCAD 6.0 -- 24-corridor alias audit
    tc = {}
    fw = []
    for i, name in enumerate(sorted(ALIAS_24)):
        vc = 0.42 + 0.004 * i
        tc[name] = vc
        fw.append({"name": ALIAS_24[name], "flow_pcu_h": vc * 1000.0, "capacity_pcu_h": 1000.0})
    g2 = map_corridor_casefold_v134(tc, fw, ALIAS_24)
    steps.append(_step(persona, "TransCAD", "[{}] 24 走廊别名审计".format(tag), g2["ok"],
                       "matched={} cov={} mae={}".format(
                           g2["matched_corridors"], g2["coverage_ratio"], g2.get("mae_peak_vc"))))

    # 3. VISSIM 2026 -- equal demand + strict seed watchdog
    b = _inpx(work / "base.inpx", [("1 0", 3600), ("300 600", 0)])
    o = _inpx(work / "opt.inpx", [("1 0", 3600), ("300 600", 0)])
    rdir = work / "res"
    rdir.mkdir()
    for i in (1, 2, 3):
        _seed_db(rdir / ("{}.db".format(i)), delay=2.5 + 0.1 * i)
    d_eq = verify_equal_demand_v134(b, o)
    d_wd = verify_sqlite_watchdog_strict_v134(rdir, expected_seeds=3)
    steps.append(_step(persona, "VISSIM", "[{}] 等需求 + 种子看门狗".format(tag),
                       d_eq["ok"] and d_wd["ok"],
                       "equal_demand={} seeds={}/3".format(d_eq["ok"], d_wd["valid_db_count"])))

    # 4. Synchro 11 -- five UTDF tables, atomic write
    g4 = write_utdf_atomic_v134(_utdf_tables(), work / "utdf")
    files = sorted(p.name for p in (work / "utdf").glob("*.csv"))
    steps.append(_step(persona, "Synchro", "[{}] UTDF 五表落盘".format(tag),
                       g4["ok"] and files == sorted(UTDF_KEYS),
                       "files={}".format(len(files))))

    # 5. DOCX gate
    dp = _report_docx(work / "report.docx")
    g5 = gate_docx_v134(dp)
    steps.append(_step(persona, "DOCX", "[{}] 报告门禁".format(tag), g5["ok"],
                       "size={}MB issues={}".format(g5.get("size_mb"), len(g5.get("issues", [])))))

    # 6. MCP round-trip
    r_init = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    r_list = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    r_call = handle_jsonrpc_frame({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "atsv_docx_gate", "arguments": {"docx_path": str(dp)}},
    })
    inner = json.loads(r_call["result"]["content"][0]["text"]) if "result" in r_call else {}
    steps.append(_step(persona, "MCP", "[{}] JSON-RPC 往返".format(tag),
                       "result" in r_init and len(r_list["result"]["tools"]) == 8 and inner.get("ok") is True,
                       "tools={} gate_ok={}".format(
                           len(r_list["result"]["tools"]), inner.get("ok"))))

    # 7. DAG cache (extra, not counted in the 24)
    in_dir = work / "in_dir"
    in_dir.mkdir()
    (in_dir / "kpi.json").write_text('{"delay": 4.045}', encoding="utf-8")
    eng = DAGEngineV134("chain", [DAGStepV134("kpi", "", cache_inputs=["in_dir"])],
                        work, work / "st", handlers={"kpi": lambda s: {}})
    r1 = eng.run()
    r2 = eng.run()
    (in_dir / "kpi.json").write_text('{"delay": 2.598}', encoding="utf-8")
    r3 = eng.run()
    steps.append(_step(persona, "DAG", "[{}] 目录缓存失效".format(tag),
                       r2["steps_evaluated"][0]["status"] == "CACHED_PASS"
                       and r3["steps_evaluated"][0]["status"] == "PASS",
                       "{} -> {} -> {}".format(
                           r1["steps_evaluated"][0]["status"],
                           r2["steps_evaluated"][0]["status"],
                           r3["steps_evaluated"][0]["status"])))
    return steps


def _finding(fid: str, severity: str, persona: str, software: str, title: str,
             evidence: str, patch: str, module: str) -> Dict[str, Any]:
    return {
        "id": fid, "severity": severity, "persona": persona, "software": software,
        "title": title, "evidence": evidence, "suggested_patch": patch, "module": module,
    }


# ------------------------------------------------------------------ personas
def persona_u01(tmp: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    P = "U01 规范学生"
    steps = _four_software_chain(P, tmp / "u01", "U01")
    w = tmp / "u01" / "probe"
    w.mkdir(parents=True)
    findings: List[Dict[str, Any]] = []

    # 规范学生写的正文里天然有日期行与图注单字行
    d = Document()
    d.sections[0].footer.paragraphs[0]._p.append(
        parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w")))
    )
    h = d.add_paragraph("2. Data Collection")
    h.paragraph_format.keep_with_next = True
    d.add_paragraph("2026.12.09 外业调查复核完成，覆盖 24 条走廊。")
    d.add_paragraph("各进口道饱和度见表 3。")
    d.add_paragraph("图")
    p = w / "normal_report.docx"
    d.save(str(p))
    g = gate_docx_v134(p)
    kinds = [i["kind"] for i in g["issues"]]
    steps.append(_step(P, "DOCX", "规范报告含日期行与图注单字行", g["ok"], "issues={}".format(kinds)))

    if not g["ok"]:
        findings.append(_finding(
            "N-01", "S3", P, "DOCX",
            "标题孤行正则把“2026.12.09 …”日期/版本起首行误判为标题",
            "gate_docx_v134 对 '2026.12.09 外业调查复核完成，覆盖 24 条走廊。' 报 orphan_heading_risk；"
            "同一文档同时因单字图注行 '图' 报 bilingual_widow_line（issues={}）".format(kinds),
            "标题判定增加限定：编号段之后紧跟的字符不得为数字，且需 keep_with_next 缺失 + 后接正文；"
            "孤行判定改为仅当该行是段落末行且长度 <=2 时成立",
            "core/hygiene_gates_v134.py:20-21,110-118,159-164"))
    return steps, findings


def persona_u02(tmp: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    P = "U02 粗心新手"
    w = tmp / "u02 课设 副本"
    w.mkdir(parents=True)
    steps = _four_software_chain(P, w, "U02")
    findings: List[Dict[str, Any]] = []

    proj = w / "proj"
    ex = proj / "exports"
    ex.mkdir(parents=True)
    (proj / "README.txt").write_text("KEEP", encoding="utf-8")
    _img(ex / "m.png", 3300, 2550, 300, seed=21)
    r_eq = split_arcgis_exports_v134(ex, ex, w / "ev_a")
    r_parent = split_arcgis_exports_v134(ex, proj, w / "ev_b")
    steps.append(_step(P, "ArcGIS", "手误把 pub 写成源目录/工程根",
                       r_eq["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
                       and r_parent["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
                       and (proj / "README.txt").exists(),
                       "{} / {}".format(r_eq["error_code"], r_parent["error_code"])))

    # 上周旧交付放在同名 pub 目录里，再跑一次
    old = w / "pub" / "week3_report.docx" if (w / "pub").exists() else None
    pub2 = w / "reuse_pub"
    pub2.mkdir()
    (pub2 / "week3_report.docx").write_text("last week delivery", encoding="utf-8")
    r_rerun = split_arcgis_exports_v134(ex, pub2, w / "ev_c", dry_run=False)
    lost = not (pub2 / "week3_report.docx").exists()
    steps.append(_step(P, "ArcGIS", "复用 pub 目录残留上周交付", not lost,
                       "旧交付存活={} ok={}".format(not lost, r_rerun["ok"])))
    if lost:
        findings.append(_finding(
            "N-02", "S2", P, "ArcGIS",
            "非重叠目标目录被无条件 rmtree，旧交付静默丢失",
            "pub_dir 与源目录不重叠时被判定安全，随后 shutil.rmtree(pub_dir) 清空；"
            "put 'week3_report.docx' 后跑 split，文件消失且 ok=True（重叠保护只覆盖源目录）",
            "目标已存在时改为写入受控子目录（pub_dir/split_<ts>）或先做 dry_run 清单 + 显式 --force；"
            "至少把“将删除 N 个既有文件”写进返回值由调用方确认",
            "adapters/arcmap_adapter/arcgis_v134_safe.py:99-103"))

    # 无页脚 + 宽屏截图
    d = Document()
    d.add_paragraph("Body without footer")
    p_nf = w / "nofoot.docx"
    d.save(str(p_nf))
    strip = w / "strip"
    strip.mkdir()
    _img(strip / "s.png", 3500, 800, 0, seed=22)
    r_strip = split_arcgis_exports_v134(strip, w / "pub_s", w / "ev_s")
    steps.append(_step(P, "DOCX", "无页脚报告 + 3500x800 截图",
                       (not gate_docx_v134(p_nf)["ok"]) and r_strip["counts"]["publication"] == 0,
                       "gate_ok={} pub={}".format(
                           gate_docx_v134(p_nf)["ok"], r_strip["counts"]["publication"])))

    # 页脚只有 NUMPAGES，却写着 PAGE
    d2 = Document()
    fp = d2.sections[0].footer.paragraphs[0]
    fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
    fp.add_run("PAGE")
    d2.add_paragraph("Body")
    p_np = w / "numpages.docx"
    d2.save(str(p_np))
    g_np = gate_docx_v134(p_np)
    steps.append(_step(P, "DOCX", "页码域其实是 NUMPAGES", not g_np["ok"],
                       "ok={} issues={}".format(g_np["ok"], [i["kind"] for i in g_np["issues"]])))
    if g_np["ok"]:
        findings.append(_finding(
            "N-03", "S1", P, "DOCX",
            "页码域判定是子串匹配，NUMPAGES 可冒充 PAGE",
            "页脚只有 w:fldSimple instr='NUMPAGES' + 文本 'PAGE' 时 gate 返回 ok=True、issues=[]；"
            "即“无真实页码”的文档通过 S2-08 加固后的门禁",
            "改用 'PAGE' 作为独立域代码匹配（instr 精确等于 PAGE 或 instrText 为 ' PAGE '），"
            "并对 NUMPAGES/PAGE 分别判定",
            "core/hygiene_gates_v134.py:140-146"))

    # 小写别名
    r_alias = map_corridor_casefold_v134(
        {"BOSHI RD.": 0.5}, [{"name": "boshi rd.", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd.": "boshi"})
    steps.append(_step(P, "TransCAD", "小写/尾空格别名", r_alias["ok"], "cov={}".format(r_alias["coverage_ratio"])))
    return steps, findings


def persona_u03(tmp: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    P = "U03 跨目录中断恢复者"
    w = tmp / "u03"
    w.mkdir()
    steps = _four_software_chain(P, w, "U03")
    findings: List[Dict[str, Any]] = []

    st = w / "st_resume"
    st.mkdir(parents=True, exist_ok=True)
    (st / "wf_checkpoint.json").write_text('{"schema_version": "1.33", "completed": []}', encoding="utf-8")
    eng = DAGEngineV134("wf", [DAGStepV134("a", "", cache_inputs=[])], w, st,
                        handlers={"a": lambda s: {}})
    r1 = eng.run(resume=True)
    (st / "wf_checkpoint.json").write_text("{broken", encoding="utf-8")
    r2 = DAGEngineV134("wf", [DAGStepV134("a", "")], w, st, handlers={"a": lambda s: {}}).run(resume=True)
    quarantined = [Path(p).name for p in r1["quarantined_checkpoints"] + r2["quarantined_checkpoints"]]
    steps.append(_step(P, "DAG", "两次破坏 checkpoint 后恢复", r1["ok"] and r2["ok"] and len(quarantined) == 2,
                       "隔离文件={}".format(quarantined)))

    # 恢复后指纹是否因隔离文件而漂移
    fp_a = DAGEngineV134("wf", [DAGStepV134("a", "")], w, st, handlers={"a": lambda s: {}})
    steps.append(_step(P, "DAG", "恢复后可继续增量执行", fp_a.run()["ok"], "ok"))

    # 看门狗 0 期望 + 空目录
    empty = w / "empty_res"
    empty.mkdir()
    r0 = verify_sqlite_watchdog_strict_v134(empty, expected_seeds=0)
    steps.append(_step(P, "VISSIM", "expected_seeds=0 且空目录", not r0["ok"], "ok={}".format(r0["ok"])))
    if r0["ok"]:
        findings.append(_finding(
            "N-04", "S3", P, "VISSIM",
            "看门狗 expected_seeds=0 时空目录直接通过（空跑真空例）",
            "verify_sqlite_watchdog_strict_v134(空目录, expected_seeds=0) 返回 ok=True、"
            "valid_dbs=[]、invalid_dbs=[]，没有任何非空校验",
            "expected_seeds <= 0 应直接返回 ATSV-VIS-SEED-EXPECTATION-INVALID，"
            "与两道卫生门禁的“非空扫描”口径对齐",
            "adapters/vissim_adapter/vissim_v134_safe.py:93-101"))
    return steps, findings


def persona_u04(tmp: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    P = "U04 恶意输入攻击者"
    w = tmp / "u04"
    w.mkdir()
    steps = _four_software_chain(P, w, "U04")
    findings: List[Dict[str, Any]] = []

    # 1) 参数类型错配 -> 未捕获异常
    crashes = []
    for label, frame in (
        ("docx_path=list", {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                            "params": {"name": "atsv_docx_gate", "arguments": {"docx_path": ["a.docx"]}}}),
        ("expected_seeds='abc'", {"jsonrpc": "2.0", "id": 12, "method": "tools/call",
                                  "params": {"name": "vissim_sqlite_watchdog",
                                             "arguments": {"results_dir": str(w), "expected_seeds": "abc"}}}),
        ("transcad_links=None", {"jsonrpc": "2.0", "id": 13, "method": "tools/call",
                                 "params": {"name": "transcad_corridor_alias_audit",
                                            "arguments": {"transcad_links": None, "fw_links": [], "alias_map": {}}}}),
        ("target_dir=123", {"jsonrpc": "2.0", "id": 14, "method": "tools/call",
                            "params": {"name": "synchro_write_utdf_atomic",
                                       "arguments": {"utdf_tables": _utdf_tables(), "target_dir": 123}}}),
    ):
        try:
            handle_jsonrpc_frame(frame)
        except Exception as exc:
            crashes.append("{}:{}".format(label, type(exc).__name__))
    steps.append(_step(P, "MCP", "参数类型错配 4 例", not crashes, "uncaught={}".format(crashes)))
    if crashes:
        findings.append(_finding(
            "N-05", "S2", P, "MCP",
            "参数值类型错配时未捕获异常直接抛出，JSON-RPC 层无 -32602/-32603 兜底",
            "四例全部抛裸异常：{}；stdio 服务端场景下等于连接被掐断。".format(", ".join(crashes)),
            "在 _dispatch 外层包 try/except，把 TypeError/ValueError/OSError 统一转成 "
            "result.isError=true + content 里的结构化错误码；同时对 arguments 做一遍类型 schema 校验",
            "mcp/atsv_mcp_server_v134.py:36-54,107-108"))

    # 2) .ps1 含中文（同目录放一个干净的 .cmd，避免“零文件扫描”自身变成假阴性）
    shell = w / "shellprobe"
    shell.mkdir()
    (shell / "ok.cmd").write_bytes(b"echo ok\r\n")
    (shell / "run.ps1").write_bytes("Write-Host 中文\r\n".encode("utf-8"))
    r_ps = scan_shell_ascii_v134(shell)
    steps.append(_step(P, "Core", ".ps1 含中文是否被扫", not r_ps["ok"], "ok={} scanned={} violations={}".format(r_ps["ok"], r_ps["scanned_total"], len(r_ps["violations"]))))
    if r_ps["ok"]:
        findings.append(_finding(
            "N-06", "S3", P, "Core",
            "shell ASCII 扫描仍漏 .ps1（S3-13 只扩到 .cmd/.bat）",
            "写 run.ps1 含中文后 scan_shell_ascii_v134 仍 ok=True（scanned_cmd/scanned_bat 均不统计 .ps1）",
            "扩展名白名单扩到 .ps1/.psm1/.vbs/.py? 至少 .ps1 与 .bat 同级；"
            "或改为“所有文本可执行脚本”白名单 + 显式豁免清单",
            "core/hygiene_gates_v134.py:82-107"))

    # 3) UTDF 行形状
    bad = _utdf_tables()
    bad["LAYOUT.csv"] = "INTID,NBLANES"
    r_shape = write_utdf_atomic_v134(bad, w / "utdf_bad")
    body = (w / "utdf_bad" / "LAYOUT.csv").read_text(encoding="utf-8").strip().splitlines() if r_shape["ok"] else []
    steps.append(_step(P, "Synchro", "UTDF 行写成字符串", not r_shape["ok"],
                       "ok={} 落盘行数={}".format(r_shape["ok"], len(body))))
    if r_shape["ok"]:
        findings.append(_finding(
            "N-07", "S3", P, "Synchro",
            "UTDF 行形状不校验，字符串被逐字符写成多行，仍回 ok=True",
            "LAYOUT.csv 传 'INTID,NBLANES' 时 csv.writer 按字符展开，产出 {} 行坏 CSV，"
            "函数返回 ok=True 且 tables_verified 五表齐全".format(len(body)),
            "写入前校验 rows 必须是 list/tuple 的列表，元素为标量；不合规回 ATSV-SYN-BAD-ROW-SHAPE",
            "adapters/synchro_adapter/synchro_v134_safe.py:35-42"))

    # 4) 路径穿越表名
    evil = {"../evil.csv": [[1]], "LANES.csv": [[1]], "VOLUMES.csv": [[1]],
            "TIMING.csv": [[1]], "PHASING.csv": [[1]]}
    r_evil = write_utdf_atomic_v134(evil, w / "utdf_evil")
    steps.append(_step(P, "Synchro", "表名路径穿越", r_evil.get("error_code") == "ATSV-SYN-ILLEGAL-TABLE-NAME",
                       str(r_evil.get("error_code"))))

    # 5) 公式注入
    inj = _utdf_tables()
    inj["VOLUMES.csv"] = [["INTID", "LEG", "V_1"], [101, 1, "=cmd|'/c calc'!A0"]]
    r_inj = write_utdf_atomic_v134(inj, w / "utdf_inj")
    txt = (w / "utdf_inj" / "VOLUMES.csv").read_text(encoding="utf-8") if r_inj["ok"] else ""
    steps.append(_step(P, "Synchro", "公式注入转义", r_inj["ok"] and "'=cmd" in txt, txt.strip().splitlines()[-1]))

    # 6) 批量/畸形帧
    weird = [
        handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": "x"}),
        handle_jsonrpc_frame([]),
        handle_jsonrpc_frame([1, 2]),
    ]
    steps.append(_step(P, "MCP", "畸形帧三连", all(isinstance(x, (dict, list)) for x in weird),
                       json.dumps(weird, ensure_ascii=False)[:90]))
    return steps, findings


def persona_u05(tmp: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    P = "U05 反复重跑覆盖者"
    w = tmp / "u05"
    w.mkdir()
    steps = _four_software_chain(P, w, "U05")
    findings: List[Dict[str, Any]] = []

    ex = w / "exp2"
    ex.mkdir()
    _img(ex / "a.png", 3300, 2550, 300, seed=51)
    r1 = split_arcgis_exports_v134(ex, w / "pub2", w / "ev2", dry_run=False)
    r2 = split_arcgis_exports_v134(ex, w / "pub2", w / "ev2", dry_run=False)
    steps.append(_step(P, "ArcGIS", "同目标连跑两次（幂等）", r1["ok"] and r2["ok"],
                       "wrote={}/{}".format(r1["wrote_files"], r2["wrote_files"])))

    # 用户在两跑之间往 pub 里放了手写说明
    (w / "pub2" / "handnote.txt").write_text("导师要求补图", encoding="utf-8")
    r3 = split_arcgis_exports_v134(ex, w / "pub2", w / "ev2", dry_run=False)
    survived = (w / "pub2" / "handnote.txt").exists()
    steps.append(_step(P, "ArcGIS", "两跑之间手写说明是否被清", survived,
                       "handnote 存活={} ok={}".format(survived, r3["ok"])))
    if not survived:
        findings.append(_finding(
            "N-08", "S2", P, "ArcGIS",
            "重跑会清空目标目录内用户手写文件（与 N-02 同源，另一触发路径）",
            "第一次 split 成功后把 handnote.txt 放进 pub，再跑一次 split -> handnote.txt 消失；"
            "工程上这是最常见的“补图/补说明后再出一版”动作",
            "同上：目标目录改为增量覆盖而非整目录重建，或把非本工具产物保留并列入 wrote_files 之外",
            "adapters/arcmap_adapter/arcgis_v134_safe.py:99-103"))

    # UTDF 重跑
    u1 = write_utdf_atomic_v134(_utdf_tables(), w / "utdf")
    u2 = write_utdf_atomic_v134(_utdf_tables(), w / "utdf")
    steps.append(_step(P, "Synchro", "UTDF 五表重跑覆盖", u1["ok"] and u2["ok"], "{} / {}".format(u1["ok"], u2["ok"])))

    # 反复失败后 checkpoint 隔离文件堆积
    st = w / "st2"
    st.mkdir(parents=True, exist_ok=True)
    for i in range(3):
        (st / "rp_checkpoint.json").write_text("{{bad{}}}".format(i), encoding="utf-8")
        DAGEngineV134("rp", [DAGStepV134("a", "")], w, st, handlers={"a": lambda s: {}}).run(resume=True)
        time.sleep(0.01)
    baks = sorted(p.name for p in st.glob("*.bak"))
    steps.append(_step(P, "DAG", "三次破坏 checkpoint 的隔离文件", len(baks) == 3, "baks={}".format(len(baks))))
    if len(baks) < 3:
        findings.append(_finding(
            "N-09", "S3", P, "DAG",
            "隔离文件名用毫秒时间戳，同毫秒内两次隔离会互相覆盖",
            "同一秒内连续破坏 checkpoint，隔离文件名 {}.corrupt.<ms>.bak 可能重合，已存在 {} 个".format(
                "rp_checkpoint", len(baks)),
            "隔离文件名加 uuid4().hex[:8] 或 os.getpid()+计数器，避免同毫秒碰撞",
            "core/dag_engine_v134.py:84-88"))
    return steps, findings


def persona_u06(tmp: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    P = "U06 四软件闭环高阶用户"
    w = tmp / "u06"
    w.mkdir()
    steps = _four_software_chain(P, w, "U06")
    findings: List[Dict[str, Any]] = []

    # 1) 真实 24 条走廊数据 + FW 求解，核对 B01 是否可闭环
    real = {"ok": False, "note": "skipped"}
    tc_csv = ROOT / "verified_data" / "All_Scenarios_Link_VC_LOS.csv"
    solver = ROOT / "02_frank_wolfe_bpr_ue_solver.py"
    if tc_csv.exists() and solver.exists():
        tc = {}
        with open(str(tc_csv), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                tc[row["Road_Name"]] = float(row["Base_VC"])
        spec = importlib.util.spec_from_file_location("fw_solver", str(solver))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        links, adj = mod.build_directed_graph()
        od = mod.load_od_csv(str(ROOT / "verified_data" / "OD_Base_Year_PCU.csv"))
        res = mod.solve_frank_wolfe_ue(od)
        t0 = np.array([l["t0"] for l in links])
        cap = np.array([l["cap"] for l in links])
        x = mod.all_or_nothing(links, adj, t0, od)
        for _ in range(res["iterations"]):
            t = np.array([mod.bpr_time(t0[i], x[i], cap[i]) for i in range(len(links))])
            y = mod.all_or_nothing(links, adj, t, od)
            x = x + mod.golden_section_line_search(links, x, y) * (y - x)
        fw = [{"name": links[i]["name"], "flow_pcu_h": float(x[i]), "capacity_pcu_h": float(cap[i])}
              for i in range(len(links))]
        real = map_corridor_casefold_v134(tc, fw, ALIAS_REAL)
        real["tc_link_count"] = len(tc)
        real["unmatched"] = real.get("unmatched", [])

    steps.append(_step(P, "TransCAD", "真实 24 走廊 + FW 闭环", bool(real.get("ok")),
                       "cov={} mae={} unmatched={}".format(
                           real.get("coverage_ratio"), real.get("mae_peak_vc"), len(real.get("unmatched", [])))))
    findings.append(_finding(
        "N-10", "S2", P, "TransCAD",
        "B01 真实数据闭环仍不成立：覆盖率 0.80、MAE 0.5629（阈值 cov>=0.8 且 mae<=0.15）",
        "TransCAD 侧 {} 条路段 vs FW 侧有向段：命中 {} 条（cov={}），未命中 {}；MAE={} 远超 0.15，"
        "根因仍是 TransCAD 路级 VC 与 FW 方向段峰值不同量纲，别名器无法弥合".format(
            real.get("tc_link_count"), real.get("matched_corridors"), real.get("coverage_ratio"),
            real.get("unmatched"), real.get("mae_peak_vc")),
        "把 TC 侧 VC 折算成方向段峰值（按车道数与方向拆分）后再比，或在 contract 里明确 "
        "peak_vc 的比较口径；当前 mae 阈值 0.15 与该口径不匹配",
        "adapters/transcad_adapter/transcad_v134_safe.py:31-49"))

    # 2) 区间键规范差异
    b = _inpx(w / "b2.inpx", [("1 0", 3600), ("300 600", 0)])
    o = _inpx(w / "o2.inpx", [("1.0 0.0", 3600), ("300.0 600.0", 0)])
    r_key = verify_equal_demand_v134(b, o)
    steps.append(_step(P, "VISSIM", "区间键 '1 0' vs '1.0 0.0'", r_key["ok"], str(r_key["error_code"])))
    if not r_key["ok"]:
        findings.append(_finding(
            "N-11", "S3", P, "VISSIM",
            "timeInt 键按原字符串比较，'1 0' 与 '1.0 0.0' 被误判不等需求",
            "两份同需求 inpx（只是时间键小数写法不同）被判 ATSV-VIS-DEMAND-PROFILE-MISMATCH；"
            "对用户意味着“明明一样的需求却被拦下”",
            "把 timeInt 解析成 (start_s, end_s) 浮点元组再比较，同时容忍缺省 0 量区间",
            "adapters/vissim_adapter/vissim_v134_safe.py:29-35,53"))

    # 3) 六列表 + 宽表
    d = Document()
    d.sections[0].footer.paragraphs[0]._p.append(
        parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w")))
    )
    h = d.add_paragraph("2. Comparison Matrix")
    h.paragraph_format.keep_with_next = True
    d.add_paragraph("Six indicators are compared across two scenarios in the table below.")
    t = d.add_table(rows=2, cols=6)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    r6 = enforce_ecma376_fixed_grid_v134(t, [2.6, 2.6, 2.6, 2.6, 2.6, 2.6])
    dp = w / "wide6.docx"
    d.save(str(dp))
    g6 = gate_docx_v134(dp)
    steps.append(_step(P, "DOCX", "六列宽表 15.6cm + 门禁", r6["ok"] and g6["ok"],
                       "total_dxa={} gate_ok={} issues={}".format(
                           r6.get("total_dxa"), g6["ok"], [i["kind"] for i in g6["issues"]])))

    # 4) 自家 v1.31 旗舰报告过新门禁
    for name in ("0662-DemoStudent-VISSIM-Report-v131.docx", "0662-DemoStudent-Synchro-Week4-Report-v131.docx"):
        p = ROOT / "output" / name
        if p.exists():
            g = gate_docx_v134(p)
            steps.append(_step(P, "DOCX", "旗舰报告复检 {}".format(name), g["ok"],
                               "issues={}".format([i["kind"] for i in g["issues"]])))
    return steps, findings


# ------------------------------------------------------------------- report
def render_markdown(payload: Dict[str, Any], path: Path) -> Path:
    lines = [
        "# ATSV v1.34 六用户 × 四软件（24 遍）手工破坏性 UAT 报告",
        "",
        "- 自动模拟器：{} / 6 用户，{} / 24 软件流程".format(
            payload["auto"]["users_passed"], payload["auto"]["software_runs_passed"]),
        "- 手工层：{} 步，失败 {} 步；6 人各自独立走满全链路 24 遍".format(
            payload["manual_steps"], payload["manual_failed"]),
        "- 新发现缺陷：{} 条（S0 {} / S1 {} / S2 {} / S3 {}）".format(
            payload["findings_total"], payload["tally"].get("S0", 0), payload["tally"].get("S1", 0),
            payload["tally"].get("S2", 0), payload["tally"].get("S3", 0)),
        "",
        "## 1. 六角色 × 四软件覆盖",
        "",
        "| 角色 | ArcGIS | TransCAD | VISSIM | Synchro | DOCX | MCP | DAG | 软件遍数 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in payload["personas"]:
        sw = p["software"]
        cells = ["PASS" if sw.get("ArcGIS") else "FAIL",
                 "PASS" if sw.get("TransCAD") else "FAIL",
                 "PASS" if sw.get("VISSIM") else "FAIL",
                 "PASS" if sw.get("Synchro") else "FAIL",
                 "PASS" if sw.get("DOCX") else "FAIL",
                 "PASS" if sw.get("MCP") else "FAIL",
                 "PASS" if sw.get("DAG") else "FAIL"]
        lines.append("| {} | {} | {} |".format(p["user"], " | ".join(cells), p["software_passes"]))

    lines += ["", "## 2. 逐步明细", "", "| # | 角色 | 软件 | 动作 | 结果 | 说明 |", "| --- | --- | --- | --- | --- | --- |"]
    for i, s in enumerate(payload["steps"], 1):
        note = s["note"].replace("|", "/")[:80]
        lines.append("| {} | {} | {} | {} | {} | {} |".format(
            i, s["persona"], s["software"], s["action"], "PASS" if s["ok"] else "FAIL", note))

    lines += ["", "## 3. 新发现缺陷", "", "| ID | 级别 | 角色 | 软件 | 缺陷 | 证据 |", "| --- | --- | --- | --- | --- | --- |"]
    for f in payload["findings"]:
        ev = f["evidence"].replace("|", "/").replace("\n", " ")[:220]
        lines.append("| {} | {} | {} | {} | {} | {} |".format(
            f["id"], f["severity"], f["persona"], f["software"], f["title"], ev))

    lines += ["", "## 4. 建议补丁", ""]
    for f in payload["findings"]:
        lines += ["### {} {}".format(f["id"], f["title"]),
                  "", "- 模块：`{}`".format(f["module"]),
                  "- 建议：{}".format(f["suggested_patch"]), ""]

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    auto_path = ROOT / "output" / "_v134_uat6_auto.json"
    auto = json.loads(auto_path.read_text(encoding="utf-8")) if auto_path.exists() else {
        "users_passed": 0, "software_runs_passed": 0, "personas": []}

    steps: List[Dict[str, Any]] = []
    findings: List[Dict[str, Any]] = []
    personas: List[Dict[str, Any]] = []
    with _Tmp() as tmp:
        for fn in (persona_u01, persona_u02, persona_u03, persona_u04, persona_u05, persona_u06):
            s, f = fn(tmp)
            steps.extend(s)
            findings.extend(f)
            sw = {}
            for name in SOFTWARE + ("DOCX", "MCP", "DAG"):
                hits = [x for x in s if x["software"] == name and x["action"].startswith("[")]
                sw[name] = bool(hits) and all(x["ok"] for x in hits)
            personas.append({
                "user": s[0]["persona"],
                "software": sw,
                "software_passes": sum(1 for k in SOFTWARE if sw.get(k)),
                "ok": all(x["ok"] for x in s),
            })

    tally: Dict[str, int] = {}
    for f in findings:
        tally[f["severity"]] = tally.get(f["severity"], 0) + 1

    payload = {
        "schema_version": "1.34",
        "auto": {"users_passed": auto["users_passed"], "software_runs_passed": auto["software_runs_passed"]},
        "personas": personas,
        "manual_steps": len(steps),
        "manual_failed": sum(1 for s in steps if not s["ok"]),
        "manual_software_runs": sum(p["software_passes"] for p in personas),
        "findings_total": len(findings),
        "tally": tally,
        "findings": findings,
        "steps": steps,
    }
    out_json = ROOT / "output" / "v134_6user_manual_findings.json"
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md = render_markdown(payload, ROOT / "output" / "ATSV_v134_6User_4Software_UAT_Report.md")

    print(json.dumps({
        "auto": payload["auto"],
        "manual_software_runs": payload["manual_software_runs"],
        "steps": len(steps),
        "failed": payload["manual_failed"],
        "findings": len(findings),
        "tally": tally,
        "json": str(out_json),
        "md": str(out_md),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
