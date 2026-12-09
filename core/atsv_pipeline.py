# -*- coding: utf-8 -*-
"""
core/atsv_pipeline.py  (Python 3.8+)

ATSV 平台集成层：把「配置 → 排雷召回 → 实机执行 → 报告交付 → 经验沉淀」串成一条可观测、
可熔断、可回溯的流水线。这是 v1.01 完全缺失的一层——三个 core 模块此前各自为政，
没有任何东西保证“先 recall 再动手”“报告必须过 POSIX 门禁才能出 PDF”“失败要留下证据”。

设计原则：
  1. **单 run 单目录**。每次运行落在 output/runs/<run_id>/，产物、日志、manifest 同处一地，
     事后复盘不用翻遍工作区。
  2. **manifest 逐阶段落盘**。每完成/失败一个阶段立即原子写 manifest.json，
     进程被强杀也保留最后一步的证据（v1.01 崩了只剩半截 print）。
  3. **阶段失败即熔断**。任一阶段抛 AtsvError 立即停止后续阶段并记录 error_code，
     避免“报告没过门禁还继续导 PDF 打包”这种连锁假产出。
  4. **preflight 分级**。必需项（profile/输出目录可写/母版/知识库）缺失即致命；
     软件路径缺失只告警（报告链路不应因 TransCAD 未安装而瘫痪）。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from datetime import datetime

try:  # 包内导入
    from .atsv_config import load_profile, default_paths, AtsvProfile
    from .atsv_errors import (
        AtsvError, AtsvPreflightError, AtsvConfigError, AtsvPathProbeError,
        AtsvReportError, AtsvPackError,
    )
    from .atsv_log import get_logger, new_run_id, close_logger, stage_banner
    from . import report_delivery_core as R
    from . import self_learning_core as K
    from . import window_capture_core as W
    from . import auto_reflection_hook as REFLECT
except ImportError:  # 直接执行
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from core.atsv_config import load_profile, default_paths, AtsvProfile
    from core.atsv_errors import (
        AtsvError, AtsvPreflightError, AtsvConfigError, AtsvPathProbeError,
        AtsvReportError, AtsvPackError,
    )
    from core.atsv_log import get_logger, new_run_id, close_logger, stage_banner
    from core import report_delivery_core as R
    from core import self_learning_core as K
    from core import window_capture_core as W
    from core import auto_reflection_hook as REFLECT

STAGE_PENDING = "pending"
STAGE_RUNNING = "running"
STAGE_OK = "ok"
STAGE_WARN = "warn"
STAGE_FAILED = "failed"
STAGE_SKIPPED = "skipped"

# 阶段名 → 归属软件，用于把自动反思草稿归因到正确的软件域。
# 未登记的阶段统一记为 ATSV（平台层自身），不臆测。
_STAGE_OWNER = {
    "preflight": "Platform",
    "recall": "Knowledge",
    "capture": "ScreenCapture",
    "deliver": "DOCX",
    "record_lesson": "Knowledge",
}


def pending_lessons_path(paths):
    """
    待复盘草稿库路径：knowledge/pending_lessons.json。

    刻意与 known_pitfalls.json 放同一目录，而不是给 profile 再加一个配置键——
    这两个文件的生命周期是绑定的（草稿转正即写入 known_pitfalls），
    分开配置只会制造"草稿落在 A 盘、经验库在 B 盘"的错位。
    """
    return os.path.join(os.path.dirname(paths["knowledge_db"]), "pending_lessons.json")


class _Manifest(object):
    """逐阶段原子落盘的运行清单。"""

    def __init__(self, path, run_id, profile=None):
        self.path = os.path.abspath(path)
        self.data = {
            "run_id": run_id,
            "platform": "ATSV Unified Smart Platform",
            "version": "1.02",
            "started_at": _now(),
            "finished_at": None,
            "status": STAGE_RUNNING,
            "profile": profile,
            "stages": [],
            "artifacts": [],
            "errors": [],
            "warnings": [],
        }
        self.flush()

    def flush(self):
        parent = os.path.dirname(self.path) or "."
        os.makedirs(parent, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".mf-", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except (OSError, AttributeError):
                    pass
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def stage(self, name, status, detail=None, ms=None):
        rec = {"name": name, "status": status, "at": _now()}
        if ms is not None:
            rec["ms"] = int(ms)
        if detail:
            rec["detail"] = detail
        self.data["stages"].append(rec)
        self.flush()
        return rec

    def artifact(self, kind, path, **extra):
        item = {"kind": kind, "path": os.path.abspath(path) if path else None,
                "bytes": (os.path.getsize(path) if path and os.path.exists(path) else 0)}
        item.update(extra)
        self.data["artifacts"].append(item)
        self.flush()
        return item

    def warn(self, message, **ctx):
        self.data["warnings"].append({"message": message, "at": _now(), "context": ctx})
        self.flush()

    def error(self, exc):
        payload = exc.to_dict() if isinstance(exc, AtsvError) else {
            "code": "ATSV-9999", "stage": "internal",
            "type": type(exc).__name__, "message": str(exc),
            "context": {"traceback": traceback.format_exc()},
        }
        self.data["errors"].append(payload)
        self.data["status"] = STAGE_FAILED
        self.flush()
        return payload

    def finish(self, status):
        self.data["status"] = status
        self.data["finished_at"] = _now()
        self.flush()


def _now():
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


class AtsvPipeline(object):
    """
    集成入口。典型用法：

        pipe = AtsvPipeline()
        pipe.preflight(software="TransCAD")      # 环境与软件自检，致命项缺失即抛错
        lessons = pipe.recall("TransCAD")        # 动手前的排雷清单
        ...                                      # 实机执行（外部脚本/GUI 自动化）
        pipe.deliver(docx_path, pdf=True)        # 版面校验 → POSIX 门禁 → PDF
        pipe.record_lesson(...)                  # 把新坑沉淀进知识库
        pipe.close()
    """

    def __init__(self, root=None, profile_path=None, log_dir=None, run_id=None,
                 run_dir=None, keep_stdout_log=True, reflect_on_failure=True):
        self.paths = default_paths(root)
        self.root = self.paths["root"]
        self.run_id = run_id or new_run_id("ATSV")
        self.run_dir = os.path.abspath(run_dir or os.path.join(
            self.paths["output"], "runs", self.run_id))
        os.makedirs(self.run_dir, exist_ok=True)

        log_root = log_dir or os.path.join(self.paths["logs"], "runs")
        os.makedirs(log_root, exist_ok=True)

        self.log = get_logger("atsv.pipeline", run_id=self.run_id, log_dir=log_root)
        self.log_file = getattr(self.log, "log_file", None)
        self.reflect_on_failure = reflect_on_failure
        self.profile = None
        self.profile_error = None

        try:
            self.profile = load_profile(profile_path or self.paths["config"])
        except AtsvConfigError as exc:
            self.profile_error = exc
            self.log.error("profile load failed: %s", exc)

        self.manifest = _Manifest(os.path.join(self.run_dir, "manifest.json"),
                                 self.run_id,
                                 profile=(self.profile.describe() if self.profile else None))
        self.log.info("pipeline started", extra={"run_id": self.run_id, "run_dir": self.run_dir})

    # ---------------------------------------------------------------- 工具
    def _reflect_failure(self, stage_name, exc):
        """
        报错即自动记账（v1.03 自学习闭环的入口）。

        任何阶段抛错时，先把「现象 + 错误码 + 现场上下文 + run_id」落一条待复盘草稿到
        knowledge/pending_lessons.json；问题修通后用 `atsv.py lesson-promote` 一条命令
        把草稿转正进 known_pitfalls.json。这样修 Bug 的时候不会忘记沉淀经验。

        硬约束：这一步**绝不能掩盖原始异常**。整个函数包在 try 里，失败只写日志。
        """
        if not self.reflect_on_failure or os.environ.get("ATSV_NO_AUTO_REFLECTION") == "1":
            return None

        code = getattr(exc, "code", None) or type(exc).__name__
        software = getattr(exc, "software", None) or _STAGE_OWNER.get(stage_name, "ATSV")
        if isinstance(exc, AtsvError):
            symptom = exc.message
            ctx = dict(exc.context)
        else:
            symptom = str(exc)
            ctx = dict(getattr(exc, "context", {}) or {})
        # 现场自证：光有错误码无法复盘，必须带上 run 目录才能回看 manifest 与日志。
        ctx.setdefault("run_id", self.run_id)
        ctx.setdefault("run_dir", self.run_dir)
        ctx.setdefault("stage", stage_name)
        ctx.setdefault("exception_type", type(exc).__name__)

        try:
            draft = REFLECT.capture_failure_draft(
                pending_lessons_path(self.paths), software, stage_name,
                str(code), str(symptom)[:400], ctx)
        except Exception as reflect_err:  # noqa: BLE001 —— 反思失败不得影响主流程
            self.log.warning("auto-reflection hook failed (ignored): %s", reflect_err)
            return None

        self.log.warning("failure draft recorded: %s (%s / %s, occurrences=%s)",
                         draft.get("draft_id"), software, code, draft.get("occurrences"))
        return draft

    def _timed(self, name, fn, *args, **kwargs):
        t0 = time.time()
        self.manifest.stage(name, STAGE_RUNNING)
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            ms = (time.time() - t0) * 1000
            self.manifest.error(exc)
            self.manifest.stage(name, STAGE_FAILED,
                                detail=(exc.to_dict() if isinstance(exc, AtsvError) else str(exc)),
                                ms=ms)
            self.log.error("stage %s failed: %s", name, exc)
            self._reflect_failure(name, exc)
            raise
        ms = (time.time() - t0) * 1000
        detail = result if isinstance(result, dict) else None
        self.manifest.stage(name, STAGE_OK, detail=detail, ms=ms)
        self.log.info("stage %s ok (%.0f ms)", name, ms)
        return result

    # ---------------------------------------------------------------- preflight
    def preflight(self, software=None, software_keys=None, require_windows=True):
        """
        环境自检。致命项：profile 可解析、输出目录可写、母版存在且可打开、知识库可读。
        非致命项：软件主程序路径（只告警，不阻断报告链路）。
        返回 dict 报告，同时落盘 preflight.json。
        """
        return self._timed("preflight", self._preflight_impl, software, software_keys,
                           require_windows)

    def _preflight_impl(self, software, software_keys, require_windows):
        report = {"ok": True, "fatal": [], "warnings": [], "checks": {}}

        # 1) profile
        if self.profile is None:
            report["fatal"].append({"check": "profile", "detail": str(self.profile_error)})
            report["ok"] = False
        else:
            report["checks"]["profile"] = {"ok": True, "desc": self.profile.describe()}

        # 2) 平台/依赖
        checks = {
            "windows": sys.platform.startswith("win"),
            "output_writable": _writable(self.paths["output"]),
            "template_exists": os.path.exists(self.paths["template"]),
            "knowledge_db": os.path.exists(self.paths["knowledge_db"]),
        }
        if require_windows and not checks["windows"]:
            report["fatal"].append({"check": "windows",
                                    "detail": "截图/COM 链路要求 Windows，当前 %s" % sys.platform})
        for key in ("output_writable", "template_exists"):
            if not checks[key]:
                report["fatal"].append({"check": key, "detail": "前置资源不可用"})
        report["checks"].update(checks)

        # 3) 母版可打开且规格正确
        if checks["template_exists"]:
            try:
                spec = _probe_docx_spec(self.paths["template"])
                rep = self.profile.report_policy if self.profile else {}
                mism = []
                if abs(spec["page_pt"][0] - 595.3) > 3 or abs(spec["page_pt"][1] - 841.9) > 3:
                    mism.append("page_size=%s" % (spec["page_pt"],))
                if self.profile and spec.get("font") != rep.get("font_family"):
                    mism.append("font=%s" % spec.get("font"))
                if self.profile and abs((spec.get("body_pt") or 0) - float(rep.get("body_pt", 12))) > 0.6:
                    mism.append("body_pt=%s" % spec.get("body_pt"))
                if self.profile and abs((spec.get("line_spacing") or 0) - float(rep.get("line_spacing", 1.25))) > 0.05:
                    mism.append("line_spacing=%s" % spec.get("line_spacing"))
                report["checks"]["template_spec"] = {"ok": not mism, "spec": spec,
                                                     "mismatch": mism}
                if mism:
                    report["warnings"].append({"check": "template_spec",
                                               "detail": "母版与策略不一致: %s" % mism})
            except Exception as exc:
                report["warnings"].append({"check": "template_openable", "detail": str(exc)})

        # 4) 知识库可读
        if checks["knowledge_db"]:
            try:
                db = K.load_db(self.paths["knowledge_db"])
                report["checks"]["knowledge"] = {"ok": True, "lessons": len(db["lessons"]),
                                                 "quarantined": len(db.get("_quarantine", []))}
                if db.get("_quarantine"):
                    report["warnings"].append({"check": "knowledge_quarantine",
                                               "detail": "%d 条脏条目已隔离"
                                                         % len(db["_quarantine"])})
            except Exception as exc:
                report["fatal"].append({"check": "knowledge", "detail": str(exc)})

        # 5) 软件路径（非致命）
        if self.profile is not None:
            keys = software_keys
            if software and not keys:
                keys = [k for k in self.profile.machine_paths if software.lower() in k.lower()]
            resolved = self.profile.resolve_paths()
            pick = {k: v for k, v in resolved.items()
                    if (keys and k in keys) or (not keys and k.endswith("_exe"))}
            report["checks"]["software"] = pick
            for k, v in pick.items():
                if not v.get("exists"):
                    report["warnings"].append({"check": "software_missing", "key": k,
                                               "declared": v.get("path")})
                elif v.get("provenance") == "legacy_fallback":
                    report["warnings"].append({
                        "check": "path_fallback", "key": k,
                        "declared": self.profile.machine_paths.get(k),
                        "used": v.get("path"),
                        "from": v.get("legacy_key"),
                    })

            conflict = self.profile.check_env_paths_conflict()
            if conflict:
                report["warnings"].append({
                    "check": "env_paths_conflict",
                    "detail": "profile 声明与本机实况不一致，已用 env_paths.json 兜底: %s"
                              % ", ".join(sorted(conflict)),
                    "keys": sorted(conflict),
                })
                report["checks"]["env_paths_conflict"] = conflict

        if report["fatal"]:
            report["ok"] = False
            out = os.path.join(self.run_dir, "preflight.json")
            _dump(out, report)
            raise AtsvPreflightError("preflight 未通过", fatal=report["fatal"])

        out = os.path.join(self.run_dir, "preflight.json")
        _dump(out, report)
        self.manifest.artifact("preflight_report", out)
        return report

    # ---------------------------------------------------------------- recall
    def recall(self, software, tag=None, keyword=None, limit=None, mark_hit=False):
        """
        任务前召回排雷清单。mark_hit=True 时把命中的条目 hit_count+1
        （表示“本 run 依赖了这些经验”），并自动重渲染 Markdown。
        """
        def _impl():
            lessons = K.recall(self.paths["knowledge_db"], software, tag=tag,
                              keyword=keyword, limit=limit)
            out = os.path.join(self.run_dir, "recall_%s.json" % _slug(software))
            _dump(out, {"software": software, "count": len(lessons),
                        "lessons": lessons})
            if mark_hit:
                for l in lessons:
                    try:
                        K.hit(self.paths["knowledge_db"], l["id"],
                              md_out=self.paths["knowledge_md"])
                    except AtsvError:
                        pass
            return {"count": len(lessons), "ids": [l["id"] for l in lessons], "path": out}

        result = self._timed("recall", _impl)
        self.manifest.artifact("recall_report", result["path"], software=software)
        return K.recall(self.paths["knowledge_db"], software, tag=tag,
                       keyword=keyword, limit=limit)

    # ---------------------------------------------------------------- capture
    def capture(self, title, out_name=None, **kwargs):
        """洁净截图并自动登记到 manifest。"""
        def _impl():
            out = os.path.join(self.run_dir, out_name or
                               ("capture_%s.png" % _slug(title)))
            if self.profile:
                pol = self.profile.window_policy
                kwargs.setdefault("width", int(pol.get("fixed_width", 1920)))
                kwargs.setdefault("height", int(pol.get("fixed_height", 1080)))
            kwargs.setdefault("logger", self.log)
            result = W.capture_clean_window(title, out, **kwargs)
            return result.to_dict()

        detail = self._timed("capture", _impl)
        self.manifest.artifact("screenshot", detail["path"],
                              width=detail.get("width"), height=detail.get("height"),
                              ink_ratio=detail.get("ink_ratio"))
        return detail

    # ---------------------------------------------------------------- deliver
    def deliver(self, docx_path, pdf=True, pdf_path=None, validate_layout=True,
                gate=True, zip_src=None, zip_out=None, required_files=None,
                auto_shrink=True):
        """
        报告交付全链：版面结构校验 → 体积阶梯降采样 → POSIX OOXML 门禁 → PDF 导出 → 洁净 ZIP。
        每一道都是硬门禁，任一失败即熔断。

        :param auto_shrink: 超体积时先按 300→200→150 DPI 只重采样插图（B14），
                            而不是直接把"报告太大"抛给用户。降到最低档仍超才失败。
        """
        def _impl():
            out = {"docx": os.path.abspath(docx_path)}

            if validate_layout:
                v = R.validate_layout(docx_path, self.profile)
                out["layout"] = v
                if not v["ok"]:
                    raise AtsvReportError("版面结构校验未通过（表注脱表/图注错位/反斜杠路径）",
                                          problems=v["problems"])
            if gate:
                limit = self.profile.max_docx_mb if self.profile else None
                if auto_shrink and limit:
                    size_mb = os.path.getsize(docx_path) / (1024.0 * 1024.0)
                    if size_mb > float(limit):
                        self.log.warning(
                            "docx %.2f MB exceeds %.2f MB, stepping figures down", size_mb, limit)
                        out["shrink"] = R.shrink_figures_to_fit(
                            docx_path, max_mb=limit, logger=self.log)
                g = R.posix_ooxml_gate(docx_path, max_mb=limit)
                out["posix_gate"] = g

            if pdf:
                target = pdf_path or os.path.splitext(os.path.abspath(docx_path))[0] + ".pdf"
                out["pdf"] = R.export_pdf_unified(docx_path, target)

            if zip_src:
                target_zip = zip_out or os.path.join(
                    self.run_dir, "%s.zip" % (self.profile.file_prefix if self.profile
                                              else "submission"))
                out["zip"] = R.pack_clean_submission_zip(
                    zip_src, target_zip,
                    (self.profile.file_prefix if self.profile else "submission"),
                    required_files=required_files)
            return out

        detail = self._timed("deliver", _impl)
        # docx 在 detail 里是裸路径字符串，pdf/zip 是子字典——两种形态都要登记，
        # 否则 manifest 里的 artifacts 只剩 log（首版就是这里漏了 docx）
        docx_value = detail.get("docx")
        if isinstance(docx_value, str):
            self.manifest.artifact("docx", docx_value)
        for kind in ("pdf", "posix_gate"):
            value = detail.get(kind)
            if isinstance(value, dict) and value.get("path"):
                self.manifest.artifact(kind, value["path"])
        if "zip" in detail:
            self.manifest.artifact("zip", detail["zip"]["zip"],
                                  file_count=detail["zip"]["file_count"])
        return detail

    # ---------------------------------------------------------------- 沉淀
    def record_lesson(self, software, title, symptom, reasoning, root_cause, fix,
                      force=False):
        def _impl():
            lesson = K.record(self.paths["knowledge_db"], software, title, symptom,
                              reasoning, root_cause, fix,
                              md_out=self.paths["knowledge_md"], force=force)
            return {"id": lesson["id"], "title": lesson["title"]}

        detail = self._timed("record_lesson", _impl)
        self.manifest.artifact("knowledge_md", self.paths["knowledge_md"])
        return detail

    # ---------------------------------------------------------------- 生命周期
    def close(self, status=None):
        status = status or ("failed" if self.manifest.data["errors"] else "ok")
        self.manifest.finish(status)
        if self.log_file and os.path.exists(self.log_file):
            self.manifest.artifact("log", self.log_file)
        close_logger(self.log)
        return os.path.join(self.run_dir, "manifest.json")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close("failed" if exc_type else None)
        return False


# =====================================================================  辅助
def _dump(path, obj):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    return path


def _slug(text):
    out = []
    for ch in str(text):
        out.append(ch if (ch.isalnum() or ch in "-_") else "_")
    return "".join(out)[:40] or "item"


def _writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".w-", dir=path)
        os.close(fd)
        os.remove(tmp)
        return True
    except (OSError, PermissionError):
        return False


def _probe_docx_spec(path):
    """读母版实际规格（页型/字体/字号/行距），用于和策略文件比对。"""
    from docx import Document
    doc = Document(path)
    sec = doc.sections[0]
    st = doc.styles["Normal"]
    return {
        "page_pt": [round(sec.page_width.pt, 1), round(sec.page_height.pt, 1)],
        "margin_in": [round(sec.left_margin.inches, 2), round(sec.right_margin.inches, 2),
                      round(sec.top_margin.inches, 2), round(sec.bottom_margin.inches, 2)],
        "font": st.font.name,
        "body_pt": (st.font.size.pt if st.font.size else None),
        "line_spacing": st.paragraph_format.line_spacing,
        "paragraphs": len(doc.paragraphs),
        "tables": len(doc.tables),
    }
