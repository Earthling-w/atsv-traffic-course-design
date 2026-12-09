# -*- coding: utf-8 -*-
"""
core/atsv_errors.py  (Python 3.8+)

统一异常体系。设计原则：
  1. 每个异常携带稳定的错误码 ``code``，便于 CI / 门禁脚本按码判定而不靠字符串匹配。
  2. 每个异常携带 ``context`` 字典，落盘到 run manifest，排雷时不必复现现场。
  3. 全部继承 AtsvError，调用方可在集成层用单条 except 做熔断兜底。

错误码分段：
  ATSV-1xxx  配置与环境
  ATSV-2xxx  截图与窗口
  ATSV-3xxx  报告渲染与 OOXML 门禁
  ATSV-4xxx  交付打包
  ATSV-5xxx  知识库
"""
from __future__ import annotations


class AtsvError(Exception):
    """所有 ATSV 业务异常的基类。"""

    code = "ATSV-0000"
    stage = "unknown"

    def __init__(self, message, **context):
        super(AtsvError, self).__init__(message)
        self.message = str(message)
        self.context = dict(context)

    def to_dict(self):
        return {
            "code": self.code,
            "stage": self.stage,
            "type": type(self).__name__,
            "message": self.message,
            "context": self.context,
        }

    def __str__(self):
        if not self.context:
            return "[%s] %s" % (self.code, self.message)
        kv = ", ".join("%s=%r" % (k, v) for k, v in sorted(self.context.items()))
        return "[%s] %s (%s)" % (self.code, self.message, kv)


# ---------------------------------------------------------------- 1xxx 配置
class AtsvConfigError(AtsvError):
    """配置缺失、结构非法、取值越界。"""
    code = "ATSV-1001"
    stage = "config"


class AtsvProfileSchemaError(AtsvConfigError):
    """machine_env_profile.json 结构不符合 schema。"""
    code = "ATSV-1002"
    stage = "config"


class AtsvPathProbeError(AtsvConfigError):
    """配置声明的本机路径不存在（非致命时由调用方降级）。"""
    code = "ATSV-1003"
    stage = "config"


class AtsvPreflightError(AtsvError):
    """preflight 环境校验未通过，禁止继续执行。"""
    code = "ATSV-1004"
    stage = "preflight"


# ---------------------------------------------------------------- 2xxx 截图
class AtsvCaptureError(AtsvError):
    """截图链路异常。"""
    code = "ATSV-2001"
    stage = "capture"


class AtsvWindowNotFoundError(AtsvCaptureError):
    """按标题未匹配到目标窗口。"""
    code = "ATSV-2002"
    stage = "capture"


class AtsvBlankFrameError(AtsvCaptureError):
    """截到空白/未重绘帧，且多帧择优后仍为空白。"""
    code = "ATSV-2003"
    stage = "capture"


# ---------------------------------------------------------------- 3xxx 报告
class AtsvReportError(AtsvError):
    """报告渲染异常。"""
    code = "ATSV-3001"
    stage = "report"


class AtsvPosixGateError(AtsvReportError):
    """POSIX OOXML 门禁未通过（存在反斜杠路径或目录条目）。"""
    code = "ATSV-3002"
    stage = "gate"


class AtsvDocSizeGateError(AtsvReportError):
    """DOCX 体积超过策略上限。"""
    code = "ATSV-3003"
    stage = "gate"


class AtsvPdfExportError(AtsvReportError):
    """PDF 导出在所有后端上均失败。"""
    code = "ATSV-3004"
    stage = "deliver"


# ---------------------------------------------------------------- 4xxx 打包
class AtsvPackError(AtsvError):
    """交付 ZIP 打包异常。"""
    code = "ATSV-4001"
    stage = "pack"


class AtsvBundleIncompleteError(AtsvPackError):
    """必需交付文件缺失或为空。"""
    code = "ATSV-4002"
    stage = "pack"


# ---------------------------------------------------------------- 5xxx 知识库
class AtsvKnowledgeError(AtsvError):
    """知识库读写异常。"""
    code = "ATSV-5001"
    stage = "knowledge"


class AtsvKnowledgeCorruptError(AtsvKnowledgeError):
    """known_pitfalls.json 无法解析，已备份并重建。"""
    code = "ATSV-5002"
    stage = "knowledge"


# ---------------------------------------------------------------- 6xxx 软件自动化（COM）
class AtsvAutomationError(AtsvError):
    """GUI/COM 自动化失败（多见于 TransCAD GISDK 宏与无窗口服务）。"""
    code = "ATSV-6001"
    stage = "automation"


class AtsvAutomationModalError(AtsvAutomationError):
    """目标软件弹出模态对话框（TransCAD 的 #32770 'Note'）并阻塞调用。"""
    code = "ATSV-6002"
    stage = "automation"


class AtsvAutomationTimeoutError(AtsvAutomationError):
    """COM 调用超过配置时限仍未返回；后台线程可能仍在运行。"""
    code = "ATSV-6003"
    stage = "automation"


__all__ = [
    "AtsvError",
    "AtsvConfigError", "AtsvProfileSchemaError", "AtsvPathProbeError", "AtsvPreflightError",
    "AtsvCaptureError", "AtsvWindowNotFoundError", "AtsvBlankFrameError",
    "AtsvReportError", "AtsvPosixGateError", "AtsvDocSizeGateError", "AtsvPdfExportError",
    "AtsvPackError", "AtsvBundleIncompleteError",
    "AtsvKnowledgeError", "AtsvKnowledgeCorruptError",
    "AtsvAutomationError", "AtsvAutomationModalError", "AtsvAutomationTimeoutError",
]
