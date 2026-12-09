# -*- coding: utf-8 -*-
"""
adapters.transcad_adapter —— TransCAD 6.0 适配层。

本包是 v1.00 起的 legacy 驱动包（``tcad_driver.TransCAD6Driver`` 等），
``adapters.registry`` 与 ``orchestrator/*`` 直接依赖它。

v1.03 新增的统一契约实现位于 ``adapters.unified.transcad_adapter``。
由于本包目录会遮蔽同名的 ``.py`` 模块（CPython 的 FileFinder 先命中带
``__init__.py`` 的包目录），统一实现无法平铺在 ``adapters/`` 下，只能放进
``adapters/unified/``。为了让 ``from adapters.transcad_adapter import
verify_map_utm49n_projection`` 这类写法仍然成立，这里做一次 PEP 562 惰性转发：
本包真实存在的属性（legacy 驱动）照旧命中，取不到的再往 unified 兜一层。
"""
import importlib

_UNIFIED_FALLBACK = frozenset([
    "BaseTrafficAdapter",
    "AdapterGateError",
    "TransCADAdapter",
    "verify_map_utm49n_projection",
    "REQUIRED_TRANSCAD_FILES",
])


def __getattr__(name):
    if name not in _UNIFIED_FALLBACK:
        raise AttributeError("module %r has no attribute %r" % (__name__, name))
    unified = importlib.import_module("adapters.unified.transcad_adapter")
    value = getattr(unified, name)
    globals()[name] = value
    return value
