# -*- coding: utf-8 -*-
"""ATSV v1.46 Week-3 driver: sanitize models, run real VISSIM 2026 (QuickMode+F5), capture native .fzp KPIs."""
from __future__ import print_function

import ctypes
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.vissim_xml_and_kpi_v146 import (
    parse_vissim_fzp_kpis,
    sanitize_and_enable_native_outputs_inpx,
    verify_fresh_vissim_output,
)

WEEK2 = REPO_ROOT / "output" / "week2_rework_v146"
OUT = REPO_ROOT / "output" / "week3_vissim_v146"
SRC = REPO_ROOT / "output" / "ATSV_v143_week3" / "vissim_stage"
VISSIM_EXE = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"
RUN_WAIT_S = 200.0


def load_handoff_v146():
    p = WEEK2 / "week2_handoff_v146.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("week2_gate_status") != "WEEK2_GATE_PASS":
        raise RuntimeError("WEEK2_GATE_BLOCKED: %s" % data.get("gate_failures"))
    return data


def launch_real_vissim_f5_v146(vissim_exe, inpx_path, screenshot_path, run_wait_s=RUN_WAIT_S):
    """Launch Vissim260 maximized, QuickMode(Ctrl+Q) + F5, wait for .fzp, Ctrl+S, screenshot, close."""
    from ctypes import wintypes
    from PIL import ImageGrab

    inpx_path = Path(inpx_path)
    t_epoch = time.time()
    res = {
        "mode": "REAL_GUI_F5_FZP",
        "inpx": str(inpx_path),
        "launch_epoch": t_epoch,
        "pid": None,
        "quickmode_sent": False,
        "f5_sent": False,
        "ctrl_s_sent": False,
        "screenshot_captured": False,
        "fzp_paths": [],
        "error": None,
    }
    if not os.path.isfile(vissim_exe):
        res["error"] = "VISSIM_EXE_MISSING"
        return res

    model_dir = inpx_path.parent
    results_dir = model_dir / (inpx_path.stem + ".results")
    results_dir.mkdir(parents=True, exist_ok=True)
    res["results_dir"] = str(results_dir)

    proc = subprocess.Popen([vissim_exe, str(inpx_path)], cwd=str(results_dir))
    res["pid"] = int(proc.pid)
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    CHILDPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _find_hwnd(pid, require_title=None):
        found = []

        def _cb(h, _lp):
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
            if int(pv.value) == int(pid) and user32.IsWindowVisible(h):
                tb = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(h, tb, 256)
                low = tb.value.lower()
                if "vissim" in low and (not require_title or require_title.lower() in low):
                    found.append((int(h), tb.value))
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return found[0] if found else (None, "")

    def _click_ignore(pid):
        clicked = [0]

        def _top(h, _lp):
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
            if int(pv.value) != int(pid) or not user32.IsWindowVisible(h):
                return True

            def _child(ch, _lp2):
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(ch, buf, 256)
                txt = buf.value.strip()
                if txt in ("忽略", "Ignore", "&Ignore") or "忽略" in txt:
                    user32.SendMessageW(ch, 0x00F5, 0, 0)
                    clicked[0] += 1
                return True

            user32.EnumChildWindows(h, CHILDPROC(_child), 0)
            return True

        user32.EnumWindows(WNDENUMPROC(_top), 0)
        return clicked[0]

    def _dismiss_32770(pid):
        closed = [0]

        def _cb(h, _lp):
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
            if int(pv.value) != int(pid) or not user32.IsWindowVisible(h):
                return True
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(h, cls, 128)
            if cls.value == "#32770":
                for ctrl in (2, 1):
                    btn = user32.GetDlgItem(h, ctrl)
                    if btn:
                        user32.SendMessageW(btn, 0x00F5, 0, 0)
                        closed[0] += 1
                        return True
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return closed[0]

    hwnd = None
    try:
        # VISSIM first shows a splash screen ("PTV Vissim") and then loads the network.
        # Only once the main window title carries the model file name is the canvas ready.
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline and proc.poll() is None:
            hwnd, title = _find_hwnd(proc.pid, require_title=inpx_path.name)
            if hwnd:
                res["window_title"] = title
                break
            time.sleep(0.5)
        if hwnd:
            res["load_wait_s"] = round(time.monotonic() - (t_epoch), 1)
            time.sleep(6.0)  # let the network canvas finish drawing
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
            user32.SetForegroundWindow(hwnd)
            time.sleep(2.5)
            res["dialogs_dismissed"] = _dismiss_32770(proc.pid)
            res["ignored_dialogs"] = _click_ignore(proc.pid)
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.8)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            cx = int((rect.left + rect.right) / 2)
            cy = int((rect.top + rect.bottom) / 2)
            user32.SetCursorPos(cx, cy)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.6)
            # Ctrl+Q -> QuickMode
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x51, 0, 0, 0)
            user32.keybd_event(0x51, 0, 2, 0)
            user32.keybd_event(0x11, 0, 2, 0)
            time.sleep(1.2)
            res["quickmode_sent"] = True
            # F5 -> start simulation (real keyboard event with scan code)
            user32.keybd_event(0x74, 0x3F, 0, 0)
            time.sleep(0.15)
            user32.keybd_event(0x74, 0x3F, 2, 0)
            res["f5_sent"] = True

            wait_deadline = time.monotonic() + max(20.0, float(run_wait_s))
            last_size = -1
            stable_count = 0
            fzps = []
            while time.monotonic() < wait_deadline:
                res["ignored_dialogs"] = res.get("ignored_dialogs", 0) + _click_ignore(proc.pid)
                fzps = []
                for search_root in (model_dir, results_dir):
                    if search_root.exists():
                        for p in search_root.glob("*.fzp"):
                            if p.stat().st_mtime > float(t_epoch) and p.stat().st_size > 100:
                                fzps.append(p)
                if fzps:
                    newest = max(fzps, key=lambda x: x.stat().st_mtime)
                    size = newest.stat().st_size
                    if size == last_size and size > 1000:
                        stable_count += 1
                        if stable_count >= 3:
                            break
                    else:
                        stable_count = 0
                    last_size = size
                time.sleep(2.0)
            res["fzp_paths"] = [str(p) for p in fzps]
            res["fzp_sizes"] = {str(p.name): p.stat().st_size for p in fzps}

            # Ctrl+S to persist the model/results, then wait 5 seconds before closing
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.4)
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x53, 0, 0, 0)
            user32.keybd_event(0x53, 0, 2, 0)
            user32.keybd_event(0x11, 0, 2, 0)
            res["ctrl_s_sent"] = True
            time.sleep(5.0)
            try:
                screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                ImageGrab.grab().save(str(screenshot_path), format="PNG")
                res["screenshot_captured"] = True
            except Exception as exc:
                res["error"] = "SCREENSHOT_ERR:%s" % exc
        else:
            res["error"] = "VISSIM_WINDOW_NOT_FOUND"
    finally:
        if proc.poll() is None:
            if hwnd:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            time.sleep(4.0)
            if proc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(proc.pid))],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8.0)
    return res


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    handoff = load_handoff_v146()
    scale = float(handoff["cal_calibration"]["demand_scale_vs_old_1078_norm"])
    sha = handoff["winner_network_sha256_16"]

    coupling = {}
    for scenario in ("Before", "After"):
        src = SRC / ("0662-DemoStudent-%s.inpx" % scenario)
        dst = OUT / ("%s.inpx" % scenario)
        coupling[scenario] = sanitize_and_enable_native_outputs_inpx(src, dst, scale, sha)

    runs = {}
    gates = {}
    for scenario in ("Before", "After"):
        inpx = OUT / ("%s.inpx" % scenario)
        shot = OUT / ("real_f5_%s.png" % scenario)
        res = launch_real_vissim_f5_v146(VISSIM_EXE, inpx, shot)
        runs[scenario] = res
        expected = float(coupling[scenario]["total_volume_after"])
        # verify_fresh_vissim_output globs <stem>*.fzp directly in work_dir; copy a fresh
        # fzp produced by this run into OUT if VISSIM wrote it in a sub-folder.
        for fp in res.get("fzp_paths", []):
            p = Path(fp)
            if p.parent != OUT and p.exists():
                target = OUT / p.name
                if not target.exists() or target.stat().st_mtime < p.stat().st_mtime:
                    target.write_bytes(p.read_bytes())
        gate = verify_fresh_vissim_output(OUT, scenario, float(res["launch_epoch"]), expected)
        gates[scenario] = gate

    all_ok = all(g.get("gate_status") == "FRESH_SIM_VERIFIED" for g in gates.values())
    manifest = {
        "version": "v1.46",
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "week2_handoff": str(WEEK2 / "week2_handoff_v146.json"),
        "week2_gate_status": handoff["week2_gate_status"],
        "demand_scale": scale,
        "coupling": coupling,
        "runs": runs,
        "gates": gates,
        "fresh_sim_gate": {
            "gate_status": "FRESH_SIM_VERIFIED" if all_ok else "STALE_OR_UNRUN_FAIL",
            "scenarios": {k: v.get("gate_status") for k, v in gates.items()},
        },
    }
    (OUT / "ATSV_v146_Week3_RealVissim_Manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "gate": manifest["fresh_sim_gate"]["gate_status"],
        "coupling": {k: {"inputs": v["updated_inputs"], "vol": v["total_volume_after"],
                         "removed_nodeEval": v["removed_invalid_nodeEval"]} for k, v in coupling.items()},
        "runs": {k: {"pid": v.get("pid"), "quick": v.get("quickmode_sent"), "f5": v.get("f5_sent"),
                     "ctrl_s": v.get("ctrl_s_sent"), "shot": v.get("screenshot_captured"),
                     "fzp": v.get("fzp_sizes"), "error": v.get("error")} for k, v in runs.items()},
        "gates": {k: {"status": v.get("gate_status"), "db": v.get("fresh_db_count"),
                      "fzp": v.get("fresh_fzp_count"),
                      "kpi": (v.get("kpis") or {}).get("throughput_veh")} for k, v in gates.items()},
    }, indent=2, ensure_ascii=False))
    if not all_ok:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
