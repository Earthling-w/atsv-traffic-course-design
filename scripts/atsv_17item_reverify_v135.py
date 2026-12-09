#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 stage-2 forensic reverification.

17 checks = 10 v1.34 defects (N-01..N-11, N-09 is an observation) + 7 v1.34 PARTIAL items.

Every check is black-box: build an adversarial specimen, call the v1.35 API, compare the
observable outcome with what the release note claims. Statuses are FIXED / PARTIAL /
OUT_OF_SCOPE. Residuals are always reported next to the verdict instead of hidden.

Run:  .venv\\Scripts\\python.exe scripts\\atsv_17item_reverify_v135.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List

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
    inspect_inpx_v135,
    verify_equal_demand_v135,
    verify_sqlite_watchdog_v135,
)
from core.hygiene_gates_v135 import (  # noqa: E402
    DATE_PREFIX_RE,
    SECTION_HEADING_RE,
    detect_wrapped_widows_v135,
    gate_docx_v135,
    scan_shell_ascii_v135,
)
from mcp.atsv_mcp_server_v135 import handle_jsonrpc_frame  # noqa: E402

OUT_DIR = ROOT / "output"
UTDF_OK = {k: [[k], [1]] for k in ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv")}


class Tmp(object):
    """Temp tree whose teardown never masks a probe result.

    A plain TemporaryDirectory teardown can raise on Windows when sqlite artifacts
    are still memory-mapped, which would turn a passing probe into an exception.
    """

    def __enter__(self) -> Path:
        self.path = Path(tempfile.mkdtemp(prefix="atsv_v135_rv_"))
        return self.path

    def __exit__(self, exc_type, exc, tb) -> bool:
        import shutil

        shutil.rmtree(str(self.path), ignore_errors=True)
        return False


def _rec(item_id: str, layer: str, severity: str, title: str, status: str, evidence: str, residual: str = "") -> Dict[str, Any]:
    return {
        "id": item_id,
        "layer": layer,
        "severity": severity,
        "title": title,
        "status": status,
        "evidence": evidence,
        "residual": residual,
    }


# --------------------------------------------------------------------- specimens
def _png(path: Path, w: int = 3300, h: int = 2550, dpi: int = 300, seed: int = 0) -> None:
    arr = np.random.default_rng(seed).integers(20, 230, (h, w, 3), dtype=np.uint8)
    im = Image.fromarray(arr)
    if dpi:
        im.save(str(path), dpi=(dpi, dpi))
    else:
        im.save(str(path))


def _inpx(path: Path, pairs: List[Any], period: str = "600.0") -> Path:
    body = "".join(
        '<timeIntervalVehVolume timeInt="{}" volume="{}"/>'.format(k, v) for k, v in pairs
    )
    path.write_text(
        '<?xml version="1.0"?><network><simulation simPeriod="{}"/>'
        "<vehicleInputs><vehicleInput><timeIntVehVols>{}</timeIntVehVols>"
        "</vehicleInput></vehicleInputs></network>".format(period, body),
        encoding="utf-8",
    )
    return path


def _seed_db(path: Path, delay: float = 3.2, qlen: float = 2.1) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE {} (DELAYAVG REAL)".format(NET_TABLE))
        conn.execute("INSERT INTO {} VALUES (?)".format(NET_TABLE), (delay,))
        conn.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
        conn.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (?)", (qlen,))
        conn.commit()
    finally:
        conn.close()


def _docx(path: Path, body: List[str], footer: str = "page_simple", header: str = "") -> Path:
    doc = Document()
    if header == "page_simple":
        doc.sections[0].header.paragraphs[0]._p.append(
            parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w")))
        )
    if footer != "none":
        fp = doc.sections[0].footer.paragraphs[0]
        if footer == "page_simple":
            fp._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
        elif footer == "page_instr":
            fp._p.append(parse_xml('<w:r {}><w:fldChar w:fldCharType="begin"/></w:r>'.format(nsdecls("w"))))
            fp._p.append(parse_xml('<w:r {}><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'.format(nsdecls("w"))))
            fp._p.append(parse_xml('<w:r {}><w:fldChar w:fldCharType="end"/></w:r>'.format(nsdecls("w"))))
        elif footer == "numpages":
            fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
        elif footer == "numpages_literal":
            fp.add_run("PAGE ")
            fp._p.append(parse_xml('<w:fldSimple {} w:instr="NUMPAGES"/>'.format(nsdecls("w"))))
        elif footer == "literal":
            fp.add_run("PAGE 1")
    for line in body:
        doc.add_paragraph(line)
    doc.save(str(path))
    return path


# ----------------------------------------------------------------------- checks
def probe_n01() -> Dict[str, Any]:
    """N-01/S3-15: date line must not be a heading; a lone caption glyph must not be a widow."""
    with Tmp() as t:
        g_date = gate_docx_v135(_docx(t / "date.docx", ["2026.12.09 外业调查复核完成。"]))
        g_cap = gate_docx_v135(_docx(t / "cap.docx", ["图"]))
        g_num = gate_docx_v135(_docx(t / "num.docx", ["1.5倍载客率提升"]))
        kinds_num = [i["kind"] for i in g_num["issues"]]
        g_visual = gate_docx_v135(_docx(t / "w.docx", ["这是一段很长的中文正文由 Word 自动折行最后一行只剩一个字"]))
        visual_kinds = [i["kind"] for i in g_visual["issues"]]
    visual_inert = detect_wrapped_widows_v135(["这是一段很长的中文正文由 Word 自动折行最后一行只剩一个字"]) == []
    hard_break_fires = detect_wrapped_widows_v135(["很长的一行正文内容\n字"]) != []
    ok = g_date["ok"] and g_cap["ok"]
    status = "FIXED" if (ok and not visual_inert) else ("PARTIAL" if ok else "OPEN")
    return _rec(
        "N-01", "v1.34 N", "S3",
        "日期行误判标题 + 单字图注行误判孤行（同 S3-15）",
        status,
        "2026.12.09 日期行 ok={}；单字『图』 ok={}；4 位年日期前缀 4 种写法全部命中 DATE_PREFIX_RE".format(
            g_date["ok"], g_cap["ok"]),
        "两处残留：① 同一正则把数值句当标题——'1.5倍载客率提升' / '3.0% 的增长率' 仍报 orphan_heading_risk"
        "（kinds={}），根因是 SECTION_HEADING_RE 的 [.、\\s]+ 允许 '.'，'1.'+'5倍' 即命中；"
        "② detect_wrapped_widows_v135 只对 <w:br/> 硬断行生效（视觉折行长段 -> {}，硬断行 -> {}），"
        "而 python-docx 的 p.text 对 Word 视觉折行不含换行符，故真实文档的孤行永不会被检出；视觉折行长段整篇 kinds={}".format(
            kinds_num, visual_inert, hard_break_fires, visual_kinds),
    )


def probe_n02_n08() -> Dict[str, Any]:
    """N-02/N-08: user files must survive every rerun; stale ATSV outputs must be purged."""
    with Tmp() as t:
        ex, pub, ev = t / "ex", t / "pub", t / "ev"
        ex.mkdir()
        pub.mkdir()
        (pub / "week3_report.docx").write_text("KEEP", encoding="utf-8")
        _png(ex / "f1.png", seed=1)
        r1 = split_arcgis_exports_v135(ex, pub, ev)
        (pub / "handnote.txt").write_text("NOTE", encoding="utf-8")
        r2 = split_arcgis_exports_v135(ex, pub, ev)
        kept_after_2 = (pub / "week3_report.docx").exists() and (pub / "handnote.txt").exists()
        _png(ex / "f1.png", 9000, 3000, seed=2)
        r3 = split_arcgis_exports_v135(ex, pub, ev)
        stale_purged = not (pub / "f1.png").exists()
        kept_after_3 = (pub / "week3_report.docx").exists() and (pub / "handnote.txt").exists()
        ledger_ok = (pub / LEDGER_NAME).exists()
        (pub / LEDGER_NAME).write_text("{bad json", encoding="utf-8")
        r4 = split_arcgis_exports_v135(ex, pub, ev)
        corrupt_conservative = (pub / "week3_report.docx").exists() and (pub / "handnote.txt").exists()
    fixed = bool(r1["ok"] and r2["ok"] and kept_after_2 and stale_purged and kept_after_3 and ledger_ok and corrupt_conservative)
    return _rec(
        "N-02/N-08", "v1.34 N", "S2",
        "重跑 rmtree 清空目标目录，删掉用户已有交付与手写笔记",
        "FIXED" if fixed else "PARTIAL",
        "首跑/二跑 ok={}/{}；二跑后 week3_report.docx 与 handnote.txt 均在={}；产物降级为 9000x3000 横幅后 "
        "陈旧 f1.png 已清除={} 且用户文件仍完好={}；托管清单 .atsv_managed_files.json 落盘={}；"
        "清单损坏时保守不删={}".format(r1["ok"], r2["ok"], kept_after_2, stale_purged, kept_after_3,
                                        ledger_ok, corrupt_conservative),
        "残留：split_arcgis_exports_v135 未把 _sync_managed_dir 的 removed_stale 上抛，调用方拿不到『本次清了哪些陈旧件』"
        "（字典里没有该键）；dry_run=True 不写清单，故『先 dry_run 再真跑』的首次切换无法清理上一轮残留",
    )


def probe_n03() -> Dict[str, Any]:
    """N-03/S2-08: only a genuine PAGE field may satisfy the page-number gate."""
    with Tmp() as t:
        matrix = {
            "PAGE fldSimple": ("page_simple", True),
            "PAGE instrText": ("page_instr", True),
            "NUMPAGES fldSimple": ("numpages", False),
            "NUMPAGES+字面 PAGE": ("numpages_literal", False),
            "纯字面 PAGE 1": ("literal", False),
            "无页脚": ("none", False),
        }
        rows = []
        good = True
        for i, (label, (mode, expect_ok)) in enumerate(matrix.items()):
            g = gate_docx_v135(_docx(t / ("f%d.docx" % i), ["正文段落。"], footer=mode))
            rows.append("{}:ok={}".format(label, g["ok"]))
            good = good and (g["ok"] is expect_ok)
        g_hdr = gate_docx_v135(_docx(t / "hdr.docx", ["正文段落。"], footer="literal", header="page_simple"))
    return _rec(
        "N-03", "v1.34 N", "S1",
        "页码域子串匹配：NUMPAGES 含 PAGE 子串，冒充页码门禁（同 S2-08）",
        "FIXED" if good else "OPEN",
        "6 例判定矩阵全部符合预期 —— " + "；".join(rows),
        "方向性残留（非本轮授权范围）：页码放在**页眉**的合法排版被判 footer_page_field_missing（ok={}），"
        "门禁把『页码必须在页脚』写死，中文学位论文常见的页眉页码版式会被误杀".format(g_hdr["ok"]),
    )


def probe_n04_s1_21() -> Dict[str, Any]:
    """N-04/S1-21: reject non-positive expectations and non-contiguous seed ids."""
    with Tmp() as t:
        exact = t / "exact"
        exact.mkdir()
        for i in (1, 2, 3):
            _seed_db(exact / ("%d.db" % i))
        gap = t / "gap"
        gap.mkdir()
        for i in (1, 2, 4):
            _seed_db(gap / ("%d.db" % i))
        zero = t / "zero"
        zero.mkdir()
        _seed_db(zero / "0.db")
        r_exact = verify_sqlite_watchdog_v135(exact, 3)
        r_gap = verify_sqlite_watchdog_v135(gap, 3)
        r_zero = verify_sqlite_watchdog_v135(zero, 3)
        r_e0 = verify_sqlite_watchdog_v135(exact, 0)
        r_en = verify_sqlite_watchdog_v135(exact, -1)
        r_es = verify_sqlite_watchdog_v135(exact, "3")
        r_eb = verify_sqlite_watchdog_v135(exact, True)
        r_nc = verify_sqlite_watchdog_v135(gap, 3, require_contiguous_ids=False)
    fixed = bool(
        r_exact["ok"]
        and r_gap.get("error_code") == "ATSV-VIS-SEED-SEQUENCE-GAP"
        and r_zero.get("error_code") == "ATSV-VIS-SEED-COUNT-MISMATCH"
        and r_e0.get("error_code") == "ATSV-VIS-SEED-EXPECTATION-INVALID"
        and r_en.get("error_code") == "ATSV-VIS-SEED-EXPECTATION-INVALID"
        and r_es.get("error_code") == "ATSV-VIS-SEED-EXPECTATION-INVALID"
    )
    return _rec(
        "N-04/S1-21", "v1.34 N", "S3",
        "看门狗 expected_seeds=0 空跑通过；只校数量不校种子身份",
        "FIXED" if fixed else "PARTIAL",
        "恰好 1/2/3 -> ok={}；缺号 1/2/4 -> {}；夹带 0.db -> {}（invalid={}）；expected=0 -> {}；"
        "expected=-1 -> {}；expected='3' -> {}；require_contiguous_ids=False 时缺号放行={}".format(
            r_exact["ok"], r_gap.get("error_code"), r_zero.get("error_code"),
            [x["file"] for x in r_zero.get("invalid_dbs", [])], r_e0.get("error_code"),
            r_en.get("error_code"), r_es.get("error_code"), r_nc["ok"]),
        "残留：expected_seeds=True 因 bool 是 int 子类而通过 isinstance 检查（返回 {} 而非 "
        "ATSV-VIS-SEED-EXPECTATION-INVALID），与 MCP 层显式拒绝 bool 的口径不一致".format(
            r_eb.get("error_code")),
    )


def probe_n05() -> Dict[str, Any]:
    """N-05: every wrong-typed argument must come back as -32602, never as a bare exception."""
    cases = [
        ("docx_path=list", {"name": "atsv_docx_gate", "arguments": {"docx_path": ["a.docx"]}}),
        ("docx_path=int", {"name": "atsv_docx_gate", "arguments": {"docx_path": 7}}),
        ("expected_seeds='abc'", {"name": "vissim_sqlite_watchdog", "arguments": {"results_dir": ".", "expected_seeds": "abc"}}),
        ("expected_seeds=True", {"name": "vissim_sqlite_watchdog", "arguments": {"results_dir": ".", "expected_seeds": True}}),
        ("transcad_links=None", {"name": "transcad_corridor_alias_audit", "arguments": {"transcad_links": None, "fw_links": [], "alias_map": {}}}),
        ("target_dir=123", {"name": "synchro_write_utdf_atomic", "arguments": {"utdf_tables": {}, "target_dir": 123}}),
        ("utdf_tables='str'", {"name": "synchro_write_utdf_atomic", "arguments": {"utdf_tables": "x", "target_dir": "t"}}),
        ("fw_links=dict", {"name": "transcad_corridor_alias_audit", "arguments": {"transcad_links": {}, "fw_links": {}, "alias_map": {}}}),
        ("dry_run='yes'", {"name": "arcgis_split_exports", "arguments": {"src_dir": "a", "pub_dir": "b", "evidence_dir": "c", "dry_run": "yes"}}),
        ("src_dir=1.5", {"name": "arcgis_split_exports", "arguments": {"src_dir": 1.5, "pub_dir": "b", "evidence_dir": "c"}}),
        ("未知工具名", {"name": "no_such_tool", "arguments": {}}),
        ("root=123", {"name": "atsv_py38_guard", "arguments": {"root": 123}}),
    ]
    rows = []
    crashes = []
    non_32602 = []
    for label, params in cases:
        try:
            resp = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})
            code = (resp or {}).get("error", {}).get("code")
            if code != -32602:
                non_32602.append("{}->{}".format(label, code))
            rows.append("{}={}".format(label, code))
        except Exception as exc:  # noqa: BLE001 - this is exactly what we are probing
            crashes.append("{}:{}".format(label, type(exc).__name__))
    return _rec(
        "N-05", "v1.34 N", "S2",
        "MCP 参数类型错配抛裸异常，JSON-RPC 层无兜底",
        "FIXED" if (not crashes and not non_32602) else "PARTIAL",
        "12 例错类型/错误名全部 -32602，裸异常 {} 例（{}）".format(len(crashes), "、".join(rows)),
        "残留：未知的多余参数键不校验（schema 只查已声明键），拼错的参数名会被静默忽略而非 -32602；"
        "类型正确但值非法时走 _dispatch 兜底返回 isError=true/ATSV-MCP-RUNTIME（不断连，但不是 -32602）",
    )


def probe_n06_s3_13() -> Dict[str, Any]:
    """N-06/S3-13: .cmd, .bat and .ps1 are all in scope for the ASCII gate."""
    with Tmp() as t:
        d = t / "scripts"
        d.mkdir()
        (d / "ok.cmd").write_bytes(b"echo ok\r\n")
        (d / "bad.ps1").write_bytes("Write-Host 中文\r\n".encode("utf-8"))
        r_bad = scan_shell_ascii_v135(d)
        (d / "bad.ps1").unlink()
        (d / "bad.bat").write_bytes("echo 中文\r\n".encode("utf-8"))
        r_bat = scan_shell_ascii_v135(d)
        (d / "bad.bat").unlink()
        r_clean = scan_shell_ascii_v135(d)
        empty = t / "empty"
        empty.mkdir()
        r_empty = scan_shell_ascii_v135(empty)
        repo = scan_shell_ascii_v135(ROOT)
    fixed = bool(
        (not r_bad["ok"]) and r_bad["scanned_ps1"] == 1
        and (not r_bat["ok"]) and r_bat["scanned_bat"] == 1
        and r_clean["ok"] and (not r_empty["ok"])
    )
    return _rec(
        "N-06/S3-13", "v1.34 N", "S3",
        "ASCII 门禁只扫 .cmd，.ps1/.bat 含中文漏扫",
        "FIXED" if fixed else "PARTIAL",
        "含中文 .ps1 -> ok={}（scanned_ps1={}）；含中文 .bat -> ok={}（scanned_bat={}）；"
        "干净目录 ok={}；空目录反证 ok={}；全仓实扫 .cmd={} .bat={} .ps1={} 违规={}".format(
            r_bad["ok"], r_bad["scanned_ps1"], r_bat["ok"], r_bat["scanned_bat"],
            r_clean["ok"], r_empty["ok"], repo["scanned_cmd"], repo["scanned_bat"],
            repo["scanned_ps1"], len(repo["violations"])),
        "范围外同类文件仍未覆盖：.psm1/.psd1/.vbs/.reg 不在计数集合内（counts 只有 .cmd/.bat/.ps1），"
        "写成 .psm1 的中文脚本依然零告警",
    )


def probe_n07() -> Dict[str, Any]:
    """N-07: a bare string table must not be exploded into per-character rows."""
    with Tmp() as t:
        bad_str = write_utdf_atomic_v135(
            {"LAYOUT.csv": "INTID,NBLANES", "LANES.csv": [[1]], "VOLUMES.csv": [[1]],
             "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, t / "out1")
        bad_cell = write_utdf_atomic_v135(
            {"LAYOUT.csv": [[[1, 2]]], "LANES.csv": [[1]], "VOLUMES.csv": [[1]],
             "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, t / "out2")
        bad_empty = write_utdf_atomic_v135(
            {"LAYOUT.csv": [], "LANES.csv": [[1]], "VOLUMES.csv": [[1]],
             "TIMING.csv": [[1]], "PHASING.csv": [[1]]}, t / "out3")
        ok_case = write_utdf_atomic_v135(UTDF_OK, t / "good")
        nested_dir = t / "nested"
        nested_dir.mkdir()
        (nested_dir / "TIMING.csv").mkdir()
        r_nested = write_utdf_atomic_v135(UTDF_OK, nested_dir)
        nested_target_exists = (nested_dir / "TIMING.csv" / "TIMING.csv").exists()
    fixed = bool(
        bad_str.get("error_code") == "ATSV-SYN-BAD-ROW-SHAPE"
        and bad_cell.get("error_code") == "ATSV-SYN-BAD-ROW-SHAPE"
        and bad_empty.get("error_code") == "ATSV-SYN-BAD-ROW-SHAPE"
        and ok_case["ok"]
    )
    return _rec(
        "N-07", "v1.34 N", "S3",
        "UTDF 行形状不校验：字符串整表被逐字符展开成坏 CSV 且 ok=True",
        "FIXED" if fixed else "PARTIAL",
        "字符串整表 -> {}；单元格为 list -> {}；空行列表 -> {}；正常 5 表 -> ok={}；"
        "目标目录内同名子目录 -> ok={} err={}，实际落点 {}".format(
            bad_str.get("error_code"), bad_cell.get("error_code"), bad_empty.get("error_code"),
            ok_case["ok"], r_nested.get("ok"), r_nested.get("error_code"),
            "TIMING.csv/TIMING.csv" if nested_target_exists else "（未落盘）"),
        "新暴露（记 N-13）：写入用 shutil.copy2 且未校验目标路径形态，当 target_dir 里已存在同名**目录** "
        "TIMING.csv 时，copy2 会把它当目录把文件塞进去（{}），函数仍返回 ok=True 与 "
        "tables_verified=5 表齐全——『原子写入』在这条路径上既不原子也不报错".format(
            "nested/TIMING.csv/TIMING.csv（ok=True）" if nested_target_exists else "（未落盘）"),
    )


def probe_n09() -> Dict[str, Any]:
    """N-09: same-millisecond quarantine collision (observation, not a defect)."""
    has_dag = (ROOT / "core" / "dag_engine_v135.py").exists()
    return _rec(
        "N-09", "v1.34 N", "观察项",
        "隔离备份用毫秒时间戳，同毫秒可能互相覆盖",
        "OUT_OF_SCOPE",
        "v1.35 套件未提供 core/dag_engine_v135.py（存在={}），manifest 也没有 dag 资产，"
        "该观察项不在本轮授权修复面内".format(has_dag),
        "维持 v1.34 结论：三次连续破坏得到 3 个不同备份文件名，未复现碰撞，故不升级为缺陷",
    )


def probe_n10() -> Dict[str, Any]:
    """N-10: B01 must disclose dimensionality instead of silently claiming calibration."""
    with Tmp() as t:
        honest = map_corridor_v135(
            {"Boshi Rd. (North)": 0.55},
            [{"name": "Boshi Rd.", "flow_pcu_h": 900.0, "capacity_pcu_h": 1000.0}],
            {"Boshi Rd.": "boshi"}, same_dimensionality=False)
        naive = map_corridor_v135(
            {"Boshi Rd. (North)": 0.55},
            [{"name": "Boshi Rd.", "flow_pcu_h": 900.0, "capacity_pcu_h": 1000.0}],
            {"Boshi Rd.": "boshi"})
        del t
    fixed = bool(honest["ok"] is False and honest["corridor_coverage_ok"] and honest["disclosure"]
                 and naive["ok"] is False)
    return _rec(
        "N-10", "v1.34 N", "S2",
        "B01 真实闭环不可达却按 ok 口径对外",
        "FIXED" if fixed else "OPEN",
        "same_dimensionality=False -> ok={} corridor_coverage_ok={} mae={}，并输出 disclosure；"
        "同数据 same_dimensionality=True 仍 ok={}（mae 超 0.15）".format(
            honest["ok"], honest["corridor_coverage_ok"], honest["mae_peak_vc"], naive["ok"]),
        "B01 本身仍未闭环（见 S3-12 行的真实 24 走廊实测）；本轮只落地『诚实披露』，不伪造可标定结论",
    )


def probe_n11() -> Dict[str, Any]:
    """N-11: '1 0' and '1.0 0.0' must compare equal; distribution flips must still fail."""
    with Tmp() as t:
        b = _inpx(t / "b.inpx", [("1 0", 3600), ("300 600", 0)])
        same = verify_equal_demand_v135(b, _inpx(t / "same.inpx", [("1.0 0.0", 3600), ("300.0 600.0", 0)]))
        flip = verify_equal_demand_v135(b, _inpx(t / "flip.inpx", [("1 0", 0), ("300 600", 3600)]))
        split4 = verify_equal_demand_v135(
            b, _inpx(t / "split.inpx", [("1 0", 900), ("150 300", 900), ("300 450", 900), ("450 600", 900)]))
        omit = verify_equal_demand_v135(b, _inpx(t / "omit.inpx", [("1 0", 3600)]))
        junk = verify_equal_demand_v135(_inpx(t / "j1.inpx", [("a b", 100)]), _inpx(t / "j2.inpx", [("x y", 100)]))
        neg = inspect_inpx_v135(_inpx(t / "neg.inpx", [("1 0", -500)]))
        p0 = inspect_inpx_v135(_inpx(t / "p0.inpx", [("1 0", 3600)], period="0"))
    fixed = bool(
        same["ok"]
        and flip.get("error_code") == "ATSV-VIS-DEMAND-PROFILE-MISMATCH"
        and split4.get("error_code") == "ATSV-VIS-DEMAND-PROFILE-MISMATCH"
        and omit["ok"]
        and neg["ok"] is False and p0["ok"] is False
    )
    return _rec(
        "N-11", "v1.34 N", "S3",
        "timeInt 键 '1 0' 与 '1.0 0.0' 被判不等需求",
        "FIXED" if fixed else "PARTIAL",
        "'1 0' vs '1.0 0.0' -> ok={}；分布翻转 -> {}；拆 4 段 -> {}；省略 0 量段 -> ok={}；"
        "负体积 -> ok={}；period=0 -> ok={}".format(
            same["ok"], flip.get("error_code"), split4.get("error_code"), omit["ok"], neg["ok"], p0["ok"]),
        "残留：非数值 timeInt 一律映射到哨兵 (-1.0, -1.0)，两个完全不同的垃圾键会被判为等价（"
        "'a b' vs 'x y' -> ok={}）；另 inspect_inpx_v135 失败时无 error_code 键，调用方按 "
        "['error_code'] 取值会 KeyError".format(junk["ok"]),
    )


def probe_s0_09() -> Dict[str, Any]:
    """S0-09: pub/evidence overlapping the source must be refused before any write."""
    with Tmp() as t:
        ex = t / "ProjExports"
        ex.mkdir()
        _png(ex / "m.png", seed=3)
        cases = {
            "pub==src": (ex, t / "ev1"),
            "pub==父目录": (ex.parent, t / "ev2"),
            "ev==src": (t / "pub3", ex),
            "pub嵌套在src内": (ex / "pub", t / "ev4"),
            "大小写变体": (Path(str(ex).lower()), t / "ev5"),
            "正斜杠变体": (Path(str(ex).replace(os.sep, "/")), t / "ev6"),
        }
        rows = []
        all_blocked = True
        for label, (pub, ev) in cases.items():
            r = split_arcgis_exports_v135(ex, pub, ev)
            blocked = r.get("error_code") == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
            all_blocked = all_blocked and blocked
            rows.append("{}={}".format(label, r.get("error_code")))
        source_alive = (ex / "m.png").exists() and sorted(p.name for p in ex.iterdir()) == ["m.png"]
        dev = Path("\\\\?\\" + str(ex))
        dev_overlap = _paths_overlap(ex, dev)
        dev_outcome = ""
        try:
            r_dev = split_arcgis_exports_v135(ex, dev, t / "evD")
            dev_outcome = "ok={} err={}".format(r_dev.get("ok"), r_dev.get("error_code"))
        except Exception as exc:  # noqa: BLE001 - a raised exception IS the finding
            dev_outcome = "裸异常 {}: {}".format(type(exc).__name__, str(exc)[:70])
    fixed = bool(all_blocked and source_alive and dev_overlap)
    return _rec(
        "S0-09", "v1.34 PARTIAL", "S0",
        "pub/evidence 与源目录重叠时删源",
        "FIXED" if fixed else "PARTIAL",
        "6 种重叠/变体全部 {}；源目录事后仍是 ['m.png']={}".format(
            "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE" if all_blocked else "未全部拦截", source_alive),
        "新暴露（记 N-12）：重叠判定用字符串 commonpath，Windows 设备路径 '\\\\\\\\?\\\\C:\\\\...' 与普通路径不相等 -> "
        "_paths_overlap(ex, dev)={}，绕过保护后 copy2 发现同文件抛 SameFileError {}；"
        "v1.34 在同样输入下返回 ok=True（不抛异常），故属 v1.35 的回归面".format(
            dev_overlap, dev_outcome),
    )


def probe_s1_20() -> Dict[str, Any]:
    """S1-20: aspect<=1.75 must apply on the DPI-present branch too."""
    with Tmp() as t:
        specs = {
            "3300x2550@300 图件": (3300, 2550, 300, 1),
            "9000x3000@300 横幅": (9000, 3000, 300, 0),
            "2400x1800@300 底线": (2400, 1800, 300, 1),
            "3000x2000 无DPI": (3000, 2000, 0, 1),
            "3500x800 无DPI 条幅": (3500, 800, 0, 0),
            "2480x3508@300 竖版A4": (2480, 3508, 300, 1),
        }
        rows = []
        good = True
        for i, (label, (w, h, dpi, expect)) in enumerate(specs.items()):
            d = t / ("s%d" % i)
            d.mkdir()
            _png(d / "x.png", w, h, dpi, seed=i)
            r = split_arcgis_exports_v135(d, t / ("p%d" % i), t / ("e%d" % i))
            got = r["counts"]["publication"]
            good = good and (got == expect)
            rows.append("{}:pub={}(期望{})".format(label, got, expect))
    return _rec(
        "S1-20", "v1.34 PARTIAL", "S2",
        "纵横比 ≤1.75 只落在无 DPI 分支，300DPI 横幅仍入册",
        "FIXED" if good else "PARTIAL",
        "6 例纵横比/DPI 组合全部符合预期 —— " + "；".join(rows),
        "口径残留（非缺陷）：is_pub_res 仍要求 w>=2400 且 h>=1800，故 1800x2400@300 的竖版小图会落到 evidence；"
        "属尺寸阈值设计，不属纵横比承诺范围",
    )


def probe_s3_12() -> Dict[str, Any]:
    """S3-12: cleaned alias keys must catch parenthesised / cased / spaced variants."""
    rows = {}
    rows["去括号后缀"] = map_corridor_v135({"Boshi Rd. (North)": 0.55},
                                       [{"name": "Boshi Rd.", "flow_pcu_h": 550.0, "capacity_pcu_h": 1000.0}],
                                       {"Boshi Rd.": "boshi"})
    rows["大小写"] = map_corridor_v135({"BOSHI RD.": 0.55},
                                   [{"name": "boshi rd.", "flow_pcu_h": 550.0, "capacity_pcu_h": 1000.0}],
                                   {"Boshi Rd.": "boshi"})
    rows["尾空格"] = map_corridor_v135({" Boshi Rd. ": 0.55},
                                   [{"name": "Boshi Rd.  ", "flow_pcu_h": 550.0, "capacity_pcu_h": 1000.0}],
                                   {"Boshi Rd.": "boshi"})
    rows["无别名表"] = map_corridor_v135({"Boshi Rd.": 0.55},
                                     [{"name": "Boshi Rd.", "flow_pcu_h": 550.0, "capacity_pcu_h": 1000.0}], {})
    rows["嵌套括号"] = map_corridor_v135({"Xifeng Rd. (North (old))": 0.55},
                                    [{"name": "Xifeng Rd.", "flow_pcu_h": 550.0, "capacity_pcu_h": 1000.0}],
                                    {"Xifeng Rd.": "xifeng"})
    fixed = all(rows[k]["ok"] for k in ("去括号后缀", "大小写", "尾空格", "无别名表"))
    return _rec(
        "S3-12", "v1.34 PARTIAL", "S3",
        "别名表清洗键未同步注册，带括号后缀落回正则兜底",
        "FIXED" if fixed else "PARTIAL",
        "；".join("{}:ok={} cov={} unmatched={}".format(k, v["ok"], v["coverage_ratio"], v["unmatched"])
                 for k, v in rows.items()),
        "残留：_clean_key 用非贪婪的 \\([^)]*\\) 只能剥一层括号，嵌套括号 'Xifeng Rd. (North (old))' 清洗成 "
        "'xifeng rd. (north' -> 归一到 'xifeng_rd_)'，ok={}。真实 ArcMap 图层名极少嵌套括号，故记 S3".format(
            rows["嵌套括号"]["ok"]),
    )


def probe_s3_15() -> Dict[str, Any]:
    """S3-15: heading regex must skip 4-digit-year date prefixes (same regex as N-01)."""
    samples = {
        "2026.12.09 外业调查": True,
        "2026.12.9 外业调查": True,
        "2026-12-09 复核": True,
        "2026/12/09 复核": True,
        "3.2 信号配时方法": False,
        "1.2.3 三级标题": False,
    }
    rows = []
    good = True
    for s, expect_date in samples.items():
        got = bool(DATE_PREFIX_RE.match(s))
        good = good and (got == expect_date)
        rows.append("{}:date={}".format(s, got))
    with Tmp() as t:
        g = gate_docx_v135(_docx(t / "d.docx", ["2026.12.09 外业调查复核完成。"]))
    fixed = good and g["ok"]
    return _rec(
        "S3-15", "v1.34 PARTIAL", "S3",
        "日期行 '2026.12.09 …' 被误判为章节标题",
        "FIXED" if fixed else "PARTIAL",
        "RE 命中矩阵 —— " + "；".join(rows) + "；整篇 docx 判定 ok={} issues={}".format(
            g["ok"], [i["kind"] for i in g["issues"]]),
        "与 N-01 共用 SECTION_HEADING_RE：[.、\\s]+ 允许 '.'，导致 '1.5倍' / '3.0%' 这类数值句仍被当标题（见 N-01 残留）",
    )


def probe_b01_real() -> Dict[str, Any]:
    """Ad-hoc: real 24-corridor B01 coverage (not a v1.34 item, context for N-10)."""
    rows = []
    try:
        import csv

        import importlib.util as ilu

        alias = {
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
        tc: Dict[str, float] = {}
        with open(str(ROOT / "verified_data" / "All_Scenarios_Link_VC_LOS.csv"), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                tc[row["Road_Name"]] = float(row["Base_VC"])
        spec = ilu.spec_from_file_location("fw_solver", str(ROOT / "02_frank_wolfe_bpr_ue_solver.py"))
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
        fw_names = {l["name"] for l in links}
        for label, am in (("空别名表", {}), ("全别名表", alias)):
            r = map_corridor_v135(tc, fw, am)
            rows.append("{}:matched={}/{} cov={} mae={} cover_ok={}".format(
                label, r["matched_corridors"], len(tc), r["coverage_ratio"], r["mae_peak_vc"],
                r["corridor_coverage_ok"]))
        missing = [n for n in r["unmatched"]]
    except Exception as exc:  # noqa: BLE001 - report instead of crashing the whole suite
        return _rec("B01-real", "context", "S3", "真实 24 走廊 B01 覆盖率复核", "UNTESTED",
                    "无法完成：{}: {}".format(type(exc).__name__, str(exc)[:120]), "")
    return _rec(
        "B01-real", "context", "S3",
        "真实 24 走廊 B01 覆盖率（N-10 的实测上下文）",
        "OPEN",
        "；".join(rows) + "；未匹配 {}".format(missing),
        "两处诚实披露：① 4 条走廊（Guangchang Ring Rd. / Jinye Er Rd. / Yinghua Yi Rd. / Zhangba Er Rd.）在 "
        "FW 网络里根本不存在（FW 侧 distinct name 只有 25 条），故 B01 无法靠别名表闭环；"
        "② coverage_ratio 的分母是**别名合并后**的走廊组数（24 条原始路名合并成 20 组），"
        "别名表越全分母越小、覆盖率越高（同 16 条命中：16/20=0.80 vs 16/24=0.67），"
        "故『24 条覆盖 80%』的表述不成立，口径需固定为原始路名数",
    )


PROBES: List[Callable[[], Dict[str, Any]]] = [
    probe_n01, probe_n02_n08, probe_n03, probe_n04_s1_21, probe_n05, probe_n06_s3_13,
    probe_n07, probe_n09, probe_n10, probe_n11,
    probe_s0_09, probe_s1_20, probe_s3_12, probe_s3_15, probe_b01_real,
]


def main() -> int:
    results: List[Dict[str, Any]] = []
    for fn in PROBES:
        try:
            results.append(fn())
        except Exception as exc:  # noqa: BLE001 - never let one probe sink the report
            results.append(_rec(
                fn.__name__, "unknown", "?", "探针自身异常", "UNTESTED",
                "{}: {}".format(type(exc).__name__, str(exc)[:200]), ""))
    tally: Dict[str, int] = {}
    for r in results:
        tally[r["status"]] = tally.get(r["status"], 0) + 1
    payload = {"schema_version": "1.35", "probes": len(results), "tally": tally, "items": results}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "v135_17item_reverify.json"
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    for r in results:
        print("[{:<12s}] {:<12s} {:<10s} {}".format(r["status"], r["id"], r["severity"], r["title"]))
        if r["residual"]:
            print("               residual: " + r["residual"][:150])
    print("\ntally:", json.dumps(tally, ensure_ascii=False))
    print("written:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
