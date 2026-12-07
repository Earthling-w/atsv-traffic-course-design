# -*- coding: utf-8 -*-
"""One-off diagnostic: enumerate VISSIM windows and test which action starts the simulation."""

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase10_eq3600"
ART = ROOT / "reports_v1_00_sim_real" / "artifacts" / "phase10_diag"
sys.path.insert(0, str(ROOT))
os.environ["PHASE8_WORK"] = str(WORK)

import orchestrator.phase8_msg_read_v2 as R  # noqa: E402


def snapshot(proc, tag):
    rows = []
    for h in R._tops(proc.pid):
        rect = (ctypes.c_long * 4)()
        R.U32.GetWindowRect(h, ctypes.byref(rect))
        rows.append({"hwnd": h, "title": R._t(h), "class": R._c(h),
                     "rect": [rect[0], rect[1], rect[2], rect[3]],
                     "visible": bool(R.U32.IsWindowVisible(h))})
    return rows


def main() -> int:
    ART.mkdir(parents=True, exist_ok=True)
    name = sys.argv[1] if len(sys.argv) > 1 else "HXL_Xifeng_BASE.inpx"
    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"], capture_output=True)
    time.sleep(2)
    ts = time.time()
    proc = subprocess.Popen([R.VISSIM_EXE, str(WORK / name)], cwd=str(WORK))
    log = {"model": name, "snapshots": [], "actions": []}

    for _ in range(12):
        time.sleep(5)
        snaps = snapshot(proc, "wait")
        log["snapshots"].append({"t": round(time.time() - ts, 1), "windows": snaps})
        if any(s["rect"][2] - s["rect"][0] >= 1200 for s in snaps):
            break

    main_hwnd = 0
    for s in log["snapshots"][-1]["windows"]:
        if s["rect"][2] - s["rect"][0] >= 1200 and s["rect"][3] - s["rect"][1] >= 700:
            main_hwnd = s["hwnd"]
    log["main_hwnd"] = main_hwnd
    R.U32.SetForegroundWindow(main_hwnd)
    time.sleep(1)
    R.shot(ART / (name + "_before_f5.png"))

    # Try F5 with no Ctrl+Q first; many clean models do not need quick mode.
    R._key(R.VK_F5, True)
    R._key(R.VK_F5, False)
    log["actions"].append({"action": "f5_only", "t": round(time.time() - ts, 1)})
    time.sleep(10)
    outs = R.scan(WORK, ts)
    log["outputs_after_f5_only"] = {k: len(v) for k, v in outs.items()}
    R.shot(ART / (name + "_after_f5_only.png"))
    log["snapshots"].append({"t": round(time.time() - ts, 1),
                             "windows": snapshot(proc, "after_f5")})

    if not any(outs[e] for e in ("db", "att", "rsr", "npe")):
        # fall back to the Phase 8 proven Ctrl+Q + F5 sequence
        R.U32.SetForegroundWindow(main_hwnd)
        time.sleep(0.5)
        R._key(R.VK_CONTROL, True)
        R._key(R.VK_Q, True)
        R._key(R.VK_Q, False)
        R._key(R.VK_CONTROL, False)
        time.sleep(0.5)
        R._key(R.VK_F5, True)
        R._key(R.VK_F5, False)
        log["actions"].append({"action": "ctrlq_f5", "t": round(time.time() - ts, 1)})
        for _ in range(12):
            time.sleep(10)
            outs = R.scan(WORK, ts)
            if any(outs[e] for e in ("db", "att", "rsr", "npe")):
                break
        log["outputs_after_ctrlq_f5"] = {k: len(v) for k, v in outs.items()}
        R.shot(ART / (name + "_after_ctrlq_f5.png"))

    log["snapshots"].append({"t": round(time.time() - ts, 1),
                             "windows": snapshot(proc, "final")})
    log["final_outputs"] = R.scan(WORK, ts)
    log["elapsed_s"] = round(time.time() - ts, 1)
    R.U32.PostMessageW(main_hwnd, R.WM_CLOSE, 0, 0)
    time.sleep(3)
    subprocess.run(["taskkill", "/F", "/PID", str(proc.pid), "/T"], capture_output=True)

    out = ART / (name + "_diag.json")
    out.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"main": main_hwnd, "actions": log["actions"],
                      "f5_only": log.get("outputs_after_f5_only"),
                      "ctrlq_f5": log.get("outputs_after_ctrlq_f5"),
                      "final": {k: len(v) for k, v in log["final_outputs"].items()},
                      "log": str(out)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
