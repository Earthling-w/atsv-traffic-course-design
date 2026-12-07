# -*- coding: utf-8 -*-
"""
adapters.registry — 适配层注册表。

编排器 / MCP 服务器只依赖本注册表，而不直接 import 任何具体软件模块，
从而保证 core 与 orchestrator 在更换被控软件时零改动。
"""
import importlib
import os
from typing import Any, Dict, List

KIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ADAPTER_MODULES = {
    "synchro_reference": {
        "synchro_driver": "adapters.synchro_reference.synchro_driver",
        "simtraffic_driver": "adapters.synchro_reference.simtraffic_driver",
        "utdf_studio": "adapters.synchro_reference.utdf_studio",
        "report_parser": "adapters.synchro_reference.report_parser",
        "metrics_evaluator": "adapters.synchro_reference.metrics_evaluator",
        "process_suite": "adapters.synchro_reference.process_suite",
    },
    "new_project_template": {
        "adapter": "adapters.new_project_template.adapter",
    },
    "vissim_reference": {
        "adapter": "adapters.vissim_reference.adapter",
    },
}


def list_adapters() -> List[str]:
    return sorted(ADAPTER_MODULES.keys())


def get_adapter(name: str = "synchro_reference") -> Dict[str, Any]:
    """按名称加载适配器模块字典；未知名称抛出 ValueError 并提示可用列表。"""
    if name not in ADAPTER_MODULES:
        raise ValueError("Unknown adapter '{}'. Available: {}".format(name, list_adapters()))
    loaded = {}  # type: Dict[str, Any]
    for alias, mod_path in ADAPTER_MODULES[name].items():
        loaded[alias] = importlib.import_module(mod_path)
    loaded["_name"] = name
    return loaded


def get_adapter_entry(name: str = "synchro_reference", dry_run: Any = None, runs_root: Any = None) -> Dict[str, Any]:
    """Return a capability-contract adapter entry.

    For ``vissim_reference`` this instantiates the driver and exposes the
    ``validate/import/run/export/parse/cleanup`` capability map plus
    ``vissim_driver``. Config paths are resolved against the kit root so the
    lookup never depends on the caller's cwd. Synchro entries are returned
    unchanged (legacy 6-key dictionary) for full backward compatibility.
    """
    loaded = get_adapter(name)
    if name != "vissim_reference":
        return loaded

    cfg_dir = os.path.join(KIT_ROOT, "config")
    factory = loaded["adapter"].register_vissim_adapter
    entry = dict(
        factory(
            config_path=os.path.join(cfg_dir, "vissim_platform_config.json"),
            calibers_path=os.path.join(cfg_dir, "calibers.json"),
            atlas_path=os.path.join(cfg_dir, "vissim_ui_atlas.json"),
            dry_run=dry_run,
            runs_root=runs_root if runs_root is not None else os.path.join(KIT_ROOT, "runs"),
        )
    )
    entry["_name"] = name
    entry["vissim_driver"] = entry["driver"]
    return entry
