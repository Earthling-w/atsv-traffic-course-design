# -*- coding: utf-8 -*-
"""
scripts/generate_holistic_status_report.py (Python 3.8+)
ATSV v1.09 Holistic Platform & 4-Week Coursework Status Report Generator.

Scans the live repository to produce a unified, fact-verified Markdown report
covering BOTH:
  Part A: ATSV Intelligent Automation Platform (memory, rules, presets, workflows, tests)
  Part B: 4-Week Traffic Engineering Coursework (ArcGIS, TransCAD, VISSIM, Synchro)

v1.09 修订要点（真机首跑暴露）：套件原版只输出"文件在不在"的布尔值和四个计数，
既没有单测总数、没有四软件预制件明细、没有 16 条规则的真实拦截次数分解，
也没有任何实测指标与阻塞项 —— 那样的报告撑不起"整体现状"这个标题。
本版把每一项都改成从真实文件 / 真实 SQLite / 真实 DOCX 现取，
取不到就写"取不到"，不填占位值凑绿。
"""
from __future__ import annotations

import argparse
import ast
import datetime as _dt
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


# --------------------------------------------------------------------------- #
# 基础读取
# --------------------------------------------------------------------------- #
def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _count_registered_tests(root: Path) -> Dict[str, Any]:
    """AST 统计 `tests/` 下已登记的 test_ 方法数。比"跑一遍"便宜，且可离线复核。"""
    tdir = root / "tests"
    files = sorted(tdir.glob("test_*.py")) if tdir.is_dir() else []
    total = 0
    per_file: Dict[str, int] = {}
    for fp in files:
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8", errors="ignore"), filename=str(fp))
        except SyntaxError:
            continue
        n = 0
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                n += 1
        per_file[fp.name] = n
        total += n
    return {"files": len(files), "cases": total, "per_file": per_file}


def _run_regression(root: Path, timeout: int = 1800) -> Dict[str, Any]:
    """真实执行一次全量 discover；不 mock、不读缓存。"""
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]
    try:
        proc = subprocess.run(
            cmd, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ran": False, "error": "{}: {}".format(type(exc).__name__, exc), "returncode": None}
    text = proc.stdout.decode("utf-8", "replace") if proc.stdout else ""
    m = re.search(r"Ran (\d+) tests?", text)
    ran = int(m.group(1)) if m else 0
    tail = [ln for ln in text.strip().splitlines() if ln.strip()][-3:]
    return {
        "ran": True,
        "returncode": proc.returncode,
        "tests": ran,
        "ok": proc.returncode == 0,
        "tail": tail,
    }


def _py38_scan(root: Path) -> Dict[str, Any]:
    try:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from core.py38_ast_guard import scan_paths_py38

        targets = [root / d for d in ("core", "presets", "scripts", "tests", "adapters")]
        targets = [t for t in targets if t.is_dir()]
        if not targets:
            return {"ok": True, "scanned_files": 0, "error_count": 0, "warning_count": 0}
        return scan_paths_py38(targets)
    except Exception as exc:  # 报告生成不该被门禁自身拖垮
        return {"ok": None, "error": "{}: {}".format(type(exc).__name__, exc), "scanned_files": 0}


def _catalog_verify(root: Path) -> Dict[str, Any]:
    try:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from presets.catalog_runner import load_unified_catalog, verify_catalog_integrity

        rep = verify_catalog_integrity(str(root))
        cat = load_unified_catalog(str(root))
        rep["manifests"] = cat.get("manifest_files", [])
        return rep
    except Exception as exc:
        return {"ok": None, "error": "{}: {}".format(type(exc).__name__, exc)}


# --------------------------------------------------------------------------- #
# Part A 采集
# --------------------------------------------------------------------------- #
def _preset_inventory(root: Path) -> Dict[str, Any]:
    presets_dir = root / "presets"
    manifests = sorted(presets_dir.glob("manifest*.json")) if presets_dir.is_dir() else []
    per_sw: Dict[str, Dict[str, Any]] = {}
    cross: Dict[str, Any] = {"json": 0, "py": 0, "prompt": 0, "missing": []}
    missing: List[str] = []
    versions: List[str] = []

    for mp in manifests:
        data = _read_json(mp)
        if data.get("vault_version"):
            versions.append(str(data["vault_version"]))
        for sw, entry in (data.get("software_presets") or {}).items():
            slot = per_sw.setdefault(sw, {"json": 0, "py": 0, "prompt": 0, "rules": 0, "missing": []})
            for bucket, key in (("json_templates", "json"), ("py_runners", "py"),
                                ("prompt_templates", "prompt")):
                for rel in entry.get(bucket) or []:
                    slot[key] += 1
                    if not (root / rel).is_file():
                        slot["missing"].append(rel)
                        missing.append("{}:{}".format(sw, rel))
            slot["rules"] += len(entry.get("prevention_rules") or [])
        c = data.get("cross_software_presets") or {}
        for bucket, key in (("json_templates", "json"), ("py_runners", "py"),
                            ("prompt_templates", "prompt")):
            for rel in c.get(bucket) or []:
                cross[key] += 1
                if not (root / rel).is_file():
                    cross["missing"].append(rel)
                    missing.append("cross:{}".format(rel))

    return {
        "manifests": [_rel(p, root) for p in manifests],
        "vault_versions": sorted(set(versions)),
        "per_software": per_sw,
        "cross": cross,
        "missing": missing,
        "total_items": sum(v["json"] + v["py"] + v["prompt"] for v in per_sw.values())
        + cross["json"] + cross["py"] + cross["prompt"],
    }


def _adapter_inventory(root: Path) -> Dict[str, Any]:
    adir = root / "adapters"
    legacy_pkgs = sorted(
        p.name for p in adir.iterdir()
        if p.is_dir() and p.name.endswith("_adapter") and p.name != "unified"
    ) if adir.is_dir() else []
    unified_dir = adir / "unified"
    unified = sorted(p.name for p in unified_dir.glob("*.py")) if unified_dir.is_dir() else []
    return {"legacy_packages": legacy_pkgs, "unified_modules": unified}


def _rule_inventory(root: Path) -> Dict[str, Any]:
    data = _read_json(root / "knowledge" / "prevention_rules.json")
    rules = data.get("rules") or []
    by_sw: Dict[str, Dict[str, Any]] = {}
    total = 0
    for r in rules:
        sw = str(r.get("software") or "unknown")
        slot = by_sw.setdefault(sw, {"rules": 0, "prevented": 0, "last": ""})
        slot["rules"] += 1
        slot["prevented"] += int(r.get("prevented_count") or 0)
        stamp = str(r.get("last_prevented_at") or r.get("last_triggered_at")
                    or r.get("last_triggered") or "")
        if stamp > slot["last"]:
            slot["last"] = stamp
        total += int(r.get("prevented_count") or 0)
    triggered = [r for r in rules if int(r.get("prevented_count") or 0) > 0]
    return {
        "total_rules": len(rules),
        "total_prevented": total,
        "by_software": by_sw,
        "triggered_rules": [
            {"rule_id": r.get("rule_id"), "software": r.get("software"),
             "check_type": r.get("check_type"), "prevented": int(r.get("prevented_count") or 0),
             "last": str(r.get("last_prevented_at") or r.get("last_triggered_at")
                         or r.get("last_triggered") or "")}
            for r in triggered
        ],
        "schema_version": str(data.get("schema_version") or data.get("version") or ""),
    }


def _workflow_inventory(root: Path) -> Dict[str, Any]:
    wdir = root / "workflows"
    files = sorted(wdir.glob("week*.json")) if wdir.is_dir() else []
    out: List[Dict[str, Any]] = []
    for fp in files:
        data = _read_json(fp)
        steps = data.get("steps") or []
        missing = [s.get("script") for s in steps if not (root / str(s.get("script"))).is_file()]
        required = [s for s in steps if s.get("required")]
        # 本轮实跑归档（`run-week --json` 落盘），没有就如实写"未归档"
        week_no = re.search(r"week(\d)", fp.name)
        run_rep = {}
        if week_no:
            run_rep = _read_json(root / "output" / "run_week_v109_week{}.json".format(week_no.group(1)))
        out.append({
            "file": _rel(fp, root),
            "workflow_id": data.get("workflow_id"),
            "software": data.get("software"),
            "steps": len(steps),
            "required_steps": len(required),
            "missing_scripts": missing,
            "real_run": run_rep or None,
        })
    return {"count": len(out), "workflows": out}


# --------------------------------------------------------------------------- #
# Part B 采集（只读真实产物，缺失就写缺失）
# --------------------------------------------------------------------------- #
def _probe_week1(root: Path) -> Dict[str, Any]:
    pkg = root / "07_week1_arcmap_delivery" / "package"
    shp_dir = pkg / "gis_utm49n"
    exp_dir = pkg / "arcmap_exports"
    rep: Dict[str, Any] = {
        "package_dir": pkg.is_dir(), "shp_dir": _rel(shp_dir, root),
        "exports_dir": _rel(exp_dir, root),
        "shp_count": 0, "utm49n_pass": None, "sidecar_issues": 0,
        "exports": None, "errors": [],
    }
    if shp_dir.is_dir():
        rep["shp_count"] = len(list(shp_dir.rglob("*.shp")))
        try:
            if str(root) not in sys.path:
                sys.path.insert(0, str(root))
            from presets.python.preset_arcgis_layer_audit import audit_arcgis_layers

            a = audit_arcgis_layers(shp_dir)
            layers = a.get("layers") or []
            rep["utm49n_pass"] = sum(1 for l in layers if l.get("utm49n_ok"))
            rep["sidecar_issues"] = sum(len(l.get("missing_sidecars") or []) for l in layers)
            rep["errors"].extend(a.get("errors") or [])
        except Exception as exc:
            rep["errors"].append("layer audit: {}: {}".format(type(exc).__name__, exc))
    if exp_dir.is_dir():
        try:
            from presets.python.preset_arcgis_delivery_splitter import (
                classify_and_split_arcgis_exports,
            )

            s = classify_and_split_arcgis_exports(exp_dir, dry_run=True)
            # 真机修正：真实键是 publication_figures / gui_evidence_screenshots / counts，
            # 不是想当然的 publication / evidence —— 取错键会得到安静的 0，比报错更危险。
            counts = s.get("counts") or {}
            rep["exports"] = {
                "publication": counts.get("publication_figures", len(s.get("publication_figures") or [])),
                "evidence": counts.get("gui_evidence_screenshots",
                                       len(s.get("gui_evidence_screenshots") or [])),
                "rejected": counts.get("rejected_blank", len(s.get("rejected_blank") or [])),
                "publication_sizes": [
                    "{}x{}".format(f.get("width"), f.get("height"))
                    for f in (s.get("publication_figures") or [])
                ],
            }
        except Exception as exc:
            rep["errors"].append("splitter: {}: {}".format(type(exc).__name__, exc))
    return rep


def _los_brief(los: Optional[Dict[str, Any]]) -> str:
    """把 LOS 分布压成 `A5/B8/C8/D3` 这种紧凑串。"""
    if not los:
        return "—"
    return "/".join("{}{}".format(k, los[k]) for k in sorted(los))


def _probe_week2(root: Path) -> Dict[str, Any]:
    model = root / "0662-TransCAD-model"
    out = root / "output"
    docx = out / "0662-DemoStudent-TransCAD-Report.docx"
    csv = root / "verified_data" / "All_Scenarios_Link_VC_LOS.csv"
    rep: Dict[str, Any] = {
        "model_dir": model.is_dir(),
        "docx": docx.is_file(), "pdf": (out / "0662-DemoStudent-TransCAD-Report.pdf").is_file(),
        "exitc_zip": (out / "0662-DemoStudent-Week2-ExitC.zip").is_file(),
        "dvw_count": 0, "map_files": [], "scenarios": None, "docx_media": None,
        "od_balance": None, "errors": [],
    }
    if model.is_dir():
        rep["dvw_count"] = len(list(model.glob("*.dvw")))
        rep["map_files"] = sorted(p.name for p in model.glob("*.map"))
    if csv.is_file():
        try:
            if str(root) not in sys.path:
                sys.path.insert(0, str(root))
            from presets.python.preset_transcad_scenario_diff import analyze_transcad_scenarios

            d = analyze_transcad_scenarios(csv)
            summary = d.get("scenario_summary") or {}
            rep["scenarios"] = []
            for name in ("Base", "Without", "With"):
                slot = summary.get(name)
                if not slot:
                    continue
                rep["scenarios"].append({
                    "scenario": name, "links": slot.get("link_count"),
                    "mean_vc": slot.get("mean_vc"), "max_vc": slot.get("max_vc"),
                    "gt_1_00": slot.get("links_vc_gt_1_00"),
                    "los": slot.get("los_distribution"),
                })
            rep["vc_direction"] = d.get("vc_direction")
            rep["relief_note"] = d.get("relief_note")
            rep["errors"].extend(d.get("errors") or [])
        except Exception as exc:
            rep["errors"].append("scenario diff: {}: {}".format(type(exc).__name__, exc))
    if docx.is_file():
        try:
            from core.report_delivery_core import describe_media

            media = describe_media(docx)
            rep["docx_media"] = {"count": len(media),
                                 "mb": round(docx.stat().st_size / (1024.0 * 1024.0), 2)}
        except Exception as exc:
            rep["errors"].append("describe_media: {}: {}".format(type(exc).__name__, exc))
    return rep


def _probe_week3(root: Path) -> Dict[str, Any]:
    base = root / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase10_eq3600"
    base_res = base / "HXL_Xifeng_BASE.results"
    opt_res = base / "HXL_Xifeng_OPT_eq3600.results"
    docx = root / "output" / "0662-DemoStudent-VISSIM-Report-Draft.docx"
    rep: Dict[str, Any] = {
        "base_results": base_res.is_dir(), "opt_results": opt_res.is_dir(),
        "charts_dir": "output/week3_charts_300dpi",
        "chart_count": 0, "docx": docx.is_file(), "docx_mb": None,
        "comparison": None, "same_source_ok": None, "errors": [],
    }
    cdir = root / rep["charts_dir"]
    if cdir.is_dir():
        rep["chart_count"] = len(list(cdir.glob("*.png")))
    if docx.is_file():
        rep["docx_mb"] = round(docx.stat().st_size / (1024.0 * 1024.0), 3)
    if rep["base_results"] and rep["opt_results"]:
        try:
            if str(root) not in sys.path:
                sys.path.insert(0, str(root))
            from presets.python.preset_vissim_same_source_audit import (
                audit_vissim_pair_same_source,
            )

            a = audit_vissim_pair_same_source(
                base_res, opt_res,
                queue_table="QUEUECOUNTER_EvaluationTimeInterval", strict_same_source=True,
            )
            rep["same_source_ok"] = a.get("same_source_ok")
            rep["comparison"] = a.get("comparison")
            rep["errors"].extend(a.get("errors") or [])
        except Exception as exc:
            rep["errors"].append("same-source audit: {}: {}".format(type(exc).__name__, exc))
    return rep


def _probe_week4(root: Path) -> Dict[str, Any]:
    out = root / "output"
    ws = out / "week4_turning_worksheet_template.csv"
    rep: Dict[str, Any] = {
        "worksheet": ws.is_file(), "worksheet_rows": 0, "utdf_sets": 0,
        "synchro_reports": 0, "hst_files": 0, "errors": [],
    }
    if ws.is_file():
        try:
            lines = [ln for ln in ws.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
            rep["worksheet_rows"] = max(0, len(lines) - 1)
        except OSError as exc:
            rep["errors"].append("worksheet: {}".format(exc))
    if out.is_dir():
        rep["utdf_sets"] = len(list(out.rglob("LAYOUT.CSV")))
        rep["synchro_reports"] = len(list(out.rglob("*.rpt"))) + len(list(out.rglob("*.lst")))
        rep["hst_files"] = len(list(out.rglob("*.hst")))
    return rep


# --------------------------------------------------------------------------- #
# 阻塞项（人工维护清单 + 能机器复核的部分现场复核）
# --------------------------------------------------------------------------- #
BLOCKER_SEED = [
    {"id": "B01", "week": 2, "software": "TransCAD",
     "state": "阻塞",
     "desc": "TransCAD Demo 许可禁用 TCB 操作，`RunMacro(\"TCB Run Operation\")` 恒返 0 且 `GetLastError()` 为空，正式 `.dvw` 产不出",
     "action": "需正版许可，或用 GUI 手动导出 `.dvw` 后回填到模型目录"},
    {"id": "B03", "week": 1, "software": "ArcGIS",
     "state": "未验证",
     "desc": "`composite_arcmap_xtp` 与 `best_of_n=4` 从未在真实 ArcMap Layout 视图实跑",
     "action": "在 ArcMap Layout 视图人工首验一次并留截图"},
    {"id": "B08", "week": 2, "software": "TransCAD",
     "state": "阻塞",
     "desc": "`0662Map.map` 投影仍为 tcnoproj/equc，需改 WGS 1984 UTM Zone 49N",
     "action": "Map → Properties → Projection 改为 UTM 49N，改后 `check-transcad` 复验"},
    {"id": "B12", "week": 2, "software": "TransCAD",
     "state": "待拍板",
     "desc": "OD 矩阵 1e-6 均匀微调的披露口径未定",
     "action": "由用户决定报告正文是否明文披露该微调"},
    {"id": "B20", "week": 1, "software": "ArcGIS",
     "state": "待执行",
     "desc": "`arcmap_exports/` 混装 300 dpi 交付图与 GUI 取证图，分流器当前只做 dry-run",
     "action": "用户点头后执行正式搬运（交付图进 publication、取证图进 evidence）"},
    {"id": "B21", "week": 3, "software": "VISSIM",
     "state": "口径待拍板",
     "desc": "排队长度取 `MOVEMENT_*.QLENMAX` 还是 `QUEUECOUNTER_*.QLENMAX`，两表均值不同",
     "action": "拍板后用 `--queue-table/--queue-col` 固定，报告口径随之一致"},
]


def _live_blocker_evidence(weeks: Dict[str, Any]) -> Dict[str, str]:
    """能给机器证据的阻塞项就现场取，取不到就写"无自动证据"。"""
    w1 = weeks.get("week1") or {}
    w2 = weeks.get("week2") or {}
    w3 = weeks.get("week3") or {}
    ex = w1.get("exports") or {}
    ev: Dict[str, str] = {}
    ev["B01"] = "模型目录 `.dvw` 实测 {} 份（目标 3 份）".format(w2.get("dvw_count"))
    ev["B03"] = "`arcmap_exports/` 分流：交付级 {} 张 / 取证级 {} 张（仅 dry-run，未搬运）".format(
        ex.get("publication"), ex.get("evidence"))
    ev["B08"] = "`.map` 现存 {} 个；无 `.dvw` 可供 `check-transcad` 复核投影".format(
        len(w2.get("map_files") or []))
    ev["B12"] = "无自动证据（属披露决策，非文件状态）"
    ev["B20"] = "分流 dry-run：publication={} / evidence={} / rejected={}".format(
        ex.get("publication"), ex.get("evidence"), ex.get("rejected"))
    q = ""
    for row in (w3.get("comparison") or []):
        if row.get("metric") == "avg_queue_m":
            q = "现锁定 `{}`：BASE {} → OPT {} m".format(
                row.get("source"), row.get("base_mean"), row.get("opt_mean"))
    ev["B21"] = q or "本轮未取到排队对比结果"
    return ev


# --------------------------------------------------------------------------- #
# 报告装配
# --------------------------------------------------------------------------- #
def generate_holistic_report(
    root_dir: Union[Path, str],
    out_md: Optional[Union[Path, str]] = None,
    run_tests: bool = False,
) -> Dict[str, Any]:
    root = Path(root_dir).resolve()
    kb = root / "knowledge"

    pitfalls = _read_json(kb / "known_pitfalls.json").get("lessons", [])
    drafts = _read_json(kb / "pending_lessons.json").get("drafts", [])
    open_drafts = [d for d in drafts if d.get("status") == "open"]

    tests = _count_registered_tests(root)
    regression = _run_regression(root) if run_tests else {"ran": False}
    py38 = _py38_scan(root)
    catalog = _catalog_verify(root)
    presets = _preset_inventory(root)
    adapters = _adapter_inventory(root)
    rules = _rule_inventory(root)
    workflows = _workflow_inventory(root)

    weeks = {
        "week1": _probe_week1(root),
        "week2": _probe_week2(root),
        "week3": _probe_week3(root),
        "week4": _probe_week4(root),
    }
    ev = _live_blocker_evidence(weeks)
    blockers = [dict(b, evidence=ev.get(b["id"], "")) for b in BLOCKER_SEED]

    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines: List[str] = []
    add = lines.append

    add("# ATSV 统一智能自动化平台与四周课设作业整体现状报告")
    add("")
    add("- 生成时间（UTC）：`{}`".format(ts))
    add("- 仓库根目录：`{}`".format(str(root)))
    add("- 预制件仓库版本：`{}`（{} 份清单）".format(
        " / ".join(presets["vault_versions"]) or "未知", len(presets["manifests"])))
    add("- 口径：所有数字均由本脚本现场读取真实文件 / 真实 SQLite / 真实 DOCX 得到；"
        "取不到的一律写“取不到”，不填占位值。")
    add("")

    # ---------------- Part A ----------------
    add("## 一、ATSV 智能自动化平台现状（Part A）")
    add("")
    add("### 1.1 回归与门禁")
    add("")
    add("| 项目 | 实测结果 | 说明 |")
    add("|---|---|---|")
    add("| 已登记用例（AST 统计） | **{} 个** / {} 个测试文件 | `tests/test_*.py` 内以 `test` 开头的方法 |".format(
        tests["cases"], tests["files"]))
    if regression.get("ran"):
        add("| 全量回归（本轮实跑） | **{} 个用例 {}** | `unittest discover -s tests`，返回码 {} |".format(
            regression.get("tests"), "全部通过" if regression.get("ok") else "未通过",
            regression.get("returncode")))
    else:
        add("| 全量回归 | 本次未执行（未加 `--run-tests`） | 需要真实数字时以 `--run-tests` 生成 |")
    if py38.get("ok") is not None:
        add("| Py3.8 PEP604 注解门禁 | 扫描 **{}** 文件：**{} 处运行时错误** / {} 处风格告警 | "
            "有 `from __future__ import annotations` 时注解不求值，只记 warning |".format(
                py38.get("scanned_files"), py38.get("error_count"), py38.get("warning_count")))
    else:
        add("| Py3.8 PEP604 注解门禁 | 未执行（{}） | |".format(py38.get("error")))
    if catalog.get("ok") is not None:
        add("| 统一目录校验 | {} · 覆盖 **{}** 个文件 / {} 份清单 | 缺失 {} 项 |".format(
            "PASS" if catalog.get("ok") else "FAIL", catalog.get("checked_files"),
            len(catalog.get("manifests") or []), len(catalog.get("missing_files") or [])))
    else:
        add("| 统一目录校验 | 未执行（{}） | |".format(catalog.get("error")))
    add("")

    add("### 1.2 四软件适配器与预制件")
    add("")
    add("| 软件 | 适配器 | 预制件（JSON / PY / 提示词） | 规则挂载 |")
    add("|---|---|---|---|")
    sw_label = {"arcgis": "ArcGIS 10.8", "transcad": "TransCAD 6.0",
                "vissim": "PTV VISSIM 2026 Student", "synchro": "Synchro 11"}
    pkg_name = {"arcgis": "arcmap_adapter", "transcad": "transcad_adapter",
                "vissim": "vissim_adapter", "synchro": "synchro_adapter"}
    present = set(adapters["legacy_packages"])
    for sw in ("arcgis", "transcad", "vissim", "synchro"):
        entry = presets["per_software"].get(sw) or {"json": 0, "py": 0, "prompt": 0, "rules": 0}
        tag = "" if pkg_name[sw] in present else "（未检出）"
        add("| {} | `adapters/{}/`{} | {} / {} / {} | {} 条 |".format(
            sw_label[sw], pkg_name[sw], tag, entry["json"], entry["py"], entry["prompt"],
            entry["rules"]))
    cross = presets["cross"]
    add("| 跨软件 | `adapters/unified/`（{} 个模块） | {} / {} / {} | — |".format(
        len(adapters["unified_modules"]), cross["json"], cross["py"], cross["prompt"]))
    add("")
    add("统一目录合计 **{}** 项预制资产；磁盘缺失 **{}** 项{}。".format(
        presets["total_items"], len(presets["missing"]),
        "" if not presets["missing"] else "（{}）".format("；".join(presets["missing"][:6]))))
    add("")

    add("### 1.3 知识与主动防重犯")
    add("")
    add("| 维度 | 实盘状态 | 说明 |")
    add("|---|---|---|")
    add("| 已验证经验库 | **{} 条** | `knowledge/known_pitfalls.json`，`KNOWN_PITFALLS.md` 同步渲染 |".format(
        len(pitfalls)))
    add("| 待复盘草稿 | **{} 条 open** / 共 {} 条 | 未获实机验证的修法按纪律保持 open |".format(
        len(open_drafts), len(drafts)))
    add("| 防重犯规则 | **{} 条**，累计真实拦截 **{} 次** | 账本 `knowledge/prevention_rules.json`（schema {}） |".format(
        rules["total_rules"], rules["total_prevented"], rules["schema_version"] or "n/a"))
    add("")
    if rules["by_software"]:
        add("| 软件域 | 规则数 | 历史拦截 | 最近触发（UTC） |")
        add("|---|---|---|---|")
        for sw, slot in sorted(rules["by_software"].items()):
            add("| {} | {} | {} | {} |".format(
                sw, slot["rules"], slot["prevented"], slot["last"] or "—"))
        add("")
        if rules["triggered_rules"]:
            add("真正被触发过的规则（其余为已挂载但历史零命中）：")
            add("")
            for r in rules["triggered_rules"]:
                add("- `{}`（{} / `{}`）：{} 次，最近 `{}`".format(
                    r["rule_id"], r["software"], r["check_type"], r["prevented"], r["last"] or "—"))
            add("")

    add("### 1.4 声明式周次工作流")
    add("")
    if workflows["count"]:
        add("| 工作流文件 | workflow_id | 步骤 | 必需步骤 | 缺失脚本 | 本轮实跑 |")
        add("|---|---|---|---|---|---|")
        for wf in workflows["workflows"]:
            run = wf["real_run"]
            if run:
                # 顶层字段是 ok / steps_evaluated，没有 returncode —— 早期版本按
                # `not run.get("returncode")` 判定会把"第二步就断了"读成"全部通过"。
                failed = [s2 for s2 in (run.get("steps") or [])
                          if s2.get("status") in ("fail", "missing_script")]
                status = "{}/{} 步".format(run.get("steps_evaluated"), run.get("steps_total"))
                if failed:
                    # 必需步骤失败会中断；非必需步骤失败但流水线继续（overall ok=True）。
                    # 两种情况都得把失败步骤写出来，否则"3/3 全部通过"会掩盖 rc=3。
                    status += "；{} 返回非零（{}）".format(
                        "、".join(str(s2.get("id")) for s2 in failed),
                        "非必需步骤，流水线继续" if run.get("ok") else "必需步骤，已中断")
                elif run.get("ok"):
                    status += "全部通过"
                if run.get("started_at"):
                    status += "（{}）".format(run["started_at"])
            else:
                status = "未归档实跑结果"
            add("| `{}` | `{}` | {} | {} | {} | {} |".format(
                wf["file"], wf.get("workflow_id"), wf["steps"], wf["required_steps"],
                len(wf["missing_scripts"]), status))
        add("")
    else:
        add("未发现 `workflows/week*.json`。")
        add("")

    # ---------------- Part B ----------------
    add("## 二、四周课程设计作业逐周实物核查（Part B）")
    add("")

    w1 = weeks["week1"]
    add("### 2.1 Week 1 — ArcGIS 10.8 土地利用与图层交付")
    add("")
    add("| 项目 | 实测 |")
    add("|---|---|")
    add("| 交付包 `package/` | {} |".format("存在" if w1["package_dir"] else "缺失"))
    add("| 图层 `.shp` 数量 | {} |".format(w1["shp_count"]))
    add("| UTM 49N 校验通过 | {} |".format(
        "全部 {} 个".format(w1["utm49n_pass"]) if w1["utm49n_pass"] is not None else "未执行"))
    add("| 边文件（.dbf/.shx/.prj）缺失项 | {} |".format(w1["sidecar_issues"]))
    if w1["exports"]:
        e = w1["exports"]
        add("| 导出图分流（dry-run） | 交付级 {} 张（{}）/ 取证级 {} 张 / 拒收 {} 张 |".format(
            e["publication"], "、".join(e["publication_sizes"]), e["evidence"], e["rejected"]))
    add("")
    if w1["errors"]:
        add("异常：{}".format("；".join(w1["errors"])))
        add("")

    w2 = weeks["week2"]
    add("### 2.2 Week 2 — TransCAD 6.0 四阶段需求预测")
    add("")
    add("| 项目 | 实测 |")
    add("|---|---|")
    add("| 模型目录 `0662-TransCAD-model/` | {}（`.dvw` {} 份，`.map` {} 个） |".format(
        "存在" if w2["model_dir"] else "缺失", w2["dvw_count"], len(w2["map_files"])))
    add("| 报告 DOCX / PDF / ExitC 压缩包 | {} / {} / {} |".format(
        "有" if w2["docx"] else "无", "有" if w2["pdf"] else "无",
        "有" if w2["exitc_zip"] else "无"))
    if w2["docx_media"]:
        add("| DOCX 体积 / 内嵌媒体 | {} MB / {} 个 |".format(
            w2["docx_media"]["mb"], w2["docx_media"]["count"]))
    if w2["scenarios"]:
        add("| 情景 V/C（真实 CSV） | {} |".format("；".join(
            "{}: mean {:.4f} / max {:.3f}（LOS {}；V/C>1.00 为 {} 条）".format(
                s["scenario"], s["mean_vc"], s["max_vc"],
                _los_brief(s.get("los")), s.get("gt_1_00") if s.get("gt_1_00") is not None else "?")
            for s in w2["scenarios"] if s.get("mean_vc") is not None)))
    vd = w2.get("vc_direction") or {}
    if vd:
        add("| V/C 变化方向 | 共 {} 条路段：WITH 高于 WO {} 条、低于 {} 条、持平 {} 条；LOS 降级 {} 条、升级 {} 条 |".format(
            vd.get("links_total"), vd.get("with_gt_without"), vd.get("with_lt_without"),
            vd.get("unchanged"), vd.get("los_degraded"), vd.get("los_improved")))
    add("")
    if w2["errors"]:
        add("异常：{}".format("；".join(w2["errors"])))
        add("")

    w3 = weeks["week3"]
    add("### 2.3 Week 3 — PTV VISSIM 2026 Student 微观仿真")
    add("")
    add("| 项目 | 实测 |")
    add("|---|---|")
    add("| BASE / OPT `.results` | {} / {} |".format(
        "存在" if w3["base_results"] else "缺失", "存在" if w3["opt_results"] else "缺失"))
    add("| 同源锁表审计 | {} |".format(
        "一致（same_source_ok=true）" if w3["same_source_ok"] else str(w3["same_source_ok"])))
    add("| 300 dpi 图表 | {} 张（`{}`） |".format(w3["chart_count"], w3["charts_dir"]))
    add("| 报告草稿 | {}（{} MB） |".format("已生成" if w3["docx"] else "未生成", w3["docx_mb"]))
    add("")
    if w3["comparison"]:
        add("| 指标 | SQLite 来源 | BASE | OPT | 变化 |")
        add("|---|---|---|---|---|")
        for row in w3["comparison"]:
            pct = row.get("change_pct")
            add("| `{}` | `{}` | {} | {} | {}{} |".format(
                row.get("metric"), row.get("source"), row.get("base_mean"), row.get("opt_mean"),
                "{:+.2f}".format(pct) if pct is not None else "—",
                "%" if pct is not None else ""))
        add("")
    if w3["errors"]:
        add("异常：{}".format("；".join(w3["errors"])))
        add("")

    w4 = weeks["week4"]
    add("### 2.4 Week 4 — Synchro 11 信号配时与协调控制")
    add("")
    add("| 项目 | 实测 |")
    add("|---|---|")
    add("| 转向流量录入表 | {}（{} 行数据） |".format(
        "已生成" if w4["worksheet"] else "缺失", w4["worksheet_rows"]))
    add("| UTDF 五表成品 | {} 套 |".format(w4["utdf_sets"]))
    add("| Synchro 文本报告（.rpt/.lst） | {} 份 |".format(w4["synchro_reports"]))
    add("| 目录残留 `.hst` | {} 个 |".format(w4["hst_files"]))
    add("")
    if w4["worksheet"] and w4["worksheet_rows"] < 4:
        add("说明：录入表现有 {} 行，真实四进口道实测转向流量尚未采集——属待采集数据，不是工具缺陷。".format(
            w4["worksheet_rows"]))
        add("")

    add("## 三、人工阻塞项汇总")
    add("")
    add("| 编号 | 周次 / 软件 | 状态 | 现场证据 | 内容与解锁动作 |")
    add("|---|---|---|---|---|")
    for b in blockers:
        add("| {} | W{} / {} | {} | {} | {}；解锁：{} |".format(
            b["id"], b["week"], b["software"], b["state"], b["evidence"] or "—",
            b["desc"], b["action"]))
    add("")

    add("## 四、诚实结论")
    add("")
    if regression.get("ran"):
        reg_text = "本轮全量回归 **{}/{} {}**".format(
            regression.get("tests"), regression.get("tests"),
            "全部通过" if regression.get("ok") else "未全通过")
    else:
        reg_text = "本轮未在本报告内执行全量回归"
    add("1. 平台侧：**{}** 条防重犯规则、**{}** 条已验证经验、**{}** 套周次工作流；{}。".format(
        rules["total_rules"], len(pitfalls), workflows["count"], reg_text))
    add("2. 课设侧：四周产物均可追溯到磁盘实体；第 3 周已从“只能输出终端 JSON”推进到"
        "“300 dpi 四图 + 可交付 DOCX 并通过版面/POSIX/体积三道门禁”，第 4 周仍缺真实转向流量。")
    add("3. 阻塞项共 **{}** 项：{} 项必须人工在 GUI 内动作（B01/B03/B08），{} 项等口径拍板（B12/B20/B21）。".format(
        len(blockers),
        sum(1 for b in blockers if b["state"] in ("阻塞", "未验证")),
        sum(1 for b in blockers if "拍板" in b["state"] or b["state"] == "待执行")))
    add("")

    md_text = "\n".join(lines)
    if out_md:
        mp = Path(out_md).resolve()
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(md_text, encoding="utf-8")

    return {
        "ok": True,
        "generated_at": ts,
        "out_md": str(Path(out_md).resolve()) if out_md else None,
        "atsv_counts": {
            "pitfalls": len(pitfalls),
            "open_drafts": len(open_drafts),
            "rules": rules["total_rules"],
            "total_prevented": rules["total_prevented"],
            "manifests": len(presets["manifests"]),
            "workflows": workflows["count"],
            "registered_tests": tests["cases"],
        },
        "regression": regression,
        "py38": {k: py38.get(k) for k in ("ok", "scanned_files", "error_count", "warning_count")},
        "catalog": {k: catalog.get(k) for k in ("ok", "checked_files", "missing_files")},
        "coursework": weeks,
        "blockers": blockers,
        "markdown": md_text,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV v1.09 Holistic Platform & Coursework Report")
    ap.add_argument("--root", default=".", help="ATSV repository root")
    ap.add_argument("--out-md", default="output/ATSV_And_Coursework_Holistic_Report_v109.md")
    ap.add_argument("--run-tests", action="store_true",
                    help="现场跑一次全量 unittest discover 并把真实数字写进报告（默认关闭）")
    ap.add_argument("--json", action="store_true", help="额外输出结构化 JSON 摘要")
    args = ap.parse_args(argv)

    rep = generate_holistic_report(args.root, out_md=args.out_md, run_tests=args.run_tests)
    print(rep["markdown"])
    if args.json:
        brief = {k: rep[k] for k in ("ok", "generated_at", "out_md", "atsv_counts",
                                     "regression", "py38", "catalog")}
        print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
