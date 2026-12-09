# -*- coding: utf-8 -*-
"""
atsv.py  (Python 3.8+)  —— ATSV 统一智能平台的命令行根入口

用法（在项目根目录执行，必须用 .venv 的 Python）：

    .venv/Scripts/python.exe atsv.py preflight --software TransCAD
    .venv/Scripts/python.exe atsv.py recall --software TransCAD --json
    .venv/Scripts/python.exe atsv.py capture --title "TransCAD" --out shot.png
    .venv/Scripts/python.exe atsv.py gate --docx output/report.docx --layout
    .venv/Scripts/python.exe atsv.py deliver --docx output/report.docx --zip-src 0662-TransCAD-model
    .venv/Scripts/python.exe atsv.py lesson --software DOCX --title "..." --symptom "..." ...
    .venv/Scripts/python.exe atsv.py pending-lessons
    .venv/Scripts/python.exe atsv.py lesson-promote --draft-id DRAFT-001 ...
    .venv/Scripts/python.exe atsv.py utdf --spec corridor.json --out-dir utdf_out
    .venv/Scripts/python.exe atsv.py check-vissim --base Base.inpx --opt Opt.inpx
    .venv/Scripts/python.exe atsv.py render-kb
    .venv/Scripts/python.exe atsv.py selftest

退出码：
    0 成功 / 1 无匹配（recall 空结果） / 2 参数错误 / 3 门禁或业务失败 / 4 未预期异常
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.atsv_errors import AtsvError  # noqa: E402
from core.atsv_config import load_profile, default_paths  # noqa: E402
from core import report_delivery_core as R  # noqa: E402
from core import self_learning_core as K  # noqa: E402
from core import auto_reflection_hook as REFLECT  # noqa: E402
from core.atsv_pipeline import AtsvPipeline, pending_lessons_path  # noqa: E402
from core.pipeline_guard_bridge import GuardBlockedError  # noqa: E402  （轻量，不带 PIL）
from core.guard_cli_helpers import (  # noqa: E402  v1.07：转正合成规则 + 前置门禁复用
    guard_target_if_available,
    maybe_synthesize_rule,
)

# `core/prevention_guard.py` 支持的检查类型全表（与其中 check_type 分派一一对应）。
# lesson-promote 用它做 choices，避免手写规则时凭空造出一个永不命中的类型名。
GUARD_CHECK_TYPES = (
    "arcgis_shp_utm49n", "arcgis_shp_sidecars", "image_non_blank_stddev",
    "transcad_map_utm49n_b08", "forbidden_extensions", "transcad_od_csv_sanity",
    "vissim_student_600s", "vissim_equal_demand", "synchro_utdf_five_files",
    "docx_posix_ooxml", "docx_max_size_mb", "cmd_ascii_only",
    "no_todo_placeholders", "forbidden_terms_scan",
)
from adapters import AdapterGateError  # noqa: E402  （惰性转发到 adapters.unified）


def _print(obj, as_json):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    return obj


# ---------------------------------------------------------------- 子命令
def cmd_preflight(args):
    with AtsvPipeline(profile_path=args.profile) as pipe:
        report = pipe.preflight(software=args.software, require_windows=not args.no_windows_check)
        if args.json:
            _print(report, True)
        else:
            print("PREFLIGHT %s" % ("PASS" if report["ok"] else "FAIL"))
            for k, v in report["checks"].items():
                if isinstance(v, dict) and "ok" in v:
                    print("  [%s] %s" % ("OK" if v["ok"] else "!!", k))
            for w in report["warnings"]:
                print("  [WARN] %s: %s" % (w.get("check"),
                                           w.get("detail") or w.get("key", "")))
            print("  manifest: %s" % os.path.join(pipe.run_dir, "manifest.json"))
        return 0 if report["ok"] else 3


def cmd_recall(args):
    with AtsvPipeline(profile_path=args.profile) as pipe:
        lessons = pipe.recall(args.software, tag=args.tag, keyword=args.keyword,
                              limit=args.limit, mark_hit=args.mark_hit)
        if args.json:
            _print({"software": args.software, "count": len(lessons),
                    "lessons": lessons}, True)
        else:
            K.print_recall(lessons, args.software)
        return 0 if lessons else 1


def cmd_capture(args):
    with AtsvPipeline(profile_path=args.profile) as pipe:
        out_name = os.path.basename(args.out) if args.out else None
        detail = pipe.capture(
            args.title, out_name=out_name,
            best_of_n=args.best_of_n,
            trim_border=args.trim_border,
            composite_arcmap_xtp=args.xtp,
            standardize=not args.no_standardize,
            mode=args.mode,
        )
        # 允许显式指定路径：复制出 run 目录
        if args.out:
            import shutil
            os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
            shutil.copy2(detail["path"], args.out)
            detail["requested_out"] = os.path.abspath(args.out)
        if args.json:
            _print(detail, True)
        else:
            print("[OK] %dx%d ink=%.3f -> %s" % (detail["width"], detail["height"],
                                                 detail["ink_ratio"],
                                                 detail.get("requested_out") or detail["path"]))
        return 0


def cmd_gate(args):
    result = {}
    if not os.path.exists(args.docx):
        print("[FAIL] DOCX 不存在: %s" % args.docx, file=sys.stderr)
        return 3
    ok = True
    if args.layout:
        v = R.validate_layout(args.docx)
        result["layout"] = v
        ok = ok and v["ok"]
        if not args.json:
            print("LAYOUT %s" % ("PASS" if v["ok"] else "FAIL"))
            for p in v["problems"]:
                print("   ", json.dumps(p, ensure_ascii=False))
    if args.posix:
        try:
            limit = None
            if not args.no_size_gate:
                try:
                    limit = load_profile(args.profile).max_docx_mb
                except AtsvError:
                    limit = None
            g = R.posix_ooxml_gate(args.docx, max_mb=limit)
            result["posix"] = g
            if not args.json:
                print("POSIX PASS  %d entries, %.2f MB" % (g["entries"], g["size_mb"]))
        except AtsvError as exc:
            ok = False
            result["posix"] = {"ok": False, "error": exc.to_dict()}
            if not args.json:
                print("POSIX FAIL  %s" % exc)
    if args.json:
        _print(result, True)
    return 0 if ok else 3


def cmd_deliver(args):
    """
    报告交付全链。

    v1.06 起，交付**前**自动跑一次主动防重犯门禁（v1.05 的 `guard` 是独立命令，
    只要忘了先敲就一条规则也不会触发）。门禁只看待交付的 .docx 本身
    （GUARD-DOC-001 反斜杠 OOXML、GUARD-DOC-002 体积上限），命中即拦住并记账，
    不让"已知踩过的坑"再次进入交付链。`--skip-guard` 是显式逃生阀。
    """
    if not args.skip_guard:
        from core.pipeline_guard_bridge import enforce_pre_action_guard

        rules = os.path.join(ROOT, "knowledge", "prevention_rules.json")
        if os.path.isfile(rules):
            rep = enforce_pre_action_guard(
                rules, software="docx", target=args.docx, record_hits=True)
            print("[GUARD] docx 前置门禁 PASS（%d 条规则，%d 条命中）"
                  % (rep["summary"]["evaluated"],
                     rep["summary"]["blocked"] + rep["summary"]["warnings"]))
        else:
            print("[GUARD] 规则库缺失，跳过前置门禁: %s" % rules, file=sys.stderr)

    with AtsvPipeline(profile_path=args.profile) as pipe:
        detail = pipe.deliver(
            args.docx,
            pdf=not args.no_pdf,
            validate_layout=not args.no_layout,
            gate=not args.no_gate,
            zip_src=args.zip_src,
            zip_out=args.zip_out,
            required_files=args.require or None,
        )
        if args.json:
            _print(detail, True)
        else:
            print("DELIVER OK")
            if "layout" in detail:
                print("  layout : PASS (%d problems)" % len(detail["layout"]["problems"]))
            if "posix_gate" in detail:
                print("  posix  : PASS %d entries %.2f MB" %
                      (detail["posix_gate"]["entries"], detail["posix_gate"]["size_mb"]))
            if "pdf" in detail:
                print("  pdf    : %s (%s)" % (detail["pdf"]["backend"], detail["pdf"]["path"]))
            if "zip" in detail:
                print("  zip    : %d files -> %s" % (detail["zip"]["file_count"],
                                                     detail["zip"]["zip"]))
            print("  manifest: %s" % os.path.join(pipe.run_dir, "manifest.json"))
        return 0


def cmd_lesson(args):
    paths = default_paths()
    lesson = K.record(paths["knowledge_db"], args.software, args.title, args.symptom,
                      args.reasoning, args.root_cause, args.fix,
                      md_out=paths["knowledge_md"], force=args.force)
    print("[OK] %s 已沉淀: %s" % (lesson["id"], lesson["title"]))
    print("     knowledge/KNOWN_PITFALLS.md 已同步重渲染")
    return 0


def cmd_render_kb(args):
    paths = default_paths()
    r = K.render_markdown(K.load_db(paths["knowledge_db"]), paths["knowledge_md"])
    print("[OK] %d 条经验 -> %s" % (r["lessons"], r["path"]))
    return 0


def cmd_selftest(args):
    """离线自检：不依赖 ArcGIS/TransCAD/Word 也能跑的核心链路验证。"""
    import subprocess
    here = os.path.join(ROOT, "tests", "test_atsv_core_v102.py")
    if not os.path.exists(here):
        print("[FAIL] 找不到测试文件 %s" % here, file=sys.stderr)
        return 3
    cmd = [sys.executable, "-m", "unittest", "tests.test_atsv_core_v102", "-v"]
    proc = subprocess.run(cmd, cwd=ROOT)
    return 0 if proc.returncode == 0 else 3


def cmd_figures(args):
    """
    图件核对（B11）：报告里写"13 张 300 DPI 图"、目录里其实只有 8 张，这类口径错
    曾被抓到一次。此命令把「目录里实际有什么」与「docx 里实际嵌了什么」都列出来，
    并在两者都给时直接判不一致。
    """
    out = {}
    ok = True
    if args.docx:
        if not os.path.exists(args.docx):
            print("[FAIL] DOCX 不存在: %s" % args.docx, file=sys.stderr)
            return 3
        media = R.describe_media(args.docx)
        out["docx"] = {
            "path": os.path.abspath(args.docx),
            "media_count": len(media),
            "media_kb": round(sum(m["kb"] for m in media), 1),
            "items": media,
        }
    if args.dir:
        if not os.path.isdir(args.dir):
            print("[FAIL] 目录不存在: %s" % args.dir, file=sys.stderr)
            return 3
        exts = tuple(args.ext.lower().split(","))
        found = []
        for root, _dirs, files in os.walk(args.dir):
            for f in sorted(files):
                if f.lower().endswith(exts):
                    full = os.path.join(root, f)
                    found.append({
                        "path": os.path.relpath(full, args.dir).replace("\\", "/"),
                        "kb": round(os.path.getsize(full) / 1024.0, 1),
                    })
        out["dir"] = {"path": os.path.abspath(args.dir), "file_count": len(found),
                      "items": found}
    if "docx" in out and "dir" in out:
        same = out["docx"]["media_count"] == out["dir"]["file_count"]
        out["consistent"] = same
        if not same:
            ok = False
            out["hint"] = ("docx 内嵌 %d 张、目录实际 %d 张，报告里的图件数目与文件对不上"
                           % (out["docx"]["media_count"], out["dir"]["file_count"]))
    if args.json:
        _print(out, True)
    else:
        if "docx" in out:
            print("DOCX  %d 张内嵌媒体, %.1f KB" % (out["docx"]["media_count"],
                                                   out["docx"]["media_kb"]))
            for m in out["docx"]["items"]:
                print("   %8.1f KB  %s" % (m["kb"], m["name"]))
        if "dir" in out:
            print("DIR   %d 张图件" % out["dir"]["file_count"])
            for m in out["dir"]["items"]:
                print("   %8.1f KB  %s" % (m["kb"], m["path"]))
        if "consistent" in out:
            print("CHECK %s%s" % ("PASS" if out["consistent"] else "FAIL  ",
                                  out.get("hint", "")))
    return 0 if ok else 3


def cmd_utdf(args):
    """
    第 4 周 Synchro 11 的一键通道：从交叉口/干线 JSON 规格生成标准 UTDF 五表 CSV。

    spec 文件既可以是 `[{...}, {...}]`，也可以是 `{"intersections": [...]}`；
    两种写法都认，因为干线级规格天然带元数据（走廊名、方向），而单点表不需要。

    v1.08：写盘改为 Staging-then-Commit。v1.07 是直接写 `--out-dir` 再过门禁，
    被 `.hst` 拦下时目录里仍留着 5 份 CSV（门禁挡住了交付，没挡住污染）。
    现在先写同级临时目录 → 回读五表 → 检查目标目录里既有的禁投文件 → 全过才切入。
    """
    from adapters import SynchroAdapter, generate_utdf_bundle
    from core.atomic_staging import StagingValidationError, staged_commit_directory

    if not os.path.isfile(args.spec):
        print("[FAIL] UTDF 规格文件不存在: %s" % args.spec, file=sys.stderr)
        return 3
    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)
    intersections = spec.get("intersections") if isinstance(spec, dict) else spec
    if not intersections:
        print("[FAIL] 规格里没有任何交叉口（intersections 为空）", file=sys.stderr)
        return 3

    expected = ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV")

    # 目标目录里已有的禁投文件（.hst 这类）在本命令写任何东西之前就要拦下：
    # 那些文件不是本命令产生的，所以不能替用户删，只能拒绝往里交付。
    if os.path.isdir(args.out_dir) and not args.skip_guard:
        _block_on_existing_forbidden(args.out_dir)

    def _producer(stage):
        adapter = SynchroAdapter()
        return {"preflight": adapter.preflight(),
                "validate": adapter.validate_inputs(intersections),
                "generate": generate_utdf_bundle(intersections, str(stage))}

    def _validator(stage):
        # 生成完必须回读：只报"写了 5 个文件"是不够的，空表也能叫文件。
        verify = {}
        root_s = str(stage)
        for name in expected:
            p = os.path.join(root_s, name)
            rows = 0
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    rows = max(0, sum(1 for _ in f) - 2)  # 去掉段头行与字段名行
            verify[name] = {"exists": os.path.isfile(p),
                            "bytes": os.path.getsize(p) if os.path.isfile(p) else 0,
                            "data_rows": rows}
        empty = [k for k, v in verify.items() if not v["exists"] or v["data_rows"] < 1]
        return {"ok": not empty, "files": verify, "empty_or_missing": empty}

    try:
        committed = staged_commit_directory(
            args.out_dir, _producer, validator=_validator)
    except StagingValidationError as exc:
        detail = exc.detail or {}
        verify = detail.get("files", {})
        if args.json:
            _print({"ok": False, "stage": "verify", "files": verify,
                    "empty_or_missing": detail.get("empty_or_missing", [])}, True)
        else:
            print("UTDF FAIL  %d 个交叉口 -> %s（暂存区未通过回读，目标目录未写入）"
                  % (len(intersections), os.path.abspath(args.out_dir)))
            for name in expected:
                v = verify.get(name, {})
                print("   %-12s rows=%-4d %6.0f B"
                      % (name, v.get("data_rows", 0), v.get("bytes", 0)))
            print("   空表或缺失: %s" % ", ".join(detail.get("empty_or_missing", [])))
        return 3

    verify = (committed.get("validation_result") or {}).get("files", {})
    result = {"preflight": (committed.get("producer_result") or {}).get("preflight"),
              "validate": (committed.get("producer_result") or {}).get("validate"),
              "verify": {"files": verify, "ok": True, "empty_or_missing": []},
              "atomic_commit": {"target_dir": committed["target_dir"],
                                "committed_count": committed["committed_count"],
                                "committed_files": committed["committed_files"]}}

    if args.json:
        _print(result, True)
    else:
        print("UTDF PASS  %d 个交叉口 -> %s（原子切入 %d 个文件）"
              % (len(intersections), os.path.abspath(args.out_dir),
                 committed["committed_count"]))
        for name in expected:
            v = verify[name]
            print("   %-12s rows=%-4d %6.0f B" % (name, v["data_rows"], v["bytes"]))
    return 0


def _block_on_existing_forbidden(target_dir):
    """
    目标目录里已有禁投扩展名（读 `prevention_rules.json` 的 synchro 规则参数，
    再按 `check_type` 过滤），直接抛 `GuardBlockedError`，本命令一个字节都不写。

    只取 `forbidden_extensions` 这一类结论：同目录跑全部 synchro 规则会把
    "五表还不存在"也报成阻断，而那正是本命令马上要补上的东西。
    注意 `run_prevention_guard` 的 `blocked` 条目**不带** `check_type`，所以类型要从
    规则库里按 `rule_id` 反查——直接读条目里的键会永远匹配不到（这条差点让门禁静默失效）。
    """
    from core.prevention_guard import run_prevention_guard
    from core.guard_cli_helpers import rules_file_for_root

    rp = rules_file_for_root(ROOT)
    if not rp.is_file():
        return
    with open(rp, "r", encoding="utf-8") as f:
        rule_types = {r.get("rule_id"): str(r.get("check_type", ""))
                      for r in json.load(f).get("rules", [])}
    rep = run_prevention_guard(rules_path=rp, software="synchro",
                              target=target_dir, record_hits=True)
    pollution = [r for r in rep.get("blocked", [])
                 if rule_types.get(r.get("rule_id")) == "forbidden_extensions"]
    if pollution:
        raise GuardBlockedError("synchro", pollution, rep)


def cmd_check_vissim(args):
    """第 3 周 VISSIM 2026 的入口门禁：学生版 600 s + 等需求红线 + 禁 .mer。"""
    from adapters import VISSIMAdapter, audit_vissim_inpx_pair

    adapter = VISSIMAdapter()
    result = {"preflight": adapter.preflight()}
    if args.base and args.opt:
        result["equal_demand_audit"] = audit_vissim_inpx_pair(args.base, args.opt)
    if args.submission:
        result["submission_gate"] = adapter.verify_outputs(args.submission)
    if not (args.base and args.opt) and not args.submission:
        print("[FAIL] 至少给出 --base/--opt 或 --submission 之一", file=sys.stderr)
        return 2

    if args.json:
        _print(result, True)
    else:
        print("VISSIM CHECK PASS")
        if "equal_demand_audit" in result:
            a = result["equal_demand_audit"]
            print("  demand : %.0f = %.0f veh/h (BASE == OPT)"
                  % (a["base"]["total_demand_veh_h"], a["opt"]["total_demand_veh_h"]))
            print("  sim    : BASE %.0fs / OPT %.0fs (limit 600s)"
                  % (a["base"]["sim_period_sec"] or 0, a["opt"]["sim_period_sec"] or 0))
        if "submission_gate" in result:
            g = result["submission_gate"]
            print("  files  : %d .inpx, %d .mer (forbidden)" % (g["inpx_count"], g["mer_count"]))
    return 0


def _record_adapter_failure(stage, exc):
    """
    四软件门禁失败的统一记账口：落一条待复盘草稿，返回 draft_id。

    check-transcad / check-arcgis 共用，保证"CLI 上跑挂一次 = 台账上多一条"，
    不必等到跑完整流水线才有草稿。
    """
    draft = REFLECT.capture_failure_draft(
        pending_lessons_path(default_paths()), exc.software, stage,
        str(exc.code), str(exc.message)[:400], dict(exc.context or {}))
    return draft["draft_id"]


def cmd_check_transcad(args):
    """
    TransCAD 6.0 三项硬门禁实机核对：B08 投影 → 6 必交文件 → 图件非零。

    与 check-vissim 的区别：这里的失败几乎必然发生（B01/B08 未解），所以**门禁失败本身
    就是有用的输出**——它把"缺哪份 .dvw""投影是 tcnoproj/eqc(0,0)"写成结构化证据，
    同时把失败自动记一条待复盘草稿，供修好后 `lesson-promote` 一键转正。
    """
    from adapters import TransCADAdapter

    adapter = TransCADAdapter()
    result = {"preflight": adapter.preflight(), "gates": {}, "drafts": []}
    ok = True

    try:
        result["gates"]["inputs"] = adapter.validate_inputs(
            args.model_dir, check_map_proj=not args.skip_proj)
    except AdapterGateError as exc:
        ok = False
        result["gates"]["inputs"] = {"ok": False, "error": exc.to_dict()}
        result["drafts"].append(_record_adapter_failure("validate_inputs", exc))

    try:
        result["gates"]["outputs"] = adapter.verify_outputs(
            args.model_dir, charts_dir=args.charts_dir, min_charts=args.min_charts)
    except AdapterGateError as exc:
        ok = False
        result["gates"]["outputs"] = {"ok": False, "error": exc.to_dict()}
        result["drafts"].append(_record_adapter_failure("verify_outputs", exc))

    result["ok"] = ok
    if args.json:
        _print(result, True)
    else:
        print("TRANSCAD CHECK %s" % ("PASS" if ok else "FAIL"))
        gi = result["gates"]["inputs"]
        if gi["ok"]:
            proj = gi["projection_check"]
            print("  proj   : PASS  utm=%s zone49=%s"
                  % (proj["has_utm"], proj["has_zone49_or_cm111"]))
        else:
            e = gi["error"]
            print("  proj   : FAIL  [%s] %s" % (e["code"], e["message"]))
        go = result["gates"]["outputs"]
        if go["ok"]:
            print("  files  : PASS  %d/6, charts=%d"
                  % (go["required_files_verified"], go["charts_verified"]))
        else:
            e = go["error"]
            print("  files  : FAIL  [%s] %s" % (e["code"], e["message"]))
            for name in (e.get("context") or {}).get("missing", []):
                print("           缺: %s" % name)
        if result["drafts"]:
            print("  已自动记账: %s（修好后 atsv.py lesson-promote 一键转正）"
                  % ", ".join(result["drafts"]))
    return 0 if ok else 3


def cmd_check_arcgis(args):
    """
    ArcGIS 10.8 对称入口：`.shp/.prj` UTM 49N 校验 + 出图/截图黑帧门禁。

    补齐四软件 CLI 对称性（transcad / vissim / synchro 早已有，ArcGIS 一直缺）。
    两个门禁都可独立启用：只查矢量就 `--shp-dir`，只查图就 `--images`。
    """
    from adapters import ArcGISAdapter

    if not args.shp_dir and not args.images:
        print("[FAIL] 至少给出 --shp-dir 或 --images 之一", file=sys.stderr)
        return 2

    adapter = ArcGISAdapter()
    result = {"preflight": adapter.preflight(), "gates": {}, "drafts": []}
    ok = True

    if args.shp_dir:
        try:
            result["gates"]["inputs"] = adapter.validate_inputs(
                args.shp_dir, require_utm49n=not args.no_utm_check)
        except AdapterGateError as exc:
            ok = False
            result["gates"]["inputs"] = {"ok": False, "error": exc.to_dict()}
            result["drafts"].append(_record_adapter_failure("validate_inputs", exc))

    if args.images:
        try:
            result["gates"]["outputs"] = adapter.verify_outputs(
                args.images, min_stddev=args.min_stddev, min_width=args.min_width)
        except AdapterGateError as exc:
            ok = False
            result["gates"]["outputs"] = {"ok": False, "error": exc.to_dict()}
            result["drafts"].append(_record_adapter_failure("verify_outputs", exc))

    result["ok"] = ok
    if args.json:
        _print(result, True)
    else:
        print("ARCGIS CHECK %s" % ("PASS" if ok else "FAIL"))
        gi = result["gates"].get("inputs")
        if gi is not None:
            if gi["ok"]:
                print("  shp/prj: PASS  %d 个 shp 全部 %s"
                      % (gi["checked_shps"], gi["crs"]))
            else:
                e = gi["error"]
                print("  shp/prj: FAIL  [%s] %s" % (e["code"], e["message"]))
                ctx = e.get("context") or {}
                for name in ctx.get("missing_prj", []):
                    print("           缺 .prj: %s" % name)
                for name in ctx.get("wrong_crs", []):
                    print("           非 UTM49N: %s" % name)
        go = result["gates"].get("outputs")
        if go is not None:
            if go["ok"]:
                for item in go["images"]:
                    print("  image  : PASS  %dx%d stddev=%.2f  %s"
                          % (item["width"], item["height"], item["stddev"],
                             os.path.basename(item["path"])))
            else:
                e = go["error"]
                print("  image  : FAIL  [%s] %s" % (e["code"], e["message"]))
        if result["drafts"]:
            print("  已自动记账: %s（修好后 atsv.py lesson-promote 一键转正）"
                  % ", ".join(result["drafts"]))
    return 0 if ok else 3


def cmd_preset_init(args):
    """
    从 `presets/` 仓库秒级派生某软件的标准 `.json` 规格 + `.py` 执行骨架。

    实现就是薄薄包一层 `presets/scaffold.py` 的 `scaffold_preset()`——刻意不复制逻辑，
    否则仓库里会存在两份"克隆规则"，迟早对不上。
    """
    from presets.scaffold import scaffold_preset

    try:
        res = scaffold_preset(software=args.software, out_dir=args.out_dir,
                              force=args.force)
    except (FileNotFoundError, ValueError) as exc:
        print("[FAIL] 派生失败: %s" % exc, file=sys.stderr)
        return 3

    if args.json:
        _print(res, True)
    else:
        print("PRESET %s -> %s" % (res["label"], res["out_dir"]))
        print("  spec  : %s" % res["spec_path"])
        print("  runner: %s" % res["runner_path"])
        for p in res["created"]:
            print("  新建: %s" % p)
        for p in res["skipped"]:
            print("  跳过（已存在，加 --force 覆盖）: %s" % p)
        print("  下一步: %s" % res["run_hint"])
    return 0


def cmd_guard(args):
    """
    v1.05 主动防重犯门禁：任务执行**前**按 knowledge/prevention_rules.json 拦错。

    与 `check-*` 系列的分工：`check-*` 是"这件事做完没有、对不对"的事后验收；
    `guard` 是"动手之前先看这条路以前有没有踩过坑"的事前拦截。`--record-hits`
    会原子递增命中规则的 `prevented_count`，让"成功阻止重犯多少次"可量化。
    """
    from core.prevention_guard import run_prevention_guard, REPO_SCOPE_EXCLUDE_DIRS

    rules = os.path.join(ROOT, "knowledge", "prevention_rules.json")
    if not os.path.isfile(rules):
        print("[FAIL] 缺少规则库: %s" % rules, file=sys.stderr)
        return 3

    rep = run_prevention_guard(
        rules_path=rules,
        software=args.software,
        target=args.target,
        base_inpx=args.base,
        opt_inpx=args.opt,
        record_hits=args.record_hits,
    )
    rep["repo_scope_excluded_dirs"] = sorted(REPO_SCOPE_EXCLUDE_DIRS)

    if args.json:
        _print(rep, True)
        return 0 if rep["ok"] else 3

    s = rep["summary"]
    print("GUARD %-9s %s   (%d evaluated: %d pass / %d warn / %d block / %d skip)"
          % (args.software.upper(), "PASS" if rep["ok"] else "FAIL",
             s["evaluated"], s["passed"], s["warnings"], s["blocked"], s["skipped"]))
    if args.target:
        print("  target: %s" % os.path.abspath(args.target))
    for item in rep["blocked"]:
        print("  BLOCK [%s] %s" % (item["rule_id"], item["title"]))
        print("        %s" % item["detail"])
        print("        修法: %s" % item["remediation"])
    for item in rep["warnings"]:
        print("  WARN  [%s] %s" % (item["rule_id"], item["title"]))
        print("        %s" % item["detail"])
    if args.record_hits:
        bumped = [i["rule_id"] for i in rep["blocked"] + rep["warnings"]]
        if bumped:
            print("  记账: %s 的 prevented_count 各 +1（knowledge/prevention_rules.json）"
                  % ", ".join(bumped))
        else:
            print("  记账: 本次无命中，prevented_count 未变")
    return 0 if rep["ok"] else 3


def cmd_learning_report(args):
    """
    v1.05 自学习遥测：知识库覆盖、四软件均衡度、待转正草稿、防重犯累计战果。

    只读不写知识库（除非给了 --out-md/--out-json），可在任意时刻反复跑。
    """
    from knowledge.learning_feedback_report import build_learning_feedback

    rep = build_learning_feedback(
        ROOT, out_md=args.out_md, out_json=args.out_json)
    if args.json:
        printable = {k: v for k, v in rep.items() if k != "markdown"}
        _print(printable, True)
    else:
        print(rep["markdown"])
    if args.out_md:
        print("[OK] Markdown -> %s" % os.path.abspath(args.out_md))
    if args.out_json:
        print("[OK] JSON     -> %s" % os.path.abspath(args.out_json))
    return 0


def cmd_catalog(args):
    """
    v1.06 统一预制件目录：薄包 presets/catalog_runner.py。

    刻意不复刻克隆/校验逻辑——两份实现迟早会对不上（v1.04 的 scaffold 与
    v1.05 的 manifest 就已经脱节过一轮）。这里只做入口转发与人类可读排版。
    """
    from presets.catalog_runner import (
        load_unified_catalog, scaffold_full_software_workspace, verify_catalog_integrity)

    if args.verify:
        res = verify_catalog_integrity(ROOT)
        if args.json:
            _print(res, True)
            return 0 if res["ok"] else 3
        print("CATALOG %s  (%d files checked across %d manifest(s))"
              % ("PASS" if res["ok"] else "FAIL", res["checked_files"],
                 len(load_unified_catalog(ROOT)["manifest_files"])))
        for miss in res["missing_files"]:
            print("  MISSING %s" % miss)
        return 0 if res["ok"] else 3

    if args.scaffold:
        out_dir = args.out_dir or os.path.join(ROOT, "output", "preset_%s" % args.scaffold)
        res = scaffold_full_software_workspace(
            args.scaffold, out_dir, root_dir=ROOT,
            include_cross_software=args.with_cross, force=args.force)
        if args.json:
            _print(res, True)
            return 0 if res["ok"] else 3
        print("SCAFFOLD %-8s -> %s" % (args.scaffold.upper(), res["out_dir"]))
        print("  created: %d   skipped: %d" % (res["created_count"], res["skipped_count"]))
        for path in res["created"]:
            print("    + %s" % os.path.basename(path))
        for rel in res["missing_sources"]:
            print("  MISSING SOURCE %s" % rel)
        return 0 if res["ok"] else 3

    cat = load_unified_catalog(ROOT)
    if args.json:
        _print(cat, True)
        return 0
    print("manifests: %s" % ", ".join(cat["manifest_files"]))
    for sw, entry in cat["software_presets"].items():
        print("%-8s json=%d py=%d prompt=%d rules=%d"
              % (sw.upper(), len(entry["json_templates"]), len(entry["py_runners"]),
                 len(entry["prompt_templates"]), len(entry["prevention_rules"])))
        for rel in entry["py_runners"]:
            print("         %s" % os.path.basename(rel))
    cross = cat["cross_software_presets"]
    print("CROSS    json=%d py=%d" % (len(cross["json_templates"]), len(cross["py_runners"])))
    for rel in cross["py_runners"]:
        print("         %s" % os.path.basename(rel))
    return 0


def cmd_lesson_promote(args):
    """
    把 knowledge/pending_lessons.json 里的一条「报错自动记账草稿」转正进 known_pitfalls.json。

    这是自学习闭环的另一半：跑崩时钩子自动落草稿，修好后一条命令转正，
    并自动重渲染 KNOWN_PITFALLS.md。
    """
    paths = default_paths()
    pdb = pending_lessons_path(paths)
    if not os.path.isfile(pdb):
        print("[FAIL] 没有待复盘草稿库: %s" % pdb, file=sys.stderr)
        print("       草稿只会在流水线某阶段抛错时自动生成。", file=sys.stderr)
        return 3
    # md_out 刻意传 None：钩子自带的 Markdown 渲染器是精简版，会丢掉
    # KNOWN_PITFALLS.md 顶部的更新时间/生成方式/勿手工编辑三行声明。
    # 统一交给 self_learning_core.render_markdown 出稿，保证全库只有一种版式。
    lesson = REFLECT.promote_draft_to_kb(
        pdb, paths["knowledge_db"], args.draft_id,
        title=args.title, reasoning=args.reasoning,
        root_cause=args.root_cause, verified_fix=args.fix,
        md_out=None,
    )
    rendered = K.render_markdown(K.load_db(paths["knowledge_db"]), paths["knowledge_md"])
    print("[OK] %s -> %s 已入库: %s（hit_count=%s）"
          % (args.draft_id, lesson["id"], lesson["title"], lesson["hit_count"]))
    print("     knowledge/KNOWN_PITFALLS.md 已同步重渲染（%d 条）" % rendered["lessons"])

    # v1.07：转正只是"人读得懂"，显式给出检查类型才算"机器拦得住"。
    # 未给 --synthesize-check-type 时保持 v1.06 行为（只入库不出规则）。
    synth = maybe_synthesize_rule(
        root_dir=ROOT,
        pitfall_id=lesson["id"],
        software=lesson["software"],
        title=lesson["title"],
        verified_fix=lesson["verified_fix"],
        check_type=args.synthesize_check_type,
        severity=args.rule_severity,
    )
    if synth:
        print("[GUARD] %s 已合成可执行规则 %s（severity=%s，created=%s）"
              % (lesson["id"], synth["rule"].get("rule_id"), args.rule_severity,
                 synth["created"]))
    return 0


def cmd_pending_lessons(args):
    """列出待复盘草稿（默认只看 status=open）。"""
    paths = default_paths()
    pdb = pending_lessons_path(paths)
    if not os.path.isfile(pdb):
        print("PENDING 0 条（%s 尚未生成）" % pdb)
        return 0
    with open(pdb, "r", encoding="utf-8") as f:
        db = json.load(f)
    drafts = db.get("drafts", [])
    if not args.all:
        drafts = [d for d in drafts if d.get("status") == "open"]
    if args.json:
        _print({"path": pdb, "count": len(drafts), "drafts": drafts}, True)
    else:
        print("PENDING %d 条 — %s" % (len(drafts), pdb))
        for d in drafts:
            print("  %-10s %-14s %-10s x%-3s %s"
                  % (d.get("draft_id"), d.get("software"), d.get("error_code"),
                     d.get("occurrences", 1), str(d.get("symptom"))[:60]))
    return 0 if drafts else 1


def cmd_run_week(args):
    """
    四软件周次一键预演/执行：薄包 `core.workflow_engine.run_workflow_file`。

    刻意不在 CLI 层重写任何编排逻辑——工作流的真相源是 `workflows/week*.json`，
    CLI 只负责把 `--week` 解析成文件、把结果打印成人能看懂的行。
    `--dry-run` 只核脚本存在与参数声明，不跑任何会写盘的步骤。
    """
    from core.workflow_engine import resolve_week_workflow, run_workflow_file

    wp = resolve_week_workflow(ROOT, args.week)
    rep = run_workflow_file(wp, root_dir=ROOT, dry_run=args.dry_run)

    # v1.09：把本轮结果落盘，供 `scripts/generate_holistic_status_report.py`
    # 引用"真实实跑状态"而不是靠人回忆。不写盘的 run-week 只能当场看。
    if getattr(args, "out_json", None):
        outp = args.out_json if os.path.isabs(args.out_json) else os.path.join(ROOT, args.out_json)
        os.makedirs(os.path.dirname(outp) or ".", exist_ok=True)
        with open(outp, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        rep["out_json"] = outp

    if args.json:
        _print(rep, True)
        return 0 if rep["ok"] else 3

    print("WEEK %s  %s  [%s]  steps=%d/%d"
          % (args.week, rep["workflow_id"], "DRY-RUN" if args.dry_run else "EXEC",
             rep["steps_evaluated"], rep["steps_total"]))
    for s in rep["steps"]:
        status = s["status"]
        mark = {"dry_run_ready": "PLAN", "pass": "PASS", "fail": "FAIL",
                "missing_script": "MISS"}.get(status, status.upper())
        line = "   %-6s %-28s %s" % (mark, s["id"], s["script"])
        if status == "missing_script":
            line += "  (required=%s)" % s["required"]
        elif status == "fail":
            line += "  rc=%s" % s.get("returncode")
        print(line)
        if status == "fail" and s.get("stderr_tail"):
            print("        stderr: %s" % s["stderr_tail"].strip().replace("\n", " | ")[:220])
    print("   -> %s" % ("OK" if rep["ok"] else "STOPPED (required step failed)"))
    return 0 if rep["ok"] else 3


def cmd_rule_health(args):
    """自学习规则健康度巡检：未转规则的经验、0 命中规则、高频草稿的规则类型建议。"""
    from core.rule_health_auditor import audit_self_learning_health

    rep = audit_self_learning_health(ROOT)
    if args.json:
        _print(rep, True)
        return 0

    c = rep["counts"]
    print("RULE HEALTH  verified_pitfalls=%d  active_rules=%d  coverage=%.3f"
          % (c["verified_pitfalls"], c["active_rules"],
             rep["pitfall_to_rule_coverage_ratio"]))
    print("             triggered=%d  dormant(0 命中)=%d  unlinked_pitfalls=%d"
          % (c["triggered_rules"], c["dormant_rules"], c["unlinked_pitfalls"]))
    if rep["triggered_rules"]:
        print("   已产生拦截:")
        for r in rep["triggered_rules"]:
            print("     %-14s %-9s x%d" % (r["rule_id"], r["software"], r["prevented_count"]))
    if rep["unlinked_pitfalls"]:
        print("   尚未转成可执行规则（%d 条，取前 8）:" % len(rep["unlinked_pitfalls"]))
        for p in rep["unlinked_pitfalls"][:8]:
            print("     %-9s %-9s %s" % (p.get("id"), p.get("software"), str(p.get("title"))[:52]))
    if rep["recurring_open_drafts"]:
        print("   可立即建规则的未闭合草稿:")
        for d in rep["recurring_open_drafts"]:
            print("     %-11s %-9s x%-3s -> %s"
                  % (d["draft_id"], d["software"], d["occurrences"],
                     d["recommended_check_type"] or "（未匹配，需人工指定）"))
    return 0


def cmd_config(args):
    paths = default_paths()
    p = load_profile(args.profile or paths["config"])
    print("PROFILE   : %s" % p.describe())
    print("OCR/CRS   : %s (EPSG %s)  bbox=%s  area=%.2f m2"
          % (p.spatial["crs_name"], p.epsg, p.bbox, p.area_m2))
    print("WINDOW    : %s  %dx%d  api=%s"
          % (p.window_policy.get("mode"), p.window_policy.get("fixed_width"),
             p.window_policy.get("fixed_height"), p.capture_api))
    print("REPORT    : %s %s %spt %.2fx  max %.1f MB"
          % (p.report_policy.get("page_size"), p.report_policy.get("font_family"),
             p.report_policy.get("body_pt"), float(p.report_policy.get("line_spacing")),
             p.max_docx_mb))
    print("PATHS     :")
    for k, v in p.resolve_paths().items():
        flag = "OK " if v.get("exists") else "!! "
        print("  %s%-18s %-16s %s" % (flag, k, v.get("provenance"), v.get("path")))
    conf = p.check_env_paths_conflict()
    if conf:
        print("CONFLICT  : env_paths.json 与 profile 声明冲突")
        for k, v in conf.items():
            print("  %s  profile=%s (exists=%s)  legacy=%s (exists=%s)"
                  % (k, v["profile"], v["profile_exists"], v["legacy"], v["legacy_exists"]))
    return 0


# ---------------------------------------------------------------- 入口
def build_parser():
    ap = argparse.ArgumentParser(
        prog="atsv", description="ATSV Unified Smart Platform v1.09 CLI "
                                 "(ArcGIS 10.8 / TransCAD 6.0 / VISSIM 2026 / Synchro 11)")
    ap.add_argument("--profile", default=None, help="自定义 machine_env_profile.json 路径")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("preflight", help="环境与软件路径自检")
    p.add_argument("--software", default=None, help="只检查与该软件相关的路径，如 TransCAD")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-windows-check", action="store_true")
    p.set_defaults(func=cmd_preflight)

    p = sub.add_parser("recall", help="任务前排雷召回")
    p.add_argument("--software", required=True)
    p.add_argument("--tag", default=None)
    p.add_argument("--keyword", default=None)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--mark-hit", action="store_true", help="命中即 hit_count+1")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_recall)

    p = sub.add_parser("capture", help="洁净窗口截图")
    p.add_argument("--title", required=True, help="窗口标题子串")
    p.add_argument("--out", default=None)
    p.add_argument("--mode", default="fixed", choices=["fixed", "maximize", "dialog"])
    p.add_argument("--best-of-n", type=int, default=1)
    p.add_argument("--trim-border", action="store_true")
    p.add_argument("--xtp", action="store_true", help="合成 ArcMap XTP 停靠面板")
    p.add_argument("--no-standardize", action="store_true", help="不改动目标窗口几何")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_capture)

    p = sub.add_parser("gate", help="对已有 DOCX 单独跑版面/POSIX 门禁")
    p.add_argument("--docx", required=True)
    p.add_argument("--layout", action="store_true")
    p.add_argument("--posix", action="store_true")
    p.add_argument("--no-size-gate", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("deliver", help="报告交付全链（版面→POSIX→PDF→洁净ZIP）")
    p.add_argument("--docx", required=True)
    p.add_argument("--no-pdf", action="store_true")
    p.add_argument("--no-layout", action="store_true")
    p.add_argument("--no-gate", action="store_true")
    p.add_argument("--skip-guard", action="store_true",
                   help="显式跳过交付前的 docx 主动防重犯门禁（v1.06）")
    p.add_argument("--zip-src", default=None)
    p.add_argument("--zip-out", default=None)
    p.add_argument("--require", nargs="*", default=None, help="ZIP 必需文件（相对 zip-src）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_deliver)

    p = sub.add_parser("lesson", help="沉淀一条新排雷经验")
    p.add_argument("--software", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--symptom", required=True)
    p.add_argument("--reasoning", required=True)
    p.add_argument("--root-cause", required=True)
    p.add_argument("--fix", required=True)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_lesson)

    p = sub.add_parser("lesson-promote",
                       help="把自动记账的失败草稿转正进 known_pitfalls.json")
    p.add_argument("--draft-id", required=True, help="如 DRAFT-001")
    p.add_argument("--title", required=True)
    p.add_argument("--reasoning", required=True)
    p.add_argument("--root-cause", required=True)
    p.add_argument("--fix", required=True)
    # v1.07：转正顺手把"已验解法"升级成机器可拦的规则。
    # 刻意用 choices 而不是自由字符串——写错一个字母就会生成一条永不命中的死规则，
    # 那比不生成更糟（台账里看着有防护，实际没拦）。
    p.add_argument("--synthesize-check-type", default=None,
                   choices=list(GUARD_CHECK_TYPES),
                   help="同时合成 GUARD-* 规则，指定检查类型；不给则只入库")
    p.add_argument("--rule-severity", default="block", choices=["block", "warn"])
    p.set_defaults(func=cmd_lesson_promote)

    p = sub.add_parser("pending-lessons", help="列出待复盘草稿")
    p.add_argument("--all", action="store_true", help="连已转正的也列出")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pending_lessons)

    p = sub.add_parser("utdf", help="生成 Synchro 11 UTDF 五表 CSV")
    p.add_argument("--spec", required=True, help="交叉口/干线 JSON 规格")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--skip-guard", action="store_true",
                   help="跳过生成后的 synchro 主动防重犯门禁（五表齐全且 0 个 .hst）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_utdf)

    p = sub.add_parser("check-vissim", help="VISSIM 学生版限额/等需求/禁 .mer 门禁")
    p.add_argument("--base", default=None, help="基准情景 .inpx")
    p.add_argument("--opt", default=None, help="优化情景 .inpx")
    p.add_argument("--submission", default=None, help="提交目录或 ZIP")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check_vissim)

    p = sub.add_parser("check-transcad", help="TransCAD B08 投影/6 必交文件/图件门禁")
    p.add_argument("--model-dir", required=True, help="如 0662-TransCAD-model")
    p.add_argument("--charts-dir", default=None)
    p.add_argument("--min-charts", type=int, default=12)
    p.add_argument("--skip-proj", action="store_true", help="跳过 B08 投影门禁")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check_transcad)

    p = sub.add_parser("check-arcgis", help="ArcGIS .shp/.prj UTM49N 与出图黑帧门禁")
    p.add_argument("--shp-dir", default=None, help="待检 .shp 所在目录")
    p.add_argument("--images", nargs="+", default=None, help="待检 PNG 出图（一个或多个）")
    p.add_argument("--min-width", type=int, default=800)
    p.add_argument("--min-stddev", type=float, default=2.0)
    p.add_argument("--no-utm-check", action="store_true", help="只查 .prj 是否存在，不校 UTM 49N")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check_arcgis)

    p = sub.add_parser("preset-init", help="从 presets/ 仓库派生某软件的规格与执行骨架")
    p.add_argument("--software", required=True,
                   choices=["arcgis", "transcad", "vissim", "synchro"])
    p.add_argument("--out-dir", required=True)
    p.add_argument("--force", action="store_true", help="覆盖已存在文件")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_preset_init)

    p = sub.add_parser("guard", help="v1.05 主动防重犯事前门禁（四软件 + DOCX/CMD/卫生）")
    p.add_argument("--software", default="all",
                   choices=["all", "arcgis", "transcad", "vissim", "synchro",
                            "docx", "cmd", "hygiene"])
    p.add_argument("--target", default=None, help="待检文件或目录")
    p.add_argument("--base", default=None, help="VISSIM BASE .inpx")
    p.add_argument("--opt", default=None, help="VISSIM OPT .inpx")
    p.add_argument("--record-hits", action="store_true",
                   help="命中即原子递增该规则的 prevented_count")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_guard)

    p = sub.add_parser("learning-report", help="v1.05 自学习与防重犯遥测报告")
    p.add_argument("--out-md", default=None)
    p.add_argument("--out-json", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_learning_report)

    p = sub.add_parser("catalog", help="v1.06 统一预制件目录（--list / --verify / --scaffold）")
    p.add_argument("--list", action="store_true", help="按四软件列出全部预制资产")
    p.add_argument("--verify", action="store_true", help="校验目录声明的文件在磁盘上全部存在")
    p.add_argument("--scaffold", default=None, choices=["arcgis", "transcad", "vissim", "synchro"],
                   help="派生该软件的全套 spec + runner + prompt 到 --out-dir")
    p.add_argument("--out-dir", default=None, help="--scaffold 的目标目录（缺省 output/preset_<sw>）")
    p.add_argument("--with-cross", action="store_true", help="同时派生跨软件报告/门禁预制件")
    p.add_argument("--force", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("run-week", help="v1.08 四软件周次一键编排（--week 1..4，支持 --dry-run）")
    p.add_argument("--week", required=True, choices=["1", "2", "3", "4"])
    p.add_argument("--dry-run", action="store_true", help="只核脚本存在与参数声明，不执行任何步骤")
    p.add_argument("--out-json", default=None,
                   help="把本轮实跑结果写到指定 JSON（相对仓库根），供整体现状报告引用")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_run_week)

    p = sub.add_parser("rule-health", help="v1.08 自学习规则健康度巡检与建规则建议")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_rule_health)

    p = sub.add_parser("render-kb", help="重渲染 KNOWN_PITFALLS.md")
    p.set_defaults(func=cmd_render_kb)

    p = sub.add_parser("config", help="打印 profile 解析结果与路径冲突")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("figures", help="核对图件：docx 内嵌媒体 vs 目录实际文件")
    p.add_argument("--docx", default=None, help="待核对 DOCX")
    p.add_argument("--dir", default=None, help="待核对图件目录")
    p.add_argument("--ext", default=".png,.jpg,.jpeg,.tif,.tiff", help="按扩展名筛选")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_figures)

    p = sub.add_parser("selftest", help="运行离线核心测试套件")
    p.set_defaults(func=cmd_selftest)

    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except AtsvError as exc:
        print("[FAIL] %s" % exc, file=sys.stderr)
        if exc.context.get("problems"):
            print("       %s" % json.dumps(exc.context["problems"], ensure_ascii=False),
                  file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("[ABORT] 用户中断", file=sys.stderr)
        return 130
    except AdapterGateError as exc:
        # 四软件硬门禁的失败态：错误码 + 现场字典都打出来，退出码与业务失败对齐为 3。
        print("[GATE FAIL] %s" % exc, file=sys.stderr)
        if exc.context:
            print("            %s" % json.dumps(exc.context, ensure_ascii=False, default=str),
                  file=sys.stderr)
        return 3
    except GuardBlockedError as exc:
        # 主动防重犯拦截：把被触发的规则、现场证据、已验证修法一并打出来，
        # 而不是只丢一句"被拦住了"。退出码与门禁失败一致为 3。
        print("[GUARD BLOCK] %s" % exc, file=sys.stderr)
        for rule in exc.blocked_rules:
            print("  [%s] %s" % (rule.get("rule_id", "?"), rule.get("title", "")), file=sys.stderr)
            print("        证据: %s" % rule.get("detail", ""), file=sys.stderr)
            print("        修法: %s" % rule.get("remediation", ""), file=sys.stderr)
        print("  如确认要绕过，加 --skip-guard（仅限已人工核对过的情况）", file=sys.stderr)
        return 3
    except Exception as exc:  # 未预期异常：保留栈，退出码区分
        import traceback
        traceback.print_exc()
        print("[FAIL] 未预期异常: %s" % exc, file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
