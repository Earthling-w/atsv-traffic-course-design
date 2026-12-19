# -*- coding: utf-8 -*-
"""VISSIM 2026 Student 纯 ctypes 实测 runner (Step 3 / Task #24).

Per model (HXL_Xifeng_BASE.inpx / HXL_Xifeng_OPT.inpx):
  1. Audit .inpx Student compliance via the Unified Kit runner (bbox excluding
     refPointMap + eval schema). Both originals are compliant with evaluation
     collectors already ON -> load the UNTOUCHED original (zero mutation).
  2. Launch Vissim260.exe (cwd = vissim_models), wait for the full main window.
  3. Open model via Ctrl+O file dialog: WM_SETTEXT path injection + Open
     BM_CLICK (pure ctypes, ZERO UIA / ZERO COM).
  4. Scan + classify modals (fatal vs confirmable); dismiss confirmable ones.
  5. Trigger simulation: Network Editor canvas focus (0.55) -> Alt+S -> C
     ('连续(C)') + F5 fallback; poll fresh .db / .att / .rsr.
  6. Parse .att evaluation tables; record modal verbatim text to JSON + Markdown.

Process cleanup only kills whitelisted Vissim260.exe.
"""
from __future__ import annotations

import ctypes
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_ROOT = HERE.parent
UNIFIED_KIT = (KIT_ROOT / "kits_imported" / "unified_coursedesign_kit_v1_00"
              / "ATSV_Workbuddy_Unified_CourseDesign_v1.00")
FIX_KIT = KIT_ROOT / "phase3_fix_kit" / "ATSV_Workbuddy_Phase3_Fix_v1.00"


def _load_mod(name: str, path: Path):
    """Load a module by file path (the two vissim_fix packages share the same
    package name but each holds a different single module, so plain package
    import would shadow one of them)."""
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit_vis = _load_mod(
    "vissim2026_schema_safe_runner",
    UNIFIED_KIT / "vissim_fix" / "vissim2026_schema_safe_runner.py",
)
ph3_vis = _load_mod(
    "vissim2026_student_launcher_and_probe",
    FIX_KIT / "vissim_fix" / "vissim2026_student_launcher_and_probe.py",
)

U32 = ctypes.windll.user32
BM_CLICK = 0x00F5
WM_SETTEXT = 0x000C
VK_CONTROL = 0x11
VK_O = 0x4F
KEYEVENTF_KEYUP = 0x0002
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

MODELS_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models"
RUNS_DIR = MODELS_DIR / "runs"
ART_DIR = KIT_ROOT / "reports_v1_00_sim_real" / "artifacts"
RESULTS_JSON = ART_DIR / "vissim_real_run_result.json"
RESULTS_MD = ART_DIR / "vissim_real_run_modal_transcript.md"
VISSIM_EXE = Path("C:\path\to\software/Traffic/VISSIM/Exe/Vissim260.exe")
MODEL_NAMES = ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx")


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


def wait_full_window(pid: int, timeout: float = 130.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for hwnd, cls, title in _pid_windows(pid):
            if "WindowsForms10.Window" not in cls:
                continue
            if "学生版本" not in title and "Student" not in title:
                continue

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

        edits = [(h, c) for h, c, t in _children(dlg) if c.lower() == "edit"]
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
            still = any(h == dlg for h, _c, _t in _pid_windows(pid))
            if not still:
                return {"opened": True, "attempts": attempts}
    return {"opened": False, "attempts": attempts}


def dismiss_confirmable_modals(pid: int):
    """Scan modals, classify, dismiss confirmable ones; return verbatim log."""
    modals = ph3_vis.scan_process_modals_and_texts(pid)
    cls = kit_vis.classify_and_handle_vissim_modal(modals)
    log = []
    for m in cls["confirmable_modals"]:
        hwnd = int(m["hwnd"])
        dismissed = None
        # Try OK / 确定 / 是 / 继续 buttons first
        for h, c, t in _children(hwnd):
            if "Button" in c:
                tl = t.replace("&", "").strip().lower()
                if tl in ("ok", "确定", "是", "yes", "继续"):
                    U32.PostMessageW(h, BM_CLICK, 0, 0)
                    dismissed = "button:" + t
                    break
        if dismissed is None:
            # Fallback: Enter key
            U32.PostMessageW(hwnd, 0x0100 | 0x0D, 0, 0)  # WM_KEYDOWN VK_RETURN
            dismissed = "enter"
        log.append({"title": m.get("title"), "texts": m.get("child_texts", []),
                    "dismissed": dismissed})
        time.sleep(0.6)
    return {"classified": cls, "dismiss_log": log}


def kill_vissim():
    try:
        subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        time.sleep(1.5)
    except Exception:
        pass


def run_model(model: Path) -> dict:
    launch_ts = time.time()
    audit = kit_vis.audit_inpx_bbox_excluding_refpoint(model)
    schema = kit_vis.inspect_inpx_eval_schema_safe(model)
    # Both originals are compliant with collectors ON -> load untouched original.
    target = model
    patch_res = {"skipped": "original_compliant_collectors_on", "audit": audit}

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([str(VISSIM_EXE)], cwd=str(target.parent), close_fds=True)
    pid = proc.pid
    main_hwnd, title = wait_full_window(pid, timeout=130.0)
    if not main_hwnd:
        kill_vissim()
        return {"model": str(model), "ok": False, "reason": "main_window_timeout",
                "launch_ts": launch_ts, "inpx_audit": audit, "eval_schema": schema,
                "patch": patch_res, "modals": ph3_vis.scan_process_modals_and_texts(pid)}

    opened = open_model_via_dialog(main_hwnd, target, pid)
    time.sleep(3.0)
    modals_loaded = ph3_vis.scan_process_modals_and_texts(pid)
    dismiss_res = dismiss_confirmable_modals(pid)
    time.sleep(1.0)

    watch_dirs = [target.parent, RUNS_DIR]
    trigger = kit_vis.trigger_vissim_via_alt_s_c(
        main_hwnd=int(main_hwnd), pid=pid, watch_dirs=watch_dirs,
        launch_ts=launch_ts, poll_timeout_sec=150.0)

    modals_after = ph3_vis.scan_process_modals_and_texts(pid)
    outs = trigger.get("outputs", {})
    att_parses = []
    for a in outs.get("att", []):
        att_parses.append(kit_vis.parse_vissim_att_file(Path(a["path"])))

    kill_vissim()
    ok = bool(outs.get("db") or outs.get("att") or outs.get("rsr"))
    return {
        "model": str(model), "ok": ok,
        "inpx_audit": audit, "eval_schema": schema, "patch": patch_res,
        "main_hwnd": main_hwnd, "main_title": title,
        "open_model": opened, "modals_after_load": modals_loaded,
        "modal_handling": dismiss_res,
        "trigger": trigger, "modals_after_trigger": modals_after,
        "fresh_outputs": outs, "att_parses": att_parses,
        "launch_ts": launch_ts,
    }


def md_transcript(results: list) -> str:
    lines = ["# VISSIM 2026 Student 实测弹窗原文实录", ""]
    for r in results:
        lines.append("## %s" % Path(r["model"]).name)
        lines.append("")
        lines.append("- 结果 ok: **%s**" % r["ok"])
        audit = r.get("inpx_audit", {})
        lines.append("- .inpx 审计: bbox %sx%s m, simPeriod %s s, numRuns %s, 合规 %s"
                     % (audit.get("bbox_span_x_m"), audit.get("bbox_span_y_m"),
                        audit.get("sim_period_s"), audit.get("num_runs"),
                        audit.get("compliant")))
        om = r.get("open_model", {})
        lines.append("- 模型加载(Ctrl+O 对话框注入): opened=%s" % om.get("opened"))
        trig = r.get("trigger", {})
        lines.append("- 触发(Alt+S->C + F5): triggered=%s, reason=%s"
                     % (trig.get("triggered"), trig.get("reason", "")))
        outs = r.get("fresh_outputs", {})
        lines.append("- 新鲜输出: db=%d, att=%d, rsr=%d"
                     % (len(outs.get("db", [])), len(outs.get("att", [])), len(outs.get("rsr", []))))
        for a in r.get("att_parses", []):
            lines.append("- .att 解析: %s 行, 列=%s" % (a.get("row_count"), a.get("columns")))
            for row in a.get("rows", [])[:10]:
                lines.append("  - %s" % json.dumps(row, ensure_ascii=False))
        lines.append("")
        lines.append("### 弹窗原文（加载后）")
        lines.append("")
        for m in r.get("modals_after_load", []):
            lines.append("- **[%s]** %s" % (m.get("title"), " | ".join(m.get("child_texts", []))))
        lines.append("")
        lines.append("### 弹窗原文（触发后）")
        lines.append("")
        for m in r.get("modals_after_trigger", []):
            lines.append("- **[%s]** %s" % (m.get("title"), " | ".join(m.get("child_texts", []))))
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    ART_DIR.mkdir(parents=True, exist_ok=True)
    kill_vissim()
    results = []
    for name in MODEL_NAMES:
        model = MODELS_DIR / name
        if not model.exists():
            print("[VISSIM-REAL] missing %s, skipped" % name, flush=True)
            continue
        print("[VISSIM-REAL] running %s ..." % name, flush=True)
        r = run_model(model)
        results.append(r)
        outs = r.get("fresh_outputs", {})
        print("[VISSIM-REAL] %s ok=%s db=%d att=%d rsr=%d reason=%s"
              % (name, r.get("ok"), len(outs.get("db", [])), len(outs.get("att", [])),
                 len(outs.get("rsr", [])), r.get("reason", r.get("trigger", {}).get("reason", ""))),
              flush=True)
        kill_vissim()
        time.sleep(2.0)
    payload = {
        "phase": "v1.00-vissim-real", "models": results,
        "ok_count": sum(1 for r in results if r.get("ok")),
        "total": len(results),
        "note": "纯 ctypes（零 UIA / 零 COM）；原始 .inpx 零改写加载；弹窗原文实录见同名 .md。",
    }
    RESULTS_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    RESULTS_MD.write_text(md_transcript(results), encoding="utf-8")
    print(json.dumps({"ok_count": payload["ok_count"], "total": payload["total"],
                      "json": str(RESULTS_JSON), "md": str(RESULTS_MD)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
