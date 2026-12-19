# -*- coding: utf-8 -*-
"""Phase 5 VISSIM 2026 Student title-gated real-machine runner (pure ctypes).

Uses the Phase 5 kit Win11 ComboBoxEx32 injection path and verifies the main
window title shows the .inpx stem before sending Alt+S -> C / F5 fallback.
All dialog titles and child texts are preserved verbatim in the JSON log.
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

KIT_ROOT = Path(__file__).resolve().parent.parent
PHASE5_KIT = KIT_ROOT / "kits_imported" / "phase5_vissim_and_report_kit_v1_00"
for _p in (str(PHASE5_KIT), str(KIT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from vissim_fix.vissim2026_inpx_integrity_and_runner import (  # noqa: E402
    open_inpx_via_win11_dialog_and_verify_title,
    parse_vissim_db_or_att,
)

U32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
BM_CLICK = 0x00F5
VK_MENU = 0x12
VK_S = 0x53
VK_C = 0x43
VK_F5 = 0x74
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VISSIM_EXE = Path("C:\path\to\software/Traffic/VISSIM/Exe/Vissim260.exe")
CLEAN_DIR = KIT_ROOT / "projects/hxl_course_design_v1_00/vissim_models_phase5_clean"
WATCH_DIRS = [
    CLEAN_DIR,
    KIT_ROOT / "projects/hxl_course_design_v1_00/vissim_models/runs",
]
OUT_JSON = KIT_ROOT / "reports_v1_00_sim_real/artifacts/phase5_vissim_real_run.json"


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _title(hwnd: int) -> str:
    n = U32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 2)
    U32.GetWindowTextW(hwnd, buf, n + 2)
    return buf.value.strip()


def _class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    U32.GetClassNameW(hwnd, buf, 256)
    return buf.value.strip()


def _pid_windows(pid: int) -> List[Tuple[int, str, str]]:
    out: List[Tuple[int, str, str]] = []

    def cb(hwnd, _lp):
        p = ctypes.c_ulong(0)
        U32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if int(p.value) == int(pid) and U32.IsWindowVisible(hwnd):
            out.append((int(hwnd), _class(hwnd), _title(hwnd)))
        return True

    U32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def _children(hwnd: int) -> List[Tuple[int, str, str]]:
    out: List[Tuple[int, str, str]] = []

    def cb(h, _lp):
        out.append((int(h), _class(h), _title(h)))
        return True

    U32.EnumChildWindows(hwnd, WNDENUMPROC(cb), 0)
    return out


def scan_modals(pid: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for hwnd, cls, title in _pid_windows(pid):
        if "WindowsForms10.Window" not in cls and cls != "#32770":
            continue
        texts = [t for _h, _c, t in _children(hwnd) if t]
        rows.append({"hwnd": hwnd, "class": cls, "title": title, "child_texts": texts})
    return rows


def kill_vissim() -> None:
    try:
        subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    except Exception:
        pass


def wait_main_window(pid: int, timeout_sec: float = 130.0) -> Tuple[int, str]:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        for hwnd, cls, title in _pid_windows(pid):
            if "WindowsForms10.Window" not in cls:
                continue
            if "学生版本" not in title and "Student" not in title:
                continue
            rc = RECT()
            U32.GetWindowRect(hwnd, ctypes.byref(rc))
            if (rc.right - rc.left) >= 1400 and (rc.bottom - rc.top) >= 800:
                return hwnd, title
        time.sleep(1.0)
    return 0, ""


def handle_vissim_yes_no(pid: int) -> List[Dict[str, Any]]:
    handled: List[Dict[str, Any]] = []
    for hwnd, cls, title in _pid_windows(pid):
        if cls != "#32770" or "VISSIM" not in title:
            continue
        ctrls = _children(hwnd)
        texts = [t for _h, _c, t in ctrls if t]
        yes = [h for h, _c, t in ctrls if t in ("是", "Yes", "yes")]
        target = yes[0] if yes else 0
        if target:
            U32.PostMessageW(target, BM_CLICK, 0, 0)
        handled.append({"hwnd": hwnd, "title": title, "child_texts": texts,
                        "clicked_yes": bool(target)})
    return handled


def trigger_simulation(main_hwnd: int, pid: int, launch_ts: float,
                       poll_timeout_sec: float = 90.0) -> Dict[str, Any]:
    U32.SetForegroundWindow(main_hwnd)
    time.sleep(0.4)
    rc = RECT()
    U32.GetWindowRect(main_hwnd, ctypes.byref(rc))
    cx = int(rc.left + (rc.right - rc.left) * 0.55)
    cy = int(rc.top + (rc.bottom - rc.top) * 0.55)
    U32.SetCursorPos(cx, cy)
    U32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    U32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.4)

    U32.keybd_event(VK_MENU, 0, 0, 0)
    U32.keybd_event(VK_S, 0, 0, 0)
    time.sleep(0.08)
    U32.keybd_event(VK_S, 0, KEYEVENTF_KEYUP, 0)
    U32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.5)
    U32.keybd_event(VK_C, 0, 0, 0)
    U32.keybd_event(VK_C, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(1.0)
    U32.keybd_event(VK_F5, 0, 0, 0)
    U32.keybd_event(VK_F5, 0, KEYEVENTF_KEYUP, 0)

    deadline = time.time() + poll_timeout_sec
    while time.time() < deadline:
        handle_vissim_yes_no(pid)
        outs = find_fresh_outputs(launch_ts)
        if outs:
            return {"triggered": True, "outputs": outs}
        time.sleep(2.0)
    return {"triggered": False, "reason": "no_fresh_db_att_rsr_within_timeout",
            "outputs": find_fresh_outputs(launch_ts)}


def find_fresh_outputs(launch_ts: float) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {"db": [], "att": [], "rsr": []}
    seen = set()
    mins = {"db": 4096, "att": 128, "rsr": 128}
    for d in WATCH_DIRS:
        directory = Path(d)
        if not directory.exists():
            continue
        for ext in ("db", "att", "rsr"):
            for fp in sorted(directory.rglob("*." + ext)):
                key = str(fp.resolve())
                if key in seen:
                    continue
                seen.add(key)
                st = fp.stat()
                if st.st_mtime >= launch_ts and st.st_size >= mins[ext]:
                    out[ext].append({"path": str(fp), "size_bytes": st.st_size,
                                     "mtime": st.st_mtime})
    return out


def run_model(name: str) -> Dict[str, Any]:
    kill_vissim()
    time.sleep(3.0)
    model = CLEAN_DIR / name
    launch_ts = time.time()
    proc = subprocess.Popen([str(VISSIM_EXE)], cwd=str(CLEAN_DIR), close_fds=True)
    pid = proc.pid
    row: Dict[str, Any] = {"model": str(model), "pid": pid, "launch_ts": launch_ts}

    hwnd, title = wait_main_window(pid)
    row["main_window"] = {"hwnd": hwnd, "title": title}
    if not hwnd:
        row["ok"] = False
        row["reason"] = "main_window_timeout"
        row["modals"] = scan_modals(pid)
        kill_vissim()
        return row

    gate = open_inpx_via_win11_dialog_and_verify_title(hwnd, model, timeout_sec=35.0)
    row["title_gate"] = gate
    row["modals_after_load"] = scan_modals(pid)
    if not gate.get("loaded"):
        row["ok"] = False
        row["reason"] = "title_gate_failed"
        kill_vissim()
        return row

    trigger = trigger_simulation(hwnd, pid, launch_ts)
    row["trigger"] = trigger
    row["yes_no_handling"] = handle_vissim_yes_no(pid)
    row["modals_after_trigger"] = scan_modals(pid)
    parsed = []
    for ext in ("db", "att", "rsr"):
        for item in trigger["outputs"].get(ext, []):
            try:
                parsed.append(parse_vissim_db_or_att(Path(item["path"])))
            except Exception as exc:
                parsed.append({"path": item["path"], "parse_error": str(exc)})
    row["parsed_outputs"] = parsed
    row["ok"] = bool(any(trigger["outputs"].get(k) for k in ("db", "att", "rsr")))
    kill_vissim()
    return row


def main() -> int:
    result: Dict[str, Any] = {"phase": "phase5-title-gated", "vissim_exe": str(VISSIM_EXE), "models": []}
    for name in ("HXL_Xifeng_BASE_clean.inpx", "HXL_Xifeng_OPT_clean.inpx"):
        print("[PHASE5] running %s" % name, flush=True)
        row = run_model(name)
        result["models"].append(row)
        print("[PHASE5] %s ok=%s reason=%s" % (
            name, row.get("ok"), row.get("reason", row.get("trigger", {}).get("reason", ""))), flush=True)
    result["ok_count"] = sum(1 for m in result["models"] if m["ok"])
    result["total"] = len(result["models"])
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok_count": result["ok_count"], "total": result["total"],
                      "log": str(OUT_JSON)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
