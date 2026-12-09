# -*- coding: utf-8 -*-
"""
ATSV v1.36 六名模拟用户 × 四款软件（6 × 4 = 24 遍）真实破坏性 UAT（Python 3.8.10 兼容）。

与 chaos/six_persona_uat_v136.py 的自动层互补：
- 每名用户在**各自的隔离目录**里独立跑完 ArcGIS 10.8 -> TransCAD 6.0 -> VISSIM 2026 -> Synchro 11；
- 每遍都叠加该用户画像对应的极限破坏性操作（并发锁竞争、软链目录、超大数值/NaN/Inf、
  超长中文路径、混合编码 CSV、只读目标目录、畸形 XML 实体等）；
- 新暴露的边角缺陷统一编号 Q-01.. 仅记录，不改动任何套件文件。
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.arcmap_adapter.arcgis_v136_precision import (  # noqa: E402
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
from core.hygiene_gates_v136 import gate_docx_v136, scan_shell_ascii_v136  # noqa: E402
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

OUT_DIR = ROOT / "output"
WORK_ROOT = OUT_DIR / "_v136_uat6_work"
FINDINGS: List[Dict[str, Any]] = []
_Q_SEQ = [0]


def _q(persona: str, severity: str, title: str, evidence: str, kind: str = "kit_defect",
       suggestion: str = "") -> str:
    """登记一条新发现的边角缺陷（仅记录，不改套件）。"""
    _Q_SEQ[0] += 1
    fid = "Q-%02d" % _Q_SEQ[0]
    FINDINGS.append({
        "id": fid,
        "persona": persona,
        "severity": severity,
        "title": title,
        "evidence": evidence,
        "kind": kind,
        "suggestion": suggestion,
    })
    return fid


def _force_rmtree(p: Any) -> None:
    """先复位只读属性再删，避免沙箱/Windows 只读文件残留。"""
    root = Path(str(p))
    if not root.exists():
        return
    for cur, dirs, files in os.walk(str(root)):
        for nm in files:
            try:
                os.chmod(os.path.join(cur, nm), 0o666)
            except OSError:
                pass
        for nm in dirs:
            try:
                os.chmod(os.path.join(cur, nm), 0o777)
            except OSError:
                pass
    shutil.rmtree(str(root), ignore_errors=True)


class Work(object):
    def __init__(self, persona_id: str) -> None:
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        self.path = Path(tempfile.mkdtemp(prefix=persona_id + "_", dir=str(WORK_ROOT)))

    def __enter__(self) -> Path:
        return self.path

    def __exit__(self, *args: Any) -> bool:
        return False  # 保留现场供人工复核；收口时统一清理


def _mkpng(path: Path, w: int, h: int, dpi: Optional[int] = 300) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if Image is None:
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        return
    im = Image.new("RGB", (w, h), (208, 230, 243))
    if dpi:
        im.save(str(path), dpi=(dpi, dpi))
    else:
        im.save(str(path))


def _mkseed(path: Path, delay: float = 9.5) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS m(id INTEGER PRIMARY KEY, delay REAL);")
        conn.execute("INSERT INTO m(delay) VALUES (?);", (float(delay),))
        conn.commit()
    finally:
        conn.close()


def _mkinpx(path: Path, rows: List[Any], period: Any = "3600") -> Path:
    body = "".join('<timeIntVehVolume timeInt="%s" volume="%s"/>' % (str(ti), str(vol))
                   for ti, vol in rows)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<network><simulation simPeriod="%s"/><vehicleInputs>'
        '<vehicleInput no="1" link="10"><timeIntVehVols>%s</timeIntVehVols></vehicleInput>'
        "</vehicleInputs></network>"
    ) % (str(period), body)
    with open(str(path), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(xml)
    return path


def _utdf(tag: str = "1") -> Dict[str, List[List[str]]]:
    return {
        "LAYOUT.csv": [["INTID", "X", "Y"], [tag, "100", "200"]],
        "LANES.csv": [["INTID", "NBLANES"], [tag, "2"]],
        "VOLUMES.csv": [["INTID", "NBVOL"], [tag, "850"]],
        "TIMING.csv": [["INTID", "CYCLE"], [tag, "110"]],
        "PHASING.csv": [["INTID", "PHASE"], [tag, "2"]],
    }


def _mkdocx(path: Path, page_in: str = "header") -> Path:
    if Document is None:
        raise RuntimeError("python-docx 不可用")
    doc = Document()
    h = doc.add_heading("3.2 信号配时与延误分析", level=1)
    h.paragraph_format.keep_with_next = True
    doc.add_paragraph("2026.12.09 复核完成。")
    doc.add_paragraph("2.5 s 延误下降 35.78%，1.5倍载客率提升，3.0% 的增长率稳定。")
    doc.add_paragraph("图 3-1 走廊延误对比")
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


def _capture(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Tuple[Any, str]:
    """调用并捕获裸异常；返回 (结果, 异常描述或空串)。"""
    try:
        return fn(*args, **kwargs), ""
    except BaseException as exc:  # noqa: BLE001 - 破坏性测试就是要抓裸异常
        return None, "%s: %s" % (type(exc).__name__, str(exc)[:160])


# --------------------------------------------------------------------------- 四软件链路
def _arcgis_step(work: Path, tag: str) -> Dict[str, Any]:
    src = work / ("arc_src_" + tag)
    pub = work / ("arc_pub_" + tag)
    ev = work / ("arc_ev_" + tag)
    _mkpng(src / "fig_map.png", 2400, 1800, 300)      # publication
    _mkpng(src / "preview.png", 800, 600, 96)          # evidence
    _mkpng(src / "banner.png", 9000, 3000, 300)        # aspect 3.0 -> evidence
    r, err = _capture(split_arcgis_exports_v136, str(src), str(pub), str(ev))
    ok = bool(r and r.get("ok")) and not err
    return {
        "ok": ok,
        "error": err,
        "code": (r or {}).get("error_code"),
        "counts": (r or {}).get("counts"),
        "pub_files": sorted(p.name for p in pub.iterdir()) if pub.exists() else [],
        "ev_files": sorted(p.name for p in ev.iterdir()) if ev.exists() else [],
    }


def _transcad_step(work: Path, tag: str) -> Dict[str, Any]:
    tc = {"Boshi Rd. (North)": 0.82, "Xifeng Rd. (North (old))": 0.74, "Ziwu Ave.": 0.65}
    fw = {"boshi_rd": 0.81, "xifeng_rd": 0.75, "ziwu_ave": 0.66}
    r, err = _capture(match_corridors_v136, tc, fw,
                      {"Boshi Rd.": "boshi_rd", "Ziwu Ave.": "ziwu_ave"})
    ok = bool(r and r.get("ok")) and not err
    return {
        "ok": ok,
        "error": err,
        "code": (r or {}).get("error_code"),
        "raw": (r or {}).get("coverage_ratio_raw"),
        "grouped": (r or {}).get("coverage_ratio_grouped"),
        "mae": (r or {}).get("mae"),
        "merge_map": (r or {}).get("merge_map"),
    }


def _vissim_step(work: Path, tag: str) -> Dict[str, Any]:
    base = _mkinpx(work / ("base_" + tag + ".inpx"), [("1 0", 1200.0), ("300 600", 900.0)])
    opt = _mkinpx(work / ("opt_" + tag + ".inpx"), [("1.0 0.0", 1200.0), ("300.0 600.0", 900.0)])
    eq, eq_err = _capture(verify_equal_demand_v136, str(base), str(opt))
    sdir = work / ("seeds_" + tag)
    for i in (1, 2, 3):
        _mkseed(sdir / ("%d.db" % i))
    wd, wd_err = _capture(verify_vissim_seeds_v136, str(sdir), 3)
    ok = bool(eq and eq.get("ok")) and bool(wd and wd.get("ok")) and not (eq_err or wd_err)
    return {
        "ok": ok,
        "error": eq_err or wd_err,
        "demand": (eq or {}).get("code"),
        "seeds": (wd or {}).get("error_code"),
        "seed_ids": (wd or {}).get("valid_seed_ids"),
    }


def _synchro_step(work: Path, tag: str) -> Dict[str, Any]:
    tdir = work / ("utdf_" + tag)
    r, err = _capture(write_utdf_atomic_v136, _utdf(tag), str(tdir))
    tables = sorted(p.name for p in tdir.iterdir() if p.is_file()) if tdir.exists() else []
    rows_ok = True
    if len(tables) == 5:
        for nm in tables:
            with open(str(tdir / nm), encoding="utf-8", newline="") as fh:
                rows_ok = rows_ok and len(list(csv.reader(fh))) >= 1
    ok = bool(r and r.get("ok")) and not err and len(tables) == 5 and rows_ok
    return {
        "ok": ok,
        "error": err,
        "code": (r or {}).get("error_code"),
        "tables": tables,
        "verified": (r or {}).get("tables_verified"),
    }


def _docx_step(work: Path, tag: str, page_in: str = "header") -> Dict[str, Any]:
    p = _mkdocx(work / ("report_" + tag + ".docx"), page_in=page_in)
    r, err = _capture(gate_docx_v136, str(p))
    return {
        "ok": bool(r and r.get("ok")) and not err,
        "error": err,
        "code": (r or {}).get("error_code"),
        "page_loc": (r or {}).get("page_field_location"),
        "issues": [i["kind"] for i in (r or {}).get("issues", [])],
    }


def _four_software(work: Path, tag: str) -> Dict[str, Any]:
    sw = {
        "arcgis": _arcgis_step(work, tag),
        "transcad": _transcad_step(work, tag),
        "vissim": _vissim_step(work, tag),
        "synchro": _synchro_step(work, tag),
    }
    sw["docx"] = _docx_step(work, tag)
    return sw


# --------------------------------------------------------------------------- 破坏性叠加
def _atk_rerun_idempotent(work: Path, tag: str) -> Dict[str, Any]:
    """反复重跑同一目标：第二次必须复用清单、不得重写用户文件。"""
    src = work / ("arc_src_" + tag)
    pub = work / ("arc_pub_" + tag)
    ev = work / ("arc_ev_" + tag)
    (pub / "handnote.txt").write_text("user", encoding="utf-8")
    r, err = _capture(split_arcgis_exports_v136, str(src), str(pub), str(ev))
    survived = (pub / "handnote.txt").exists()
    ledgers = sorted(p.name for p in pub.iterdir() if "atsv_managed" in p.name)
    return {
        "id": "ATK-RERUN",
        "defended": bool(r and r.get("ok") and survived and len(ledgers) == 2 and not err),
        "detail": "重跑 ok={}，用户文件存活={}，清单={}，异常={}".format(
            (r or {}).get("ok"), survived, ledgers, err or "无"),
    }


def _atk_empty_and_blank(work: Path, tag: str) -> Dict[str, Any]:
    """空串 / 纯空白 / None 三类入口在隔离 CWD 中不得落任何文件。"""
    cwd_iso = work / ("cwd_iso_" + tag)
    cwd_iso.mkdir(parents=True, exist_ok=True)
    old = os.getcwd()
    try:
        os.chdir(str(cwd_iso))
        r1, e1 = _capture(split_arcgis_exports_v136, "", str(work / "p"), str(work / "e"))
        r2, e2 = _capture(split_arcgis_exports_v136, "   ", str(work / "p"), str(work / "e"))
        r3, e3 = _capture(split_arcgis_exports_v136, None, str(work / "p"), str(work / "e"))
        r4, e4 = _capture(write_utdf_atomic_v136, _utdf(tag), "")
        r5, e5 = _capture(write_utdf_atomic_v136, _utdf(tag), None)
        left = sorted(p.name for p in cwd_iso.iterdir())
    finally:
        os.chdir(old)
    codes = [(r1 or {}).get("error_code"), (r2 or {}).get("error_code"),
             (r3 or {}).get("error_code"), (r4 or {}).get("error_code"),
             (r5 or {}).get("error_code")]
    expected = ["ATSV-ARC-EMPTY-PATH"] * 3 + ["ATSV-SYN-EMPTY-TARGET"] * 2
    return {
        "id": "ATK-EMPTY-PATH",
        "defended": bool(codes == expected and left == [] and not (e1 or e2 or e3 or e4 or e5)),
        "detail": "错误码={}，CWD 残留={}，裸异常={}".format(
            codes, left, [x for x in (e1, e2, e3, e4, e5) if x] or "无"),
    }


def _atk_ledger_loss(work: Path, tag: str) -> Dict[str, Any]:
    """删双份清单 + 图像降级：陈旧件必须清、用户文件必须留。"""
    src = work / ("arc_src_" + tag)
    pub = work / ("arc_pub_" + tag)
    ev = work / ("arc_ev_" + tag)
    (pub / "week3_report.docx").write_text("user doc", encoding="utf-8")
    for base in (pub, ev):
        for lf in (".atsv_managed_files.json", ".atsv_managed_files.bak.json"):
            lp = base / lf
            if lp.exists():
                lp.unlink()
    _mkpng(src / "fig_map.png", 9000, 3000, 300)
    r, err = _capture(split_arcgis_exports_v136, str(src), str(pub), str(ev))
    stale_gone = not (pub / "fig_map.png").exists()
    user_kept = (pub / "week3_report.docx").exists() and (pub / "handnote.txt").exists() \
        if (pub / "handnote.txt").exists() else (pub / "week3_report.docx").exists()
    removed = (r or {}).get("removed_stale") or []
    return {
        "id": "ATK-LEDGER-LOSS",
        "defended": bool(stale_gone and user_kept and "fig_map.png" in removed and not err),
        "detail": "陈旧件清除={}，removed_stale={}，用户文件存留={}，异常={}".format(
            stale_gone, removed, user_kept, err or "无"),
    }


def _atk_readonly_target(work: Path, tag: str) -> Dict[str, Any]:
    """只读目标目录/文件：不得抛裸异常，且必须给出结构化错误码。"""
    tdir = work / ("utdf_ro_" + tag)
    r0, _ = _capture(write_utdf_atomic_v136, _utdf(tag), str(tdir))
    target = tdir / "TIMING.csv"
    os.chmod(str(target), 0o444)
    r1, e1 = _capture(write_utdf_atomic_v136, _utdf("2"), str(tdir))
    os.chmod(str(target), 0o666)

    # 独立源目录：必须产出 publication 图，才能真正走到 copy2 覆盖只读同名文件这一步
    ro_src = work / ("ro_src_" + tag)
    _mkpng(ro_src / "fig_map.png", 2400, 1800, 300)
    pub = work / ("arc_pub_ro_" + tag)
    pub.mkdir(parents=True, exist_ok=True)
    ro = pub / "fig_map.png"
    ro.write_bytes(b"locked")
    os.chmod(str(ro), 0o444)
    r2, e2 = _capture(split_arcgis_exports_v136, str(ro_src), str(pub),
                      str(work / ("arc_ev_ro_" + tag)))
    vanished = not ro.exists()
    if ro.exists():
        try:
            os.chmod(str(ro), 0o666)
        except OSError:
            pass
    code1 = (r1 or {}).get("error_code")
    detail = ("UTDF 只读 CSV -> code={}, 异常={}；ArcGIS 向只读同名目标 copy2 -> ok={}, code={}, "
              "异常={}；只读文件被清除={}").format(
        code1, e1 or "无", (r2 or {}).get("ok"), (r2 or {}).get("error_code"), e2 or "无", vanished)
    defended = bool(not e1 and not e2 and code1 is not None and not vanished)
    if not defended:
        _q("U03", "S1", "ArcGIS 同步向只读同名目标 copy2 时抛裸 PermissionError，无结构化错误码",
           detail, "kit_defect",
           "copy2 需包 try/except PermissionError 并返回 ATSV-ARC-TARGET-READONLY，"
           "同时把已写成功的文件回滚，避免调用方拿到半截输出")
    return {"id": "ATK-READONLY-TARGET", "defended": defended, "detail": detail}


def _atk_concurrency(work: Path, tag: str) -> Dict[str, Any]:
    """同进程多线程并发写同一 UTDF 目录（12 轮重复采样，竞态需按复现率记账）。

    临时文件名若只含 pid，同一进程内多线程会共用同一 .atsv_tmp_<pid>_<表名>，
    进而互相 os.replace 对方的半截文件。
    """
    rounds = 12
    mixed_rounds = 0
    torn_rounds = 0
    err_rounds = 0
    sample = ""
    first_cols_sample: List[str] = []

    for ridx in range(rounds):
        tdir = work / ("utdf_conc_%s_r%02d" % (tag, ridx))
        barrier = threading.Barrier(4)
        errs: List[str] = []

        def worker(idx: int) -> None:
            try:
                barrier.wait(timeout=10)
            except Exception:
                pass
            _res, err = _capture(write_utdf_atomic_v136, _utdf(str(idx + 1)), str(tdir))
            if err:
                errs.append(err)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        first_col: set = set()
        torn: List[str] = []
        if tdir.exists():
            for nm in ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"):
                p = tdir / nm
                if not p.is_file():
                    torn.append(nm + ":missing")
                    continue
                try:
                    with open(str(p), encoding="utf-8", newline="") as fh:
                        rows = list(csv.reader(fh))
                except Exception as exc:  # noqa: BLE001
                    torn.append("%s:%s" % (nm, type(exc).__name__))
                    continue
                if len(rows) != 2:
                    torn.append("%s:rows=%d" % (nm, len(rows)))
                else:
                    first_col.add(rows[1][0])
        if len(first_col) > 1:
            mixed_rounds += 1
            if len(first_cols_sample) < 2:
                first_cols_sample = sorted(first_col)
        if torn:
            torn_rounds += 1
        if errs:
            err_rounds += 1

    detail = "{0} 轮 × 4 线程并发写同一目标：跨线程混写轮次={1}/{0}，表撕裂轮次={2}，异常轮次={3}；示例首列集合={4}".format(
        rounds, mixed_rounds, torn_rounds, err_rounds, first_cols_sample or "无")
    defended = bool(mixed_rounds == 0 and torn_rounds == 0 and err_rounds == 0)
    if not defended:
        _q("U05", "S2", "同进程多线程并发写同一 UTDF 目录时临时文件互相踩踏",
           detail, "kit_defect",
           "临时文件名需并入线程标识 / uuid4，或改用 tempfile.mkstemp(dir=目标目录)，"
           "否则并发下 5 表会被跨线程内容混合，Synchro 导入出现静默错表")
    return {"id": "ATK-CONCURRENCY", "defended": defended, "detail": detail}


def _atk_nan_inf(work: Path, tag: str) -> Dict[str, Any]:
    """NaN / Inf / 超大数值：不得静默产出非法 JSON 或伪通过。"""
    nan, inf = float("nan"), float("inf")
    r1, e1 = _capture(match_corridors_v136, {"Rd A": nan, "Rd B": 1e308}, {"rd_a": 0.5},
                      {}, 0.80, 0.15, True)
    dumped1 = ""
    if r1 is not None:
        dumped1 = json.dumps(r1, ensure_ascii=False)
    p = _mkinpx(work / ("nan_" + tag + ".inpx"), [("1 0", "nan")])
    r2, e2 = _capture(inspect_inpx_v136, str(p))
    huge = _mkinpx(work / ("huge_" + tag + ".inpx"), [("1 0", 1e308)])
    r3, e3 = _capture(verify_equal_demand_v136, str(huge), str(_mkinpx(
        work / ("huge2_" + tag + ".inpx"), [("1 0", 1e308)])))
    bad_json = ("NaN" in dumped1) or ("Infinity" in dumped1)
    detail = ("TC NaN/Inf -> ok={} mae={} 序列化含 NaN/Infinity={}；"
              "INPX volume='nan' -> code={}, ok={}；1e308 双文件等价 -> ok={}").format(
        (r1 or {}).get("ok"), (r1 or {}).get("mae"), bad_json,
        (r2 or {}).get("error_code"), (r2 or {}).get("ok"), (r3 or {}).get("ok"))
    if bad_json or (r2 or {}).get("ok"):
        _q("U04", "S2", "NaN/Inf 进入业务结果后未被拒绝，且 json.dumps 会输出非法 JSON 字面量",
           detail, "kit_defect",
           "入口应对 float 做 math.isfinite 校验并返回 ATSV-*-NONFINITE；"
           "对外序列化统一 json.dumps(..., allow_nan=False) 以免下游严格解析器崩")
    return {"id": "ATK-NAN-INF", "defended": not (bad_json or (r2 or {}).get("ok") or e1 or e2 or e3),
            "detail": detail}


def _atk_long_path(work: Path, tag: str) -> Dict[str, Any]:
    """超长中文路径（>260 字符）：不得抛裸异常；错误码语义也须可辨（不可把存在当缺失）。"""
    chain = work
    for i in range(20):
        chain = chain / ("超长中文目录段%02d" % i)
    src = chain / "src"
    pub = chain / "pub"
    ev = chain / "ev"
    try:
        os.makedirs("\\\\?\\" + str(src), exist_ok=True)
    except OSError as exc:
        return {"id": "ATK-LONG-PATH", "defended": True, "skipped": True,
                "detail": "宿主拒绝创建超长目录（%s），测试降级为跳过（未真正覆盖）" % type(exc).__name__}
    if Image is None:
        return {"id": "ATK-LONG-PATH", "defended": True, "skipped": True,
                "detail": "Pillow 不可用，降级跳过（未真正覆盖）"}
    Image.new("RGB", (2400, 1800), (200, 220, 240)).save(
        "\\\\?\\" + str(src / "fig_map.png"), dpi=(300, 300))
    r, err = _capture(split_arcgis_exports_v136, str(src), str(pub), str(ev))
    reachable = src.exists()
    code = (r or {}).get("error_code")
    misleading = bool(reachable and code == "ATSV-ARC-SOURCE-MISSING")
    detail = "源/目标路径长度={}；宿主可达性={}；ok={}；code={}；裸异常={}；错误码语义错位={}".format(
        len(str(pub)), reachable, (r or {}).get("ok"), code, err or "无", misleading)
    return {"id": "ATK-LONG-PATH", "defended": bool(err == "" and not misleading),
            "detail": detail}


def _atk_symlink(work: Path, tag: str) -> Dict[str, Any]:
    """软链/目录联接：源与目标经软链互指时不得重复计入或死循环。"""
    real_src = work / ("sym_src_" + tag)
    _mkpng(real_src / "m.png", 2400, 1800, 300)
    link = work / ("sym_link_" + tag)
    try:
        os.symlink(str(real_src), str(link), target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        return {"id": "ATK-SYMLINK", "defended": True, "skipped": True,
                "detail": "宿主无符号链接权限（%s），测试降级为跳过（未真正覆盖）" % type(exc).__name__}
    r, err = _capture(split_arcgis_exports_v136, str(link), str(work / ("sym_pub_" + tag)),
                      str(work / ("sym_ev_" + tag)))
    overlap = paths_overlap_v136(str(real_src), str(link))
    detail = "软链与实体同源判定 overlap={}；经软链读取 ok={} code={} 异常={}".format(
        overlap, (r or {}).get("ok"), (r or {}).get("error_code"), err or "无")
    return {"id": "ATK-SYMLINK", "defended": bool(overlap and not err), "detail": detail}


def _atk_mixed_encoding(work: Path, tag: str) -> Dict[str, Any]:
    """混合编码 CSV（GBK 输入 / UTF-8 输出）：中文不得变成乱码或静默丢字。"""
    tdir = work / ("utdf_enc_" + tag)
    tables = _utdf(tag)
    tables["LAYOUT.csv"] = [["INTID", "路口名称", "X"], ["1", "西沣路与锦业三路口", "100"]]
    r, err = _capture(write_utdf_atomic_v136, tables, str(tdir))
    raw = (tdir / "LAYOUT.csv").read_bytes() if (tdir / "LAYOUT.csv").exists() else b""
    try:
        utf8_ok = "西沣路与锦业三路口" in raw.decode("utf-8")
    except UnicodeDecodeError:
        utf8_ok = False
    try:
        gbk_ok = "西沣路与锦业三路口" in raw.decode("gbk")
    except UnicodeDecodeError:
        gbk_ok = False
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    detail = "写入 ok={} code={}；UTF-8 可读={}；GBK 可读={}；含 BOM={}".format(
        (r or {}).get("ok"), (r or {}).get("error_code"), utf8_ok, gbk_ok, has_bom)
    if utf8_ok and not gbk_ok and not has_bom:
        _q("U06", "S3", "UTDF CSV 无 BOM 且固定 UTF-8，Synchro/Excel 中文列名经 GBK 解码即乱码",
           detail, "interop_risk",
           "对外交付表加 UTF-8 BOM（encoding='utf-8-sig'）或按目标软件要求提供 GBK 变体，"
           "并在返回体声明编码，避免用户用 Excel 直开时中文字段乱码")
    return {"id": "ATK-MIXED-ENCODING", "defended": bool((r or {}).get("ok") and utf8_ok and not err),
            "detail": detail}


def _atk_malformed_xml(work: Path, tag: str) -> Dict[str, Any]:
    """畸形 XML：实体炸弹、外部实体、截断标签、控制字符。"""
    cases = {}
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
        '<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">]>'
        '<network><simulation simPeriod="3600"/><vehicleInputs><vehicleInput no="1">'
        '<timeIntVehVols><timeIntVehVolume timeInt="&lol2;" volume="1"/></timeIntVehVols>'
        "</vehicleInput></vehicleInputs></network>"
    )
    xxe = (
        '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///c:/windows/win.ini">]>'
        '<network><simulation simPeriod="3600"/><vehicleInputs><vehicleInput no="1">'
        '<timeIntVehVols><timeIntVehVolume timeInt="&x;" volume="1"/></timeIntVehVols>'
        "</vehicleInput></vehicleInputs></network>"
    )
    for nm, txt in (("bomb", bomb), ("xxe", xxe), ("trunc", "<network><simulation"),
                    ("ctrl", '<network><simulation simPeriod="3600">\x00\x01</network>')):
        p = work / ("xml_%s_%s.inpx" % (nm, tag))
        with open(str(p), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
        r, err = _capture(inspect_inpx_v136, str(p))
        cases[nm] = {"code": (r or {}).get("error_code"), "bare": err}
    bad = [k for k, v in cases.items() if v["bare"]]
    detail = "；".join("%s->%s%s" % (k, v["code"], (" 裸异常:" + v["bare"]) if v["bare"] else "")
                       for k, v in cases.items())
    if bad:
        _q("U04", "S1", "畸形 XML（实体展开/外部实体）触发裸异常而非结构化错误码",
           detail, "kit_defect", "统一以 ATSV-VIS-INPX-PARSE-ERROR 兜底并禁用 DTD 实体展开")
    return {"id": "ATK-MALFORMED-XML", "defended": not bad, "detail": detail}


def _atk_mcp_frames(work: Path, tag: str) -> Dict[str, Any]:
    """MCP 畸形帧：非 JSON、空串、数组批、NaN、未声明键、超深嵌套。"""
    mcp = ATSVMCPServerV136()
    frames = {
        "garbage": "{not json",
        "empty": "",
        "array": json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, 5, "x"]),
        "nan": '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"vissim_verify_seeds",'
               '"arguments":{"results_dir":"x","expected_seeds":NaN}}}',
        "deep": json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                            "params": {"name": "docx_quality_gate",
                                       "arguments": {"docx_path": "n" * 5000}}}),
        "extra": json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": "vissim_verify_seeds",
                                        "arguments": {"results_dir": str(work), "typo": 1}}}),
    }
    out = {}
    bare: List[str] = []
    for nm, raw in frames.items():
        try:
            parsed = json.loads(mcp.handle_json(raw))
            if isinstance(parsed, list):
                codes = [((x or {}).get("error") or {}).get("code") for x in parsed]
            else:
                codes = ((parsed or {}).get("error") or {}).get("code")
            if isinstance(parsed, dict) and parsed.get("result"):
                codes = "result"
            out[nm] = codes
        except BaseException as exc:  # noqa: BLE001
            out[nm] = type(exc).__name__
            bare.append(nm)
    detail = "帧响应={}；裸异常={}".format(out, bare or "无")
    if bare:
        _q("U04", "S1", "MCP 畸形帧（尤其 NaN 载荷）导致服务端抛裸异常而非 JSON-RPC 错误",
           detail, "kit_defect", "handle_json 外层加 BaseException 兜底并统一回 -32700/-32602")
    return {"id": "ATK-MCP-FRAMES", "defended": not bare, "detail": detail}


def _atk_stale_and_scale(work: Path, tag: str) -> Dict[str, Any]:
    """陈旧件 + 规模：50 张图分批降级，验证每次只剩当轮清单、无累积泄漏。"""
    src = work / ("scale_src_" + tag)
    pub = work / ("scale_pub_" + tag)
    ev = work / ("scale_ev_" + tag)
    for i in range(50):
        _mkpng(src / ("fig_%02d.png" % i), 2400, 1800, 300)
    r1, e1 = _capture(split_arcgis_exports_v136, str(src), str(pub), str(ev))
    n1 = len([p for p in pub.iterdir() if p.suffix.lower() == ".png"]) if pub.exists() else 0
    for i in range(0, 50, 2):
        (src / ("fig_%02d.png" % i)).unlink()
    r2, e2 = _capture(split_arcgis_exports_v136, str(src), str(pub), str(ev))
    n2 = len([p for p in pub.iterdir() if p.suffix.lower() == ".png"]) if pub.exists() else 0
    removed = len((r2 or {}).get("removed_stale") or [])
    detail = "首轮 pub={} 张；删 25 张源图后 pub={} 张，removed_stale={} 条；异常={}".format(
        n1, n2, removed, (e1 or e2) or "无")
    return {"id": "ATK-STALE-SCALE", "defended": bool(n1 == 50 and n2 == 25 and removed == 25 and not (e1 or e2)),
            "detail": detail}


def _atk_ps1_ascii(work: Path, tag: str) -> Dict[str, Any]:
    """脚本目录 ASCII 门禁：只放 .ps1 的目录不得因漏扫而伪装成通过。"""
    d = work / ("scripts_" + tag)
    d.mkdir(parents=True, exist_ok=True)
    (d / "run.ps1").write_text("# 中文注释\n", encoding="utf-8")
    r1, err = _capture(scan_shell_ascii_v136, str(d))
    (d / "ok.cmd").write_text("@echo off\r\n", encoding="ascii")
    r2, _ = _capture(scan_shell_ascii_v136, str(d))
    detail = "仅 .ps1 -> ok={} total={}；补 1 个干净 .cmd 后 -> ok={} violations={}".format(
        (r1 or {}).get("ok"), (r1 or {}).get("scanned_total"), (r2 or {}).get("ok"),
        len((r2 or {}).get("violations") or []))
    # 夹具自清：故意投毒的非 ASCII 脚本不得留在仓库内污染后续门禁
    for nm in ("run.ps1", "ok.cmd"):
        try:
            (d / nm).unlink()
        except OSError:
            pass
    try:
        d.rmdir()
    except OSError:
        pass
    return {"id": "ATK-ASCII-GATE", "defended": bool(r1 and not r1.get("ok") and r2 and not r2.get("ok") and not err),
            "detail": detail}


# --------------------------------------------------------------------------- 六名用户
def _persona_1(work: Path) -> Dict[str, Any]:
    """U01 规范学生：走标准流程，叠加幂等重跑与交付件门禁。"""
    sw = _four_software(work, "u01")
    atks = [_atk_rerun_idempotent(work, "u01"), _atk_ps1_ascii(work, "u01")]
    return {"software": sw, "attacks": atks}


def _persona_2(work: Path) -> Dict[str, Any]:
    """U02 粗心新手：空串/None 路径、目录冒充 docx、缺表 UTDF、扩展名大小写。"""
    sw = _four_software(work, "u02")
    atks = [_atk_empty_and_blank(work, "u02")]
    d = work / "novice.docx"
    d.mkdir()
    r_docx, e_docx = _capture(gate_docx_v136, str(d))
    trunc = work / "novice_trunc.docx"
    with zipfile.ZipFile(str(trunc), "w") as zf:
        zf.writestr("dummy.txt", "x")
    r_trunc, e_trunc = _capture(gate_docx_v136, str(trunc))
    partial = _utdf("1")
    partial.pop("PHASING.csv")
    r_utdf, e_utdf = _capture(write_utdf_atomic_v136, partial, str(work / "utdf_missing"))
    upper = work / "UPPER.PNG"
    _mkpng(upper, 2400, 1800, 300)
    atks.append({
        "id": "ATK-NOVICE-INPUTS",
        "defended": bool((r_docx or {}).get("error_code") == "ATSV-DOCX-INVALID-OOXML"
                         and (r_trunc or {}).get("error_code") == "ATSV-DOCX-INVALID-OOXML"
                         and (r_utdf or {}).get("error_code") == "ATSV-SYN-MISSING-TABLES"
                         and not (e_docx or e_trunc or e_utdf)),
        "detail": "目录冒充 docx={}；截断 zip={}；缺 PHASING={}；裸异常={}".format(
            (r_docx or {}).get("error_code"), (r_trunc or {}).get("error_code"),
            (r_utdf or {}).get("error_code"), [x for x in (e_docx, e_trunc, e_utdf) if x] or "无"),
    })
    return {"software": sw, "attacks": atks}


def _persona_3(work: Path) -> Dict[str, Any]:
    """U03 跨目录中断恢复者：清单丢失、只读目标、超长中文路径。"""
    sw = _four_software(work, "u03")
    atks = [_atk_ledger_loss(work, "u03"), _atk_readonly_target(work, "u03"),
            _atk_long_path(work, "u03")]
    return {"software": sw, "attacks": atks}


def _persona_4(work: Path) -> Dict[str, Any]:
    """U04 恶意输入攻击者：畸形 XML、MCP 畸形帧、NaN/Inf、软链。"""
    sw = _four_software(work, "u04")
    atks = [_atk_malformed_xml(work, "u04"), _atk_mcp_frames(work, "u04"),
            _atk_nan_inf(work, "u04"), _atk_symlink(work, "u04")]
    return {"software": sw, "attacks": atks}


def _persona_5(work: Path) -> Dict[str, Any]:
    """U05 反复重跑覆盖者：并发锁竞争 + 规模陈旧件 + 幂等。"""
    sw = _four_software(work, "u05")
    atks = [_atk_concurrency(work, "u05"), _atk_stale_and_scale(work, "u05"),
            _atk_rerun_idempotent(work, "u05")]
    return {"software": sw, "attacks": atks}


def _persona_6(work: Path) -> Dict[str, Any]:
    """U06 四软件闭环高阶用户：真实 24 走廊 + 混合编码 + 页眉页码 + 双清单。"""
    sw = _four_software(work, "u06")
    atks = [_atk_mixed_encoding(work, "u06")]
    # 真实 24 走廊（道路级 V/C）与合成 FW 侧，验证 raw/grouped 双口径与诚实披露
    real, err = _capture(match_corridors_v136,
                         {"Xifeng Rd. (North (old))": 0.74, "Boshi Rd. (North)": 0.82,
                          "Ziwu Ave.": 0.65, "Missing Rd.": 0.5},
                         {"xifeng_rd": 0.75, "boshi_rd": 0.81, "ziwu_ave": 0.66},
                         {"Boshi Rd.": "boshi_rd", "Ziwu Ave.": "ziwu_ave"}, 0.80, 0.15, False)
    atks.append({
        "id": "ATK-CLOSED-LOOP-REAL",
        "defended": bool(real and real.get("raw_corridor_count") == 4
                         and real.get("corridor_coverage_ok") is False
                         and real.get("disclosure") and not err),
        "detail": "4 走廊(3 命中/1 缺失) raw={} grouped={} 门禁={} 披露={}".format(
            (real or {}).get("coverage_ratio_raw"), (real or {}).get("coverage_ratio_grouped"),
            (real or {}).get("corridor_coverage_ok"), bool((real or {}).get("disclosure"))),
    })
    atks.append({
        "id": "ATK-NESTED-NAME",
        "defended": clean_corridor_key_v136("Xifeng Rd. (North (old))") == "xifeng_rd"
                    and clean_corridor_key_v136("Xifeng Rd. （北段（旧））") == "xifeng_rd",
        "detail": "嵌套半角/全角括号均归一为 xifeng_rd",
    })
    return {"software": sw, "attacks": atks}


PERSONAS: List[Any] = [
    ("U01", "U01_规范学生", _persona_1),
    ("U02", "U02_粗心新手", _persona_2),
    ("U03", "U03_跨目录中断恢复者", _persona_3),
    ("U04", "U04_恶意输入攻击者", _persona_4),
    ("U05", "U05_反复重跑覆盖者", _persona_5),
    ("U06", "U06_四软件闭环高阶用户", _persona_6),
]
SW_KEYS = ("arcgis", "transcad", "vissim", "synchro")


def _post_snapshot() -> Dict[str, Any]:
    """后置全仓指纹核验：既有文件 modified/deleted 必须为 0。"""
    sys.path.insert(0, str(ROOT))
    from core.workspace_isolation_guard_v132 import (  # noqa: WPS433
        diff_workspace_snapshots,
        snapshot_directory_hashes,
    )

    pre_path = ROOT / "_v136_pre_snapshot.json"
    pre = json.loads(pre_path.read_text(encoding="utf-8"))
    post = snapshot_directory_hashes(ROOT, exclude_prefixes=("output/", "_v136_kit_unzip/"))
    diff = diff_workspace_snapshots(pre, post)
    v136_added = [a for a in diff["added"] if "_v136" in a]
    other_added = [a for a in diff["added"] if "_v136" not in a]
    diff["added_v136"] = len(v136_added)
    diff["added_other"] = other_added
    diff["baseline_files"] = len(pre)
    diff["post_files"] = len(post)
    return diff


def main() -> int:
    results: List[Dict[str, Any]] = []
    _force_rmtree(WORK_ROOT)  # 清掉上一轮现场，避免残留夹具干扰门禁
    for pid, label, fn in PERSONAS:
        with Work(pid) as work:
            t0 = time.time()
            try:
                payload = fn(work)
                crash = ""
            except BaseException:  # noqa: BLE001 - 单个用户崩不得拖垮整轮
                payload = {"software": {}, "attacks": []}
                crash = traceback.format_exc()
                _q(pid, "S1", "该用户画像下出现未捕获异常导致整轮中断",
                   crash.splitlines()[-1][:200], "harness_or_kit",
                   "先复现最小用例再判归属，勿直接计入套件缺陷")
            sw = payload["software"]
            sw_pass = sum(1 for k in SW_KEYS if (sw.get(k) or {}).get("ok"))
            atks = payload["attacks"]
            atk_pass = sum(1 for a in atks if a["defended"])
            atk_skipped = sum(1 for a in atks if a.get("skipped"))
            results.append({
                "persona_id": pid,
                "persona": label,
                "dir": str(work),
                "elapsed_s": round(time.time() - t0, 2),
                "software": sw,
                "software_passed": sw_pass,
                "software_total": len(SW_KEYS),
                "attacks": atks,
                "attacks_defended": atk_pass,
                "attacks_skipped": atk_skipped,
                "attacks_total": len(atks),
                "crash": crash.splitlines()[-6:] if crash else [],
                "ok": bool(sw_pass == len(SW_KEYS) and not crash),
            })
            print("[{}] {:<26s} 软件 {}/{}  攻击 {}/{}  {:.1f}s".format(
                "PASS" if results[-1]["ok"] else "FAIL", label, sw_pass, len(SW_KEYS),
                atk_pass, len(atks), results[-1]["elapsed_s"]))

    sw_runs = sum(r["software_passed"] for r in results)
    users_passed = sum(1 for r in results if r["ok"])
    post = _post_snapshot()

    payload = {
        "schema_version": "1.36",
        "layer": "manual_persona_isolation",
        "ok": bool(users_passed == 6 and sw_runs == 24),
        "users_passed": users_passed,
        "software_runs_passed": sw_runs,
        "software_runs_total": 24,
        "attacks_total": sum(r["attacks_total"] for r in results),
        "attacks_defended": sum(r["attacks_defended"] for r in results),
        "attacks_skipped": sum(r.get("attacks_skipped", 0) for r in results),
        "attacks_failed": sum(r["attacks_total"] - r["attacks_defended"] for r in results),
        "personas": results,
        "new_findings": FINDINGS,
        "post_snapshot": post,
        "generated_by": "scripts/atsv_six_persona_manual_uat_v136.py",
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "v136_6user_manual_findings.json"
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    post_out = OUT_DIR / "_v136_post_uat_snapshot.json"
    with post_out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(post, ensure_ascii=False, indent=2) + "\n")

    print("\n用户通过 {}/6，软件流程 {}/24，攻击项 {}/{}，新发现 {} 条".format(
        users_passed, sw_runs, payload["attacks_defended"], payload["attacks_total"], len(FINDINGS)))
    print("后置指纹：modified={} deleted={} added_v136={} added_other={}".format(
        len(post["modified"]), len(post["deleted"]), post["added_v136"], len(post["added_other"])))
    for f in FINDINGS:
        print("  {} [{}] {} -> {}".format(f["id"], f["severity"], f["title"], f["kind"]))
    print("written:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
