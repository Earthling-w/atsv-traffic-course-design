# -*- coding: utf-8 -*-
"""
ATSV v1.36 P-01..P-12 + 2 项 PARTIAL + v1.35 残留项逐条实测复验（Python 3.8.10 兼容）。

每条探针只调用仓库里 v1.36 的真实函数，不做任何桩替换；探针自身异常单独记账，
绝不因为一条探针失败而中断整份报告。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "output"

from adapters.arcmap_adapter.arcgis_v136_precision import (  # noqa: E402
    canonical_path_str_v136,
    paths_overlap_v136,
    split_arcgis_exports_v136,
)
from adapters.synchro_adapter.synchro_v136_precision import write_utdf_atomic_v136  # noqa: E402
from adapters.transcad_adapter.transcad_v136_precision import (  # noqa: E402
    clean_corridor_key_v136,
    match_corridors_v136,
)
from adapters.vissim_adapter.vissim_v136_precision import (  # noqa: E402
    inspect_inpx_v136,
    verify_equal_demand_v136,
    verify_vissim_seeds_v136,
)
from core.hygiene_gates_v136 import (  # noqa: E402
    gate_docx_v136,
    has_page_field_in_xml,
    is_section_heading_v136,
    scan_shell_ascii_v136,
)
from mcp.atsv_mcp_server_v136 import ATSVMCPServerV136  # noqa: E402

try:
    from PIL import Image  # type: ignore
except Exception:  # pragma: no cover
    Image = None  # type: ignore

try:
    from docx import Document  # type: ignore
    from docx.oxml import OxmlElement  # type: ignore
    from docx.oxml.ns import qn  # type: ignore
except Exception:  # pragma: no cover
    Document = None  # type: ignore


class Tmp(object):
    """ignore_errors rmtree 兜底：沙箱里 rmtree 偶发抛 NotADirectoryError。"""

    def __init__(self) -> None:
        self.path = Path(tempfile.mkdtemp(prefix="atsv_v136_p12_"))

    def __enter__(self) -> Path:
        return self.path

    def __exit__(self, *args: Any) -> bool:
        shutil.rmtree(str(self.path), ignore_errors=True)
        return False


def _rec(item_id: str, scope: str, severity: str, title: str, status: str,
         evidence: str, residual: str = "") -> Dict[str, Any]:
    return {
        "id": item_id,
        "scope": scope,
        "severity": severity,
        "title": title,
        "status": status,
        "evidence": evidence,
        "residual": residual,
    }


def _mkpng(path: Path, w: int, h: int, dpi: int = 300) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if Image is not None:
        im = Image.new("RGB", (w, h), (210, 232, 244))
        im.save(str(path), dpi=(dpi, dpi))
    else:
        path.write_bytes(b"\x89PNG\r\n\x1a\n")


def _mkseed(path: Path) -> None:
    import sqlite3

    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS m(id INTEGER PRIMARY KEY, delay REAL);")
        conn.execute("INSERT INTO m(delay) VALUES (9.5);")
        conn.commit()
    finally:
        conn.close()


def _mkinpx(path: Path, rows: List[Any], period: str = "3600") -> Path:
    body = "".join(
        '<timeIntVehVolume timeInt="%s" volume="%s"/>' % (str(ti), str(vol)) for ti, vol in rows
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<network><simulation simPeriod="%s"/><vehicleInputs>'
        '<vehicleInput no="1" link="10"><timeIntVehVols>%s</timeIntVehVols></vehicleInput>'
        "</vehicleInputs></network>"
    ) % (period, body)
    with open(str(path), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(xml)
    return path


def _utdf_tables(formula: bool = False) -> Dict[str, List[List[str]]]:
    cell = "=1+1" if formula else "1"
    return {
        "LAYOUT.csv": [["INTID", "X", "Y"], ["1", "100", "200"]],
        "LANES.csv": [["INTID", "NBLANES"], ["1", "2"]],
        "VOLUMES.csv": [["INTID", "NBVOL"], ["1", "850"]],
        "TIMING.csv": [["INTID", "CYCLE"], ["1", "110"]],
        "PHASING.csv": [["INTID", "PHASE"], ["1", cell]],
    }


def _mkdocx(path: Path, body: List[Any], page_in: str = "footer",
            heading_keep: bool = True) -> Path:
    """body 元素：('h', 文本) 用 Heading 1 样式；('p', 文本) 普通段落。"""
    if Document is None:
        raise RuntimeError("python-docx 不可用")
    doc = Document()
    for kind, text in body:
        if kind == "h":
            para = doc.add_heading(text, level=1)
            para.paragraph_format.keep_with_next = bool(heading_keep)
        else:
            doc.add_paragraph(text)
    sec = doc.sections[0]
    targets = []
    if page_in in ("footer", "both"):
        targets.append(sec.footer)
    if page_in in ("header", "both"):
        targets.append(sec.header)
    for tgt in targets:
        para = tgt.paragraphs[0]
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), "PAGE")
        para._p.append(fld)
    doc.save(str(path))
    return path


# --------------------------------------------------------------------------- P-01 / N-01
def probe_p01_n01() -> Dict[str, Any]:
    nums = ["1.5倍载客率提升", "2.5 s 延误下降 35.78%", "3.0% 的增长率稳定",
            "2.5s延误下降", "12.5% 停车率下降", "3 600 veh/h 的通行能力",
            "2026.12.09 外业调查复核完成", "2026-12-09 周三"]
    with Tmp() as t:
        head_flags = [is_section_heading_v136(s) for s in nums]
        real_heads = ["3.2 信号配时方法", "1.2.3 三级标题", "第二章 数据与方法", "4、结论与建议"]
        head_true = [is_section_heading_v136(s) for s in real_heads]

        # 真实 OOXML 路径：这些行缺 keep_with_next 也不得报 orphan_heading_risk
        p = _mkdocx(t / "numeric.docx", [("p", nums[0]), ("p", nums[1]), ("p", nums[2]),
                                         ("p", nums[6]), ("p", "正文段落，含 2.5 s 与 1.5倍 的引用。")])
        g = gate_docx_v136(str(p))
        kinds = [i["kind"] for i in g["issues"]]
        # 反向守门：真正的标题缺 keep_with_next 仍必须被抓到
        p2 = _mkdocx(t / "heading.docx", [("h", "3.2 信号配时方法")], heading_keep=False)
        g2 = gate_docx_v136(str(p2))
        kinds2 = [i["kind"] for i in g2["issues"]]
    fixed = (not any(head_flags)) and all(head_true) and ("orphan_heading_risk" not in kinds) \
        and ("orphan_heading_risk" in kinds2)
    return _rec(
        "P-01 / N-01", "v1.35 新 P", "S2",
        "数值句（1.5倍 / 2.5 s / 3.0%）与日期行被误判为标题",
        "FIXED" if fixed else "OPEN",
        "数值句 is_section_heading 全 False={}；真实标题仍 True={}；缺失 keep_with_next 的数值段落 "
        "issues={}（无 orphan_heading_risk）；反向守门：真标题缺 keep_with_next -> {}；"
        "widow_detection_mode={}".format(
            not any(head_flags), all(head_true), kinds, kinds2, g["widow_detection_mode"]),
        "数值单位白名单是枚举式的：'1.5 台'、'2.5 折'、'0.8 个百分点' 这类未登记量词仍会回落到"
        "标题判定（需补白名单而非改正则结构）",
    )


# --------------------------------------------------------------------------- P-02
def probe_p02() -> Dict[str, Any]:
    with Tmp() as t:
        d = t / "fake.docx"
        d.mkdir()
        r_dir = gate_docx_v136(str(d))

        trunc = t / "trunc.docx"
        with zipfile.ZipFile(str(trunc), "w") as zf:
            zf.writestr("dummy.txt", "hello")
        r_trunc = gate_docx_v136(str(trunc))

        empty_doc = t / "emptydoc.docx"
        with zipfile.ZipFile(str(empty_doc), "w") as zf:
            zf.writestr("[Content_Types].xml",
                        '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                        'package/2006/content-types"/>')
            zf.writestr("word/document.xml", "")
        r_empty = gate_docx_v136(str(empty_doc))

        zero = t / "zero.docx"
        zero.write_bytes(b"")
        r_zero = gate_docx_v136(str(zero))

        r_missing = gate_docx_v136(str(t / "nope.docx"))
        bare = []
        for fn, arg in ((gate_docx_v136, str(d)), (gate_docx_v136, str(trunc)),
                        (gate_docx_v136, str(empty_doc)), (gate_docx_v136, str(zero))):
            try:
                fn(arg)
            except BaseException as exc:  # noqa: BLE001 - 只记裸异常
                bare.append(type(exc).__name__)
    codes = [r_dir["error_code"], r_trunc["error_code"], r_empty["error_code"], r_zero["error_code"]]
    fixed = (codes == ["ATSV-DOCX-INVALID-OOXML"] * 4
             and r_missing["error_code"] == "ATSV-DOCX-MISSING" and not bare
             and all(r["page_field_location"] == "none" for r in (r_dir, r_trunc, r_empty, r_zero)))
    return _rec(
        "P-02", "v1.35 新 P", "S0",
        "坏包 / 目录冒充 .docx / 空 document.xml 抛裸异常",
        "FIXED" if fixed else "OPEN",
        "目录冒充={}；截断 zip={}；空 document.xml={}；0 字节={}；不存在={}；裸异常={}".format(
            codes[0], codes[1], codes[2], codes[3], r_missing["error_code"], bare or "无"),
        "错误码把『不是文件』与『不是合法 OOXML』合并为同一码 ATSV-DOCX-INVALID-OOXML，"
        "调用方无法仅凭 error_code 区分两者，需读 issues[0].kind",
    )


# --------------------------------------------------------------------------- P-03 / P-04
def probe_p03_p04() -> Dict[str, Any]:
    with Tmp() as t:
        src, pub, ev = t / "src", t / "pub", t / "ev"
        _mkpng(src / "fig_map.png", 2400, 1800, 300)
        _mkpng(src / "preview.png", 800, 600, 96)
        r1 = split_arcgis_exports_v136(str(src), str(pub), str(ev))

        (pub / "week3_report.docx").write_text("user doc", encoding="utf-8")
        (pub / "handnote.txt").write_text("user note", encoding="utf-8")
        (ev / "handnote_ev.txt").write_text("keep", encoding="utf-8")
        for lf in (".atsv_managed_files.json", ".atsv_managed_files.bak.json"):
            for base in (pub, ev):
                lp = base / lf
                if lp.exists():
                    lp.unlink()

        _mkpng(src / "fig_map.png", 9000, 3000, 300)  # aspect 3.0 -> 降级为 evidence
        r2 = split_arcgis_exports_v136(str(src), str(pub), str(ev))
        survivors = sorted(p.name for p in pub.iterdir() if p.is_file())
        ev_survivors = sorted(p.name for p in ev.iterdir() if p.is_file())
        ledgers = sorted(x.name for x in list(pub.iterdir()) + list(ev.iterdir()) if "atsv_managed" in x.name)

        empty_src = t / "empty_src"
        empty_src.mkdir()
        (empty_src / "readme.txt").write_text("no images", encoding="utf-8")
        r_empty = split_arcgis_exports_v136(str(empty_src), str(t / "pub_e"), str(t / "ev_e"))
        r_miss = split_arcgis_exports_v136(str(t / "nope_src"), str(t / "pub_m"), str(t / "ev_m"))
        r_first_ok = bool(r1["ok"])
        # 断言必须在临时目录存活期内求值（Tmp 退出即 rmtree，离开 with 后再 exists() 恒为 False）
        fixed = (r_first_ok and r_miss["error_code"] == "ATSV-ARC-SOURCE-MISSING"
                 and r_empty["error_code"] == "ATSV-ARC-SOURCE-EMPTY"
                 and "fig_map.png" in r2["removed_stale"]
                 and not (pub / "fig_map.png").exists()
                 and r2["removed_stale_evidence"] == [] and r2["preserved_user_files"]
                 and (pub / "week3_report.docx").exists() and (pub / "handnote.txt").exists()
                 and (ev / "handnote_ev.txt").exists() and len(ledgers) >= 2)
    return _rec(
        "P-03 / P-04", "v1.35 新 P", "S0",
        "托管清单丢失后陈旧件滞留 + 源目录不存在时 error_code=None",
        "FIXED" if fixed else "OPEN",
        "首轮 ok={}；删双份清单后重跑 removed_stale={}；pub 存留={}；ev 存留={}；"
        "重建清单={}；源目录不存在={}；源目录无图={}；重跑后 pub 内 fig_map.png 残留={}".format(
            r_first_ok, r2["removed_stale"], survivors, ev_survivors, ledgers,
            r_miss["error_code"], r_empty["error_code"], (pub / "fig_map.png").exists()),
        "清单全失时的清理判据是『文件名与当前源图同名』：用户若把手写稿命名为与源图完全同名"
        "（fig_map.png）仍会被当陈旧件清掉，属设计边界而非可消除缺陷",
    )


# --------------------------------------------------------------------------- P-05
def probe_p05() -> Dict[str, Any]:
    with Tmp() as t:
        tdir = t / "utdf"
        (tdir / "TIMING.csv").mkdir(parents=True)
        r = write_utdf_atomic_v136(_utdf_tables(), str(tdir))
        inner = sorted(p.name for p in (tdir / "TIMING.csv").iterdir())
        other = sorted(p.name for p in tdir.iterdir() if p.is_file())

        # 合法目标仍必须成功，且 5 表齐全
        ok_dir = t / "ok"
        r_ok = write_utdf_atomic_v136(_utdf_tables(formula=True), str(ok_dir))
        written = sorted(p.name for p in ok_dir.iterdir())
        inj = (ok_dir / "PHASING.csv").read_text(encoding="utf-8").splitlines()[-1]
        # 目标整体是文件而非目录
        f = t / "afile"
        f.write_text("x", encoding="utf-8")
        r_file = write_utdf_atomic_v136(_utdf_tables(), str(f))
    fixed = (r["error_code"] == "ATSV-SYN-TARGET-NOT-FILE" and inner == [] and other == []
             and r_ok["ok"] and len(written) == 5 and "'=1+1" in inj
             and r_file["error_code"] == "ATSV-SYN-TARGET-NOT-DIR")
    return _rec(
        "P-05", "v1.35 新 P", "S2",
        "UTDF 目标内同名子目录吞掉 CSV（copy2 静默塞进目录）",
        "FIXED" if fixed else "OPEN",
        "TIMING.csv/ 目录 -> {}，目录内文件={}，目标目录未落任何表={}；正常目标写入={}；"
        "公式注入中和后 PHASING 末行={}；目标为文件 -> {}".format(
            r["error_code"], inner, other, sorted(written), inj, r_file["error_code"]),
        "冲突只在『目标目录已存在』时预检；若 5 个 CSV 名恰好是符号链接指向他处，"
        "os.replace 会替换链接本身而非目标（Windows 下需管理员权限创建，未纳入攻击面）",
    )


# --------------------------------------------------------------------------- P-06 / P-07 / P-12
def probe_p06_p07_p12() -> Dict[str, Any]:
    with Tmp() as t:
        src = t / "src"
        _mkpng(src / "m.png", 2400, 1800, 300)
        cwd_iso = t / "cwd_iso"
        cwd_iso.mkdir()
        old = os.getcwd()
        try:
            os.chdir(str(cwd_iso))
            r1 = split_arcgis_exports_v136("", str(t / "p1"), str(t / "e1"))      # P-12 src
            r2 = split_arcgis_exports_v136(str(src), "", str(t / "e2"))           # P-06 pub
            r3 = split_arcgis_exports_v136(str(src), str(t / "p3"), "")           # evidence
            r4 = write_utdf_atomic_v136(_utdf_tables(), "")                       # P-07 target
            r5 = split_arcgis_exports_v136("   ", str(t / "p5"), str(t / "e5"))   # 纯空白
            r6 = write_utdf_atomic_v136(_utdf_tables(), "   ")
            cwd_files = sorted(p.name for p in cwd_iso.iterdir())
        finally:
            os.chdir(old)
        root_guard = split_arcgis_exports_v136(str(Path(t.anchor) / ""), str(t / "p7"), str(t / "e7"))
    fixed = (r1["error_code"] == "ATSV-ARC-EMPTY-PATH" and r2["error_code"] == "ATSV-ARC-EMPTY-PATH"
             and r3["error_code"] == "ATSV-ARC-EMPTY-PATH" and r4["error_code"] == "ATSV-SYN-EMPTY-TARGET"
             and r5["error_code"] == "ATSV-ARC-EMPTY-PATH" and r6["error_code"] == "ATSV-SYN-EMPTY-TARGET"
             and cwd_files == [] and root_guard["error_code"] == "ATSV-ARC-ROOT-PATH-FORBIDDEN")
    return _rec(
        "P-06 / P-07 / P-12", "v1.35 新 P", "S0",
        "空串路径被 Path('') 折成 '.' 从而污染进程 CWD",
        "FIXED" if fixed else "OPEN",
        "src_dir='' -> {}；pub_dir='' -> {}；evidence_dir='' -> {}；target_dir='' -> {}；"
        "纯空白串 -> {} / {}；隔离 CWD 新增文件={}；盘根作为源 -> {}".format(
            r1["error_code"], r2["error_code"], r3["error_code"], r4["error_code"],
            r5["error_code"], r6["error_code"], cwd_files, root_guard["error_code"]),
        "仅拦截空串/空白串与盘根；'..' 或 '.' 这类相对路径仍被解析为真实目录（语义合法，不作拦截），"
        "调用方若传 '.' 会同步进 CWD —— 属调用契约而非缺陷",
    )


# --------------------------------------------------------------------------- P-08 / S3-12
def probe_p08_s3_12() -> Dict[str, Any]:
    nested_cases = [
        ("Xifeng Rd. (North (old))", "xifeng_rd"),
        ("Xifeng Rd. （北段（旧））", "xifeng_rd"),
        ("Boshi Rd. (North (old (pre-2019)))", "boshi_rd"),
    ]
    cleaned = [(src, clean_corridor_key_v136(src)) for src, _exp in nested_cases]
    nested_ok = all(got == exp for (_s, got), (_s2, exp) in zip(cleaned, nested_cases))

    syn = match_corridors_v136(
        {"A (N)": 0.5, "A (S)": 0.5, "B": 0.6, "Missing": 0.7},
        {"a": 0.5, "b": 0.6},
        aliases={"A (N)": "a", "A (S)": "a"},
        min_coverage=0.80,
    )
    syn_ok = (syn["raw_corridor_count"] == 4 and syn["coverage_ratio_raw"] == 0.75
              and syn["grouped_corridor_count"] == 3
              and abs(syn["coverage_ratio_grouped"] - 0.6667) <= 0.001
              and syn["corridor_coverage_ok"] is False)

    real = _b01_real()
    return _rec(
        "P-08 / S3-12", "v1.35 新 P", "S3",
        "TransCAD 覆盖率分母被别名合并收缩 + 嵌套括号未归一",
        "FIXED" if (nested_ok and syn_ok and real.get("ok")) else "OPEN",
        "嵌套括号归一={}；合成 4 原始->3 组：raw={} ({}), grouped={} ({}), 门禁按 raw 判={}；"
        "真实 24 走廊 B01：raw={} ({}/{}), grouped={} ({}/{}), corridor_coverage_ok={}, "
        "gate_consistent={}，未匹配 {} 条".format(
            cleaned, syn["coverage_ratio_raw"], syn["raw_matched_count"],
            syn["coverage_ratio_grouped"], syn["grouped_matched_count"], syn["corridor_coverage_ok"],
            real.get("coverage_ratio_raw"), real.get("raw_matched_count"), real.get("raw_corridor_count"),
            real.get("coverage_ratio_grouped"), real.get("grouped_matched_count"),
            real.get("grouped_corridor_count"), real.get("corridor_coverage_ok"),
            real.get("gate_consistent"), len(real.get("unmatched", []))),
        "B01 真闭环不可达：{}".format(real.get("note", "")),
    )


def _b01_real() -> Dict[str, Any]:
    """真实 24 走廊：TransCAD 侧取 verified_data 实测 V/C，FW 侧现跑 UE 求解。"""
    try:
        import csv
        import importlib.util as ilu

        import numpy as np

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

        spec = ilu.spec_from_file_location("fw_solver_v136", str(ROOT / "02_frank_wolfe_bpr_ue_solver.py"))
        mod = ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        links, adj = mod.build_directed_graph()
        od = mod.load_od_csv(str(ROOT / "verified_data" / "OD_Base_Year_PCU.csv"))
        res = mod.solve_frank_wolfe_ue(od)
        t0 = np.array([ln["t0"] for ln in links])
        cap = np.array([ln["cap"] for ln in links])
        x = mod.all_or_nothing(links, adj, t0, od)
        for _ in range(res["iterations"]):
            tt = np.array([mod.bpr_time(t0[i], x[i], cap[i]) for i in range(len(links))])
            y = mod.all_or_nothing(links, adj, tt, od)
            x = x + mod.golden_section_line_search(links, x, y) * (y - x)
        fw: Dict[str, float] = {}
        for i in range(len(links)):
            vc = float(x[i]) / float(cap[i]) if float(cap[i]) > 0 else 0.0
            nm = str(links[i]["name"])
            fw[nm] = max(fw.get(nm, -1.0), round(vc, 6))

        r = match_corridors_v136(tc, fw, alias, min_coverage=0.80, same_dimensionality=False)
        gate_consistent = (r.get("corridor_coverage_ok")
                           == (float(r.get("coverage_ratio_raw", 0.0)) >= 0.80))
        r["gate_consistent"] = bool(gate_consistent)
        r["ok"] = bool(
            r.get("raw_corridor_count") == 24
            and r.get("grouped_corridor_count") == 20
            and gate_consistent
            and isinstance(r.get("disclosure"), str)
            and isinstance(r.get("merge_map"), dict)
            and abs(float(r.get("coverage_ratio_raw", 0.0))
                    - round(float(r["raw_matched_count"]) / 24.0, 4)) < 1e-9
        )
        r["note"] = (
            "原始路名 24 条、别名合并后 {} 组；raw 口径 {}（{}/{}）vs grouped 口径 {}（{}/{}）；"
            "门禁按 raw 判定（gate_consistent={}）；未匹配 4 条为 Guangchang Ring Rd. / Jinye Er Rd. / "
            "Yinghua Yi Rd. / Zhangba Er Rd.，FW 网络侧根本不存在，故 B01 结构上不可闭环；"
            "MAE={} 远超 0.15，跨维度（道路级 V/C vs 有向链路 V/C）不可标定".format(
                r.get("grouped_corridor_count"), r.get("coverage_ratio_raw"), r.get("raw_matched_count"),
                r.get("raw_corridor_count"), r.get("coverage_ratio_grouped"),
                r.get("grouped_matched_count"), r.get("grouped_corridor_count"), gate_consistent,
                r.get("mae"))
        )
        return r
    except Exception as exc:  # noqa: BLE001 - 真实数据缺失时如实降级
        return {"ok": False, "note": "真实数据不可用：{}: {}".format(type(exc).__name__, str(exc)[:120]),
                "coverage_ratio_raw": 0.0, "coverage_ratio_grouped": 0.0, "unmatched": []}


# --------------------------------------------------------------------------- P-09 / S0-09
def probe_p09_s0_09() -> Dict[str, Any]:
    with Tmp() as t:
        src = t / "src"
        _mkpng(src / "m.png", 2400, 1800, 300)
        dev = "\\\\?\\" + str(src)
        dev_unc_style = "//?/" + str(src).replace("\\", "/")
        upper = str(src).upper()
        e1 = paths_overlap_v136(str(src), dev)
        e2 = paths_overlap_v136(str(src), upper)
        e3 = paths_overlap_v136(str(src), dev_unc_style)
        r1 = split_arcgis_exports_v136(str(src), dev, str(t / "ev_a"))
        r2 = split_arcgis_exports_v136(dev, str(t / "pub_b"), str(t / "ev_b"))
        r3 = split_arcgis_exports_v136(str(src), str(t / "pub_c"), upper)
        # 设备前缀指向源目录内部的子目录：仍必须按嵌套重叠拦截
        r4 = split_arcgis_exports_v136(str(src), "\\\\?\\" + str(src / "sub"), str(t / "ev_d"))
        bare: List[str] = []
        for args in ((str(src), dev, str(t / "ev_a")), (str(src), "\\\\?\\" + str(src / "sub"),
                                                       str(t / "ev_d")),
                     (str(src), str(t / "pub_c"), upper)):
            try:
                split_arcgis_exports_v136(*args)
            except BaseException as exc:  # noqa: BLE001
                bare.append(type(exc).__name__)
        canonical = (canonical_path_str_v136(dev) == canonical_path_str_v136(str(src)))
        nested = paths_overlap_v136(str(src), str(src / "sub"))
        sibling = paths_overlap_v136(str(t / "a"), str(t / "b"))
    fixed = (e1 and e2 and e3 and canonical and nested and not sibling
             and r1["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
             and r4["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
             and r3["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE" and not bare)
    return _rec(
        "P-09 / S0-09", "v1.35 新 P", "S0",
        "Windows \\\\?\\ 设备路径变体绕过重叠保护并抛裸 SameFileError",
        "FIXED" if fixed else "OPEN",
        "\\\\?\\ 归一={}；大写路径重叠={}；//?/ 正斜杠变体={}；设备路径作 pub -> {}；"
        "设备路径指向源内子目录作 pub -> {}；大写路径作 evidence -> {}；"
        "设备路径作 src（合法读取）-> ok={}, code={}；子目录判定={}；兄弟目录不误判={}；裸异常={}".format(
            canonical, e2, e3, r1["error_code"], r4["error_code"], r3["error_code"],
            r2["ok"], r2["error_code"], nested, not sibling, bare or "无"),
        "仅处理 \\\\?\\ 与 \\\\?\\UNC\\ 前缀；\\\\.\\ 设备命名空间（GLOBALROOT / Volume{}）与 8.3 短名"
        "仍可能落在 normcase 之外，需另立归一规则",
    )


# --------------------------------------------------------------------------- P-10 / P-11
def probe_p10_p11() -> Dict[str, Any]:
    with Tmp() as t:
        body = [("h", "2.1 结果"), ("p", "正文段落。")]
        p_none = _mkdocx(t / "none.docx", body, page_in="none")
        p_foot = _mkdocx(t / "foot.docx", body, page_in="footer")
        p_head = _mkdocx(t / "head.docx", body, page_in="header")
        p_both = _mkdocx(t / "both.docx", body, page_in="both")
        g_none = gate_docx_v136(str(p_none))
        g_foot = gate_docx_v136(str(p_foot))
        g_head = gate_docx_v136(str(p_head))
        g_both = gate_docx_v136(str(p_both))
        # NUMPAGES 不得被当成 PAGE 域
        numpages_xml = (
            '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:p><w:r><w:instrText> NUMPAGES </w:instrText></w:r></w:p></w:ftr>'
        )
        numpages_rejected = not has_page_field_in_xml(numpages_xml)

        sh = t / "sh"
        sh.mkdir()
        (sh / "ok.cmd").write_text("@echo off\r\n", encoding="ascii")
        (sh / "ok.ps1").write_text("# ascii only\n", encoding="ascii")
        c1 = scan_shell_ascii_v136(str(sh))
        cases: Dict[str, str] = {}
        for ext in (".psm1", ".psd1", ".vbs", ".reg", ".bat"):
            p = sh / ("bad" + ext)
            p.write_text("# 中文授权模块\n", encoding="utf-8")
            cases[ext] = p.name
        c2 = scan_shell_ascii_v136(str(sh))
        c3 = scan_shell_ascii_v136(str(sh), extensions=[".cmd"])
        c4 = scan_shell_ascii_v136(str(sh), extensions=["psm1"])
    fixed = (g_head["ok"] and g_head["page_field_location"] == "header"
             and g_foot["ok"] and g_foot["page_field_location"] == "footer"
             and g_both["ok"] and g_both["page_field_location"] == "both"
             and (not g_none["ok"]) and g_none["page_field_location"] == "none"
             and any(i["kind"] == "page_field_missing" for i in g_none["issues"])
             and numpages_rejected and c1["ok"]
             and (not c2["ok"]) and all(c2["counts_by_ext"][e] >= 1 for e in cases)
             and c3["scanned_total"] == 1 and c4["counts_by_ext"][".psm1"] == 1)
    return _rec(
        "P-10 / P-11", "v1.35 新 P", "S2",
        "页眉 PAGE 域被误杀 + .psm1/.psd1/.vbs/.reg ASCII 扫描盲区",
        "FIXED" if fixed else "OPEN",
        "page_field_location：none->{}（{}）, footer->{}, header->{}, both->{}；NUMPAGES 被拒={}；"
        "ASCII 目录干净={}；注入 .psm1/.psd1/.vbs/.reg/.bat 中文后 ok={}, counts={}；"
        "自定义扩展名 [.cmd] -> total={}；['psm1'] -> psm1={}".format(
            g_none["page_field_location"], g_none["error_code"], g_foot["page_field_location"],
            g_head["page_field_location"], g_both["page_field_location"], numpages_rejected,
            c1["ok"], c2["ok"], c2["counts_by_ext"], c3["scanned_total"],
            c4["counts_by_ext"][".psm1"]),
        "扩展名白名单仍是硬编码默认集：'.ahk' / '.inf' / '.cmd.txt' 等未纳入；"
        "调用方必须显式传 extensions 才能覆盖",
    )


# --------------------------------------------------------------------------- v1.35 残留 4 项
def probe_residuals() -> Dict[str, Any]:
    with Tmp() as t:
        sdir = t / "seeds"
        for i in (1, 2, 3):
            _mkseed(sdir / ("%d.db" % i))
        r_bool = verify_vissim_seeds_v136(str(sdir), expected_seeds=True)
        r_zero = verify_vissim_seeds_v136(str(sdir), expected_seeds=0)
        r_str = verify_vissim_seeds_v136(str(sdir), expected_seeds="3")
        r_ok = verify_vissim_seeds_v136(str(sdir), expected_seeds=3)
        r_gap = verify_vissim_seeds_v136(str(sdir), expected_seeds=4)

        p1 = _mkinpx(t / "a.inpx", [("a b", 100)])
        p2 = _mkinpx(t / "b.inpx", [("x y", 100)])
        r_ti_a = inspect_inpx_v136(str(p1))
        r_ti_b = inspect_inpx_v136(str(p2))
        r_ti_eq = verify_equal_demand_v136(str(p1), str(p2))
        keys = []
        for fn_arg in ("", str(t / "missing.inpx"), str(t / "bad.xml")):
            (t / "bad.xml").write_text("<network>", encoding="utf-8")
            res = inspect_inpx_v136(fn_arg)
            keys.append((res.get("error_code"), "error_code" in res))
        p0 = inspect_inpx_v136(str(_mkinpx(t / "p0.inpx", [("1 0", 3600)], period="0")))

        mcp = ATSVMCPServerV136()
        def call(name: str, args: Any, req_id: int = 1) -> Dict[str, Any]:
            return json.loads(mcp.handle_json(json.dumps({
                "jsonrpc": "2.0", "id": req_id, "method": "tools/call",
                "params": {"name": name, "arguments": args},
            }, ensure_ascii=False)))

        m_extra = call("docx_quality_gate", {"docx_path": "x.docx", "typo_param": 1})
        m_miss = call("vissim_verify_seeds", {})
        m_type = call("vissim_verify_seeds", {"results_dir": str(sdir), "expected_seeds": True})
        m_unknown = call("no_such_tool", {})
        m_list = json.loads(mcp.handle_json(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})))
        schema_closed = all(s["inputSchema"]["additionalProperties"] is False for s in m_list["result"]["tools"])
        m_params = json.loads(mcp.handle_json(json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call"})))
    fixed = (r_bool["error_code"] == "ATSV-VIS-SEED-EXPECTATION-INVALID"
             and r_zero["error_code"] == "ATSV-VIS-SEED-EXPECTATION-INVALID"
             and r_str["error_code"] == "ATSV-VIS-SEED-EXPECTATION-INVALID"
             and r_ok["ok"] and r_gap["error_code"] == "ATSV-VIS-SEED-COUNT-MISMATCH"
             and r_ti_a["error_code"] == "ATSV-VIS-INVALID-TIMEINT"
             and r_ti_b["error_code"] == "ATSV-VIS-INVALID-TIMEINT"
             and r_ti_eq["error_code"] == "ATSV-VIS-INVALID-TIMEINT"
             and all(k[1] is True for k in keys) and p0["error_code"] == "ATSV-VIS-INVALID-SIM-PERIOD"
             and m_extra["error"]["code"] == -32602 and m_miss["error"]["code"] == -32602
             and m_type["error"]["code"] == -32602 and m_unknown["error"]["code"] == -32602
             and schema_closed and m_params["error"]["code"] == -32602)
    return _rec(
        "N-04 / N-05 / N-11 / inspect(M)", "v1.35 残留", "S3",
        "bool 种子期望、非数值 timeInt 哨兵碰撞、inspect 缺 error_code、MCP 多余参数键",
        "FIXED" if fixed else "OPEN",
        "expected_seeds=True -> {}；=0 -> {}；='3' -> {}；=3 -> ok={}；=4 -> {}；"
        "非数值 timeInt 'a b' -> {}；'x y' -> {}；跨文件比对 -> {}；"
        "inspect 三种失败路径 error_code 键齐备={}；period=0 -> {}；"
        "MCP 多余键 -> {}；缺必填 -> {}；bool 冒充 int -> {}；未知工具 -> {}；"
        "inputSchema.additionalProperties 全 False={}；缺 params.arguments -> {}".format(
            r_bool["error_code"], r_zero["error_code"], r_str["error_code"], r_ok["ok"],
            r_gap["error_code"], r_ti_a["error_code"], r_ti_b["error_code"], r_ti_eq["error_code"],
            keys, p0["error_code"], m_extra["error"]["code"], m_miss["error"]["code"],
            m_type["error"]["code"], m_unknown["error"]["code"], schema_closed,
            m_params["error"]["code"]),
        "MCP 层只校验类型不校验语义区间：expected_seeds=99999 仍返回 -32602 之外的业务错误码"
        "（由业务函数判 SEED-COUNT-MISMATCH），协议层与业务层错误码语义存在交叠",
    )


PROBES: List[Callable[[], Dict[str, Any]]] = [
    probe_p01_n01,
    probe_p02,
    probe_p03_p04,
    probe_p05,
    probe_p06_p07_p12,
    probe_p08_s3_12,
    probe_p09_s0_09,
    probe_p10_p11,
    probe_residuals,
]

# 12 项新缺陷 / 2 项 PARTIAL / 4 项 v1.35 残留 -> 承载探针
ITEM_MAP: List[Any] = [
    ("P-01", "probe_p01_n01", "v1.35 P", "数值句误判标题"),
    ("P-02", "probe_p02", "v1.35 P", "坏 OOXML 裸异常"),
    ("P-03", "probe_p03_p04", "v1.35 P", "清单丢失陈旧件滞留"),
    ("P-04", "probe_p03_p04", "v1.35 P", "源目录缺失无错误码"),
    ("P-05", "probe_p05", "v1.35 P", "UTDF 同名子目录吞文件"),
    ("P-06", "probe_p06_p07_p12", "v1.35 P", "pub_dir 空串污染 CWD"),
    ("P-07", "probe_p06_p07_p12", "v1.35 P", "target_dir 空串污染 CWD"),
    ("P-08", "probe_p08_s3_12", "v1.35 P", "覆盖率分母收缩"),
    ("P-09", "probe_p09_s0_09", "v1.35 P", "设备路径绕过重叠保护"),
    ("P-10", "probe_p10_p11", "v1.35 P", "页眉页码被误杀"),
    ("P-11", "probe_p10_p11", "v1.35 P", "脚本扩展名 ASCII 盲区"),
    ("P-12", "probe_p06_p07_p12", "v1.35 P", "src_dir 空串污染 CWD"),
    ("N-01(PARTIAL)", "probe_p01_n01", "v1.35 PARTIAL", "数值句白名单"),
    ("S3-12(PARTIAL)", "probe_p08_s3_12", "v1.35 PARTIAL", "嵌套括号归一"),
    ("S0-09", "probe_p09_s0_09", "v1.35 残留", "设备路径重叠"),
    ("N-04-bool", "probe_residuals", "v1.35 残留", "bool 冒充 int 种子期望"),
    ("N-05", "probe_residuals", "v1.35 残留", "MCP 多余参数键"),
    ("N-11", "probe_residuals", "v1.35 残留", "非数值 timeInt 哨兵碰撞"),
]


def main() -> int:
    results: List[Dict[str, Any]] = []
    for fn in PROBES:
        try:
            results.append(fn())
        except Exception as exc:  # noqa: BLE001 - 单条探针异常不得拖垮整份报告
            results.append(_rec(
                fn.__name__, "unknown", "?", "探针自身异常", "UNTESTED",
                "{}: {}".format(type(exc).__name__, str(exc)[:200]), "需人工复核该条"))
    tally: Dict[str, int] = {}
    for r in results:
        tally[r["status"]] = tally.get(r["status"], 0) + 1

    by_probe = {}
    for r in results:
        by_probe[r["id"]] = r
    # 探针 id -> 探针函数名的映射由 results 顺序决定
    fn_names = [fn.__name__ for fn in PROBES]
    fn_status: Dict[str, str] = {}
    for idx, name in enumerate(fn_names):
        if idx < len(results):
            fn_status[name] = results[idx]["status"]
    matrix = []
    for item_id, probe_name, scope, title in ITEM_MAP:
        matrix.append({
            "id": item_id,
            "scope": scope,
            "title": title,
            "probe": probe_name,
            "status": fn_status.get(probe_name, "UNTESTED"),
        })
    matrix_tally: Dict[str, int] = {}
    for row in matrix:
        matrix_tally[row["status"]] = matrix_tally.get(row["status"], 0) + 1
    payload = {
        "schema_version": "1.36",
        "probe_count": len(results),
        "items_covered": 12,
        "partial_covered": 2,
        "tally": tally,
        "matrix_tally": matrix_tally,
        "generated_by": "scripts/atsv_p12_reverify_v136.py",
        "matrix": matrix,
        "items": results,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "v136_p12_reverify.json"
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    for r in results:
        print("[{:<8s}] {:<28s} {:<6s} {}".format(r["status"], r["id"], r["severity"], r["title"]))
        print("           " + r["evidence"][:260])
    print("\ntally:", json.dumps(tally, ensure_ascii=False))
    print("written:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
