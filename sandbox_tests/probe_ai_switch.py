# -*- coding: utf-8 -*-
"""探针：-ai 是否生效——用种子库自带 Macro "Shutdown"（内部 Exit()）验证。"""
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


def main() -> None:
    if WORK.exists():
        shutil.rmtree(str(WORK))
    WORK.mkdir(parents=True)
    for s in SEED_DIR.glob("BMP_SVR.*"):
        shutil.copy2(str(s), str(WORK / s.name))
    target = WORK / "BMP_SVR.DBD"
    drv = TransCAD6Driver()
    for macro in ("Shutdown", "BMP_SVR Dummy"):
        started = time.monotonic()
        proc = subprocess.Popen([drv.tcw_exe, "-q", "-a", str(target), "-ai", macro],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True)
        timed_out = False
        while time.monotonic() - started < 20:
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
        print("macro=%-14s timed_out=%s rc=%s elapsed=%.1f" % (macro, timed_out, rc, time.monotonic() - started))
        terminate_whitelisted_process("tcw.exe")
        time.sleep(0.8)
        _cleanup_transcad_temp()


if __name__ == "__main__":
    main()
