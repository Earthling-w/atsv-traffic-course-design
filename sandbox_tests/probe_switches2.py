# -*- coding: utf-8 -*-
"""探针：tcw.exe 开关附着式写法（-a<dbd> / -ai<macro>）是否能加载 UI 库并执行宏。"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_ROOT))

from adapters.transcad_adapter.tcad_driver import TransCAD6Driver, _cleanup_transcad_temp  # noqa: E402
from core.desktop_guard import terminate_whitelisted_process  # noqa: E402

DBD = str(KIT_ROOT / "sandbox_tests" / "gisdk_probe" / "BMP_SVR.DBD")


def run(drv, args, label, limit=15):
    started = time.monotonic()
    proc = subprocess.Popen([drv.tcw_exe] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            universal_newlines=True)
    timed_out = False
    while time.monotonic() - started < limit:
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    else:
        timed_out = True
    rc = proc.poll()
    if rc is None:
        terminate_whitelisted_process("tcw.exe")
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        rc = proc.poll()
    print("%-46s timed_out=%-5s rc=%-4s elapsed=%.1fs" % (label, timed_out, rc, time.monotonic() - started))
    terminate_whitelisted_process("tcw.exe")
    time.sleep(0.6)
    _cleanup_transcad_temp()
    return not timed_out


def main() -> None:
    drv = TransCAD6Driver()
    combos = [
        (["-q", "-a", DBD, "-ai", "BMP_SVR.Shutdown"], "q a dbd ai BMP_SVR.Shutdown"),
        (["-q", "-a", DBD, "-ai", "BMP_SVR|Shutdown"], "q a dbd ai BMP_SVR|Shutdown"),
        (["-q", "-a", DBD, "-ai", "Shutdown()"], "q a dbd ai Shutdown()"),
        (["-q", "-a", DBD, "-ai", "DDE", "Shutdown"], "q a dbd ai DDE Shutdown"),
    ]
    for args, label in combos:
        if run(drv, args, label):
            print("  >>> EXITED BY ITSELF")


if __name__ == "__main__":
    main()
