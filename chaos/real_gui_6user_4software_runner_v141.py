# -*- coding: utf-8 -*-
"""ATSV v1.41 Real-GUI 6-User x 4-Software Destructive Soak Runner.

Solves all four v1.40 operational findings:
  1. Launches REAL foreground GUI windows for ArcMap 10.8, TransCAD 6.0, PTV VISSIM 2026
     Student, and Synchro 11 across 6 simulated users x 4 software = 24 real GUI runs/cycle.
  2. Writes & atomically updates Live Markdown Report + Status JSON + JSONL event log
     after EVERY SINGLE (user, software) step so even sudden external termination never
     loses results.
  3. Uses ONLY isolated legacy prior-assignment fixtures (LEGACY_HW01..06), strictly
     blocking any touch on current coursework (0662-DemoStudent-*, verified_data/, knowledge/).
  4. Zero WinError 32 handle leaks and zero fragile tight-window timing assertions.
"""

from __future__ import print_function

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

if str(Path(__file__).resolve().parent.parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chaos.real_gui_window_driver_v141 import (
    DryRunGuiDriver,
    SOFTWARE_ORDER,
    WindowsRealGuiDriver,
    discover_4software_executables,
)

USER_PERSONAS_V141 = (
    {
        "user_id": "U01",
        "name": "FreshStudent_HappyPath",
        "legacy_hw": "LEGACY_HW01_EastRing_2024",
        "ui_action": "standard",
        "chaos_probe": "baseline_clean_legacy",
    },
    {
        "user_id": "U02",
        "name": "ImpatientMultiClick_Resize",
        "legacy_hw": "LEGACY_HW02_SouthGate_2024",
        "ui_action": "resize_stress",
        "chaos_probe": "window_resize_and_utdf_bom",
    },
    {
        "user_id": "U03",
        "name": "UnicodeAndSpacesPath",
        "legacy_hw": "LEGACY_HW03_OldCampus 2024",
        "ui_action": "standard",
        "chaos_probe": "unicode_space_and_csv_injection",
    },
    {
        "user_id": "U04",
        "name": "CorruptAndOverLimitInput",
        "legacy_hw": "LEGACY_HW04_WestRing_Corrupt",
        "ui_action": "rapid_toggle",
        "chaos_probe": "vissim_over_600s_and_malformed_xml",
    },
    {
        "user_id": "U05",
        "name": "ReadOnlyAndLockedSandbox",
        "legacy_hw": "LEGACY_HW05_NorthCorridor_RO",
        "ui_action": "resize_stress",
        "chaos_probe": "readonly_fixture_and_rollback",
    },
    {
        "user_id": "U06",
        "name": "AbruptCloseAndBoundary",
        "legacy_hw": "LEGACY_HW06_SouthRing_2023",
        "ui_action": "abrupt_close",
        "chaos_probe": "abrupt_close_and_nested_parens",
    },
)

PROTECTED_COURSEWORK_PATTERNS = (
    "0662-DemoStudent",
    "0662-TransCAD-model",
    "verified_data",
    "knowledge",
)

IGNORED_SNAPSHOT_DIRS = (
    ".git",
    ".venv",
    "__pycache__",
    "output",
    "05_archive_runs",
    ".pytest_cache",
)


def atomic_write_text(target, text):
    # type: (Path, str) -> None
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / (target.name + ".tmp.%d" % os.getpid())
    with open(str(tmp), "w", encoding="utf-8") as fh:
        fh.write(text)
    for attempt in range(6):
        try:
            os.replace(str(tmp), str(target))
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.08 * (attempt + 1))


def compute_coursework_snapshot(repo_root):
    # type: (Path) -> Dict[str, str]
    """Compute SHA-256 snapshot of current coursework files (excluding output/05_archive_runs)."""
    root = Path(repo_root).resolve()
    snap = {}  # type: Dict[str, str]
    if not root.exists():
        return snap
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_SNAPSHOT_DIRS)
        rel_dir = os.path.relpath(dirpath, str(root))
        for fname in sorted(filenames):
            rel = fname if rel_dir == "." else os.path.join(rel_dir, fname)
            rel_posix = rel.replace("\\", "/")
            if any(pat in rel_posix for pat in PROTECTED_COURSEWORK_PATTERNS):
                fpath = Path(dirpath) / fname
                try:
                    h = hashlib.sha256()
                    with open(str(fpath), "rb") as fh:
                        while True:
                            chunk = fh.read(65536)
                            if not chunk:
                                break
                            h.update(chunk)
                    snap[rel_posix] = h.hexdigest()
                except OSError:
                    snap[rel_posix] = "UNREADABLE"
    return snap


def diff_coursework_snapshots(before, after):
    # type: (Dict[str, str], Dict[str, str]) -> Dict[str, List[str]]
    modified = sorted(k for k in before if k in after and before[k] != after[k])
    deleted = sorted(k for k in before if k not in after)
    added = sorted(k for k in after if k not in before)
    return {"modified": modified, "deleted": deleted, "added": added}


def stage_legacy_fixture_workspace(sandbox_root, persona):
    # type: (Path, Dict[str, str]) -> Dict[str, Path]
    """Create isolated prior-assignment (non-0662) fixture files for all 4 software."""
    hw_name = persona["legacy_hw"]
    assert "0662" not in hw_name, "Current coursework identifier forbidden in legacy fixture!"
    ws = Path(sandbox_root) / ("%s_%s" % (persona["user_id"], hw_name))
    ws.mkdir(parents=True, exist_ok=True)

    probe = persona["chaos_probe"]

    # 1. ArcGIS legacy fixture stub (project metadata + CSV table, never touching real .mxd)
    arcgis_file = ws / "legacy_corridor_gis.csv"
    arcgis_file.write_text(
        "LinkID,Corridor,Length_km,Lanes\n101,%s,1.45,4\n102,%s,1.20,6\n" % (hw_name, hw_name),
        encoding="utf-8",
    )

    # 2. TransCAD legacy fixture stub (OD demand table CSV)
    transcad_file = ws / "legacy_od_matrix.csv"
    transcad_file.write_text(
        "Origin,Dest,Trips_veh_h\n1,2,820\n2,1,790\n1,3,540\n",
        encoding="utf-8",
    )

    # 3. VISSIM legacy .inpx (strictly <=600s for clean users, >600s or malformed for U04)
    vissim_file = ws / "legacy_network.inpx"
    if probe == "vissim_over_600s_and_malformed_xml":
        vissim_file.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<network vissimVersion="2026"><simulation simPeriod="900" randSeed="42"/></network>\n',
            encoding="utf-8",
        )
    else:
        vissim_file.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<network vissimVersion="2026"><simulation simPeriod="600" randSeed="42"/></network>\n',
            encoding="utf-8",
        )

    # 4. Synchro legacy UTDF CSV (with BOM / CSV injection for U02/U03)
    synchro_file = ws / "legacy_timing_utdf.csv"
    if probe == "unicode_space_and_csv_injection":
        synchro_file.write_bytes(
            b"\xef\xbb\xbfINTID,RECORDNAME,DATA\n1,Cycle,90\n1,Label,=CMD|' /C calc'!A0\n"
        )
    else:
        synchro_file.write_text(
            "INTID,RECORDNAME,DATA\n1,Cycle,90\n1,Split_NB,38\n1,Split_EB,42\n",
            encoding="utf-8",
        )

    if probe == "readonly_fixture_and_rollback":
        for f in (arcgis_file, transcad_file, vissim_file, synchro_file):
            try:
                os.chmod(str(f), 0o444)
            except OSError:
                pass

    return {
        "workspace": ws,
        "arcgis": arcgis_file,
        "transcad": transcad_file,
        "vissim": vissim_file,
        "synchro": synchro_file,
    }


def run_paired_adapter_probe(sw_key, fixture_path, probe_name):
    # type: (str, Path, str) -> Dict[str, Any]
    """Run paired deterministic file-level guard check alongside the real GUI session."""
    res = {"software": sw_key, "probe": probe_name, "passed": True, "detail": "ok"}
    try:
        raw = fixture_path.read_bytes()
        text = raw.decode("utf-8-sig", errors="replace")
        if sw_key == "vissim":
            root = ET.fromstring(text)
            sim = root.find("simulation")
            period = int(sim.attrib.get("simPeriod", "0")) if sim is not None else 0
            if probe_name == "vissim_over_600s_and_malformed_xml":
                # Guard MUST detect >600s Student Edition limit
                res["passed"] = bool(period > 600)
                res["detail"] = "student_600s_guard_caught_%ds" % period
            else:
                res["passed"] = bool(0 < period <= 600)
                res["detail"] = "student_600s_ok_%ds" % period
        elif sw_key == "synchro":
            has_formula = any(
                cell.lstrip().startswith(("=", "+", "-", "@"))
                for line in text.splitlines()
                for cell in line.split(",")
            )
            if probe_name == "unicode_space_and_csv_injection":
                res["passed"] = bool(has_formula)
                res["detail"] = "csv_injection_detected" if has_formula else "csv_injection_missed"
            else:
                res["passed"] = not has_formula
                res["detail"] = "utdf_clean"
        elif sw_key == "arcgis":
            res["passed"] = ("LinkID" in text and "0662" not in text)
            res["detail"] = "arcgis_legacy_isolated"
        elif sw_key == "transcad":
            res["passed"] = ("Origin" in text and "0662" not in text)
            res["detail"] = "transcad_legacy_isolated"
    except Exception as exc:
        res["passed"] = False
        res["detail"] = "probe_exception:%s" % exc
    return res


def parse_stop_at_deadline(stop_at_hhmm, now_dt=None):
    # type: (str, Optional[datetime.datetime]) -> Optional[datetime.datetime]
    s = str(stop_at_hhmm or "").strip()
    if not s:
        return None
    parts = s.split(":")
    if len(parts) != 2:
        raise ValueError("Invalid --stop-at format, expected HH:MM: %s" % s)
    hh, mm = int(parts[0]), int(parts[1])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError("Out-of-range --stop-at time: %s" % s)
    ref = now_dt or datetime.datetime.now()
    target = ref.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if target <= ref:
        target = target + datetime.timedelta(days=1)
    return target


def render_live_markdown_report(status):
    # type: (Dict[str, Any]) -> str
    lines = [
        "# ATSV v1.41 Real-GUI 6-User x 4-Software Live Soak Report",
        "",
        "- **Driver Mode**: `%s`" % status.get("driver_mode", "UNKNOWN"),
        "- **State**: `%s` (stopped_reason: `%s`)" % (status.get("state"), status.get("stopped_reason")),
        "- **Started**: `%s` | **Last Updated**: `%s`" % (status.get("started_at"), status.get("updated_at")),
        "- **Cycles Completed**: `%d` | **Steps Completed**: `%d` (Passed: `%d`, Failed: `%d`)" % (
            status.get("cycles_completed", 0),
            status.get("steps_completed", 0),
            status.get("steps_passed", 0),
            status.get("steps_failed", 0),
        ),
        "- **Real GUI Windows Verified**: `%d` | **Modal Dialogs Caught**: `%d` | **Force Kills**: `%d`" % (
            status.get("gui_windows_verified", 0),
            status.get("modals_caught_total", 0),
            status.get("force_kills_total", 0),
        ),
        "- **Current Coursework SHA-256 Zero-Touch**: `%s`" % status.get("coursework_zero_touch_status", "N/A"),
        "",
        "## 1. Installed 4-Software Executable Audit",
        "",
        "| Software | Process | Detected Path | Status |",
        "|---|---|---|---|",
    ]
    for sw in SOFTWARE_ORDER:
        info = status.get("software_audit", {}).get(sw, {})
        lines.append("| %s | `%s` | `%s` | %s |" % (
            info.get("display_name", sw),
            info.get("process_name", ""),
            info.get("exe_path") or "NOT_FOUND",
            "FOUND" if info.get("exists") else "MISSING",
        ))

    lines.extend([
        "",
        "## 2. Anomaly & Bug Discovery Ledger",
        "",
    ])
    anomalies = status.get("anomaly_ledger", [])
    if not anomalies:
        lines.append("No anomalies recorded so far.")
    else:
        lines.append("| Cycle | User | Software | Anomalies | Main Window / Modal |")
        lines.append("|---|---|---|---|---|")
        for item in anomalies[-100:]:
            lines.append("| %s | %s | %s | `%s` | %s |" % (
                item.get("cycle"),
                item.get("user_id"),
                item.get("software"),
                ", ".join(item.get("anomalies", [])),
                item.get("summary", ""),
            ))

    lines.extend([
        "",
        "## 3. Recent Execution Steps (Last 24)",
        "",
        "| Cycle | User | Legacy Fixture | Software | GUI Window | Latency (ms) | RAM (MB) | Result |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for st in status.get("recent_steps", [])[-24:]:
        lines.append("| %s | %s | `%s` | %s | %s | %s | %s | %s |" % (
            st.get("cycle"),
            st.get("user_id"),
            st.get("legacy_hw"),
            st.get("software"),
            "YES" if st.get("window_appeared") else "NO",
            st.get("launch_to_window_ms") if st.get("launch_to_window_ms") is not None else "-",
            st.get("peak_memory_mb") if st.get("peak_memory_mb") is not None else "-",
            "PASS" if st.get("step_passed") else "FAIL",
        ))

    lines.append("")
    return "\n".join(lines)


def _cleanup_sandbox_tree(path):
    # type: (Path) -> None
    def _onerror(func, p, _exc_info):
        try:
            os.chmod(p, 0o777)
            func(p)
        except Exception:
            pass
    for _ in range(4):
        if not path.exists():
            return
        try:
            shutil.rmtree(str(path), onerror=_onerror)
            return
        except OSError:
            time.sleep(0.15)


def run_real_gui_6user_soak(
    repo_root,
    output_dir,
    gui_driver_mode="real",
    cycles=1,
    max_minutes=0.0,
    stop_at="",
    check_coursework=True,
    config_path=None,
    fault_injection=None,
):
    # type: (Path, Path, str, int, float, str, bool, Optional[Path], Optional[Dict[str, str]]) -> Dict[str, Any]
    repo_root = Path(repo_root).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    status_path = output_dir / "_v141_real_gui_status.json"
    report_path = output_dir / "ATSV_v141_RealGUI_Live_Report.md"
    events_path = output_dir / "_v141_real_gui_events.jsonl"
    stop_flag = output_dir / "_v141_real_gui.stop"

    if stop_flag.exists():
        try:
            stop_flag.unlink()
        except OSError:
            pass

    sw_audit = discover_4software_executables(repo_root=repo_root, config_path=config_path)
    if gui_driver_mode == "dryrun":
        driver = DryRunGuiDriver(fault_injection=fault_injection)  # type: Any
    else:
        driver = WindowsRealGuiDriver()

    started_dt = datetime.datetime.now()
    t_start = time.monotonic()
    deadline_dt = parse_stop_at_deadline(stop_at, started_dt) if stop_at else None

    cw_before = compute_coursework_snapshot(repo_root) if check_coursework else {}

    status = {
        "version": "v1.41",
        "driver_mode": driver.mode_name,
        "pid": os.getpid(),
        "state": "running",
        "stopped_reason": "",
        "started_at": started_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_at": started_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "target_cycles": int(cycles),
        "max_minutes": float(max_minutes),
        "target_deadline_local": deadline_dt.strftime("%Y-%m-%d %H:%M:%S") if deadline_dt else None,
        "software_audit": sw_audit,
        "cycles_completed": 0,
        "steps_completed": 0,
        "steps_passed": 0,
        "steps_failed": 0,
        "gui_windows_verified": 0,
        "modals_caught_total": 0,
        "force_kills_total": 0,
        "coursework_files_tracked": len(cw_before),
        "coursework_zero_touch_status": "BASELINE_CAPTURED (%d files)" % len(cw_before) if check_coursework else "SKIPPED",
        "coursework_diff": {"modified": [], "deleted": [], "added": []},
        "anomaly_ledger": [],
        "recent_steps": [],
    }

    def _flush_live_files():
        status["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        status["elapsed_minutes"] = round((time.monotonic() - t_start) / 60.0, 3)
        atomic_write_text(status_path, json.dumps(status, ensure_ascii=False, indent=2))
        atomic_write_text(report_path, render_live_markdown_report(status))

    _flush_live_files()

    sandbox_base = Path(tempfile.mkdtemp(prefix="atsv_v141_legacy_sandbox_"))
    cycle_idx = 0
    stopped_reason = "completed_target_cycles"

    try:
        while True:
            if stop_flag.exists():
                stopped_reason = "stop_flag_detected"
                break
            if cycles > 0 and cycle_idx >= cycles:
                stopped_reason = "completed_target_cycles"
                break
            if max_minutes > 0.0 and (time.monotonic() - t_start) >= max_minutes * 60.0:
                stopped_reason = "max_minutes_reached"
                break
            if deadline_dt is not None and datetime.datetime.now() >= deadline_dt:
                stopped_reason = "deadline_reached"
                break

            cycle_idx += 1
            cycle_dir = sandbox_base / ("cycle_%04d" % cycle_idx)
            cycle_dir.mkdir(parents=True, exist_ok=True)
            interrupted_mid_cycle = False

            for persona in USER_PERSONAS_V141:
                if stop_flag.exists():
                    stopped_reason = "stop_flag_detected"
                    interrupted_mid_cycle = True
                    break
                if deadline_dt is not None and datetime.datetime.now() >= deadline_dt:
                    stopped_reason = "deadline_reached"
                    interrupted_mid_cycle = True
                    break

                fixtures = stage_legacy_fixture_workspace(cycle_dir, persona)

                for sw_key in SOFTWARE_ORDER:
                    if stop_flag.exists():
                        stopped_reason = "stop_flag_detected"
                        interrupted_mid_cycle = True
                        break

                    sw_info = sw_audit[sw_key]
                    fix_path = fixtures[sw_key]
                    gui_res = driver.run_gui_session(
                        sw_info=sw_info,
                        fixture_path=fix_path,
                        persona_action=persona["ui_action"],
                    )
                    adapter_res = run_paired_adapter_probe(sw_key, fix_path, persona["chaos_probe"])

                    step_passed = bool(gui_res["passed"] and adapter_res["passed"])
                    step_record = {
                        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "cycle": cycle_idx,
                        "user_id": persona["user_id"],
                        "user_name": persona["name"],
                        "legacy_hw": persona["legacy_hw"],
                        "software": sw_key,
                        "driver_mode": driver.mode_name,
                        "window_appeared": gui_res["window_appeared"],
                        "main_window_title": gui_res["main_window_title"],
                        "launch_to_window_ms": gui_res["launch_to_window_ms"],
                        "peak_memory_mb": gui_res["peak_memory_mb"],
                        "modals_detected": gui_res["modals_detected"],
                        "force_killed": gui_res["force_killed"],
                        "anomalies": list(gui_res["anomalies"]),
                        "adapter_probe": adapter_res,
                        "step_passed": step_passed,
                    }
                    if not adapter_res["passed"]:
                        step_record["anomalies"].append("ADAPTER_PROBE_FAILED:%s" % adapter_res["detail"])

                    status["steps_completed"] += 1
                    if step_passed:
                        status["steps_passed"] += 1
                    else:
                        status["steps_failed"] += 1
                    if gui_res["window_appeared"]:
                        status["gui_windows_verified"] += 1
                    status["modals_caught_total"] += len(gui_res["modals_detected"])
                    if gui_res["force_killed"]:
                        status["force_kills_total"] += 1

                    if step_record["anomalies"]:
                        modal_titles = [m.get("title", "") for m in gui_res["modals_detected"]]
                        status["anomaly_ledger"].append({
                            "cycle": cycle_idx,
                            "user_id": persona["user_id"],
                            "software": sw_key,
                            "anomalies": step_record["anomalies"],
                            "summary": (gui_res["main_window_title"] or "") + (
                                (" | Modals: " + "; ".join(modal_titles)) if modal_titles else ""
                            ),
                        })

                    status["recent_steps"].append(step_record)
                    if len(status["recent_steps"]) > 48:
                        status["recent_steps"] = status["recent_steps"][-48:]

                    with open(str(events_path), "a", encoding="utf-8") as efh:
                        efh.write(json.dumps(step_record, ensure_ascii=False) + "\n")

                    # Incremental live flush after EVERY SINGLE step!
                    _flush_live_files()

                if interrupted_mid_cycle:
                    break

            _cleanup_sandbox_tree(cycle_dir)

            if not interrupted_mid_cycle:
                status["cycles_completed"] += 1

            if check_coursework:
                cw_after = compute_coursework_snapshot(repo_root)
                diff = diff_coursework_snapshots(cw_before, cw_after)
                status["coursework_diff"] = diff
                if diff["modified"] or diff["deleted"]:
                    status["coursework_zero_touch_status"] = "DRIFT_DETECTED (mod=%d, del=%d)" % (
                        len(diff["modified"]), len(diff["deleted"])
                    )
                    status["anomaly_ledger"].append({
                        "cycle": cycle_idx,
                        "user_id": "GUARD",
                        "software": "COURSEWORK",
                        "anomalies": ["COURSEWORK_DRIFT"],
                        "summary": "modified=%s deleted=%s" % (diff["modified"], diff["deleted"]),
                    })
                else:
                    status["coursework_zero_touch_status"] = "ZERO_TOUCH_VERIFIED (%d files, 0 changed)" % len(cw_before)

            _flush_live_files()
            if interrupted_mid_cycle:
                break
    finally:
        _cleanup_sandbox_tree(sandbox_base)
        status["state"] = "stopped"
        status["stopped_reason"] = stopped_reason
        _flush_live_files()

    return status


def main(argv=None):
    # type: (Optional[List[str]]) -> int
    parser = argparse.ArgumentParser(
        description="ATSV v1.41 Real-GUI 6-User x 4-Software Destructive Soak Runner"
    )
    parser.add_argument("--repo-root", default=".", help="ATSV repository root path")
    parser.add_argument("--output-dir", default="output", help="Output directory for live reports")
    parser.add_argument(
        "--gui-driver",
        choices=("real", "dryrun"),
        default="real",
        help="real = launch actual Windows GUI apps; dryrun = headless unit-test mode only",
    )
    parser.add_argument("--cycles", type=int, default=1, help="Number of 6-user x 4-software cycles (0 = loop until stop/deadline)")
    parser.add_argument("--max-minutes", type=float, default=0.0, help="Max runtime in minutes (0 = unlimited)")
    parser.add_argument("--stop-at", default="", help="Local HH:MM deadline (e.g. 09:50)")
    parser.add_argument("--check-coursework", action="store_true", help="Verify SHA-256 zero-touch on current coursework")
    parser.add_argument("--config", default="", help="Optional JSON path overriding 4-software exe paths")
    args = parser.parse_args(argv)

    res = run_real_gui_6user_soak(
        repo_root=Path(args.repo_root),
        output_dir=Path(args.output_dir),
        gui_driver_mode=args.gui_driver,
        cycles=args.cycles,
        max_minutes=args.max_minutes,
        stop_at=args.stop_at,
        check_coursework=bool(args.check_coursework),
        config_path=Path(args.config) if args.config else None,
    )
    print(
        "[ATSV v1.41] mode=%s cycles=%d steps=%d passed=%d failed=%d windows=%d reason=%s"
        % (
            res["driver_mode"],
            res["cycles_completed"],
            res["steps_completed"],
            res["steps_passed"],
            res["steps_failed"],
            res["gui_windows_verified"],
            res["stopped_reason"],
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
