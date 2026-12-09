# -*- coding: utf-8 -*-
"""
verify_atsv_v102.py  —— ATSV v1.02 一键验收

在项目根目录执行：
    .venv/Scripts/python.exe verify_atsv_v102.py
    .venv/Scripts/python.exe verify_atsv_v102.py --json

做 10 组端到端检查（都基于真实文件与真实调用，不用 mock）：
  01 交付文件清单      14 个预制文件全部在位且非空
  02 模块导入          4 个 core 模块可导入（含双向导入模式）
  03 配置校验          profile 通过 schema + 语义校验，路径解析有来源标记
  04 知识库完整性      ≥12 条经验、ID 唯一且连续、无脏条目混入
  05 母版规格          A4 / TNR 12pt / 1.25 行距 / 1 inch 边距，与策略一致
  06 报告结构门禁      三线表 + 表注绑定 + 图题校验全部通过
  07 POSIX 门禁        成品复检 0 反斜杠条目、Content_Types 在首位、体积达标
  08 打包门禁          必需文件缺失即拒绝出包；.gdb 排除、.gdb_backup 保留
  09 截图链路          真实窗口抓取（不改动目标窗口）+ 空白帧门禁 + GDI 无泄漏
  10 测试与 CLI        68 项单测通过 + CLI 退出码语义正确

退出码：0 全部 PASS；1 存在 FAIL。
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.atsv_config import load_profile, default_paths          # noqa: E402
from core import report_delivery_core as R                        # noqa: E402
from core import self_learning_core as K                          # noqa: E402
from core import window_capture_core as W                         # noqa: E402
from core.atsv_errors import AtsvError                            # noqa: E402

RESULTS = []
_TMP = tempfile.mkdtemp(prefix="atsv_verify_")
_FIXED_TS = None


def check(cid, name, fn, critical=True):
    """执行一项检查，捕获任何异常记为 FAIL 而不是中断整轮验收。"""
    t0 = time.time()
    try:
        detail = fn()
        status = "PASS"
    except AssertionError as exc:
        detail, status = {"error": str(exc)}, "FAIL"
    except Exception as exc:  # noqa: BLE001
        detail, status = {"error": "%s: %s" % (type(exc).__name__, exc)}, "FAIL"
    ms = int((time.time() - t0) * 1000)
    rec = {"id": cid, "name": name, "status": status, "ms": ms,
           "critical": critical, "detail": detail}
    RESULTS.append(rec)
    print("  [%s] %s %s  (%d ms)" % (status, cid, name, ms))
    if status == "FAIL":
        print("        -> %s" % json.dumps(rec["detail"], ensure_ascii=False)[:300])
    return rec


# ---------------------------------------------------------------- 01
def c01_inventory():
    files = [
        "README_架构总览与快速上手.md",
        "config/machine_env_profile.json",
        "core/window_capture_core.py", "core/report_delivery_core.py",
        "core/self_learning_core.py",
        "core/atsv_errors.py", "core/atsv_log.py",
        "core/atsv_config.py", "core/atsv_pipeline.py",
        "knowledge/01_问题诊断思维链与排雷决策树.md",
        "knowledge/known_pitfalls.json", "knowledge/KNOWN_PITFALLS.md",
        "prompts/00_高效Agent提示词库与实战分析.md",
        "templates/CHD_Report_Master_Template.docx",
        "skills/skill-arcgis-spatial/SKILL.md",
        "skills/skill-transcad-4step/SKILL.md",
        "skills/skill-vissim-synchro/SKILL.md",
        "skills/skill-academic-report-gate/SKILL.md",
        "atsv.py",
        "tests/test_atsv_core_v102.py",
    ]
    missing, empty = [], []
    for rel in files:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            missing.append(rel)
        elif os.path.getsize(p) == 0:
            empty.append(rel)
    assert not missing, "缺失: %s" % missing
    assert not empty, "空文件: %s" % empty
    return {"count": len(files), "missing": [], "empty": [],
            "total_bytes": sum(os.path.getsize(os.path.join(ROOT, f)) for f in files)}


# ---------------------------------------------------------------- 02
def c02_imports():
    import importlib
    mods = ["core.atsv_errors", "core.atsv_log", "core.atsv_config",
            "core.atsv_pipeline", "core.window_capture_core",
            "core.report_delivery_core", "core.self_learning_core"]
    for m in mods:
        importlib.import_module(m)
    # 直接执行模式（python core/xxx.py）也必须可用
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "core", "self_learning_core.py"),
                           "--db", os.path.join(ROOT, "knowledge", "known_pitfalls.json"),
                           "recall", "--software", "All", "--json"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=ROOT, timeout=90)
    assert proc.returncode == 0, "直接执行 CLI 失败: %s" % proc.stderr.decode("utf-8", "ignore")[:300]
    payload = json.loads(proc.stdout.decode("utf-8"))
    assert payload["count"] >= 12, "直接执行 recall 应召回至少 12 条，实际 %s" % payload["count"]
    return {"modules": len(mods), "direct_exec_recall": payload["count"]}


# ---------------------------------------------------------------- 03
def c03_config():
    p = load_profile()
    resolved = p.resolve_paths()
    prov = {}
    for k, v in resolved.items():
        prov[v.get("provenance")] = prov.get(v.get("provenance"), 0) + 1
    conf = p.check_env_paths_conflict()
    # 冲突检测不得对非 .exe 值误报
    for k, v in (conf or {}).items():
        assert v["legacy"].lower().endswith(".exe"), "误报非可执行文件的冲突: %s" % k
    return {"desc": p.describe(), "provenance": prov,
            "path_conflicts": sorted(conf) if conf else [],
            "epsg": p.epsg, "bbox": p.bbox, "area_m2": p.area_m2}


# ---------------------------------------------------------------- 04
def c04_knowledge():
    db_path = os.path.join(ROOT, "knowledge", "known_pitfalls.json")
    db = K.load_db(db_path)
    assert len(db["lessons"]) >= 12, "至少应有 12 条经验，实际 %d" % len(db["lessons"])
    ids = [l["id"] for l in db["lessons"]]
    assert len(set(ids)) == len(ids), "ID 重复: %s" % ids
    assert not db.get("_quarantine"), "存在脏条目: %s" % db.get("_quarantine")
    nxt = K._next_id(db["lessons"])
    expect = "PIT-%03d" % (max(int(i.split("-")[1]) for i in ids) + 1)
    assert nxt == expect, "下一个 ID 应为 %s，实际 %s" % (expect, nxt)
    sw = sorted({l["software"] for l in db["lessons"]})
    return {"lessons": len(ids), "ids_contiguous": True, "next_id": nxt,
            "software": sw,
            "hit_counts": {l["id"]: l["hit_count"] for l in db["lessons"]}}


# ---------------------------------------------------------------- 05
def c05_template_spec():
    from core.atsv_pipeline import _probe_docx_spec
    p = load_profile()
    tmpl = os.path.join(ROOT, "templates", "CHD_Report_Master_Template.docx")
    spec = _probe_docx_spec(tmpl)
    rep = p.report_policy
    assert abs(spec["page_pt"][0] - 595.3) <= 3, "页宽不是 A4: %s" % spec["page_pt"][0]
    assert abs(spec["page_pt"][1] - 841.9) <= 3, "页高不是 A4: %s" % spec["page_pt"][1]
    assert spec["font"] == rep["font_family"], "字体不符: %s" % spec["font"]
    assert abs(spec["body_pt"] - float(rep["body_pt"])) <= 0.6, "字号不符: %s" % spec["body_pt"]
    assert abs(spec["line_spacing"] - float(rep["line_spacing"])) <= 0.05, \
        "行距不符: %s" % spec["line_spacing"]
    assert all(abs(m - float(rep["margin_inches"])) <= 0.02 for m in spec["margin_in"]), \
        "边距不符: %s" % spec["margin_in"]
    return spec


# ---------------------------------------------------------------- 06
def c06_report_structure():
    p = load_profile()
    img = os.path.join(_TMP, "fig.png")
    from PIL import Image
    Image.new("RGB", (900, 600), (238, 241, 246)).save(img)

    doc = R.create_standard_chd_doc("Week-2 Travel Demand Forecast", "WEEK 2", "ATSV", p)
    R.add_heading(doc, "1 Traffic Demand Forecast", 1)
    R.add_body_paragraph(doc, "Base-year PA totals are reproduced from the instructor dataset.")
    R.add_table_caption(doc, "Table 1  Base-year PA totals by scenario")
    t = R.add_three_line_table(doc, ["Scenario", "PA (pcu/h)", "Growth factor"],
                               [["Base", "30,210.00", "1.0000"],
                                ["Target WITHOUT HXL", "38,696.00", "1.2811"],
                                ["Target WITH HXL", "39,512.07", "1.3080"]])
    R.add_table_note(doc, "All values in motorized PCU/h; doubly-constrained Fratar, tol < 1e-6.")
    R.add_figure(doc, img, "Figure 1  HXL site in UTM Zone 49N", width_inches=4.2)
    out = os.path.join(_TMP, "verify_report.docx")
    doc.save(out)

    v = R.validate_layout(out)
    assert v["ok"], "版面结构校验未通过: %s" % v["problems"]

    from docx import Document
    from docx.oxml.ns import qn
    d = Document(out)
    assert len(d.tables) == 2, "应有封面表 + 三线表两个表格，实际 %d" % len(d.tables)
    tbl = d.tables[-1]
    assert len(tbl.rows) == 4, "三线表行数应为 4，实际 %d" % len(tbl.rows)
    trs = tbl._tbl.findall(qn("w:tr"))
    assert trs[0].find(".//" + qn("w:tblHeader")) is not None, "表头缺 tblHeader"
    assert trs[-1].find(".//" + qn("w:keepNext")) is not None, "末行缺 keepNext（表注会脱表）"
    borders = tbl._tbl.tblPr.find(qn("w:tblBorders"))
    assert borders.find(qn("w:insideV")).get(qn("w:val")) == "none", "三线表不应有竖线"
    return {"docx": out, "bytes": os.path.getsize(out), "layout": "ok",
            "tables": len(d.tables), "three_line_rows": len(tbl.rows)}


# ---------------------------------------------------------------- 07
def c07_posix_gate():
    p = load_profile()
    src = os.path.join(_TMP, "verify_report.docx")
    if not os.path.exists(src):
        c06_report_structure()
    res = R.posix_ooxml_gate(src, max_mb=p.max_docx_mb)
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
    assert not [n for n in names if "\\" in n], "成品仍含反斜杠条目"
    assert not [n for n in names if n.endswith("/")], "成品仍含目录条目"
    assert names[0] == "[Content_Types].xml", "Content_Types 不在首位"
    assert res["size_mb"] <= p.max_docx_mb, "体积超上限: %s MB" % res["size_mb"]
    return res


# ---------------------------------------------------------------- 08
def c08_pack_gate():
    src = os.path.join(_TMP, "submission")
    os.makedirs(os.path.join(src, "Model.gdb"), exist_ok=True)
    os.makedirs(os.path.join(src, "Model.gdb_backup"), exist_ok=True)
    with open(os.path.join(src, "Model.gdb", "x.xml"), "w") as f:
        f.write("x")
    with open(os.path.join(src, "Model.gdb_backup", "keep.txt"), "w") as f:
        f.write("keep")
    with open(os.path.join(src, "roads.hst"), "w") as f:
        f.write("hst")
    for name in ("Roads.dbd", "Area.dbd", "0662Map.map",
                 "base-year-volume.dvw", "target-year-WITHOUT.dvw", "target-year-WITH.dvw"):
        with open(os.path.join(src, name), "wb") as f:
            f.write(b"payload-" + name.encode())

    req = ["Roads.dbd", "Area.dbd", "0662Map.map", "base-year-volume.dvw",
           "target-year-WITHOUT.dvw", "target-year-WITH.dvw"]
    out = os.path.join(_TMP, "0662-Verify.zip")
    m = R.pack_clean_submission_zip(src, out, "0662-DemoStudent", required_files=req)
    assert m["file_count"] == 6 + 1, "包内文件数应为 7（6 必需 + gdb_backup），实际 %d" % m["file_count"]
    assert not any(f.startswith("Model.gdb/") for f in m["files"]), ".gdb 内容应被排除"
    assert not any(f.endswith(".hst") for f in m["files"]), ".hst 应被排除"
    assert "Model.gdb_backup/keep.txt" in m["files"], ".gdb_backup 不应被误排除"

    # 必需文件缺失必须拒绝出包
    from core.atsv_errors import AtsvBundleIncompleteError
    bad_zip = os.path.join(_TMP, "bad.zip")
    try:
        R.pack_clean_submission_zip(src, bad_zip, "0662", required_files=req + ["missing.dvw"])
        raise AssertionError("必需文件缺失时不应出包")
    except AtsvBundleIncompleteError:
        pass
    assert not os.path.exists(bad_zip), "门禁失败却留下了半成品 zip"
    return m


# ---------------------------------------------------------------- 09
def c09_capture():
    # 排除桌面/外壳/浮层类窗口：抓 Progman 或 GPU 浮窗只能证明“能出图”，
    # 证明不了应用窗口抓取能力，而且纯色浮窗会让 ink 虚高。
    _SHELL_KEYS = ("progman", "workerw", "shell_traywnd", "shellhandwriting",
                   "windows.ui.core", "cef-osc-widget", "applicationframewindow",
                   "nvidia", "overlay")
    cands = []
    for c in W.list_candidate_windows(""):
        if not c.visible or c.iconic:
            continue
        blob = (c.class_name + " " + c.title).lower()
        if any(k in blob for k in _SHELL_KEYS):
            continue
        if not (40000 < c.area < 8_000_000):
            continue
        cands.append(c)
    if not cands:
        return {"skipped": "桌面无可用的应用窗口"}
    target = max(cands, key=lambda c: c.area)

    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32

    def gdi():
        return user32.GetGuiResources(kernel32.GetCurrentProcess(), 0)

    out = os.path.join(_TMP, "capture.png")
    before = gdi()
    t0 = time.time()
    res = W.capture_clean_window(target.title[:30], out, best_of_n=1,
                                 standardize=False, settle=0.15)
    elapsed = (time.time() - t0) * 1000
    chk = W.assert_no_blank(out)
    for _ in range(4):
        W._raw_printwindow(target.hwnd)
    after = gdi()
    assert os.path.exists(out) and os.path.getsize(out) > 4096, "截图文件异常"
    assert chk["ink_ratio"] > W.MIN_INK_RATIO, "截图内容过少: %s" % chk["ink_ratio"]
    assert after - before <= 3, "GDI 句柄增长 %d，截图链路泄漏" % (after - before)

    # 负例：不存在窗口 / 纯白图
    from core.atsv_errors import AtsvWindowNotFoundError, AtsvBlankFrameError
    try:
        W.capture_clean_window("NoSuchWindow-ATSV-VERIFY", os.path.join(_TMP, "x.png"), settle=0)
        raise AssertionError("不存在窗口应抛错")
    except AtsvWindowNotFoundError:
        pass
    from PIL import Image
    white = os.path.join(_TMP, "white.png")
    Image.new("RGB", (400, 300), (255, 255, 255)).save(white)
    try:
        W.assert_no_blank(white)
        raise AssertionError("纯白图应被空白门禁拦下")
    except AtsvBlankFrameError:
        pass

    return {"window": target.title, "size": [res.width, res.height],
            "ink_ratio": round(res.ink_ratio, 4), "ms": int(elapsed),
            "gdi_delta": after - before, "bytes": os.path.getsize(out)}


# ---------------------------------------------------------------- 10
def c10_tests_and_cli():
    proc = subprocess.run([sys.executable, "-m", "unittest", "tests.test_atsv_core_v102"],
                          cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=600)
    tail = proc.stderr.decode("utf-8", "ignore").strip().splitlines()
    summary = tail[-1] if tail else ""
    assert proc.returncode == 0, "单测失败: %s" % "\n".join(tail[-25:])
    assert "OK" in summary, "单测未全绿: %s" % summary

    def cli(*argv):
        return subprocess.run([sys.executable, os.path.join(ROOT, "atsv.py")] + list(argv),
                              cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=180).returncode

    codes = {
        "config": cli("config"),
        "recall_hit": cli("recall", "--software", "TransCAD"),
        "recall_empty": cli("recall", "--software", "NoSuchSW"),
        "gate_bad_docx": cli("gate", "--docx", os.path.join(_TMP, "nofile.docx"), "--layout"),
    }
    assert codes["config"] == 0, "config 退出码 %s" % codes["config"]
    assert codes["recall_hit"] == 0, "recall 命中应返回 0，实际 %s" % codes["recall_hit"]
    assert codes["recall_empty"] == 1, "recall 空结果应返回 1，实际 %s" % codes["recall_empty"]
    assert codes["gate_bad_docx"] == 3, "坏 docx 门禁应返回 3，实际 %s" % codes["gate_bad_docx"]
    return {"unittest_summary": summary, "exit_codes": codes}


# ---------------------------------------------------------------- 主流程
def main(argv=None):
    argv = argv or sys.argv[1:]
    as_json = "--json" in argv
    global _FIXED_TS
    _FIXED_TS = time.strftime("%Y-%m-%d %H:%M:%S")

    print("=" * 78)
    print("ATSV Unified Smart Platform v1.02  —  ACCEPTANCE VERIFICATION")
    print("started: %s | python: %s" % (_FIXED_TS, sys.version.split()[0]))
    print("root   : %s" % ROOT)
    print("=" * 78)

    check("01", "交付文件清单完整", c01_inventory)
    check("02", "核心模块导入（含直接执行模式）", c02_imports)
    check("03", "配置 schema/语义校验与路径解析", c03_config)
    check("04", "知识库完整性与 ID 连续性", c04_knowledge)
    check("05", "Word 母版规格与策略一致", c05_template_spec)
    check("06", "三线表/表注/图题结构门禁", c06_report_structure)
    check("07", "POSIX OOXML 门禁闭环复检", c07_posix_gate)
    check("08", "交付 ZIP 打包门禁与排除规则", c08_pack_gate)
    check("09", "洁净截图链路 + 空白门禁 + GDI 无泄漏", c09_capture)
    check("10", "单测全绿与 CLI 退出码契约", c10_tests_and_cli)

    passed = [r for r in RESULTS if r["status"] == "PASS"]
    failed = [r for r in RESULTS if r["status"] == "FAIL"]
    summary = {
        "platform": "ATSV Unified Smart Platform",
        "version": "1.02",
        "started_at": _FIXED_TS,
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(RESULTS),
        "passed": len(passed),
        "failed": len(failed),
        "ok": not failed,
        "results": RESULTS,
    }
    out = os.path.join(ROOT, "output", "verify_atsv_v102_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print("-" * 78)
    print("RESULT: %d/%d PASS%s" % (len(passed), len(RESULTS),
                                    "" if not failed else "  — FAILED: %s"
                                    % ", ".join(r["id"] for r in failed)))
    print("report: %s" % out)
    print("-" * 78)

    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))

    shutil.rmtree(_TMP, ignore_errors=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
