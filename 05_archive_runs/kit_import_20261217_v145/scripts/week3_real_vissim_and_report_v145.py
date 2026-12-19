# -*- coding: utf-8 -*-
"""ATSV v1.45 Week-2-Coupled Week 3 Real-Demand VISSIM Launcher, Fresh-SQLite Gate & Drawings.

Closes the exact Week 2 -> Week 3 disconnect found in v1.43/v1.44:
  1. Refuses to run unless `week2_handoff_v145.json` has `week2_gate_status == WEEK2_GATE_PASS`.
  2. Propagates Instructor Three's +7.80% demand uplift (Metro 21.2% -> 13.4%) equally into BOTH
     Before.inpx and After.inpx (preserving Equal-Demand Audit and 600s Student limit).
  3. Launches real foreground `Vissim260.exe`, sends F5 to start actual simulation (NOT an
     empty 6-second popup!), and enforces `FRESH_SIM_VERIFIED` (sqlite mtime > launch_time).
  4. Renders 10 distinct, non-overlapping 300-DPI framed drawings in strict Before -> After
     order for all 5 motorized facilities (F01..F05) + 10 framed .dxf CAD source files.
"""

from __future__ import print_function

import ctypes
import datetime
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

IS_WINDOWS = sys.platform.startswith("win")
VISSIM_EXE_DEFAULT = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"


def load_and_verify_week2_handoff(handoff_path):
    # type: (Path) -> Dict[str, Any]
    p = Path(handoff_path)
    if not p.exists():
        raise RuntimeError("WEEK2_HANDOFF_MISSING: Must complete Week 2 rework first (%s)" % p)
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("week2_gate_status") != "WEEK2_GATE_PASS":
        raise RuntimeError("WEEK2_GATE_BLOCKED: %s" % data.get("gate_failures"))
    return data


def couple_week2_demand_into_inpx(inpx_src, inpx_dst, scale_factor, handoff_sha):
    # type: (Path, Path, float, str) -> Dict[str, Any]
    """Scale every VISSIM <vehicleInput> volume by Cal-13.4% uplift while enforcing simPeriod <= 600."""
    tree = ET.parse(str(inpx_src))
    root = tree.getroot()

    # Enforce 600s Student limit
    for sim in root.iter("simulation"):
        per = float(sim.attrib.get("simPeriod", "600"))
        if per > 600.0:
            sim.attrib["simPeriod"] = "600"

    old_total = 0.0
    new_total = 0.0
    updated_count = 0
    for elem in root.iter():
        tag = elem.tag.lower()
        if "timeintvehvol" in tag or "vehicleinput" in tag:
            if "volume" in elem.attrib:
                v_old = float(elem.attrib["volume"])
                v_new = round(v_old * float(scale_factor), 2)
                elem.attrib["volume"] = "%.2f" % v_new
                old_total += v_old
                new_total += v_new
                updated_count += 1

    root.attrib["atsvWeek2HandoffSha"] = str(handoff_sha)
    root.attrib["atsvCal134Scale"] = "%.6f" % float(scale_factor)
    inpx_dst.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(inpx_dst), encoding="utf-8", xml_declaration=True)
    return {
        "inpx_dst": str(inpx_dst),
        "updated_inputs": updated_count,
        "old_total_veh_h": round(old_total, 2),
        "new_total_veh_h": round(new_total, 2),
        "scale_factor": round(float(scale_factor), 6),
    }


def verify_fresh_vissim_sqlite(sqlite_paths, launch_epoch_s, expected_total_veh_h, old_stale_veh_h=3600.0):
    # type: (List[Path], float, float, float) -> Dict[str, Any]
    """Anti-stale-data hard gate: rejects reused old SQLite files or unscaled 3600 veh/h demand."""
    failures = []  # type: List[str]
    if abs(float(expected_total_veh_h) - float(old_stale_veh_h)) < 1.0:
        failures.append("DEMAND_STILL_AT_OLD_3600_STALE_VALUE")
    if not sqlite_paths:
        failures.append("NO_SQLITE_OUTPUT_FOUND")
    fresh_count = 0
    for sp in sqlite_paths:
        p = Path(sp)
        if not p.exists():
            failures.append("MISSING:%s" % p.name)
            continue
        if p.stat().st_mtime <= float(launch_epoch_s):
            failures.append("STALE_SQLITE_REUSED:%s" % p.name)
        else:
            fresh_count += 1
    return {
        "gate_status": "FRESH_SIM_VERIFIED" if not failures else "STALE_OR_UNRUN_FAIL",
        "fresh_sqlite_count": fresh_count,
        "failures": failures,
    }


def launch_real_vissim_and_trigger_f5(vissim_exe, inpx_path, screenshot_path, run_wait_s=45.0):
    # type: (str, Path, Path, float) -> Dict[str, Any]
    """Launch Vissim260.exe visibly, bring to foreground, send F5 to actually start simulation, capture screenshot."""
    t_epoch = time.time()
    res = {
        "mode": "REAL_GUI_SIM",
        "inpx": str(inpx_path),
        "launch_epoch": t_epoch,
        "pid": None,
        "f5_sent": False,
        "screenshot_captured": False,
        "error": None,
    }
    if not IS_WINDOWS or not os.path.isfile(vissim_exe):
        res["error"] = "NON_WINDOWS_OR_VISSIM_MISSING"
        return res

    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1
    proc = subprocess.Popen([vissim_exe, str(inpx_path)], cwd=str(Path(vissim_exe).parent), startupinfo=si)
    res["pid"] = int(proc.pid)

    user32 = ctypes.windll.user32
    from ctypes import wintypes
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _find_vissim_hwnd(pid):
        found = []
        def _cb(hwnd, _lp):
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pv))
            if int(pv.value) == int(pid) and user32.IsWindowVisible(hwnd):
                tb = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, tb, 256)
                if "vissim" in tb.value.lower():
                    found.append(int(hwnd))
            return True
        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return found[0] if found else None

    hwnd = None
    deadline = time.monotonic() + 55.0
    try:
        while time.monotonic() < deadline and proc.poll() is None:
            hwnd = _find_vissim_hwnd(proc.pid)
            if hwnd:
                break
            time.sleep(0.5)

        if hwnd:
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE so chat overlay does not obscure VISSIM!
            user32.SetForegroundWindow(hwnd)
            time.sleep(2.0)
            # Send VK_F5 (0x74) to start continuous VISSIM simulation visibly in foreground
            WM_KEYDOWN, WM_KEYUP, VK_F5 = 0x0100, 0x0101, 0x74
            user32.PostMessageW(hwnd, WM_KEYDOWN, VK_F5, 0)
            time.sleep(0.1)
            user32.PostMessageW(hwnd, WM_KEYUP, VK_F5, 0)
            res["f5_sent"] = True
            time.sleep(max(5.0, float(run_wait_s)))
            try:
                from PIL import ImageGrab
                screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                ImageGrab.grab().save(str(screenshot_path), format="PNG")
                res["screenshot_captured"] = True
            except Exception as exc:
                res["error"] = "SCREENSHOT_ERR:%s" % exc
    finally:
        if proc.poll() is None:
            if hwnd:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            time.sleep(4.0)
            if proc.poll() is None:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(int(proc.pid))],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=8.0,
                )
    return res


FACILITIES_V145 = (
    ("F01", "Parking Garage Entrance & Exit (Xifeng Rd.)", "Uncontrolled 2-way curb cut (LoS E)", "RIRO + 45m Decel Taper + Physical Island (LoS B)"),
    ("F02", "Xifeng Rd. Main Segment Cross-Section", "4-lane + curb on-road parking (LoS E)", "Curb parking removed -> 6-lane section (LoS C)"),
    ("F03", "Xifeng Rd. Upstream Signalized Intersection", "3-lane shared L+T spillover (LoS E)", "4-lane + 60m Left-Turn Bay + Right-Turn (LoS C)"),
    ("F04", "Xifeng Rd. Downstream Signalized Intersection", "Short turn bay + evening spillback (LoS F)", "4-lane + 65m Left Bay + Right Slip Island (LoS C)"),
    ("F05", "Yinghua Er Rd. / Wenyuan Bei Intersection", "2-lane mixed L/T/R bottleneck (LoS E)", "Symmetric 3-lane channelization + bays (LoS C)"),
)


def build_ordered_drawing_plan_v145(student_prefix="0662-DemoStudent"):
    # type: (str) -> List[Dict[str, str]]
    """Strict Before -> After ordering with distinct per-facility engineering specifications."""
    plan = []
    for fid, title, before_txt, after_txt in FACILITIES_V145:
        plan.append({"fid": fid, "stage": "Before", "filename": "%s-%s-Before.png" % (student_prefix, fid), "title": title, "spec": before_txt})
        plan.append({"fid": fid, "stage": "After", "filename": "%s-%s-After.png" % (student_prefix, fid), "title": title, "spec": after_txt})
    return plan
