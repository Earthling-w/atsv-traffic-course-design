# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths, save_env_paths
from core.desktop_guard import IS_WINDOWS, ModalDialogWatchdog, terminate_whitelisted_process


class TransCAD6Driver:
    """Dual-channel TransCAD 6.0 Demo driver: LocalServer32 COM + GISDK rsccw CLI."""

    def __init__(self, env_paths: Optional[Dict[str, Any]] = None) -> None:
        self.env_paths = env_paths or load_env_paths()
        self.tcw_exe = self.env_paths["transcad6_exe"]
        self.rsccw_exe = self.env_paths["transcad6_rsccw"]
        self.macro_src = Path(__file__).resolve().parent / "macros" / "atsv_four_step.rsc"

    def compile_gisdk_macro(self, out_ui_db: Path) -> Dict[str, Any]:
        out_ui_db = Path(out_ui_db)
        out_ui_db.parent.mkdir(parents=True, exist_ok=True)
        if not Path(self.rsccw_exe).exists():
            return {"compiled": False, "error": "rsccw.exe not found: %s" % self.rsccw_exe}
        try:
            proc = subprocess.run(
                [self.rsccw_exe, "-c", "-u", str(out_ui_db), str(self.macro_src)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        except subprocess.TimeoutExpired:
            # rsccw.exe 在缺少可用 GISDK UI 数据库时会弹出模态错误框并阻塞；
            # 此处按非致命失败处理，交由 COM 通道继续探测。
            return {
                "compiled": False,
                "returncode": None,
                "timed_out": True,
                "ui_db": str(out_ui_db),
                "error": "rsccw.exe timed out (modal UI database error dialog)",
                "stdout": "",
                "stderr": "",
            }
        return {
            "compiled": proc.returncode == 0,
            "returncode": proc.returncode,
            "ui_db": str(out_ui_db),
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }

    def probe_channels(self, auto_update_config: bool = False) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "tcw_exists": Path(self.tcw_exe).exists(),
            "rsccw_exists": Path(self.rsccw_exe).exists(),
            "macro_src_exists": self.macro_src.exists(),
            "com_available": False,
            "com_error": None,
            "gisdk_compile": None,
            "recommended_channel": "gisdk_cli",
        }
        tmp_ui = KIT_ROOT / "sandbox_tests" / "compiled_atsv_macro.dbd"
        if result["rsccw_exists"] and result["macro_src_exists"]:
            result["gisdk_compile"] = self.compile_gisdk_macro(tmp_ui)

        if IS_WINDOWS and result["tcw_exists"]:
            watchdog = ModalDialogWatchdog(("tcw.exe",))
            watchdog.start()
            try:
                import win32com.client  # type: ignore

                srv = win32com.client.Dispatch("TransCAD.AutomationServer")
                # Safe read-only GISDK version query (ITransCAD exposes Function/RunMacro/Macro)
                ver = srv.Function("GetProgram")
                result["com_available"] = True
                result["com_program_info"] = str(ver)
                result["recommended_channel"] = "com"
            except Exception as exc:
                result["com_available"] = False
                result["com_error"] = str(exc)
                result["recommended_channel"] = "gisdk_cli"
            finally:
                result["watchdog_events"] = watchdog.stop()
                terminate_whitelisted_process("tcw.exe")

        if auto_update_config:
            self.env_paths["transcad_preferred_channel"] = result["recommended_channel"]
            save_env_paths(self.env_paths)
        return result

    def run_four_step_cli(self, job_ini: Path, ui_db: Path, timeout_sec: int = 300) -> Dict[str, Any]:
        """Unattended CLI execution of compiled GISDK macro with modal watchdog."""
        watchdog = ModalDialogWatchdog(("tcw.exe",))
        watchdog.start()
        try:
            proc = subprocess.run(
                [self.tcw_exe, "-q", "-a", str(ui_db), "-ai", "ATSV_RunFourStep", str(job_ini)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            return {
                "returncode": proc.returncode,
                "watchdog_events": watchdog.stop(),
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
            }
        finally:
            watchdog.stop()
            terminate_whitelisted_process("tcw.exe")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="TransCAD 6.0 Dual-Channel Driver")
    parser.add_argument("--probe", action="store_true", help="Probe COM & GISDK rsccw availability")
    parser.add_argument("--update-config", action="store_true", help="Persist recommended channel to env_paths.json")
    args = parser.parse_args()
    drv = TransCAD6Driver()
    if args.probe:
        print(json.dumps(drv.probe_channels(auto_update_config=args.update_config), indent=2, ensure_ascii=False))
