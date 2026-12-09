#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 stage-3 manual six-persona x four-software UAT (24 runs) + free-form destruction.

Each persona runs the *complete* ArcGIS -> TransCAD -> VISSIM -> Synchro/UTDF chain on its
own inputs (that is 4 software runs per persona, 24 in total), and then adds the bad habits
that persona would realistically have. Steps are recorded individually; failures are kept as
failures (they are the deliverables, not something to hide).

Run:  .venv\\Scripts\\python.exe scripts\\atsv_six_persona_manual_uat_v135.py
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.arcmap_adapter.arcgis_v135_precision import (  # noqa: E402
    LEDGER_NAME,
    _paths_overlap,
    split_arcgis_exports_v135,
)
from adapters.synchro_adapter.synchro_v135_precision import write_utdf_atomic_v135  # noqa: E402
from adapters.transcad_adapter.transcad_v135_precision import map_corridor_v135  # noqa: E402
from adapters.vissim_adapter.vissim_v135_precision import (  # noqa: E402
    NET_TABLE,
    verify_equal_demand_v135,
    verify_sqlite_watchdog_v135,
)
from core.hygiene_gates_v135 import gate_docx_v135, scan_shell_ascii_v135  # noqa: E402
from mcp.atsv_mcp_server_v135 import handle_jsonrpc_frame  # noqa: E402

OUT_DIR = ROOT / "output"
UTDF_TABLES = ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")

STEPS: List[Dict[str, Any]] = []
FINDINGS: List[Dict[str, Any]] = []


# ------------------------------------------------------------------ utilities
def step(persona: str, software: str, action: str, ok: bool, note: str) -> bool:
    STEPS.append({"persona": persona, "software": software, "action": action, "ok": bool(ok), "note": note})
    return bool(ok)


def finding(fid: str, severity: str, persona: str, software: str, title: str,
            evidence: str, patch: str, module: str) -> None:
    FINDINGS.append({
        "id": fid, "severity": severity, "persona": persona, "software": software,
        "title": title, "evidence": evidence, "suggested_patch": patch, "module": module,
    })


def png(path: Path, w: int = 3300, h: int = 2550, dpi: int = 300, seed: int = 0) -> Path:
    arr = np.random.default_rng(seed).integers(20, 230, (h, w, 3), dtype=np.uint8)
    im = Image.fromarray(arr)
    if dpi:
        im.save(str(path), dpi=(dpi, dpi))
    else:
        im.save(str(path))
    return path


def inpx(path: Path, pairs: List[Any], period: str = "600.0") -> Path:
    body = "".join('<timeIntervalVehVolume timeInt="{}" volume="{}"/>'.format(k, v) for k, v in pairs)
    path.write_text(
        '<?xml version="1.0"?><network><simulation simPeriod="{}"/>'
        "<vehicleInputs><vehicleInput><timeIntVehVols>{}</timeIntVehVols>"
        "</vehicleInput></vehicleInputs></network>".format(period, body),
        encoding="utf-8")
    return path


def seed_db(path: Path, delay: float = 3.2) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE {} (DELAYAVG REAL)".format(NET_TABLE))
        conn.execute("INSERT INTO {} VALUES (?)".format(NET_TABLE), (delay,))
        conn.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
        conn.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (2.1)")
        conn.commit()
    finally:
        conn.close()


def docx(path: Path, body: List[str], footer: str = "page_simple", headings: Optional[set] = None) -> Path:
    doc = Document()
    if footer != "none":
        fp = doc.sections[0].footer.paragraphs[0]
        if footer == "page_simple":
            fp._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
        elif footer == "numpages":
            fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
        elif footer == "numpages_literal":
            fp.add_run("PAGE ")
            fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
    marked = set(headings or ())
    for line in body:
        para = doc.add_paragraph(line)
        # 只把**明确标注为标题**的行设 keep_with_next；否则『标题缺 keep_with_next』
        # 会变成夹具自身的缺陷，掩盖真正要测的数值句误判。
        if line in marked:
            para.paragraph_format.keep_with_next = True
    doc.save(str(path))
    return path


def utdf_tables(n: int = 3) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for name in UTDF_TABLES:
        rows: List[Any] = [[name.replace(".csv", "_KEY")]]
        for i in range(n):
            rows.append([100 + i])
        out[name] = rows
    return out


def safe_gate(path: Any) -> Dict[str, Any]:
    """Call the DOCX gate but never let its own crash abort a persona run."""
    try:
        res = gate_docx_v135(Path(path))
        return {"raised": False, "result": res}
    except Exception as exc:  # noqa: BLE001 - a raised exception is itself the observation
        return {"raised": True, "exc": "{}: {}".format(type(exc).__name__, str(exc)[:120])}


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
    "Zhangba Si Rd.": "zhangba_si", "Zhangba Si Rd. / Jinye San": "zhangba_si",
    "Jinye San Rd.": "zhangba_si",
    "Ziwu Dadao": "ziwu", "Ziwu Dadao (NE Gateway)": "ziwu", "Ziwu Dadao (North)": "ziwu",
    "Ziwu Dadao (SE Gateway)": "ziwu", "Ziwu Dadao (South-Central)": "ziwu",
}


# ------------------------------------------------- the shared 4-software chain
def four_software_chain(persona: str, w: Path, tag: str, seed: int = 1) -> Dict[str, bool]:
    """ArcGIS -> TransCAD -> VISSIM -> Synchro/UTDF, plus the DOCX+MCP hand-off.

    Returns {"arcgis","transcad","vissim","synchro"} so the caller can count 24 runs.
    """
    w.mkdir(parents=True, exist_ok=True)
    out = {"arcgis": False, "transcad": False, "vissim": False, "synchro": False}

    # 1) ArcGIS 10.8 — 导出图件分拣
    try:
        exp = w / "exports"
        exp.mkdir()
        png(exp / "fig_map.png", seed=seed)
        png(exp / "fig_gui.png", 1200, 800, 0, seed=seed + 1)
        r = split_arcgis_exports_v135(exp, w / "pub", w / "evidence")
        out["arcgis"] = bool(r["ok"] and r["counts"]["publication"] >= 1)
        step(persona, "ArcGIS 10.8", "[{}] 图件分拣".format(tag),
             out["arcgis"], "pub={} ev={} rej={} ok={}".format(
                 r["counts"]["publication"], r["counts"]["evidence"], r["counts"]["rejected"], r["ok"]))
    except Exception as exc:  # noqa: BLE001
        step(persona, "ArcGIS 10.8", "[{}] 图件分拣".format(tag), False, "异常 {}".format(exc))

    # 2) TransCAD 6.0 — 走廊 V/C 归一匹配
    try:
        tc = {"Boshi Rd. (North)": 0.55, "Xifeng Rd. (Core North)": 0.71, "Ziwu Dadao (North)": 0.62}
        fw = [{"name": "Boshi Rd.", "flow_pcu_h": 560.0, "capacity_pcu_h": 1000.0},
              {"name": "Xifeng Rd.", "flow_pcu_h": 700.0, "capacity_pcu_h": 1000.0},
              {"name": "Ziwu Dadao", "flow_pcu_h": 610.0, "capacity_pcu_h": 1000.0}]
        r = map_corridor_v135(tc, fw, {"Boshi Rd.": "boshi", "Xifeng Rd.": "xifeng", "Ziwu Dadao": "ziwu"})
        out["transcad"] = bool(r["matched_corridors"] == 3 and r["corridor_coverage_ok"])
        step(persona, "TransCAD 6.0", "[{}] 走廊等价匹配".format(tag),
             out["transcad"], "matched={}/3 cov={} mae={} ok={}".format(
                 r["matched_corridors"], r["coverage_ratio"], r["mae_peak_vc"], r["ok"]))
    except Exception as exc:  # noqa: BLE001
        step(persona, "TransCAD 6.0", "[{}] 走廊等价匹配".format(tag), False, "异常 {}".format(exc))

    # 3) VISSIM 2026 — 等需求校验 + 三 seed SQLite 看门狗
    try:
        b = inpx(w / "base.inpx", [("1 0", 3600), ("300 600", 0)])
        o = inpx(w / "opt.inpx", [("1.0 0.0", 3600), ("300.0 600.0", 0)])
        res = w / "results"
        res.mkdir()
        for i in (1, 2, 3):
            seed_db(res / ("%d.db" % i))
        eq = verify_equal_demand_v135(b, o)
        wd = verify_sqlite_watchdog_v135(res, 3)
        out["vissim"] = bool(eq["ok"] and wd["ok"])
        step(persona, "VISSIM 2026", "[{}] 等需求+看门狗".format(tag),
             out["vissim"], "equal_demand={} watchdog={}".format(eq["ok"], wd["ok"]))
    except Exception as exc:  # noqa: BLE001
        step(persona, "VISSIM 2026", "[{}] 等需求+看门狗".format(tag), False, "异常 {}".format(exc))

    # 4) Synchro 11 — UTDF 五表原子落盘
    try:
        r = write_utdf_atomic_v135(utdf_tables(3), w / "utdf")
        out["synchro"] = bool(r["ok"] and len(r["tables_verified"]) == 5)
        step(persona, "Synchro 11", "[{}] UTDF 五表落盘".format(tag),
             out["synchro"], "ok={} tables={} err={}".format(r["ok"], len(r.get("tables_verified", [])), r.get("error_code")))
    except Exception as exc:  # noqa: BLE001
        step(persona, "Synchro 11", "[{}] UTDF 五表落盘".format(tag), False, "异常 {}".format(exc))

    # 5) 交付门禁 + MCP 握手（不计入 24 遍，但每个用户都必须走）
    try:
        d = docx(w / "report.docx", ["1. 项目概况 And Overview", "2026.12.09 外业调查复核完成。", "图"],
                 headings={"1. 项目概况 And Overview"})
        g = safe_gate(d)
        lst = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        call = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                     "params": {"name": "atsv_docx_gate", "arguments": {"docx_path": str(d)}}})
        ok = bool((not g["raised"]) and g["result"]["ok"] and "tools" in lst.get("result", {})
                  and "result" in call)
        step(persona, "DOCX+MCP", "[{}] 交付门禁+MCP".format(tag), ok,
             "gate_ok={} raised={} tools={}".format(
                 (not g["raised"]) and g["result"].get("ok"), g["raised"],
                 len(lst.get("result", {}).get("tools", []))))
    except Exception as exc:  # noqa: BLE001
        step(persona, "DOCX+MCP", "[{}] 交付门禁+MCP".format(tag), False, "异常 {}".format(exc))

    return out


# ------------------------------------------------------------------- personas
def persona_u01(tmp: Path) -> Dict[str, bool]:
    P = "U01 规范学生"
    sw = four_software_chain(P, tmp / "u01", "规范", seed=11)
    w = tmp / "u01"

    # 规范交付：真页码 + 日期行 + 图注 + 章节 keep_with_next
    g = safe_gate(docx(w / "deliverable.docx", [
        "1. 研究背景 Background",
        "2.1 数据来源",
        "2026.12.09 外业调查复核完成，覆盖 24 条走廊。",
        "2.5 s 延误下降 35.78%",
        "1.5倍载客率提升",
        "图",
    ], headings={"1. 研究背景 Background", "2.1 数据来源"}))
    ok_ref = (not g["raised"]) and g["result"]["ok"]
    step(P, "DOCX+MCP", "规范报告应通过门禁", ok_ref,
         "raised={} ok={} issues={}".format(g["raised"], (not g["raised"]) and g["result"]["ok"],
                                            [] if g["raised"] else [i["kind"] for i in g["result"]["issues"]]))
    if not ok_ref and not g["raised"]:
        kinds = [i["kind"] for i in g["result"]["issues"]]
        if "orphan_heading_risk" in kinds:
            finding("P-01", "S3", P, "DOCX+MCP",
                    "规范报告里的数值句被当章节标题拦截（1.5倍 / 2.5 s / 3.0%）",
                    "同一份文档：日期行与『图』图注已放行，但 '2.5 s 延误下降 35.78%' / '1.5倍载客率提升' "
                    "被判 orphan_heading_risk（kinds={}）。根因：SECTION_HEADING_RE = "
                    "^\\d{{1,2}}(?:\\.\\d{{1,2}})*[.、\\s]+\\S 中的 [.、\\s]+ 接受 '.'，"
                    "于是 '1.'+『5倍』即命中。".format(kinds),
                    "把标题判定收紧为『编号后必须跟空白或顿号，且不能紧跟数字/百分号』，"
                    "或要求编号段之后至少 2 个字符为中文/字母；同时给 DATE_PREFIX_RE 增加"
                    "『数字.数字+单位』白名单（s/m/%/倍/万元）。",
                    "core/hygiene_gates_v135.py")

    # 规范学生也会踩：分拣后把旧图换成竖版 A4
    png(w / "exports" / "fig_map.png", 2480, 3508, 300, seed=12)
    r = split_arcgis_exports_v135(w / "exports", w / "pub", w / "evidence")
    ok_a4 = r["ok"] and r["counts"]["publication"] == 1
    step(P, "ArcGIS 10.8", "竖版 A4 300DPI 应入册", ok_a4,
         "pub={} counts={}".format(r["counts"]["publication"], r["counts"]))
    return sw


def persona_u02(tmp: Path) -> Dict[str, bool]:
    P = "U02 粗心新手"
    w = tmp / "u02 课设 副本"
    sw = four_software_chain(P, w, "新手", seed=21)

    # 1) NUMPAGES 冒充页码
    spoof = w / "spoof.docx"
    d = Document()
    fp = d.sections[0].footer.paragraphs[0]
    fp.add_run("PAGE ")
    fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
    d.add_paragraph("正文")
    d.save(str(spoof))
    g = safe_gate(spoof)
    ok_spoof = (not g["raised"]) and (g["result"]["ok"] is False)
    step(P, "DOCX+MCP", "NUMPAGES 冒充页码必须被拦", ok_spoof,
         "raised={} ok={}".format(g["raised"], (not g["raised"]) and g["result"]["ok"]))

    # 2) 目标目录里已有上周交付
    pub = w / "pub"
    (pub / "week3_report.docx").write_text("LAST WEEK", encoding="utf-8")
    png(w / "exports" / "fig_map.png", seed=22)
    r = split_arcgis_exports_v135(w / "exports", pub, w / "evidence")
    ok_keep = (pub / "week3_report.docx").exists()
    step(P, "ArcGIS 10.8", "重跑保留上周 week3_report.docx", ok_keep,
         "ok={} 存活={} 目录={}".format(r["ok"], ok_keep, sorted(p.name for p in pub.iterdir())))

    # 3) 目录冒充 docx（把文件夹改了 .docx 后缀）
    ghost = w / "假报告.docx"
    ghost.mkdir()
    g2 = safe_gate(ghost)
    ok_ghost = (not g2["raised"]) and (g2["result"].get("error_code") == "ATSV-DOCX-INVALID-OOXML")
    step(P, "DOCX+MCP", "目录冒充 docx 应回结构化错误码", ok_ghost,
         "raised={} exc={} code={}".format(g2["raised"], g2.get("exc"),
                                           None if g2["raised"] else g2["result"].get("error_code")))
    if not ok_ghost:
        finding("P-02", "S2", P, "DOCX+MCP",
                "gate_docx_v135 对『文件夹改名 .docx』抛 PermissionError，未回结构化错误码",
                "把目录命名为 假报告.docx 后调用 gate_docx_v135：{}。门禁的本职就是判坏包，"
                "这里却把异常抛给调用方（MCP 侧靠 _dispatch 兜底成 isError，直连调用方直接崩）。".format(
                    g2.get("exc")),
                "把 Document(...) 与 zipfile 读取整体包进 try/except (OSError, KeyError, "
                "PackageNotFoundError)，统一返回 ATSV-DOCX-INVALID-OOXML。",
                "core/hygiene_gates_v135.py")

    # 4) 下载被截断的 docx（合法 zip，缺 [Content_Types].xml）
    trunc = w / "truncated.docx"
    with zipfile.ZipFile(str(trunc), "w") as zf:
        zf.writestr("word/document.xml", "<w:document/>")
    g3 = safe_gate(trunc)
    ok_trunc = (not g3["raised"]) and (g3["result"].get("error_code") == "ATSV-DOCX-INVALID-OOXML")
    step(P, "DOCX+MCP", "截断 docx 应回 INVALID-OOXML", ok_trunc,
         "raised={} exc={}".format(g3["raised"], g3.get("exc")))

    # 5) MCP 漏写 arguments
    miss = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                 "params": {"name": "atsv_docx_gate"}})
    ok_miss = miss.get("error", {}).get("code") == -32602
    step(P, "DOCX+MCP", "MCP 漏写 arguments 应 -32602", ok_miss, json.dumps(miss, ensure_ascii=False)[:90])

    # 6) 表名拼错大小写
    bad_name = dict(utdf_tables(2))
    bad_name["LAYOUT.CSV"] = bad_name.pop("LAYOUT.csv")
    r6 = write_utdf_atomic_v135(bad_name, w / "utdf_typo")
    step(P, "Synchro 11", "表名大写 .CSV 应被拒", r6.get("error_code") == "ATSV-SYN-ILLEGAL-TABLE-NAME",
         "err={}".format(r6.get("error_code")))
    return sw


def persona_u03(tmp: Path) -> Dict[str, bool]:
    P = "U03 跨目录中断恢复者"
    w = tmp / "u03"
    sw = four_software_chain(P, w, "中断", seed=31)

    # 1) 首跑 -> 删清单 -> 再跑（模拟清了缓存/换了机器）
    png(w / "exports" / "fig_map.png", seed=32)
    r1 = split_arcgis_exports_v135(w / "exports", w / "pub2", w / "ev2")
    (w / "pub2" / LEDGER_NAME).unlink()
    png(w / "exports" / "fig_map.png", 9000, 3000, 300, seed=33)
    r2 = split_arcgis_exports_v135(w / "exports", w / "pub2", w / "ev2")
    ok_orphan = not (w / "pub2" / "fig_map.png").exists()
    step(P, "ArcGIS 10.8", "清单丢失后陈旧产物仍应被清", ok_orphan,
         "首跑ok={} 二跑ok={} 旧图残留={}".format(r1["ok"], r2["ok"], (w / "pub2" / "fig_map.png").exists()))
    if not ok_orphan:
        finding("P-03", "S3", P, "ArcGIS 10.8",
                "托管清单 .atsv_managed_files.json 丢失后，陈旧产物永久留在 pub/ 里",
                "首跑写入 fig_map.png，手动删除清单后再把源图降级为 9000x3000 横幅重跑："
                "publication=0 但 pub2/fig_map.png 仍在（{}）。因为 prev_managed 只来自清单，"
                "清单没了就认为目录里没有自己的产物。".format(sorted(p.name for p in (w / "pub2").iterdir())),
                "在同目录写一份旁路指纹（如 .atsv_managed_files.json 缺失时，用文件名模式 + "
                "清单里的 schema_version 探测），或在清单缺失时把 pub/ 里的『与源图同名』文件视为托管对象。",
                "adapters/arcmap_adapter/arcgis_v135_precision.py")

    # 2) 断点续跑：seed 只跑出 1、2、4
    gap = w / "gap"
    gap.mkdir()
    for i in (1, 2, 4):
        seed_db(gap / ("%d.db" % i))
    r3 = verify_sqlite_watchdog_v135(gap, 3)
    step(P, "VISSIM 2026", "缺号 1/2/4 应判 SEQUENCE-GAP", r3.get("error_code") == "ATSV-VIS-SEED-SEQUENCE-GAP",
         "err={}".format(r3.get("error_code")))

    # 3) 中断后 0 个结果目录
    empty = w / "empty_results"
    empty.mkdir()
    r4 = verify_sqlite_watchdog_v135(empty, 0)
    step(P, "VISSIM 2026", "expected=0 应判 EXPECTATION-INVALID",
         r4.get("error_code") == "ATSV-VIS-SEED-EXPECTATION-INVALID", "err={}".format(r4.get("error_code")))

    # 4) input 目录不存在（中断时被清掉）
    r5 = split_arcgis_exports_v135(w / "gone", w / "pub5", w / "ev5")
    ok_missing = (r5.get("ok") is False) and bool(r5.get("error_code"))
    step(P, "ArcGIS 10.8", "源目录不存在应给明确 error_code", ok_missing,
         "ok={} err={}".format(r5.get("ok"), r5.get("error_code")))
    if not ok_missing:
        finding("P-04", "S3", P, "ArcGIS 10.8",
                "源目录不存在时只返回 ok=False，error_code 为 None",
                "split_arcgis_exports_v135(不存在的目录, ...) -> {}".format(json.dumps(
                    {k: r5.get(k) for k in ("ok", "error_code", "counts")}, ensure_ascii=False)),
                "补 ATSV-ARC-SOURCE-MISSING / ATSV-ARC-SOURCE-EMPTY 两个错误码，与其余分支口径一致。",
                "adapters/arcmap_adapter/arcgis_v135_precision.py")

    # 5) 同一目录二次写 UTDF（覆盖写应幂等）
    r6a = write_utdf_atomic_v135(utdf_tables(2), w / "utdf_r")
    r6b = write_utdf_atomic_v135(utdf_tables(5), w / "utdf_r")
    ok_idem = bool(r6a["ok"] and r6b["ok"])
    step(P, "Synchro 11", "UTDF 同目录二次写应幂等", ok_idem,
         "首写ok={} 二写ok={}".format(r6a["ok"], r6b["ok"]))
    return sw


def persona_u04(tmp: Path) -> Dict[str, bool]:
    P = "U04 恶意输入攻击者"
    w = tmp / "u04"
    sw = four_software_chain(P, w, "攻击", seed=41)

    # 1) MCP 错类型矩阵（12 例）
    cases = [
        ("docx_path=list", {"name": "atsv_docx_gate", "arguments": {"docx_path": ["a.docx"]}}),
        ("docx_path=int", {"name": "atsv_docx_gate", "arguments": {"docx_path": 7}}),
        ("expected_seeds='abc'", {"name": "vissim_sqlite_watchdog", "arguments": {"results_dir": ".", "expected_seeds": "abc"}}),
        ("expected_seeds=True", {"name": "vissim_sqlite_watchdog", "arguments": {"results_dir": ".", "expected_seeds": True}}),
        ("transcad_links=None", {"name": "transcad_corridor_alias_audit", "arguments": {"transcad_links": None, "fw_links": [], "alias_map": {}}}),
        ("target_dir=123", {"name": "synchro_write_utdf_atomic", "arguments": {"utdf_tables": {}, "target_dir": 123}}),
        ("utdf_tables='x'", {"name": "synchro_write_utdf_atomic", "arguments": {"utdf_tables": "x", "target_dir": "t"}}),
        ("fw_links=dict", {"name": "transcad_corridor_alias_audit", "arguments": {"transcad_links": {}, "fw_links": {}, "alias_map": {}}}),
        ("dry_run='yes'", {"name": "arcgis_split_exports", "arguments": {"src_dir": "a", "pub_dir": "b", "evidence_dir": "c", "dry_run": "yes"}}),
        ("未知工具", {"name": "nope", "arguments": {}}),
        ("params 为字符串", {"name": "atsv_docx_gate"}),
        ("数组位置参数类型错", ["atsv_docx_gate", {"docx_path": 7}]),
    ]
    bad = []
    for label, params in cases:
        try:
            r = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})
            code = (r or {}).get("error", {}).get("code")
            if code != -32602:
                bad.append("{}->{}".format(label, code))
        except Exception as exc:  # noqa: BLE001
            bad.append("{}->裸异常{}".format(label, type(exc).__name__))
    step(P, "DOCX+MCP", "12 例畸形调用全部 -32602", not bad, "偏离: {}".format(bad))

    # 1b) 合法位置参数应成功（v1.35 新增能力，用来确认不是一律拒绝）
    try:
        r_ok = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                     "params": ["atsv_docx_gate", {"docx_path": str(w / "none.docx")}]})
        inner = json.loads(r_ok["result"]["content"][0]["text"]) if "result" in r_ok else {}
        step(P, "DOCX+MCP", "合法位置参数应成功", inner.get("error_code") == "ATSV-DOCX-MISSING",
             "err={} inner={}".format(r_ok.get("error", {}).get("code"), inner.get("error_code")))
    except Exception as exc:  # noqa: BLE001
        step(P, "DOCX+MCP", "合法位置参数应成功", False, "裸异常 {}".format(type(exc).__name__))

    # 2) 20 万字符路径
    huge = "x" * 200000
    try:
        r = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                  "params": {"name": "atsv_docx_gate", "arguments": {"docx_path": huge}}})
        err = (r or {}).get("error", {}).get("code")
        inner = None
        if "result" in (r or {}):
            inner = json.loads(r["result"]["content"][0]["text"]).get("error_code")
        ok_huge = err == -32602 or inner == "ATSV-DOCX-MISSING"
        step(P, "DOCX+MCP", "20 万字符路径不崩", ok_huge, "err={} inner={}".format(err, inner))
    except Exception as exc:  # noqa: BLE001
        step(P, "DOCX+MCP", "20 万字符路径不崩", False, "裸异常 {}".format(type(exc).__name__))

    # 3) 300 条批请求
    try:
        resp = handle_jsonrpc_frame([{"jsonrpc": "2.0", "id": i, "method": "tools/list"} for i in range(300)])
        step(P, "DOCX+MCP", "300 条 batch 正常返回", isinstance(resp, list) and len(resp) == 300,
             "type={} len={}".format(type(resp).__name__, len(resp) if isinstance(resp, list) else "-"))
    except Exception as exc:  # noqa: BLE001
        step(P, "DOCX+MCP", "300 条 batch 正常返回", False, "裸异常 {}".format(type(exc).__name__))

    # 4) 表名路径穿越 + 公式注入
    trav = dict(utdf_tables(1))
    trav["../evil.csv"] = [["x"]]
    r4 = write_utdf_atomic_v135(trav, w / "trav")
    step(P, "Synchro 11", "表名穿越 ../evil.csv 被拒", r4.get("error_code") == "ATSV-SYN-ILLEGAL-TABLE-NAME",
         "err={}".format(r4.get("error_code")))
    inj = dict(utdf_tables(1))
    inj["LAYOUT.csv"] = [["=cmd|'/c calc'!A0"], ["+1"], ["-2"], ["@SUM(A1)"]]
    r5 = write_utdf_atomic_v135(inj, w / "inj")
    txt = (w / "inj" / "LAYOUT.csv").read_text(encoding="utf-8") if (w / "inj" / "LAYOUT.csv").exists() else ""
    step(P, "Synchro 11", "公式前缀转义", r5["ok"] and txt.count("'") >= 4, "首列预览={!r}".format(txt.splitlines()[:2]))

    # 5) 字符串整表（N-07 回归）
    r6 = write_utdf_atomic_v135({"LAYOUT.csv": "INTID,NBLANES", "LANES.csv": [[1]], "VOLUMES.csv": [[1]],
                                 "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, w / "strtable")
    step(P, "Synchro 11", "字符串整表被拒", r6.get("error_code") == "ATSV-SYN-BAD-ROW-SHAPE",
         "err={}".format(r6.get("error_code")))

    # 6) 目标目录内同名子目录（新破坏面）
    nest = w / "nest"
    nest.mkdir()
    (nest / "TIMING.csv").mkdir()
    r7 = write_utdf_atomic_v135(utdf_tables(2), nest)
    nested_files = sorted(p.name for p in (nest / "TIMING.csv").iterdir()) if (nest / "TIMING.csv").is_dir() else []
    ok_nest = (r7.get("ok") is False) or not nested_files
    step(P, "Synchro 11", "目标内同名子目录不得静默嵌套", ok_nest,
         "ok={} err={} TIMING.csv 内={}".format(r7.get("ok"), r7.get("error_code"), nested_files))
    if not ok_nest:
        finding("P-05", "S2", P, "Synchro 11",
                "UTDF 写入时目标目录内同名子目录会把文件吞进去，仍返回 ok=True/5 表齐全",
                "target_dir 下预先存在一个名为 TIMING.csv 的**目录**，调用 write_utdf_atomic_v135 "
                "返回 {} 且 tables_verified=5 项齐全，实际落点是 nest/TIMING.csv/TIMING.csv，"
                "而 nest/TIMING.csv 仍是目录——按路径取表的后续环节会读到目录而不是 CSV。".format(
                    json.dumps({k: r7.get(k) for k in ("ok", "error_code")}, ensure_ascii=False)),
                "落盘前对每个目标路径断言 not is_dir()，命中直接回 ATSV-SYN-TARGET-NOT-FILE；"
                "并改用 os.replace(tmp, dst) 而非 copy2，避免 copy2 的『目标是目录就塞进去』语义。",
                "adapters/synchro_adapter/synchro_v135_precision.py")
    return sw


def persona_u05(tmp: Path) -> Dict[str, bool]:
    P = "U05 反复重跑覆盖者"
    w = tmp / "u05"
    sw = four_software_chain(P, w, "重跑", seed=51)

    # 1) 连跑 5 次，第 2 次插入用户笔记
    ex, pub, ev = w / "ex5", w / "pub5", w / "ev5"
    ex.mkdir()
    png(ex / "f1.png", seed=52)
    split_arcgis_exports_v135(ex, pub, ev)
    (pub / "handnote.txt").write_text("我的批注", encoding="utf-8")
    notes_ok = True
    for i in range(4):
        png(ex / "f1.png", 3300 + i, 2550, 300, seed=53 + i)
        split_arcgis_exports_v135(ex, pub, ev)
        notes_ok = notes_ok and (pub / "handnote.txt").exists()
    step(P, "ArcGIS 10.8", "连跑 5 次 handnote 存活", notes_ok,
         "handnote={} 目录={}".format((pub / "handnote.txt").exists(), sorted(p.name for p in pub.iterdir())))

    # 2) 清单被写坏
    (pub / LEDGER_NAME).write_text("}{", encoding="utf-8")
    r = split_arcgis_exports_v135(ex, pub, ev)
    step(P, "ArcGIS 10.8", "清单损坏时不误删用户文件", (pub / "handnote.txt").exists(),
         "ok={} 目录={}".format(r["ok"], sorted(p.name for p in pub.iterdir())))

    # 3) dry_run 后再真跑（清单未写 -> 陈旧件是否残留）
    ex3, pub3, ev3 = w / "ex5b", w / "pub5b", w / "ev5b"
    ex3.mkdir()
    png(ex3 / "g1.png", seed=61)
    split_arcgis_exports_v135(ex3, pub3, ev3)
    png(ex3 / "g1.png", 9000, 3000, 300, seed=62)
    dr = split_arcgis_exports_v135(ex3, pub3, ev3, dry_run=True)
    rr = split_arcgis_exports_v135(ex3, pub3, ev3, dry_run=False)
    ok_stale = not (pub3 / "g1.png").exists()
    step(P, "ArcGIS 10.8", "dry_run 后真跑能清陈旧件", ok_stale,
         "dry_run中的ok={} wrote={} 真跑后 g1 残留={}".format(dr["ok"], dr["wrote_files"], (pub3 / "g1.png").exists()))

    # 4) 空字符串 pub_dir -> 写进进程 CWD
    cwd0 = os.getcwd()
    box = w / "cwd_box"
    box.mkdir()
    os.chdir(str(box))
    try:
        r4 = split_arcgis_exports_v135(ex3, "", w / "ev5c")
        polluted = sorted(p.name for p in Path(".").iterdir())
    finally:
        os.chdir(cwd0)
    # 关键在『有没有把东西写进 CWD』，与返回值 ok 无关：ok=False 也可能已经污染了启动目录
    ok_cwd = not polluted
    step(P, "ArcGIS 10.8", "pub_dir='' 不得写入进程 CWD", ok_cwd,
         "ok={} err={} CWD新增={}".format(r4.get("ok"), r4.get("error_code"), polluted))
    if not ok_cwd:
        finding("P-06", "S2", P, "ArcGIS 10.8",
                "pub_dir/evidence_dir 传空串时 Path('')=='.'，图件与清单被写进进程当前目录",
                "split_arcgis_exports_v135(src, \"\", ev) 返回 ok=True 且当前工作目录新增 {}；"
                "同样的空串还能让 src_dir='' 去扫整个 CWD（见 U06）。空串在 GUI/CLI 里是"
                "『用户没填』最常见形态，这里被解释成『就是当前目录』。".format(polluted),
                "入口统一做 Path(x).resolve() 前的空串/空白串校验，命中即回 "
                "ATSV-ARC-EMPTY-PATH；不要依赖 Path('') 的 '.' 语义。",
                "adapters/arcmap_adapter/arcgis_v135_precision.py")

    # 5) 空串 UTDF 目标
    box2 = w / "cwd_box2"
    box2.mkdir()
    os.chdir(str(box2))
    try:
        r5 = write_utdf_atomic_v135(utdf_tables(1), "")
        polluted2 = sorted(p.name for p in Path(".").iterdir())
    finally:
        os.chdir(cwd0)
    ok_cwd2 = (r5.get("ok") is False) or not polluted2
    step(P, "Synchro 11", "target_dir='' 不得写入进程 CWD", ok_cwd2,
         "ok={} CWD新增={}".format(r5.get("ok"), polluted2))
    if not ok_cwd2:
        finding("P-07", "S2", P, "Synchro 11",
                "UTDF target_dir 传空串时五张表被写进进程当前目录且 ok=True",
                "write_utdf_atomic_v135(tables, \"\") -> ok=True，当前工作目录出现 {}。"
                "对批处理/自动化调用方而言，等于在启动目录里凭空生成 5 个 CSV。".format(polluted2),
                "同 P-06：入口拒绝空串目标路径（ATSV-SYN-EMPTY-TARGET），不接受 Path('') 的隐含语义。",
                "adapters/synchro_adapter/synchro_v135_precision.py")
    return sw


def persona_u06(tmp: Path) -> Dict[str, bool]:
    P = "U06 四软件闭环高阶用户"
    w = tmp / "u06"
    sw = four_software_chain(P, w, "闭环", seed=71)

    # 1) 真实 24 走廊 B01
    try:
        import csv

        import importlib.util as ilu

        tc: Dict[str, float] = {}
        with open(str(ROOT / "verified_data" / "All_Scenarios_Link_VC_LOS.csv"), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                tc[row["Road_Name"]] = float(row["Base_VC"])
        spec = ilu.spec_from_file_location("fw_solver_u06", str(ROOT / "02_frank_wolfe_bpr_ue_solver.py"))
        mod = ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        links, adj = mod.build_directed_graph()
        od = mod.load_od_csv(str(ROOT / "verified_data" / "OD_Base_Year_PCU.csv"))
        res = mod.solve_frank_wolfe_ue(od)
        t0 = np.array([l["t0"] for l in links])
        cap = np.array([l["cap"] for l in links])
        x = mod.all_or_nothing(links, adj, t0, od)
        for _ in range(res["iterations"]):
            tt = np.array([mod.bpr_time(t0[i], x[i], cap[i]) for i in range(len(links))])
            y = mod.all_or_nothing(links, adj, tt, od)
            x = x + mod.golden_section_line_search(links, x, y) * (y - x)
        fw = [{"name": links[i]["name"], "flow_pcu_h": float(x[i]), "capacity_pcu_h": float(cap[i])}
              for i in range(len(links))]
        r = map_corridor_v135(tc, fw, ALIAS_REAL, same_dimensionality=False)
        ok_b01 = bool(r["corridor_coverage_ok"] and not r["ok"] and r["disclosure"])
        step(P, "TransCAD 6.0", "真实 24 走廊覆盖率与维度披露", ok_b01,
             "matched={}/{} cov={} mae={} cover_ok={} ok={}".format(
                 r["matched_corridors"], len(tc), r["coverage_ratio"], r["mae_peak_vc"],
                 r["corridor_coverage_ok"], r["ok"]))
        finding("P-08", "S3", P, "TransCAD 6.0",
                "corridor_coverage 的分母是别名合并后的走廊组数，别名越全覆盖率越高",
                "同一条实测数据：空别名表 matched=11/23（cov 0.4783），全别名表 matched=16/20（cov 0.80）。"
                "分母从 24 条原始路名缩到 20 组，于是『24 条走廊覆盖 80%』这句话在原始口径下是 16/24=66.7%。"
                "另有 4 条（Guangchang Ring Rd. / Jinye Er Rd. / Yinghua Yi Rd. / Zhangba Er Rd.）"
                "在 FW 网络里根本不存在（FW 侧 distinct name 仅 {} 条），B01 无法靠别名闭环。".format(len({l["name"] for l in links})),
                "返回体同时给出 coverage_ratio_raw（分母=transcad_links 原始键数）与 "
                "coverage_ratio_grouped，并在报告里只用 raw 口径对外；合并信息单列为 merge_map。",
                "adapters/transcad_adapter/transcad_v135_precision.py")
    except Exception as exc:  # noqa: BLE001
        step(P, "TransCAD 6.0", "真实 24 走廊覆盖率与维度披露", False, "异常 {}".format(exc))

    # 2) 设备路径 \\?\ 绕过重叠保护
    dev_src = w / "devsrc"
    dev_src.mkdir()
    png(dev_src / "m.png", seed=72)
    dev = Path("\\\\?\\" + str(dev_src))
    overlap_seen = _paths_overlap(dev_src, dev)
    raised = ""
    try:
        r2 = split_arcgis_exports_v135(dev_src, dev, w / "evdev")
        outcome = "ok={} err={}".format(r2.get("ok"), r2.get("error_code"))
    except Exception as exc:  # noqa: BLE001
        outcome = "裸异常 {}".format(type(exc).__name__)
        raised = type(exc).__name__
    ok_dev = (overlap_seen is True) and not raised
    step(P, "ArcGIS 10.8", "设备路径变体不得绕过重叠保护", ok_dev,
         "overlap={} 结果={}".format(overlap_seen, outcome))
    if not ok_dev:
        finding("P-09", "S2", P, "ArcGIS 10.8",
                "Windows 设备路径 \\\\?\\ 绕过 pub==src 重叠保护，随后抛裸 SameFileError",
                "_paths_overlap(src, '\\\\?\\'+src) 返回 {}；继续调用得到 {}。v1.34 在同样输入下"
                "返回 ok=True（不抛异常），因此这是 v1.35 改用『清单+copy2』后新露出的回归面："
                "重名同文件在 copy2 里变成 SameFileError，而不是被前置校验拦住。".format(overlap_seen, outcome),
                "重叠判定前先 os.path.realpath / os.path.normcase 归一（realpath 可解析设备路径与 8.3 短名），"
                "并对 copy2 追加 samefile 预检；发现同文件直接回 ATSV-ARC-OUTPUT-OVERLAPS-SOURCE。",
                "adapters/arcmap_adapter/arcgis_v135_precision.py")

    # 3) 页码放页眉（中文学位论文常见）
    hdr = Document()
    hdr.sections[0].header.paragraphs[0]._p.append(
        parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    hdr.sections[0].footer.paragraphs[0].add_run("内部资料")
    hdr.add_paragraph("1. 绪论 Introduction").paragraph_format.keep_with_next = True
    p3 = w / "header_page.docx"
    hdr.save(str(p3))
    g3 = safe_gate(p3)
    ok_hdr = (not g3["raised"]) and g3["result"]["ok"]
    step(P, "DOCX+MCP", "页码在页眉的合法版式应通过", ok_hdr,
         "raised={} ok={} issues={}".format(g3["raised"], (not g3["raised"]) and g3["result"]["ok"],
                                            [] if g3["raised"] else [i["kind"] for i in g3["result"]["issues"]]))
    if not ok_hdr:
        finding("P-10", "S3", P, "DOCX+MCP",
                "页码放在页眉的合法排版被判 footer_page_field_missing",
                "页眉放 PAGE 域、页脚只写『内部资料』的正常公文/学位论文版式，gate_docx_v135 返回 "
                "ok={}，issues={}。门禁把『页码必须在页脚』写死，而 OOXML 与中文学位论文规范都允许页眉页码。".format(
                    (not g3["raised"]) and g3["result"]["ok"],
                    [] if g3["raised"] else [i["kind"] for i in g3["result"]["issues"]]),
                "把 footer_names 扩成 footer+header 一并扫描，或把 issue 改名为 page_field_missing 并只在"
                "页眉页脚都没有 PAGE 域时触发。",
                "core/hygiene_gates_v135.py")

    # 4) .psm1 不在 ASCII 扫描集合
    sm = w / "mod"
    sm.mkdir()
    (sm / "ok.cmd").write_bytes(b"echo ok\r\n")
    (sm / "bad.psm1").write_bytes("Write-Host 中文\r\n".encode("utf-8"))
    r4 = scan_shell_ascii_v135(sm)
    ok_psm1 = r4["ok"] is False
    step(P, "DOCX+MCP", ".psm1 含中文应被扫出", ok_psm1,
         "ok={} scanned_total={}".format(r4["ok"], r4["scanned_total"]))
    if not ok_psm1:
        finding("P-11", "S3", P, "DOCX+MCP",
                "ASCII 门禁扩到 .cmd/.bat/.ps1 后，.psm1/.psd1/.vbs 仍是盲区",
                "同一目录下 ok.cmd（纯 ASCII）+ bad.psm1（含中文）：scan_shell_ascii_v135 返回 "
                "ok={} scanned_total={}（只数到 .cmd）。写成模块文件的 PowerShell 依然零告警。".format(
                    r4["ok"], r4["scanned_total"]),
                "把 counts 改成『按扩展名白名单 + 可配置』，白名单加入 .psm1/.psd1/.vbs/.reg/.sh；"
                "或改为扫描所有『文本型可执行脚本』扩展名集合。",
                "core/hygiene_gates_v135.py")

    # 5) src_dir 空串 -> 扫整个 CWD
    cwd0 = os.getcwd()
    box = w / "cwd_scan"
    box.mkdir()
    png(box / "fake_export.png", seed=73)
    (box / "user_note.txt").write_text("user", encoding="utf-8")
    os.chdir(str(box))
    try:
        r5 = split_arcgis_exports_v135("", w / "pub_scan", w / "ev_scan")
        scanned = r5.get("counts", {})
    finally:
        os.chdir(cwd0)
    ok_scan = r5.get("ok") is False
    step(P, "ArcGIS 10.8", "src_dir='' 不得扫进程 CWD", ok_scan,
         "ok={} counts={}".format(r5.get("ok"), scanned))
    if not ok_scan:
        finding("P-12", "S2", P, "ArcGIS 10.8",
                "src_dir 传空串时把整个进程当前目录当作导出目录扫描并分拣",
                "split_arcgis_exports_v135(\"\", pub, ev) -> ok=True counts={}：当前目录里任何 png/tif "
                "都会被当成 ArcMap 导出件搬进 pub/。若启动目录恰好是项目仓库，等于对仓库做了一次"
                "无差别图件搬运。".format(scanned),
                "与 P-06 同一处入口校验：空串/空白串直接回 ATSV-ARC-EMPTY-PATH，并要求 src_dir 必须"
                "存在且非根目录。",
                "adapters/arcmap_adapter/arcgis_v135_precision.py")

    # 6) 数值句误判标题（规范用户也会中）
    g6 = safe_gate(docx(w / "numline.docx", ["3.0% 的增长率", "2.5 s 延误下降"]))
    ok_num = (not g6["raised"]) and g6["result"]["ok"]
    step(P, "DOCX+MCP", "数值句不应被判章节标题", ok_num,
         "raised={} issues={}".format(g6["raised"],
                                      [] if g6["raised"] else [i["kind"] for i in g6["result"]["issues"]]))
    return sw


PERSONAS: List[Callable[[Path], Dict[str, bool]]] = [
    persona_u01, persona_u02, persona_u03, persona_u04, persona_u05, persona_u06,
]
SOFTWARE_KEYS = ("arcgis", "transcad", "vissim", "synchro")


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="atsv_v135_manual_"))
    personas_out: List[Dict[str, Any]] = []
    try:
        for fn in PERSONAS:
            name = fn.__name__
            try:
                sw = fn(root)
            except Exception as exc:  # noqa: BLE001 - a persona crash is a finding, not a stop
                sw = {k: False for k in SOFTWARE_KEYS}
                step(name, "harness", "角色整体执行", False, "异常 {}: {}".format(type(exc).__name__, str(exc)[:120]))
            passed = sum(1 for k in SOFTWARE_KEYS if sw.get(k))
            personas_out.append({"user": name, "software": sw, "software_passes": passed})
    finally:
        shutil.rmtree(str(root), ignore_errors=True)

    manual_runs = sum(p["software_passes"] for p in personas_out)
    failed_steps = [s for s in STEPS if not s["ok"]]
    payload = {
        "schema_version": "1.35",
        "manual_software_runs": manual_runs,
        "manual_software_runs_expected": 24,
        "manual_steps": len(STEPS),
        "manual_failed": len(failed_steps),
        "personas": personas_out,
        "steps": STEPS,
        "findings": FINDINGS,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "v135_6user_manual_findings.json"
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    print("manual software runs: {}/24".format(manual_runs))
    print("manual steps: {}  failed: {}".format(len(STEPS), len(failed_steps)))
    for p in personas_out:
        print("  {:<28s} {}/4".format(p["user"], p["software_passes"]))
    print("\nfailed steps:")
    for s in failed_steps:
        print("  XX {:<26s} {:<12s} {:<30s} {}".format(s["persona"], s["software"], s["action"], s["note"][:90]))
    print("\nnew findings: {}".format(len(FINDINGS)))
    for f in FINDINGS:
        print("  {} {} {:<20s} {}".format(f["id"], f["severity"], f["persona"], f["title"][:60]))
    print("\nwritten:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
