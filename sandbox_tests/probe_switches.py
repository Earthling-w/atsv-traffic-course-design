# -*- coding: utf-8 -*-
"""探针：暴力枚举 tcw.exe 命令行开关，寻找能真正执行宏并自行退出的组合。"""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_ROOT))

from adapters.transcad_adapter.tcad_driver import TransCAD6Driver, _cleanup_transcad_temp  # noqa: E402
from core.desktop_guard import terminate_whitelisted_process  # noqa: E402

SEED_DIR = Path(r"C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE")
WORK = KIT_ROOT / "sandbox_tests" / "gisdk_probe"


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
    print("%-40s timed_out=%-5s rc=%-4s elapsed=%.1fs" % (label, timed_out, rc, time.monotonic() - started))
    terminate_whitelisted_process("tcw.exe")
    time.sleep(0.6)
    _cleanup_transcad_temp()
    return not timed_out


def main() -> None:
    if not (WORK / "BMP_SVR.DBD").exists():
        WORK.mkdir(parents=True, exist_ok=True)
        for s in SEED_DIR.glob("BMP_SVR.*"):
            shutil.copy2(str(s), str(WORK / s.name))
    drv = TransCAD6Driver()
    dbd = str(WORK / "BMP_SVR.DBD")
    combos = [
        (["-q", "-m", "Shutdown"], "q m Shutdown"),
        (["-q", "-a", dbd, "-m", "Shutdown"], "q a dbd m Shutdown"),
        (["-q", "-m", "Shutdown", "-a", dbd], "q m Shutdown a dbd"),
        (["-m", "Shutdown", "-a", dbd], "m Shutdown a dbd (no q)"),
        (["-q", "-macro", "Shutdown", "-a", dbd], "q macro Shutdown a dbd"),
        (["-q", "-run", "Shutdown", "-a", dbd], "q run Shutdown a dbd"),
        (["-q", "-a", dbd, "-ai", "Shutdown", "-w"], "q a dbd ai Shutdown w"),
        (["-q", dbd, "-ai", "Shutdown"], "q dbd ai Shutdown"),
    ]
    for args, label in combos:
        if run(drv, args, label):
            print("  >>> EXITED BY ITSELF")


if __name__ == "__main__":
    main()
