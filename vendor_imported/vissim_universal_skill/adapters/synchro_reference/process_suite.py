# -*- coding: utf-8 -*-
"""
adapters.synchro_reference.process_suite — Synchro 11 进程套件清理。

Step 16 实机修复：必须同时清理 SynchroHelper.exe，否则其残留会阻塞下一批次的
TfrmReportSetup 报告导出。通用清理能力来自 core.process_cleanup。
"""
from typing import Any, Dict

from core.process_cleanup import kill_process_suite

SYNCHRO_PROCESS_SUITE = ["Synchro11.exe", "SynchroHelper.exe", "SimTraffic11.exe"]


def kill_synchro_suite(timeout: float = 8.0) -> Dict[str, Any]:
    return kill_process_suite(SYNCHRO_PROCESS_SUITE, timeout=timeout)
