# -*- coding: utf-8 -*-
"""
adapters.new_project_template — 新项目/新软件空白适配器模板。

迁移到 VISSIM / TransCAD / ArcMap / 任意新软件时，只需修改本目录下的 4 个位置：
  [1] 目标进程白名单与窗口类名：config/default_platform_config.json -> aux_window_policy
  [2] UI 定位配置：config/ui_atlas_blank.json（控件树提示 / OCR 关键词与 ROI / 归一化比例）
  [3] 输入/导出脚本：adapter.py 中的 launch / import_input / run / export_output / cleanup
  [4] 结果解析与报告模板：adapter.py 中的 parse_result 与 orchestrator 报告模板

其余 core/（DPI、键鼠、白名单停靠、3 层定位、看门狗、断点续跑）全部无需改动。
"""
from adapters.new_project_template.adapter import ProjectAdapterTemplate  # noqa: F401

__all__ = ["ProjectAdapterTemplate"]
