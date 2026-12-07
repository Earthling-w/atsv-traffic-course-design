# -*- coding: utf-8 -*-
"""诊断：为何 bridge daemon 调用无响应（手工管道可响应）。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.bridge_py3 import ArcMapBridge  # noqa: E402

PY27 = r"C:\path\to\software\pycharm\python\ArcGISpython27\ArcGIS10.8\python.exe"
WORKER = str(KIT_ROOT / "adapters" / "arcmap_adapter" / "arcpy_worker_py27.py")
REQ = json.dumps({"action": "inspect_workspace",
                  "params": {"shp_dir": r"C:\path\to\software\traffic\transCAD\file\SiouxFalls_Shapefiles"}},
                 ensure_ascii=False) + "\n"


def trial(label, env, bufsize):
    print("=== %s ===" % label)
    proc = subprocess.Popen([PY27, WORKER, "--daemon"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, universal_newlines=True, encoding="utf-8",
                            errors="replace", bufsize=bufsize, env=env)
    started = time.monotonic()
    proc.stdin.write(REQ)
    proc.stdin.flush()
    print("wrote at %.2fs" % (time.monotonic() - started))

    def rd():
        line = proc.stdout.readline()
        print("reader got %d chars at %.2fs: %r" % (len(line), time.monotonic() - started, line[:80]))

    t = threading.Thread(target=rd, daemon=True)
    t.start()
    t.join(30)
    print("alive=%s rc=%s elapsed=%.2f" % (t.is_alive(), proc.poll(), time.monotonic() - started))
    try:
        proc.stdin.write("__EXIT__\n")
        proc.stdin.flush()
    except Exception:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    err = proc.stderr.read() or ""
    if err:
        print("stderr:", err[:500])


def main():
    bridge = ArcMapBridge()
    trial("clean-env bufsize=1", bridge._build_clean_env(), 1)
    trial("full-env bufsize=1", dict(os.environ), 1)
    trial("clean-env bufsize=-1", bridge._build_clean_env(), -1)


if __name__ == "__main__":
    main()
