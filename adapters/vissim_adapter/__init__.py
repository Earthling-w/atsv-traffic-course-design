# -*- coding: utf-8 -*-
"""
adapters.vissim_adapter —— PTV VISSIM 适配层。

legacy 驱动（``vissim_zero_com_wrapper``）在本包内；v1.03 的统一契约实现位于
``adapters.unified.vissim_adapter``（原因见 ``adapters/__init__.py`` 的说明）。
此处做 PEP 562 惰性转发，保证 ``from adapters.vissim_adapter import
audit_vissim_inpx_pair`` 这类写法可用。
"""
import importlib

_UNIFIED_FALLBACK = frozenset([
    "BaseTrafficAdapter",
    "AdapterGateError",
    "VISSIMAdapter",
    "audit_vissim_inpx_pair",
    "parse_inpx_metadata",
    "STUDENT_MAX_SIM_SEC",
])


def __getattr__(name):
    if name not in _UNIFIED_FALLBACK:
        raise AttributeError("module %r has no attribute %r" % (__name__, name))
    unified = importlib.import_module("adapters.unified.vissim_adapter")
    value = getattr(unified, name)
    globals()[name] = value
    return value
