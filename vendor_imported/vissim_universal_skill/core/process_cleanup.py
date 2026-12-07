# -*- coding: utf-8 -*-
"""
core.process_cleanup — 通用进程套件清理器（与具体软件无关）。

通过 taskkill 按可执行文件名批量结束目标进程套件，并返回可审计的尝试/成功清单。
适配层负责提供本软件的进程名列表，例如：
    kill_process_suite(["Synchro11.exe", "SynchroHelper.exe", "SimTraffic11.exe"])
"""
import subprocess
import time
from typing import Any, Dict, List, Sequence

from core import win32_core


def kill_process_suite(exe_names: Sequence[str], timeout: float = 8.0, settle: float = 0.5) -> Dict[str, Any]:
    """结束一组进程（大小写不敏感的 .exe 名称），返回尝试清单与已清理清单。

    在非 Windows 平台仅返回尝试清单，保证离线单元测试可安全运行。
    """
    attempted = [str(n) for n in exe_names]
    killed: List[str] = []
    if not win32_core.IS_WINDOWS:
        return {"attempted": attempted, "killed": killed, "platform": "non_windows_noop"}
    for exe in attempted:
        try:
            proc = subprocess.run(
                ["taskkill", "/F", "/IM", exe],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=float(timeout),
            )
            if proc.returncode == 0:
                killed.append(exe)
        except Exception:
            pass
    if settle > 0:
        time.sleep(settle)
    return {"attempted": attempted, "killed": killed, "platform": "windows"}
