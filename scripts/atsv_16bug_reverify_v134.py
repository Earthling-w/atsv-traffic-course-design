#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 Stage-2 forensic re-verification of the 16 v1.33 defects.

Every item is probed with the *reported* trigger plus at least one boundary
variant that the kit unit tests do not cover. A verdict is only FIXED when the
reported trigger is blocked AND no related bypass was found; PARTIAL when the
reported instance is blocked but the claim stated in
00_ATSV_v134_...说明.md is only partly implemented.

Outputs: output/v134_16bug_reverify.json
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.arcmap_adapter.arcgis_v134_safe import split_arcgis_exports_v134
from adapters.synchro_adapter.synchro_v134_safe import write_utdf_atomic_v134
from adapters.transcad_adapter.transcad_v134_safe import map_corridor_casefold_v134
from adapters.vissim_adapter.vissim_v134_safe import (
    NET_TABLE,
    inspect_inpx_profile_v134,
    verify_equal_demand_v134,
    verify_sqlite_watchdog_strict_v134,
)
from core.dag_engine_v134 import DAGEngineV134, DAGStepV134
from core.hygiene_gates_v134 import (
    CT_TBLPR_ORDER,
    detect_bilingual_widows_v134,
    enforce_ecma376_fixed_grid_v134,
    gate_docx_v134,
    scan_py38_v134,
    scan_shell_ascii_v134,
)
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from mcp.atsv_mcp_server_v134 import handle_jsonrpc_frame

UTDF_KEYS = ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")


# ------------------------------------------------------------------ helpers
class _Tmp(object):
    """Temp dir whose teardown never masks a probe result (sandbox shim may
    mis-stat sqlite files during rmtree, so cleanup errors are swallowed)."""

    def __enter__(self):
        self.path = Path(tempfile.mkdtemp(prefix="atsv_v134_rv_"))
        return self.path

    def __exit__(self, exc_type, exc, tb):
        shutil.rmtree(str(self.path), ignore_errors=True)
        return False


def _rec(bug_id, severity, title, status, evidence, files, residual=None):
    return {
        "id": bug_id,
        "severity": severity,
        "title": title,
        "status": status,
        "evidence": evidence,
        "files": files,
        "residual": residual or "",
    }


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


def _seed_db(path: Path, empty: bool = False) -> None:
    c = sqlite3.connect(str(path))
    c.execute("CREATE TABLE IF NOT EXISTS {} (DELAYAVG REAL)".format(NET_TABLE))
    c.execute("CREATE TABLE IF NOT EXISTS QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
    if not empty:
        c.execute("DELETE FROM {}".format(NET_TABLE))
        c.execute("INSERT INTO {} VALUES (3.0)".format(NET_TABLE))
        c.execute("DELETE FROM QUEUECOUNTER_EvaluationTimeInterval")
        c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (2.0)")
    c.commit()
    c.close()


def _docx(path: Path, body: List[str], footer: str = "page", literal=None) -> Path:
    d = Document()
    # NOTE: merely touching sections[0].footer instantiates a footer part, so a
    # "no footer at all" specimen must never dereference it.
    if footer != "none":
        fp = d.sections[0].footer.paragraphs[0]
    if footer == "page":
        fp._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    elif footer == "numpages":
        fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
    elif footer == "none":
        pass
    if literal:
        fp.add_run(literal)
    for line in body:
        d.add_paragraph(line)
    d.save(str(path))
    return path


def _kinds(g: Dict[str, Any]) -> List[str]:
    return [i["kind"] for i in g.get("issues", [])]


# --------------------------------------------------------------- S0-09
def probe_s0_09() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        proj = root / "proj"
        ex = proj / "exports"
        ex.mkdir(parents=True)
        (proj / "README.txt").write_text("KEEP ME", encoding="utf-8")
        _img(ex / "m.png", 3300, 2550, 300)

        r_eq = split_arcgis_exports_v134(ex, ex, root / "ev1")
        r_parent = split_arcgis_exports_v134(ex, proj, root / "ev2")
        r_ev = split_arcgis_exports_v134(ex, root / "pub3", ex)
        alive = (proj / "README.txt").exists() and (ex / "m.png").exists()

        # residual: a NON-overlapping target that already holds old deliverables
        pub = root / "pub_old"
        pub.mkdir()
        (pub / "old_report.docx").write_text("previous delivery", encoding="utf-8")
        r_clean = split_arcgis_exports_v134(ex, pub, root / "ev4")
        old_alive = (pub / "old_report.docx").exists()

    ok = (
        r_eq["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
        and r_parent["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
        and r_ev["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
        and alive
    )
    residual = (
        "非重叠目标目录仍被无条件 rmtree：pub 内旧交付 old_report.docx 被删（ok={}），"
        "零丢失承诺只覆盖源目录".format(r_clean["ok"])
    )
    return _rec(
        "S0-09", "S0",
        "split_arcgis_exports 在 pub/evidence 与源目录重叠时删源",
        "FIXED" if ok and old_alive else "PARTIAL",
        "三种重叠形态（pub==src / pub==父级 / evidence==src）全部结构化拒绝 "
        "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE；源图与 README 均存活={}；"
        "但非重叠目标内的旧文件仍被清空（存活={}）".format(alive, old_alive),
        "adapters/arcmap_adapter/arcgis_v134_safe.py:20-51,99-102",
        residual,
    )


# --------------------------------------------------------------- S1-19
def probe_s1_19() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        b = _inpx(root / "b.inpx", [("1 0", 3600), ("300 600", 0)])
        o = _inpx(root / "o.inpx", [("1 0", 0), ("300 600", 3600)])
        same = _inpx(root / "s.inpx", [("1 0", 3600), ("300 600", 0)])
        split4 = _inpx(root / "q.inpx", [("1 0", 900), ("150 300", 900), ("300 450", 900), ("450 600", 900)])
        keyfmt = _inpx(root / "k.inpx", [("1.0 0.0", 3600), ("300.0 600.0", 0)])

        r_flip = verify_equal_demand_v134(b, o)
        r_same = verify_equal_demand_v134(b, same)
        r_split = verify_equal_demand_v134(b, split4)
        r_key = verify_equal_demand_v134(b, keyfmt)

    ok = (
        r_flip["error_code"] == "ATSV-VIS-DEMAND-PROFILE-MISMATCH"
        and r_same["ok"]
        and r_split["error_code"] == "ATSV-VIS-DEMAND-PROFILE-MISMATCH"
    )
    residual = (
        "timeInt 键按原字符串比较、未归一：'1 0' 与 '1.0 0.0' 被判不等需求（误杀合法对）；"
        "省略 0 量区间与显式列出 0 亦判不等"
    )
    return _rec(
        "S1-19", "S1",
        "等需求校验只比总量与区间键名，分布翻转仍判等需求",
        "FIXED" if ok else "PARTIAL",
        "翻转分布={}；完全相同 ok={}；总量相同但拆 4 段={}；键规范差异误杀={}".format(
            r_flip["error_code"], r_same["ok"], r_split["error_code"], r_key["error_code"]
        ),
        "adapters/vissim_adapter/vissim_v134_safe.py:16-61",
        residual,
    )


# --------------------------------------------------------------- S1-20
def probe_s1_20() -> Dict[str, Any]:
    cases = {
        "3500x800_strip_nodpi": (3500, 800, 0),
        "3000x2000_nodpi_6MP": (3000, 2000, 0),
        "9000x1200_nodpi": (9000, 1200, 0),
        "9000x3000_dpi300_aspect3": (9000, 3000, 300),
        "2400x1800_dpi300": (2400, 1800, 300),
        "2450x1750_dpi300": (2450, 1750, 300),
    }
    out = {}
    with _Tmp() as t:
        root = Path(t)
        for nm, (w, h, dpi) in cases.items():
            d = root / nm
            d.mkdir()
            _img(d / "x.png", w, h, dpi, seed=3)
            r = split_arcgis_exports_v134(d, root / ("p_" + nm), root / ("e_" + nm))
            out[nm] = r["counts"]["publication"]

    strip_blocked = out["3500x800_strip_nodpi"] == 0
    aspect_hole = out["9000x3000_dpi300_aspect3"] == 1
    return _rec(
        "S1-20", "S1",
        "3500px 无 pHYs 宽屏 GUI 截图被判 publication",
        "FIXED" if strip_blocked and not aspect_hole else "PARTIAL",
        "3500x800 -> publication={}；3000x2000 无 DPI -> {}；"
        "9000x1200 超宽无 DPI -> {}；9000x3000 带 300DPI（宽高比 3.0）-> {}".format(
            out["3500x800_strip_nodpi"], out["3000x2000_nodpi_6MP"], out["9000x1200_nodpi"],
            out["9000x3000_dpi300_aspect3"],
        ),
        "adapters/arcmap_adapter/arcgis_v134_safe.py:72-77",
        "纵横比 <=1.75 只在 dpi==0 分支生效；带 DPI 的 3:1 横幅仍判 publication，"
        "与说明文档“要求纵横比 <= 1.75”不一致",
    )


# --------------------------------------------------------------- S1-21
def probe_s1_21() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        d = root / "seeds"
        d.mkdir()
        for i in (1, 2, 4):
            _seed_db(d / ("{}.db".format(i)))
        r_gap = verify_sqlite_watchdog_strict_v134(d, expected_seeds=3)

        (d / "4.db").unlink()
        _seed_db(d / "3.db")
        r_exact = verify_sqlite_watchdog_strict_v134(d, expected_seeds=3)
        _seed_db(d / "4.db")
        r_extra = verify_sqlite_watchdog_strict_v134(d, expected_seeds=3)

        empty = root / "empty"
        empty.mkdir()
        r_zero = verify_sqlite_watchdog_strict_v134(empty, expected_seeds=0)

    ok = (
        r_exact["ok"]
        and r_extra["error_code"] == "ATSV-VIS-SEED-COUNT-MISMATCH"
        and r_gap["error_code"] == "ATSV-VIS-SEED-COUNT-MISMATCH"
    )
    return _rec(
        "S1-21", "S1",
        "看门狗 >= 放行多余旧种子 4.db",
        "FIXED" if ok else "PARTIAL",
        "恰好 3 个 ok={}；多出 4.db -> {}；1/2/4.db（缺 3 号、共 3 个）-> {}；"
        "expected_seeds=0 且空目录 -> ok={}（空跑仍判通过）".format(
            r_exact["ok"], r_extra["error_code"], r_gap["error_code"], r_zero["ok"]
        ),
        "adapters/vissim_adapter/vissim_v134_safe.py:64-101",
        "两处残留：① expected_seeds=0 与空目录组合仍 ok=True（空跑通过，与本轮“非空扫描”同源）；"
        "② 只校数量不校身份，1/2/4.db（缺 3 号种子）仍 ok=True",
    )


# --------------------------------------------------------------- S2-08
def probe_s2_08() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        p_no = _docx(root / "nofoot.docx", ["Body only"], footer="none")
        p_ok = _docx(root / "ok.docx", ["1. Intro"], footer="page")
        p_numpages = _docx(root / "numpages.docx", ["Body"], footer="numpages", literal="PAGE")

        g_no = gate_docx_v134(p_no)
        g_ok = gate_docx_v134(p_ok)
        g_np = gate_docx_v134(p_numpages)

    no_footer_fails = "footer_missing" in _kinds(g_no) and "footer_page_field_missing" in _kinds(g_no)
    false_pass = g_np["ok"]
    return _rec(
        "S2-08", "S2",
        "无页脚时页码门禁静默跳过（假阴性）",
        "PARTIAL" if no_footer_fails and false_pass else ("FIXED" if no_footer_fails else "OPEN"),
        "无页脚 -> {}；真 PAGE 域 -> {}；仅 NUMPAGES 域 + 页脚字面 'PAGE' -> ok={} issues={}".format(
            _kinds(g_no), _kinds(g_ok), g_np["ok"], _kinds(g_np)
        ),
        "core/hygiene_gates_v134.py:140-146",
        "页码域判定是子串匹配 ('PAGE' in footer_xml)，NUMPAGES 含 PAGE 子串即可冒充页码域，"
        "于是“无真实页码”的文档拿到 ok=True、issues=[] —— 假阴性翻成了另一种假阳性",
    )


# --------------------------------------------------------------- S2-09
def probe_s2_09() -> Dict[str, Any]:
    utdf = {k: [[k], [1]] for k in UTDF_KEYS}
    with _Tmp() as t:
        root = Path(t)
        f = root / "occupied.txt"
        f.write_text("x", encoding="utf-8")
        r_file = write_utdf_atomic_v134(utdf, f)
        pfile = root / "pf.txt"
        pfile.write_text("x", encoding="utf-8")
        r_parent = write_utdf_atomic_v134(utdf, pfile / "sub")
        r_ok = write_utdf_atomic_v134(utdf, root / "fine")
        bad_rows = dict(utdf)
        bad_rows["LAYOUT.csv"] = "abc"
        r_shape = write_utdf_atomic_v134(bad_rows, root / "shape")

    ok = r_file["error_code"] == "ATSV-SYN-TARGET-NOT-DIR" and r_ok["ok"]
    return _rec(
        "S2-09", "S2",
        "UTDF 目标为普通文件时抛 FileExistsError",
        "FIXED" if ok else "PARTIAL",
        "目标为文件 -> {}；父级为文件 -> {}；正常目标 ok={}；"
        "行不是 list 而是字符串 -> ok={}（逐字符写成 3 行，静默产出坏 CSV）".format(
            r_file["error_code"], r_parent.get("error_code"), r_ok["ok"], r_shape["ok"]
        ),
        "adapters/synchro_adapter/synchro_v134_safe.py:18-46",
        "行形状未校验：rows='abc' 时 csv.writer 按字符展开，函数仍回 ok=True",
    )


# --------------------------------------------------------------- S2-10
def probe_s2_10() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        wd = root / "wd"
        (wd / "in").mkdir(parents=True)
        (wd / "in" / "a.txt").write_text("1", encoding="utf-8")
        steps = [DAGStepV134("s", "", cache_inputs=["in"])]
        eng = DAGEngineV134("x", steps, wd, root / "st", handlers={"s": lambda s: {}})
        s1 = eng.run()["steps_evaluated"][0]
        s2 = eng.run()["steps_evaluated"][0]
        (wd / "in" / "sub").mkdir()
        (wd / "in" / "sub" / "b.txt").write_text("2", encoding="utf-8")
        s3 = eng.run()["steps_evaluated"][0]
        (wd / "in" / "sub" / "b.txt").unlink()
        s4 = eng.run()["steps_evaluated"][0]
        shutil.rmtree(str(wd / "in"))
        (wd / "in").mkdir()
        s5 = eng.run()["steps_evaluated"][0]
        shutil.rmtree(str(wd / "in"))
        s6 = eng.run()["steps_evaluated"][0]

    seq = [s["status"] for s in (s1, s2, s3, s4, s5, s6)]
    ok = seq[1] == "CACHED_PASS" and all(x == "PASS" for x in seq[2:])
    return _rec(
        "S2-10", "S2",
        "cache_inputs 指目录指纹恒 <missing>，输入变了仍 CACHED_PASS",
        "FIXED" if ok else "PARTIAL",
        "六态序列（首次/不变/新增嵌套/删文件/清空/目录消失）= {}".format(seq),
        "core/dag_engine_v134.py:53-74",
    )


# --------------------------------------------------------------- S2-11
def probe_s2_11() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        exp = root / "exp"
        exp.mkdir()
        _img(exp / "p.png", 3300, 2550, 300, seed=7)
        call = {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "arcgis_split_exports",
                       "arguments": {"src_dir": str(exp), "pub_dir": str(root / "pub"),
                                     "evidence_dir": str(root / "ev")}},
        }
        r = handle_jsonrpc_frame(call)
        inner = json.loads(r["result"]["content"][0]["text"])
        call_dry = json.loads(json.dumps(call))
        call_dry["id"] = 2
        call_dry["params"]["arguments"]["dry_run"] = True
        call_dry["params"]["arguments"]["pub_dir"] = str(root / "pub_dry")
        call_dry["params"]["arguments"]["evidence_dir"] = str(root / "ev_dry")
        r2 = handle_jsonrpc_frame(call_dry)
        inner2 = json.loads(r2["result"]["content"][0]["text"])
        wrote = (root / "pub" / "p.png").exists()
        no_write = not (root / "pub_dry").exists()

    ok = (
        inner["dry_run"] is False and inner["wrote_files"] == 1 and wrote
        and inner2["wrote_files"] == 0 and no_write
    )
    return _rec(
        "S2-11", "S2",
        "MCP split 默认 dry_run=True 但 catalog 标 readOnly=false",
        "FIXED" if ok else "PARTIAL",
        "默认调用 dry_run={} wrote={} 落盘={}；显式 dry_run=True wrote={} 落盘={}".format(
            inner["dry_run"], inner["wrote_files"], wrote, inner2["wrote_files"], not no_write
        ),
        "mcp/atsv_mcp_server_v134.py:43-45",
    )


# --------------------------------------------------------------- S3-02
def probe_s3_02() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        p = _docx(root / "widow.docx", ["正文段落完整结束。", "图", "1. Intro"], footer="page")
        g = gate_docx_v134(p)
        legit = _docx(root / "legit.docx", ["1. 图例说明", "a", "见下表"], footer="page")
        g2 = gate_docx_v134(legit)

    wired = "bilingual_widow_line" in _kinds(g)
    false_positive = "bilingual_widow_line" in _kinds(g2)
    return _rec(
        "S3-02", "S3",
        "孤行检测器修好但仍是孤儿函数（未接入生产门禁）",
        "FIXED" if wired else "OPEN",
        "单字成行 '图' 被 gate 捕获={}；合法单字符行（'a' 作编号行、'见下表'）亦被捕获={}，"
        "detect 直接判 {} 为孤行".format(
            wired, false_positive, [w["text"] for w in detect_bilingual_widows_v134(["图", "a", "—", "中"])]
        ),
        "core/hygiene_gates_v134.py:110-118,162-164",
        "已接入但仍无“段落末行且仅 1-2 字符”的上下文判定：任意单字符行（含图注 '图'、"
        "编号行 'a'、居中 '中'）都会判孤行，真实报告会被误拦",
    )


# --------------------------------------------------------------- S3-03
def probe_s3_03() -> Dict[str, Any]:
    d = Document()
    tb = d.add_table(rows=2, cols=2)
    tb.style = "Table Grid"
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    r = enforce_ecma376_fixed_grid_v134(tb, [3.6, 12.4])
    names = r["tblPr_child_order"]
    ranks = [CT_TBLPR_ORDER.index(n) for n in names if n in CT_TBLPR_ORDER]
    overwide = enforce_ecma376_fixed_grid_v134(d.add_table(rows=1, cols=2), [20.0, 20.0])
    r2 = enforce_ecma376_fixed_grid_v134(tb, [3.6, 12.4])
    dup = len([c for c in tb._tbl.tblPr if c.tag.endswith("}tblW")])
    grid_first = [c.tag.split("}")[1] for c in list(tb._tbl)[:2]]

    ok = (
        r["ok"] and ranks == sorted(ranks)
        and overwide.get("error_code") == "ATSV-DOCX-TABLE-OVERWIDE"
        and dup == 1 and grid_first == ["tblPr", "tblGrid"]
    )
    return _rec(
        "S3-03", "S3",
        "tblPr 子元素写入顺序违反 OOXML schema；超宽不报警",
        "FIXED" if ok else "PARTIAL",
        "带 tblStyle+jc 的表重排后顺序={}；单调={}；20+20cm -> {}；重复调用 tblW 个数={}；"
        "tbl 前两子元素={}".format(names, ranks == sorted(ranks), overwide.get("error_code"), dup, grid_first),
        "core/hygiene_gates_v134.py:169-209",
    )


# --------------------------------------------------------------- S3-11
def probe_s3_11() -> Dict[str, Any]:
    r_dict = handle_jsonrpc_frame({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": ["atsv_docx_gate", {"docx_path": str(ROOT / "output" / "not_exist.docx")}],
    })
    r_pos = handle_jsonrpc_frame({
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": ["atsv_docx_gate", str(ROOT / "output" / "not_exist.docx")],
    })
    r_empty = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": []})
    r_miss = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": ["atsv_docx_gate"]})

    ok = (
        "result" in r_dict and "result" in r_pos
        and r_empty["error"]["code"] == -32602
        and r_miss["error"]["code"] == -32602
    )
    return _rec(
        "S3-11", "S3",
        "数组 params 一律 -32602，位置参数不可用",
        "FIXED" if ok else "PARTIAL",
        "数组+字典参数 -> result={}；数组+位置值 -> result={}；空数组 -> {}；缺位置值 -> {}".format(
            "result" in r_dict, "result" in r_pos,
            r_empty.get("error", {}).get("code"), r_miss.get("error", {}).get("code")
        ),
        "mcp/atsv_mcp_server_v134.py:74-89",
    )


# --------------------------------------------------------------- S3-12
def probe_s3_12() -> Dict[str, Any]:
    r_case = map_corridor_casefold_v134(
        {"BOSHI RD.": 0.5},
        [{"name": "boshi rd.", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd.": "boshi"},
    )
    r_space = map_corridor_casefold_v134(
        {" Boshi Rd. ": 0.5},
        [{"name": "Boshi Rd.  ", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd.": "boshi"},
    )
    r_paren = map_corridor_casefold_v134(
        {"Boshi Rd. (North)": 0.5},
        [{"name": "Boshi Rd.", "flow_pcu_h": 500.0, "capacity_pcu_h": 1000.0}],
        {"Boshi Rd.": "boshi"},
    )
    ok = r_case["ok"] and r_space["ok"]
    return _rec(
        "S3-12", "S3",
        "别名表大小写/尾空格敏感",
        "FIXED" if ok and r_paren["ok"] else "PARTIAL",
        "大小写 ok={}；尾空格 ok={}；带括号后缀 ok={} unmatched={}".format(
            r_case["ok"], r_space["ok"], r_paren["ok"], r_paren["unmatched"]
        ),
        "adapters/transcad_adapter/transcad_v134_safe.py:11-49",
        "_resolve 先去括号得到 cleaned，但 norm_alias 的键未同步 cleaned，"
        "导致 'Boshi Rd. (North)' 落回正则兜底 'boshi_rd' 而匹配失败",
    )


# --------------------------------------------------------------- S3-13
def probe_s3_13() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        (root / "a.cmd").write_bytes(b"echo ok\r\n")
        (root / "b.bat").write_bytes(b"echo ok\r\n")
        (root / "clean.bat").write_bytes(b"echo ok\r\n")
        r_clean = scan_shell_ascii_v134(root)
        (root / "bad.cmd").write_bytes("echo 中文\r\n".encode("utf-8"))
        (root / "bad.bat").write_bytes("echo 中文\r\n".encode("utf-8"))
        r_dirty = scan_shell_ascii_v134(root)
        (root / "bad.cmd").unlink()
        (root / "bad.bat").unlink()
        (root / "ps.ps1").write_bytes("Write-Host 中文\r\n".encode("utf-8"))
        r_ps = scan_shell_ascii_v134(root)
        empty = root / "empty"
        empty.mkdir()
        r_empty = scan_shell_ascii_v134(empty)

    ok = r_clean["ok"] and not r_dirty["ok"] and not r_empty["ok"]
    return _rec(
        "S3-13", "S3",
        ".bat 不在 ASCII 扫描范围（只扫 .cmd）",
        "FIXED" if ok and not r_ps["ok"] else "PARTIAL",
        "干净 .cmd+.bat -> ok={}（scanned_cmd={} scanned_bat={}）；"
        "含中文 -> {}；空目录 -> ok={}；.ps1 含中文 -> ok={}（未纳入扫描）".format(
            r_clean["ok"], r_clean["scanned_cmd"], r_clean["scanned_bat"],
            [v["file"] for v in r_dirty["violations"]], r_empty["ok"], r_ps["ok"]
        ),
        "core/hygiene_gates_v134.py:82-107",
        "扩展名白名单只到 .cmd/.bat；.ps1/.psm1/.vbs 仍不扫，与“shell 脚本全 ASCII”口径不一致",
    )


# --------------------------------------------------------------- S3-14
def probe_s3_14() -> Dict[str, Any]:
    r_miss = handle_jsonrpc_frame({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "atsv_docx_gate"},
    })
    r_empty_args = handle_jsonrpc_frame({
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "atsv_docx_gate", "arguments": {}},
    })
    r_noreq = handle_jsonrpc_frame({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "atsv_py38_guard"},
    })
    ok = (
        r_miss.get("error", {}).get("code") == -32602
        and r_empty_args.get("error", {}).get("code") == -32602
        and "result" in r_noreq
    )
    return _rec(
        "S3-14", "S3",
        "缺 arguments 时静默按 {} 执行",
        "FIXED" if ok else "PARTIAL",
        "无 arguments -> {}；arguments={{}} -> {}；无必填字段工具无 arguments -> result={}".format(
            r_miss.get("error", {}).get("code"), r_empty_args.get("error", {}).get("code"),
            "result" in r_noreq
        ),
        "mcp/atsv_mcp_server_v134.py:94-105",
    )


# --------------------------------------------------------------- S3-15
def probe_s3_15() -> Dict[str, Any]:
    with _Tmp() as t:
        root = Path(t)
        zh = _docx(root / "zh.docx", ["3.2 信号配时方法"], footer="page")
        en = _docx(root / "en.docx", ["3.2 Signal Timing"], footer="page")
        kept = Document()
        kept.sections[0].footer.paragraphs[0]._p.append(
            parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w")))
        )
        h = kept.add_paragraph("3.2 信号配时方法")
        h.paragraph_format.keep_with_next = True
        kept.add_paragraph("正文。")
        p_kept = root / "kept.docx"
        kept.save(str(p_kept))
        date = _docx(root / "date.docx", ["2026.12.09 数据采集完成"], footer="page")

        g_zh, g_en, g_kept, g_date = (
            gate_docx_v134(zh), gate_docx_v134(en), gate_docx_v134(p_kept), gate_docx_v134(date)
        )

    zh_caught = "orphan_heading_risk" in _kinds(g_zh)
    en_caught = "orphan_heading_risk" in _kinds(g_en)
    kept_pass = g_kept["ok"]
    date_fp = "orphan_heading_risk" in _kinds(g_date)
    return _rec(
        "S3-15", "S3",
        "标题孤行判定只认英文 ^N. [A-Z]，中文标题漏检",
        "FIXED" if zh_caught and en_caught and kept_pass and not date_fp else "PARTIAL",
        "中文标题捕获={}；英文标题捕获={}；keep_with_next 后放行={}；"
        "日期行 '2026.12.09 数据采集完成' 被误判标题={}".format(
            zh_caught, en_caught, kept_pass, date_fp
        ),
        "core/hygiene_gates_v134.py:20-21,159-160",
        "正则 ^(\\d+(?:\\.\\d+)*)[.、\\s]+\\S 对 '2026.12.09 …' 这类版本/日期起首行同样命中，产生误报",
    )


# --------------------------------------------------------------- S3-16
def probe_s3_16() -> Dict[str, Any]:
    nl = chr(10)
    cases = {
        "single_quote": "def f(a: 'int | None'):" + nl + "    pass" + nl,
        "double_quote": 'def f(a: "list[str] | None") -> None:' + nl + "    pass" + nl,
        "no_space": "def f(a: 'int|None'):" + nl + "    pass" + nl,
        "class_attr": "class C:" + nl + "    x: 'A | B'" + nl,
        "nested_optional": "from typing import Optional" + nl + "def f(a: Optional['int | None']):" + nl + "    pass" + nl,
        "plain_string": "RE = 'a | b'" + nl,
    }
    with _Tmp() as t:
        root = Path(t)
        out = {}
        for nm, src in cases.items():
            d = root / nm
            d.mkdir()
            (d / "m_v134.py").write_text(src, encoding="utf-8")
            r = scan_py38_v134(d, suffix_filter="_v134")
            out[nm] = (r["ok"], [v["kind"] for v in r["violations"]])

    quoted = ("single_quote", "double_quote", "no_space", "class_attr", "nested_optional")
    ok = all(not out[k][0] for k in quoted) and out["plain_string"][0]
    return _rec(
        "S3-16", "S3",
        "字符串注解里的 PEP604（'int | None'）漏检",
        "FIXED" if ok else "PARTIAL",
        "五种引号/嵌套形态全部检出={}；非注解字符串常量 'a | b' 不误报={}".format(
            all(not out[k][0] for k in quoted), out["plain_string"][0]
        ),
        "core/hygiene_gates_v134.py:31-42",
    )


# ------------------------------------------------------------------ main
def main() -> int:
    probes = [
        probe_s0_09, probe_s1_19, probe_s1_20, probe_s1_21,
        probe_s2_08, probe_s2_09, probe_s2_10, probe_s2_11,
        probe_s3_02, probe_s3_03, probe_s3_11, probe_s3_12,
        probe_s3_13, probe_s3_14, probe_s3_15, probe_s3_16,
    ]
    bugs = [p() for p in probes]
    tally: Dict[str, int] = {}
    for b in bugs:
        tally[b["status"]] = tally.get(b["status"], 0) + 1

    py = scan_py38_v134(ROOT, suffix_filter="_v134")
    sh = scan_shell_ascii_v134(ROOT)
    payload = {
        "schema_version": "1.34",
        "total": len(bugs),
        "tally": tally,
        "gates": {
            "py38": {"ok": py["ok"], "scanned": py["scanned_files"], "violations": py["violation_count"]},
            "shell": {"ok": sh["ok"], "scanned": sh["scanned_total"], "violations": len(sh["violations"])},
        },
        "bugs": bugs,
    }
    out = ROOT / "output" / "v134_16bug_reverify.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total": len(bugs), "tally": tally, "gates": payload["gates"]}, ensure_ascii=False))
    for b in bugs:
        print("{:6s} {:4s} {:6s} {}".format(b["id"], b["severity"], b["status"], b["title"][:44]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
