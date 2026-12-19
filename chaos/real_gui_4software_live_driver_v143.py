# -*- coding: utf-8 -*-
"""
chaos/real_gui_4software_live_driver_v143.py (Python 3.8.10 strict typing)
ATSV v1.43 Real Foreground 4-Software GUI Live Driver.

Actually launches ArcMap 10.8, TransCAD 6.0, PTV VISSIM 2026 Student, and
Synchro 11 visibly in the foreground on Windows (NO background/headless bypass),
verifies real top-level GUI windows, runs staged 35 s graceful close via
`core/real_gui_lifecycle_v143.py`, collects WER Event ID 1000/1001 crash details
on failure, enforces SHA-256 Zero-Touch verification on protected coursework
directories, and outputs machine-readable JSONL + JSON evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
KIT_ROOT = SCRIPT_DIR.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.real_gui_lifecycle_v143 import (
    WIN32_AVAILABLE,
    _win32_enum_pid_windows,
    compute_close_budget,
    execute_staged_graceful_close,
    is_crash_dialog,
)
from core.safe_tempdir_v143 import SafeDetachedTempDir
from core.transcad_profile_seeder_v143 import (
    classify_transcad_exit,
    launch_transcad_visible_com,
    seed_transcad_profile,
)
from core.wer_crash_collector_v143 import collect_recent_wer_crashes

DEFAULT_MATRIX_PATH = KIT_ROOT / "presets" / "real_gui_launch_matrix_v143.json"
SOFTWARE_ORDER: Tuple[str, ...] = ("arcgis", "transcad", "vissim", "synchro")


def load_launch_matrix(matrix_path: Path) -> Dict[str, Any]:
    with open(str(matrix_path), "r", encoding="utf-8") as fh:
        return json.load(fh)


def snapshot_coursework_hashes(roots: Sequence[Path]) -> Dict[str, str]:
    """Computes SHA-256 hashes of all files under protected coursework directories."""
    hashes: Dict[str, str] = {}
    for root in roots:
        if not root.exists():
            continue
        if root.is_file():
            hashes[str(root.resolve())] = _sha256_file(root)
            continue
        for dirpath, _dirnames, filenames in os.walk(str(root)):
            for fname in sorted(filenames):
                fpath = Path(dirpath) / fname
                try:
                    hashes[str(fpath.resolve())] = _sha256_file(fpath)
                except OSError:
                    hashes[str(fpath.resolve())] = "UNREADABLE"
    return hashes


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_zero_touch(before: Dict[str, str], after: Dict[str, str]) -> Dict[str, Any]:
    changed: List[str] = []
    deleted: List[str] = []
    added: List[str] = []
    for k, v in before.items():
        if k not in after:
            deleted.append(k)
        elif after[k] != v:
            changed.append(k)
    for k in after:
        if k not in before:
            added.append(k)
    ok = (len(changed) == 0) and (len(deleted) == 0) and (len(added) == 0)
    return {
        "status": "ZERO_TOUCH_VERIFIED" if ok else "ZERO_TOUCH_VIOLATED",
        "total_files": len(before),
        "changed_count": len(changed),
        "deleted_count": len(deleted),
        "added_count": len(added),
        "changed_sample": changed[:5],
        "deleted_sample": deleted[:5],
        "added_sample": added[:5],
    }


def _build_launch_env(software_key: str, isolated_appdata: Path) -> Dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = ""
    env["PYTHONNOUSERSITE"] = "1"
    if software_key == "transcad":
        env["APPDATA"] = str(isolated_appdata)
    return env


def _wait_for_visible_window(
    proc: Any,
    title_keywords: Sequence[str],
    launch_timeout_s: float,
    poll_interval_s: float = 0.5,
) -> Dict[str, Any]:
    t0 = time.monotonic()
    last_title = ""
    matched_hwnd = 0
    while (time.monotonic() - t0) < launch_timeout_s:
        rc = proc.poll()
        if rc is not None:
            return {
                "ready": False,
                "premature_exit": True,
                "return_code": rc,
                "window_title": last_title,
                "hwnd": matched_hwnd,
                "launch_ms": round((time.monotonic() - t0) * 1000.0, 1),
            }
        wins = _win32_enum_pid_windows(proc.pid)
        for w in wins:
            title = str(w.get("title", "")).strip()
            if title:
                last_title = title
            if is_crash_dialog(title, w.get("child_texts", ())):
                return {
                    "ready": False,
                    "premature_exit": False,
                    "crash_dialog_on_launch": True,
                    "return_code": None,
                    "window_title": title,
                    "hwnd": int(w.get("hwnd", 0)),
                    "launch_ms": round((time.monotonic() - t0) * 1000.0, 1),
                }
            if any(kw.lower() in title.lower() for kw in title_keywords):
                matched_hwnd = int(w.get("hwnd", 0))
                return {
                    "ready": True,
                    "premature_exit": False,
                    "return_code": None,
                    "window_title": title,
                    "hwnd": matched_hwnd,
                    "launch_ms": round((time.monotonic() - t0) * 1000.0, 1),
                }
        time.sleep(poll_interval_s)

    return {
        "ready": False,
        "premature_exit": False,
        "timeout": True,
        "return_code": proc.poll(),
        "window_title": last_title,
        "hwnd": matched_hwnd,
        "launch_ms": round((time.monotonic() - t0) * 1000.0, 1),
    }


def _check_residual_processes(process_names: Sequence[str]) -> List[str]:
    if not WIN32_AVAILABLE:
        return []
    try:
        res = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        out_low = res.stdout.lower()
        return [p for p in process_names if p.lower() in out_low]
    except Exception:
        return []


def run_single_software_real_gui(
    software_key: str,
    cfg: Dict[str, Any],
    cycle_index: int,
    dwell_s: float = 3.0,
) -> Dict[str, Any]:
    """
    Launches one real desktop application visibly in the foreground on Windows,
    verifies its top-level window, dwells briefly, and runs staged graceful close.
    """
    exe_path = str(cfg.get("exe_path", ""))
    display_name = str(cfg.get("display_name", software_key))
    proc_name = str(cfg.get("process_name", Path(exe_path).name))
    launch_timeout_s = float(cfg.get("launch_timeout_s", 40.0))
    close_timeout_s = compute_close_budget(software_key, float(cfg.get("close_timeout_s", 25.0)))
    title_keywords = cfg.get("window_title_keywords", [display_name])
    dismiss_keywords = cfg.get("dismiss_keywords", ["Confirm", "Exit", "Save changes"])
    prefer_alt_f4 = bool(cfg.get("prefer_alt_f4_fallback", False))

    event: Dict[str, Any] = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "cycle": cycle_index,
        "software": software_key,
        "display_name": display_name,
        "process_name": proc_name,
        "exe_path": exe_path,
        "driver_mode": "REAL_GUI",
        "exe_exists": Path(exe_path).exists() if exe_path else False,
        "status": "PENDING",
        "close_mode": "not_started",
        "launch_ms": 0.0,
        "close_ms": 0.0,
        "modals_detected": [],
        "crash_dialogs": [],
        "wer_crashes": [],
        "profile_seed": None,
        "defect_classification": None,
    }

    if not WIN32_AVAILABLE:
        event["status"] = "SKIPPED_NON_WINDOWS"
        event["note"] = "Real foreground GUI execution requires Windows 10/11 desktop session."
        return event

    if not event["exe_exists"]:
        event["status"] = "FAIL_EXE_NOT_FOUND"
        return event

    with SafeDetachedTempDir(prefix="atsv_v143_" + software_key + "_") as tmp_dir:
        isolated_appdata = tmp_dir / "appdata"
        if software_key == "transcad":
            seed_info = seed_transcad_profile(
                isolated_appdata_root=isolated_appdata,
                explicit_golden_dir=str(cfg.get("golden_profile_dir", "")),
            )
            event["profile_seed"] = seed_info

        env = _build_launch_env(software_key, isolated_appdata)
        cmd = [exe_path]
        opt_mxd = str(cfg.get("optional_mxd_fixture", "")).strip()
        if software_key == "arcgis" and opt_mxd and Path(opt_mxd).exists():
            cmd.append(opt_mxd)

        proc = subprocess.Popen(cmd, env=env)
        wait_res = _wait_for_visible_window(
            proc=proc,
            title_keywords=title_keywords,
            launch_timeout_s=launch_timeout_s,
        )
        event["launch_ms"] = wait_res.get("launch_ms", 0.0)
        event["window_title"] = wait_res.get("window_title", "")

        if wait_res.get("premature_exit"):
            rc = wait_res.get("return_code")
            if software_key == "transcad":
                event["defect_classification"] = classify_transcad_exit(
                    return_code=rc,
                    window_title=str(wait_res.get("window_title", "")),
                    elapsed_s=float(event["launch_ms"]) / 1000.0,
                )
                if bool(cfg.get("allow_visible_com_fallback", False)):
                    com_res = launch_transcad_visible_com(
                        com_prog_id=str(cfg.get("com_prog_id", "TransCAD.AutomationServer"))
                    )
                    event["com_fallback"] = com_res
            event["wer_crashes"] = collect_recent_wer_crashes(proc_name).get("crashes", [])
            event["status"] = "FAIL_PREMATURE_EXIT_RC_" + str(rc)
            event["close_mode"] = "premature_crash"
            return event

        if not wait_res.get("ready"):
            event["wer_crashes"] = collect_recent_wer_crashes(proc_name).get("crashes", [])
            close_res = execute_staged_graceful_close(
                pid=proc.pid,
                software=software_key,
                is_alive_fn=lambda: proc.poll() is None,
                close_timeout_s=close_timeout_s,
                dismiss_keywords=dismiss_keywords,
                prefer_alt_f4_fallback=prefer_alt_f4,
            )
            event["close_mode"] = close_res.get("close_mode", "force_kill")
            event["close_ms"] = close_res.get("close_ms", 0.0)
            event["modals_detected"] = close_res.get("modals_detected", [])
            event["crash_dialogs"] = close_res.get("crash_dialogs", [])
            event["status"] = (
                "FAIL_CRASH_ON_LAUNCH"
                if wait_res.get("crash_dialog_on_launch")
                else "FAIL_LAUNCH_TIMEOUT"
            )
            return event

        # Visible GUI verified; dwell briefly before staged graceful close
        if dwell_s > 0:
            time.sleep(dwell_s)

        close_res = execute_staged_graceful_close(
            pid=proc.pid,
            software=software_key,
            is_alive_fn=lambda: proc.poll() is None,
            close_timeout_s=close_timeout_s,
            dismiss_keywords=dismiss_keywords,
            prefer_alt_f4_fallback=prefer_alt_f4,
        )
        event["close_mode"] = close_res.get("close_mode", "unknown")
        event["close_ms"] = close_res.get("close_ms", 0.0)
        event["modals_detected"] = close_res.get("modals_detected", [])
        event["crash_dialogs"] = close_res.get("crash_dialogs", [])

        if close_res.get("crash_dialogs"):
            event["wer_crashes"] = collect_recent_wer_crashes(proc_name).get("crashes", [])
            event["status"] = "FAIL_EXIT_CRASH_DIALOG"
        else:
            event["status"] = "PASS"
        return event


def build_execution_plan(
    matrix: Dict[str, Any],
    selected_software: Sequence[str],
    cycles: int,
    max_minutes: float,
) -> Dict[str, Any]:
    sw_map = matrix.get("software", {})
    planned: List[Dict[str, Any]] = []
    for key in selected_software:
        if key not in sw_map:
            continue
        item = sw_map[key]
        planned.append(
            {
                "software": key,
                "display_name": item.get("display_name", key),
                "exe_path": item.get("exe_path", ""),
                "launch_timeout_s": item.get("launch_timeout_s", 40.0),
                "close_timeout_s": compute_close_budget(key, item.get("close_timeout_s")),
                "modal_class_names": item.get("modal_class_names", ["#32770"]),
                "prefer_alt_f4_fallback": bool(item.get("prefer_alt_f4_fallback", False)),
            }
        )
    return {
        "schema_version": matrix.get("schema_version", "1.43"),
        "driver_mode": "REAL_GUI",
        "cycles": cycles,
        "max_minutes": max_minutes,
        "software_plan": planned,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="ATSV v1.43 Real Foreground 4-Software GUI Live Driver")
    parser.add_argument("--matrix", type=str, default=str(DEFAULT_MATRIX_PATH))
    parser.add_argument("--software", type=str, default="arcgis,transcad,vissim,synchro")
    parser.add_argument("--cycles", type=int, default=2)
    parser.add_argument("--max-minutes", type=float, default=30.0)
    parser.add_argument("--dwell-s", type=float, default=3.0)
    parser.add_argument("--output-dir", type=str, default="output")
    parser.add_argument("--protect-dir", action="append", default=[])
    parser.add_argument("--dry-run-plan", action="store_true")
    args = parser.parse_args(argv)

    matrix = load_launch_matrix(Path(args.matrix))
    selected = [s.strip().lower() for s in args.software.split(",") if s.strip()]
    plan = build_execution_plan(matrix, selected, args.cycles, args.max_minutes)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    events_path = out_dir / "_v143_real_gui_events.jsonl"
    status_path = out_dir / "_v143_real_gui_status.json"

    if args.dry_run_plan:
        with open(str(status_path), "w", encoding="utf-8") as fh:
            json.dump({"mode": "DRY_RUN_PLAN", "plan": plan}, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"mode": "DRY_RUN_PLAN", "software_count": len(plan["software_plan"])}, ensure_ascii=False))
        return 0

    protect_roots = [Path(p) for p in args.protect_dir if p]
    before_hashes = snapshot_coursework_hashes(protect_roots)
    t_start = time.monotonic()
    all_events: List[Dict[str, Any]] = []
    stopped_reason = "cycles_completed"

    with open(str(events_path), "w", encoding="utf-8") as ev_fh:
        for cycle in range(1, max(1, args.cycles) + 1):
            for key in selected:
                if (time.monotonic() - t_start) >= (args.max_minutes * 60.0):
                    stopped_reason = "max_minutes_reached"
                    break
                cfg = matrix.get("software", {}).get(key)
                if not cfg:
                    continue
                ev = run_single_software_real_gui(key, cfg, cycle, dwell_s=args.dwell_s)
                all_events.append(ev)
                ev_fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
                ev_fh.flush()
            if stopped_reason == "max_minutes_reached":
                break

    after_hashes = snapshot_coursework_hashes(protect_roots)
    zero_touch = verify_zero_touch(before_hashes, after_hashes)
    proc_names = [
        str(matrix.get("software", {}).get(k, {}).get("process_name", ""))
        for k in selected
        if k in matrix.get("software", {})
    ]
    residuals = _check_residual_processes([p for p in proc_names if p])

    summary = {
        "schema_version": "1.43",
        "driver_mode": "REAL_GUI",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "duration_s": round(time.monotonic() - t_start, 2),
        "stopped_reason": stopped_reason,
        "total_runs": len(all_events),
        "pass_count": sum(1 for e in all_events if e.get("status") == "PASS"),
        "fail_count": sum(1 for e in all_events if str(e.get("status", "")).startswith("FAIL")),
        "graceful_close_count": sum(
            1 for e in all_events if str(e.get("close_mode", "")).startswith("graceful_")
        ),
        "force_kill_count": sum(1 for e in all_events if e.get("close_mode") == "force_kill"),
        "residual_processes": residuals,
        "zero_touch": zero_touch,
        "events_file": str(events_path),
    }

    with open(str(status_path), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if (summary["fail_count"] == 0 and len(residuals) == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
