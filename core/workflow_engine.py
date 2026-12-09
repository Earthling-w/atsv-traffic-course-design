# -*- coding: utf-8 -*-
"""
core/workflow_engine.py (Python 3.8+)
ATSV v1.08 Declarative Four-Software Weekly Workflow Orchestrator (`run-week`).

Loads `workflows/week{1..4}_*.json` and executes declared steps sequentially
with stop-on-failure semantics, script existence verification, `--dry-run`
planning, and structured JSON telemetry output.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


WEEK_FILE_MAP: Dict[str, str] = {
    "1": "workflows/week1_arcgis.json",
    "2": "workflows/week2_transcad.json",
    "3": "workflows/week3_vissim.json",
    "4": "workflows/week4_synchro.json",
}


def load_workflow(workflow_path: Path | str) -> Dict[str, Any]:
    wp = Path(workflow_path).resolve()
    if not wp.is_file():
        raise FileNotFoundError(f"Workflow specification not found: {wp}")
    data = json.loads(wp.read_text(encoding="utf-8"))
    if "steps" not in data or not isinstance(data["steps"], list):
        raise ValueError(f"Invalid workflow schema (missing 'steps' list) in {wp}")
    return data


def resolve_week_workflow(root_dir: Path | str, week: Union[str, int]) -> Path:
    key = str(week).strip()
    if key not in WEEK_FILE_MAP:
        raise ValueError(f"Unsupported week '{week}'. Expected one of: 1, 2, 3, 4")
    return (Path(root_dir).resolve() / WEEK_FILE_MAP[key]).resolve()


def run_workflow_file(
    workflow_path: Path | str,
    root_dir: Path | str,
    dry_run: bool = False,
    python_exe: Optional[str] = None,
) -> Dict[str, Any]:
    root = Path(root_dir).resolve()
    wp = Path(workflow_path).resolve()
    wf = load_workflow(wp)
    py = python_exe or sys.executable
    started_at = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    step_reports: List[Dict[str, Any]] = []
    overall_ok = True

    for step in wf["steps"]:
        step_id = str(step.get("id", "step"))
        script_rel = str(step.get("script", "")).strip()
        args = [str(a) for a in step.get("args", [])]
        required = bool(step.get("required", True))
        script_abs = (root / script_rel).resolve()

        if not script_abs.is_file():
            rec = {
                "id": step_id,
                "script": script_rel,
                "status": "missing_script",
                "returncode": 3,
                "required": required,
            }
            step_reports.append(rec)
            if required:
                overall_ok = False
                break
            continue

        cmd = [py, str(script_abs)] + args
        if dry_run:
            step_reports.append(
                {
                    "id": step_id,
                    "script": script_rel,
                    "script_exists": True,
                    "status": "dry_run_ready",
                    "cmd": cmd,
                    "required": required,
                }
            )
            continue

        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        ok_step = proc.returncode == 0
        step_reports.append(
            {
                "id": step_id,
                "script": script_rel,
                "status": "pass" if ok_step else "fail",
                "returncode": proc.returncode,
                "required": required,
                "stdout_tail": proc.stdout[-400:] if proc.stdout else "",
                "stderr_tail": proc.stderr[-400:] if proc.stderr else "",
            }
        )
        if not ok_step and required:
            overall_ok = False
            break

    return {
        "ok": overall_ok,
        "workflow_id": wf.get("workflow_id", wp.stem),
        "software": wf.get("software", "ATSV"),
        "dry_run": dry_run,
        "started_at": started_at,
        "steps_total": len(wf["steps"]),
        "steps_evaluated": len(step_reports),
        "steps": step_reports,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV v1.08 Weekly Workflow Orchestrator")
    ap.add_argument("--root", default=".", help="ATSV repository root")
    ap.add_argument("--week", choices=["1", "2", "3", "4"], default=None)
    ap.add_argument("--workflow", default=None, help="Explicit workflow JSON path")
    ap.add_argument("--dry-run", action="store_true", help="Verify scripts and print plan without executing")
    args = ap.parse_args(argv)

    wp = Path(args.workflow) if args.workflow else resolve_week_workflow(args.root, args.week or "1")
    rep = run_workflow_file(wp, root_dir=args.root, dry_run=args.dry_run)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
