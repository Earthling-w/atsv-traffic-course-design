# -*- coding: utf-8 -*-
"""
adapters.synchro_adapter —— Synchro 11 / SimTraffic 适配层。

legacy 驱动（``synchro_wrapper.Synchro11Wrapper``）在本包内；v1.03 的统一契约
实现位于 ``adapters.unified.synchro_adapter``（原因见 ``adapters/__init__.py`` 的说明）。
此处做 PEP 562 惰性转发，保证 ``from adapters.synchro_adapter import
generate_utdf_bundle`` 这类写法可用。
"""
import importlib

_UNIFIED_FALLBACK = frozenset([
    "BaseTrafficAdapter",
    "AdapterGateError",
    "SynchroAdapter",
    "generate_utdf_bundle",
    "parse_synchro_summary_text",
    "UTDF_MOVEMENTS",
])


def __getattr__(name):
    if name not in _UNIFIED_FALLBACK:
        raise AttributeError("module %r has no attribute %r" % (__name__, name))
    unified = importlib.import_module("adapters.unified.synchro_adapter")
    value = getattr(unified, name)
    globals()[name] = value
    return value
