# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import Any, Dict, Optional

from adapters.arcmap_adapter.bridge_py3 import ArcMapBridge
from adapters.synchro_adapter.synchro_wrapper import Synchro11Wrapper
from adapters.transcad_adapter.tcad_driver import TransCAD6Driver
from adapters.vissim_adapter.vissim_zero_com_wrapper import VissimZeroComRunner


def build_adapter_registry(env_paths: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "arcmap": ArcMapBridge(env_paths),
        "transcad": TransCAD6Driver(env_paths),
        "synchro": Synchro11Wrapper(env_paths),
        "vissim": VissimZeroComRunner(env_paths),
    }
