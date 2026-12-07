# -*- coding: utf-8 -*-
"""Probe a VISSIM .inpx: open it, reveal the filter messages and print them verbatim."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import orchestrator.phase8_msg_read_v2 as R  # noqa: E402


def probe(inpx: Path, seconds: int = 35) -> dict:
    work = inpx.parent
    os.environ["PHASE8_WORK"] = str(work)
    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"], capture_output=True)
    time.sleep(1.5)
    proc = subprocess.Popen([R.VISSIM_EXE, str(inpx)], cwd=str(work))
    rows, shown = [], False
    deadline = time.time() + seconds
    while time.time() < deadline:
        time.sleep(1)
        for top in R._tops(proc.pid):
            if "初始化过滤器" in R._t(top) and not shown:
                if R._click(top, ["显示"]):
                    shown = True
                    time.sleep(1.5)
        if shown and not rows:
            for top in R._tops(proc.pid):
                for hwnd in [top] + R._kids(top):
                    if "SysListView32" in R._c(hwnd):
                        got = R.read_listview(hwnd, proc.pid)
                        if got:
                            rows = got
                            break
                if rows:
                    break
        if rows:
            break
    subprocess.run(["taskkill", "/F", "/PID", str(proc.pid), "/T"], capture_output=True)
    time.sleep(1)
    return {"inpx": str(inpx), "shown": shown, "rows": rows}


if __name__ == "__main__":
    result = probe(Path(sys.argv[1]).resolve(), int(sys.argv[2]) if len(sys.argv) > 2 else 35)
    print(json.dumps(result, ensure_ascii=False, indent=2))
