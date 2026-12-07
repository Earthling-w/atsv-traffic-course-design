# -*- coding: utf-8 -*-
"""
adapter.py — 新项目标准适配器骨架。

设计原则：core 提供“怎么做”（DPI/输入/定位/看窗/清理/续跑），
本适配器只回答“做什么”（对哪个进程、点哪些控件、导入什么、导出什么、怎么解析）。

修改点（仅这 4 处）：
  [1] PROCESS_WHITELIST / MAIN_WINDOW_CLASS / AUX_WINDOW_CLASSES  -> 目标进程与窗口类名
  [2] UI_ATLAS_PATH / LOCATOR_TIERS                              -> UI 定位配置
  [3] launch / import_input / run / export_output / cleanup       -> 输入/导出脚本
  [4] parse_result / REPORT_SECTIONS                              -> 结果解析与报告模板
"""
from typing import Any, Dict, List, Optional

from core import browser_helper, process_cleanup, win32_core  # noqa: F401
from core.adaptive_locator import AdaptiveLocator  # noqa: F401
from core.modal_watchdog import ModalWatchdog  # noqa: F401

MODIFICATION_POINTS = [
    "target_process_and_window_classes",
    "ui_locator_configuration",
    "input_and_export_scripts",
    "result_parser_and_report_template",
]


class ProjectAdapterTemplate:
    """空白适配器：所有方法均为可运行的最小骨架，按目标软件逐步填充。"""

    # [1] 目标进程白名单与窗口类名
    PROCESS_WHITELIST = ["yourapp.exe"]
    MAIN_WINDOW_CLASS = "TYourMainForm"
    AUX_WINDOW_CLASSES: List[str] = []
    MODAL_WINDOW_CLASSES: List[str] = []

    # [2] UI 定位配置
    UI_ATLAS_PATH = "adapters/new_project_template/config/ui_atlas_blank.json"
    LOCATOR_TIERS = ["win32_control", "ocr_dynamic", "normalized_ratio"]

    def __init__(self, config_path: str, atlas_path: Optional[str] = None, dry_run: bool = False) -> None:
        import json
        import os

        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.dry_run = dry_run or (not win32_core.IS_WINDOWS)
        self.locator = AdaptiveLocator(
            atlas_path=atlas_path or self.UI_ATLAS_PATH,
            cache_path=self.cfg.get("locator_policy", {}).get("cache_file", "config/ui_calibration_cache.json"),
            tesseract_exe=self.cfg.get("tesseract_exe", ""),
        )
        self.hwnd = 0
        self.watchdog = ModalWatchdog(self.MODAL_WINDOW_CLASSES, dry_run=self.dry_run) if self.MODAL_WINDOW_CLASSES else None
        self._ = os  # 保留 os 供后续填充脚本使用

    # [3] 输入/导出脚本：启动
    def launch(self) -> Dict[str, Any]:
        exe = self.cfg.get("app_exe", "")
        if self.dry_run:
            self.hwnd = 1001
            return {"ok": True, "dry_run": True, "hwnd": self.hwnd}
        if not exe:
            return {"ok": False, "error": "app_exe 未配置（禁止写入个人绝对路径，请用环境变量或自动探测）。"}
        import subprocess
        subprocess.Popen([exe])
        return {"ok": True, "exe": exe}

    # [3] 输入/导出脚本：导入输入文件
    def import_input(self, input_path: str) -> Dict[str, Any]:
        return {"ok": True, "action": "import_input", "path": input_path, "dry_run": self.dry_run}

    # [3] 输入/导出脚本：执行计算/仿真
    def run(self) -> Dict[str, Any]:
        return {"ok": True, "action": "run", "dry_run": self.dry_run}

    # [3] 输入/导出脚本：导出结果
    def export_output(self, out_path: str) -> Dict[str, Any]:
        return {"ok": True, "action": "export_output", "path": out_path, "dry_run": self.dry_run}

    # [3] 输入/导出脚本：进程套件清理
    def cleanup(self) -> Dict[str, Any]:
        return process_cleanup.kill_process_suite(self.PROCESS_WHITELIST)

    # [4] 结果解析与报告模板
    def parse_result(self, text: str, scenario_id: str = "") -> Dict[str, Any]:
        """示例：返回一个最小可用的结构化结果，替换为真实正则即可。"""
        return {"scenario_id": scenario_id, "raw_length": len(text), "metrics": {}}

    def open_report_in_browser(self, report_path: str) -> Dict[str, Any]:
        return browser_helper.open_in_new_browser_window(report_path, dry_run=self.dry_run)
