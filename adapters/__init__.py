# -*- coding: utf-8 -*-
"""
adapters —— 交通软件适配层。

本包下同时存在两代适配器：

1. **legacy 子包**（v1.00 起）：``adapters.transcad_adapter.tcad_driver``、
   ``adapters.arcmap_adapter.bridge_py3``、``adapters.vissim_adapter.*``、
   ``adapters.synchro_adapter.*``。这些是按软件各自长出来的 COM / arcpy 驱动，
   被 ``adapters.registry`` 与 ``orchestrator/*`` 直接引用。

2. **unified 子包**（v1.03 起）：``adapters.unified.*``。四个软件统一
   ``preflight → validate_inputs → verify_outputs`` 契约 + 硬门禁。

为什么 unified 不是平铺在 ``adapters/`` 下（v1.03 落地说明）
------------------------------------------------------------
v1.03 套件原始设计是把 ``base_adapter.py`` / ``arcgis_adapter.py`` /
``transcad_adapter.py`` / ``vissim_adapter.py`` / ``synchro_adapter.py``
平铺进 ``adapters/``。但本机 ``adapters/`` 下已经存在 **同名包目录**
``transcad_adapter/``、``vissim_adapter/``、``synchro_adapter/``（各带
``__init__.py``）。CPython 的 ``FileFinder`` 先命中「带 ``__init__.py`` 的包目录」，
再回落到同名的 ``.py`` 模块——实测确认包目录胜出（见本文末 ``_IMPORT_PRECEDENCE_NOTE``）。
也就是说：平铺的五个 ``.py`` 会变成**永远无法导入的死文件**，而
``adapters/registry.py`` 对老包的引用又必须继续可用。两者不能共存于同一层。

因此把 v1.03 五模块整体放进 ``adapters/unified/``：文件名、类名、函数名、
错误码全部与套件原始文件**逐字节一致**，只是多套了一层命名空间。

``from adapters import TransCADAdapter`` 这类顶层写法仍然可用——通过 PEP 562
模块级 ``__getattr__`` 惰性转发，且**不在 ``import adapters`` 时执行任何导入**，
以免老链路（含 ArcGIS 的 Python 2.7 侧）因为多拉一个 Pillow 依赖而受影响。

_IMPORT_PRECEDENCE_NOTE:
    os.makedirs("pkg"); write "pkg/__init__.py" and "pkg.py";
    ``import pkg`` -> 命中 ``pkg/__init__.py``（package wins over module）。
"""

_LAZY_EXPORTS = {
    "BaseTrafficAdapter": ".unified",
    "AdapterGateError": ".unified",
    "ArcGISAdapter": ".unified",
    "TransCADAdapter": ".unified",
    "verify_map_utm49n_projection": ".unified",
    "VISSIMAdapter": ".unified",
    "audit_vissim_inpx_pair": ".unified",
    "SynchroAdapter": ".unified",
    "generate_utdf_bundle": ".unified",
}

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name):
    """PEP 562 惰性导出：只在真正取用某个符号时才 import adapters.unified。"""
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(
            "module %r has no attribute %r（可用: %s）" % (__name__, name, ", ".join(__all__))
        )
    import importlib

    module = importlib.import_module(target, __name__)
    value = getattr(module, name)
    globals()[name] = value  # 缓存，后续访问不再走 __getattr__
    return value


def __dir__():
    return sorted(list(globals().keys()) + __all__)
