# -*- coding: utf-8 -*-
"""探针：用 COM RunMacro 执行已编译 UI 库中的宏（-ai 在本 Demo 构建中无效时的替代通道）。"""
from __future__ import annotations

import gc
import json
import sys
import time
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_ROOT))

from adapters.transcad_adapter.tcad_driver import _cleanup_transcad_temp  # noqa: E402
from core.desktop_guard import terminate_whitelisted_process  # noqa: E402

DBD = str(KIT_ROOT / "sandbox_tests" / "gisdk_probe" / "BMP_SVR.DBD")


def attempt(ui_arg: str) -> dict:
    import pythoncom  # type: ignore
    import win32com.client  # type: ignore

    pythoncom.CoInitialize()
    srv = None
    out = {"ui_arg": ui_arg}
    t0 = time.monotonic()
    try:
        srv = win32com.client.Dispatch("TransCAD.AutomationServer")
        out["program"] = str(srv.Function("GetProgram"))
        out["ret"] = str(srv.Function("RunMacro", "Shutdown", ui_arg))
        out["ok"] = True
    except Exception as exc:  # noqa: BLE001
        out["ok"] = False
        out["error"] = "%s: %s" % (type(exc).__name__, exc)
    finally:
        srv = None
        gc.collect()
        pythoncom.CoUninitialize()
        out["elapsed"] = round(time.monotonic() - t0, 2)
    return out


def main() -> None:
    for ui_arg in ("BMP_SVR", DBD):
        print(json.dumps(attempt(ui_arg), indent=2))
        terminate_whitelisted_process("tcw.exe")
        time.sleep(0.8)
        print("temp:", _cleanup_transcad_temp())


if __name__ == "__main__":
    main()
