# -*- coding: utf-8 -*-
"""Run v1.01 clean (zero nodeEval) VISSIM models using the AttachThreadInput focus trigger."""

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_v1_01"
ART = ROOT / "reports_v1_00_sim_real" / "artifacts" / "v101"
sys.path.insert(0, str(ROOT))
os.environ["PHASE8_WORK"] = str(WORK)

import orchestrator.phase8_msg_read_v2 as base_runner  # noqa: E402
from vissim_v101.vissim_clean_focus_trigger import activate_and_trigger_vissim_clean  # noqa: E402


def find_main(proc, deadline):
    seen = []
    while time.time() < deadline:
        for hwnd in base_runner._tops(proc.pid):
            rect = (ctypes.c_long * 4)()
            base_runner.U32.GetWindowRect(hwnd, ctypes.byref(rect))
            w, h = rect[2] - rect[0], rect[3] - rect[1]
            title = base_runner._t(hwnd)
            seen.append({"hwnd": hwnd, "title": title, "w": w, "h": h})
            if w >= 1200 and h >= 700 and ".inpx" in title:
                return hwnd, seen
        time.sleep(1.0)
    return 0, seen


def save_as_once(proc, target, state):
    for hwnd in base_runner._tops(proc.pid):
        if "另存为" not in base_runner._t(hwnd) or state.get("saved"):
            continue
        cb_ex = base_runner.U32.FindWindowExW(hwnd, 0, "ComboBoxEx32", None)
        cb = base_runner.U32.FindWindowExW(cb_ex, 0, "ComboBox", None) if cb_ex else 0
        edit = base_runner.U32.FindWindowExW(cb, 0, "Edit", None) if cb else base_runner.U32.FindWindowExW(hwnd, 0, "Edit", None)
        if edit:
            base_runner.U32.SendMessageW(edit, base_runner.WM_SETTEXT, 0, ctypes.c_wchar_p(str(target)))
            time.sleep(0.3)
            base_runner.U32.SendMessageW(hwnd, base_runner.WM_COMMAND, base_runner.IDOK, 0)
            state["saved"] = True


def run_model(name, budget=180.0):
    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"], capture_output=True)
    time.sleep(2.0)
    ts = time.time()
    proc = subprocess.Popen([base_runner.VISSIM_EXE, str(WORK / name)], cwd=str(WORK))
    main, seen = find_main(proc, ts + 120.0)
    result = {"model": name, "main_hwnd": main, "windows_seen": seen[-12:],
              "trigger": [], "saved_once": False}
    if not main:
        subprocess.run(["taskkill", "/F", "/PID", str(proc.pid), "/T"], capture_output=True)
        result["ok"] = False
        return result

    state = {"saved": False}
    for phase in range(2):
        trig = activate_and_trigger_vissim_clean(
            main,
            send_quick_mode=(phase == 0),
            send_alt_s_c_fallback=False,
        )
        result["trigger"].append({"phase": phase, **trig})
        deadline = time.time() + (25.0 if phase == 0 else 180.0)
        while time.time() < deadline:
            save_as_once(proc, WORK / (Path(name).stem + "_saved.inpx"), state)
            outs = base_runner.scan(WORK, ts)
            if len(outs["db"]) >= 3:
                break
            if proc.poll() is not None:
                break
            time.sleep(2.0)
        outs = base_runner.scan(WORK, ts)
        if len(outs["db"]) >= 3:
            break
    result["saved_once"] = state["saved"]
    base_runner.shot(ART / (Path(name).stem + "_post_trigger.png"))
    outs = base_runner.scan(WORK, ts)
    result["outputs"] = outs
    result["ok"] = len(outs["db"]) >= 3
    base_runner.U32.PostMessageW(main, base_runner.WM_CLOSE, 0, 0)
    time.sleep(3.0)
    subprocess.run(["taskkill", "/F", "/PID", str(proc.pid), "/T"], capture_output=True)
    time.sleep(1.5)
    result["elapsed_s"] = round(time.time() - ts, 1)
    return result


def main():
    ART.mkdir(parents=True, exist_ok=True)
    names = sys.argv[1:] or ["HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT_eq3600.inpx"]
    models = []
    for name in names:
        print("[V101] launching %s" % name, flush=True)
        res = run_model(name)
        models.append(res)
        print("[V101] %s ok=%s dbs=%d" % (
            name, res["ok"], len(res.get("outputs", {}).get("db", []))), flush=True)
    payload = {"work_dir": str(WORK), "models": models,
               "ok_count": sum(1 for m in models if m["ok"]), "total": len(models)}
    out = ART / "v101_clean_focus_runs.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[V101] evidence -> %s" % out, flush=True)
    return 0 if payload["ok_count"] == payload["total"] else 2


if __name__ == "__main__":
    sys.exit(main())
