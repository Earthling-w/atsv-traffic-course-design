# -*- coding: utf-8 -*-
"""Phase 3 Stage C runner: VISSIM 2026 Student pure-ctypes launch + Alt+S simulation trigger.

ZERO UIA / ZERO COM. Combines the Phase-2 verified path-injection mechanism
(Ctrl+O -> WM_SETTEXT into the File-Name Edit -> 'Open' BM_CLICK) with the
Phase-3 kit's Student-compliance audit, modal/license sniffer and Alt+S menu
trigger. All findings (including any blocking license modal text) are recorded
verbatim into stage_c_result.json.
"""
from __future__ import annotations

import ctypes
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_ROOT = HERE.parent
FIX_KIT = KIT_ROOT / "phase3_fix_kit" / "ATSV_Workbuddy_Phase3_Fix_v1.00"
for p in (str(FIX_KIT), str(KIT_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from vissim_fix import vissim2026_student_launcher_and_probe as vis  # noqa: E402

U32 = ctypes.windll.user32
BM_CLICK = 0x00F5
WM_SETTEXT = 0x000C
VK_CONTROL = 0x11
VK_O = 0x4F
KEYEVENTF_KEYUP = 0x0002
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

MODELS = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models"
RESULTS = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts" / "stage_c_result.json"
VISSIM_EXE = Path("C:\path\to\software/Traffic/VISSIM/Exe/Vissim260.exe")


def _text(hwnd: int) -> str:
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


def _pid_windows(pid: int):
    out = []

    def cb(hwnd, _lp):
        p = ctypes.c_ulong(0)
        U32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if int(p.value) == int(pid) and U32.IsWindowVisible(hwnd):
            out.append((int(hwnd), _class(hwnd), _text(hwnd)))
        return True

    U32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def _children(hwnd: int):
    out = []

    def cb(h, _lp):
        out.append((int(h), _class(h), _text(h)))
        return True

    U32.EnumChildWindows(hwnd, WNDENUMPROC(cb), 0)
    return out


def _key(vk: int, up: bool = False):
    U32.keybd_event(vk, 0, KEYEVENTF_KEYUP if up else 0, 0)


def _ctrl_o():
    _key(VK_CONTROL)
    _key(VK_O)
    time.sleep(0.08)
    _key(VK_O, True)
    _key(VK_CONTROL, True)


def wait_full_window(pid: int, timeout: float = 120.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for hwnd, cls, title in _pid_windows(pid):
            if "WindowsForms10.Window" not in cls:
                continue
            if "学生版本" not in title and "Student" not in title:
                continue
            rect = ctypes.create_string_buffer(16)
            class RECT(ctypes.Structure):
                _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                            ("r", ctypes.c_long), ("b", ctypes.c_long)]
            rc = RECT()
            U32.GetWindowRect(hwnd, ctypes.byref(rc))
            if (rc.r - rc.l) >= 1400 and (rc.b - rc.t) >= 800:
                return hwnd, title
        time.sleep(1.0)
    return 0, ""


def open_model_via_dialog(main_hwnd: int, model: Path, pid: int) -> dict:
    """Ctrl+O -> inject path into the File-Name Edit -> click Open (pure ctypes)."""
    attempts = []
    for attempt in range(4):
        U32.SetForegroundWindow(main_hwnd)
        time.sleep(0.4)
        _ctrl_o()
        dlg = 0
        deadline = time.time() + 8
        while time.time() < deadline:
            for hwnd, cls, title in _pid_windows(pid):
                if cls == "#32770" or "打开" in title or "Open" in title:
                    dlg = hwnd
                    break
            if dlg:
                break
            time.sleep(0.25)
        if not dlg:
            attempts.append({"attempt": attempt + 1, "dialog": 0})
            continue

        edits = [(h, c) for h, c, t in _children(dlg)
                 if c.lower() == "edit"]
        # The File-Name edit is the lowest Edit inside the bottom ComboBox area;
        # pick the one with the largest top coordinate (excluding the address bar).
        if not edits:
            attempts.append({"attempt": attempt + 1, "dialog": dlg, "edits": 0})
            continue
        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                        ("r", ctypes.c_long), ("b", ctypes.c_long)]
        rc = RECT()
        best = None
        best_top = -1
        for h, _c in edits:
            U32.GetWindowRect(h, ctypes.byref(rc))
            if rc.t > best_top:
                best_top = rc.t
                best = h
        U32.SendMessageW(best, WM_SETTEXT, 0, ctypes.c_wchar_p(str(model)))
        time.sleep(0.3)

        clicked = False
        for h, c, t in _children(dlg):
            if "Button" not in c:
                continue
            if ("打开" in t) or t.replace("&", "").strip().lower() in ("open", "open(&o)"):
                U32.PostMessageW(h, BM_CLICK, 0, 0)
                clicked = True
                break
        attempts.append({"attempt": attempt + 1, "dialog": dlg,
                         "edit": best, "clicked": clicked})
        if clicked:
            time.sleep(2.0)
            # Model loaded when a network-editor child appears or dialog closes.
            still = any(h == dlg for h, _c, _t in _pid_windows(pid))
            if not still:
                return {"opened": True, "attempts": attempts}
    return {"opened": False, "attempts": attempts}


def run_model(model: Path) -> dict:
    launch_ts = time.time()
    audit = vis.audit_inpx_student_compliance(model)
    patched = model.parent / (model.stem + "__P3.inpx")
    if audit["compliant"] and any(audit["eval_flags"].values()):
        # Load the original untouched: ElementTree rewrites VISSIM's proprietary
        # XML layout and caused a hard "Vissim has encountered a problem" crash.
        target = model
        patch_res = {"skipped": "original_already_compliant", "audit": audit}
    else:
        patch_res = vis.patch_inpx_eval_switches(model, patched)
        target = patched

    import subprocess
    proc = subprocess.Popen([str(VISSIM_EXE)], cwd=str(target.parent), close_fds=True)
    pid = proc.pid
    main_hwnd, title = wait_full_window(pid, timeout=130.0)
    if not main_hwnd:
        return {"model": str(model), "ok": False, "reason": "main_window_timeout",
                "launch_ts": launch_ts, "audit": audit, "patch": patch_res,
                "modals": vis.scan_process_modals_and_texts(pid)}

    opened = open_model_via_dialog(main_hwnd, target, pid)
    time.sleep(3.0)
    modals_before = vis.scan_process_modals_and_texts(pid)

    watch_dirs = [target.parent, KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models" / "runs"]
    trigger = vis.trigger_vissim_simulation_via_menu(
        main_hwnd=int(main_hwnd), pid=pid, watch_dirs=watch_dirs,
        launch_ts=launch_ts, poll_timeout_sec=100.0)

    modals_after = vis.scan_process_modals_and_texts(pid)
    fresh = vis.find_fresh_vissim_dbs(watch_dirs, launch_ts)
    try:
        proc.terminate()
    except Exception:
        pass

    return {
        "model": str(model), "inpx_audit": audit, "patched_inpx": str(target),
        "patch": patch_res, "main_hwnd": main_hwnd, "main_title": title,
        "open_model": opened, "modals_before_trigger": modals_before,
        "trigger": trigger, "modals_after_trigger": modals_after,
        "fresh_dbs": fresh, "ok": bool(fresh),
        "launch_ts": launch_ts,
    }


def main() -> int:
    result = {"phase": "phase3-stage-c", "models": [], "vissim_exe": str(VISSIM_EXE)}
    for name in ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"):
        model = MODELS / name
        if not model.exists():
            continue
        print("[STAGE-C] running %s" % name, flush=True)
        r = run_model(model)
        result["models"].append(r)
        print("[STAGE-C] %s ok=%s dbs=%s reason=%s" %
              (name, r["ok"], len(r.get("fresh_dbs", [])), r.get("reason", r.get("trigger", {}).get("reason", ""))),
              flush=True)
    result["ok_count"] = sum(1 for m in result["models"] if m["ok"])
    result["total"] = len(result["models"])
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok_count": result["ok_count"], "total": result["total"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
