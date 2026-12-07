# -*- coding: utf-8 -*-
"""探针：用 INTERFACE 自动运行 + Exit() 是否可行（绕过 -ai 与种子 INTERFACE 阻塞）。"""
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
WORK = KIT_ROOT / "sandbox_tests" / "gisdk_iface"
LOG = KIT_ROOT / "sandbox_tests" / "probe_interface.log"
RSC = KIT_ROOT / "sandbox_tests" / "probe_interface.rsc"


def main() -> None:
    if WORK.exists():
        shutil.rmtree(str(WORK))
    WORK.mkdir(parents=True)
    for s in SEED_DIR.glob("BMP_SVR.*"):
        shutil.copy2(str(s), str(WORK / s.name))
    target = WORK / "BMP_SVR.DBD"
    rc = subprocess.run([str(TransCAD6Driver().rsccw_exe), "-c", "-u", str(target), str(RSC)],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        universal_newlines=True, timeout=30).returncode
    print("rsccw rc=%s" % rc)
    if LOG.exists():
        LOG.unlink()
    drv = TransCAD6Driver()
    started = time.monotonic()
    proc = subprocess.Popen([drv.tcw_exe, "-q", "-a", str(target)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            universal_newlines=True)
    timed_out = False
    while time.monotonic() - started < 25:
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
    print("timed_out=%s rc=%s elapsed=%.1f" % (timed_out, rc, time.monotonic() - started))
    print("log_exists=%s content=%r" % (LOG.exists(), LOG.read_text(encoding="utf-8", errors="replace") if LOG.exists() else ""))
    terminate_whitelisted_process("tcw.exe")
    time.sleep(0.8)
    print("temp_cleaned=%s" % _cleanup_transcad_temp())


if __name__ == "__main__":
    main()
