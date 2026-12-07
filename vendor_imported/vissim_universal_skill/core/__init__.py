# -*- coding: utf-8 -*-
"""
core — 通用桌面自动化底座（与具体软件无关）。

包含：
  win32_core        Per-Monitor DPI v2 + 纯 ctypes 键鼠/窗口/控件原语
  window_docker     进程白名单窗口停靠器
  browser_helper    独立新窗口浏览器启动器
  adaptive_locator  3 层自适应定位引擎
  auto_calibrator   零人工自校准器
  modal_watchdog    后台模态弹窗看门狗
  process_cleanup   进程套件清理器
  state_machine     断点续跑状态机
  reporting         通用图表与 Word 报告构建器
"""

__all__ = [
    "win32_core", "window_docker", "browser_helper", "adaptive_locator",
    "auto_calibrator", "modal_watchdog", "process_cleanup", "state_machine",
]
