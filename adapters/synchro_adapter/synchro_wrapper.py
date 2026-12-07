# -*- coding: utf-8 -*-
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths
from core.desktop_guard import BaseDesktopDriver, IS_WINDOWS, ModalDialogWatchdog, terminate_whitelisted_process


class Synchro11Wrapper:
    """Wrapper unifying Synchro 11 & SimTraffic sub-mode (no standalone SimTraffic11.exe)."""

    def __init__(self, env_paths: Optional[Dict[str, Any]] = None) -> None:
        self.env_paths = env_paths or load_env_paths()
        self.synchro_exe = self.env_paths["synchro11_exe"]
        self.desktop = BaseDesktopDriver("Synchro11.exe")

    def build_simtraffic_cmd(self, syn_file: Path) -> List[str]:
        """Exact audited invocation: Synchro11.exe SimTraffic <file.syn>."""
        return [self.synchro_exe, "SimTraffic", str(syn_file)]

    def launch_and_dock_synchro(self, input_file: Path, simtraffic_mode: bool = False) -> Dict[str, Any]:
        cmd = self.build_simtraffic_cmd(input_file) if simtraffic_mode else [self.synchro_exe, str(input_file)]
        if not IS_WINDOWS:
            return {"launched": False, "mock": True, "cmd": cmd}
        watchdog = ModalDialogWatchdog(("Synchro11.exe",))
        watchdog.start()
        proc = subprocess.Popen(cmd)
        try:
            dock_info = self.desktop.dock_left_mandatory()
            return {"launched": True, "pid": proc.pid, "cmd": cmd, "dock": dock_info}
        finally:
            watchdog.stop()

    def cleanup(self) -> None:
        terminate_whitelisted_process("Synchro11.exe")
