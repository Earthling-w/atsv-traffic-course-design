#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 DAG Workflow Orchestration Engine with Content-Addressed Cache & Checkpoints."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


class DAGCycleError(ValueError):
    """Raised when a workflow DAG contains a dependency cycle."""


@dataclass
class DAGStep:
    step_id: str
    description: str
    command: Optional[List[str]] = None
    depends_on: List[str] = field(default_factory=list)
    required: bool = True
    cache_inputs: List[str] = field(default_factory=list)
    timeout_sec: int = 300
    software: str = "ATSV-Core"


class DAGEngineV130:
    """Topological DAG executor supporting dry-run, SHA-256 caching, checkpoint resume & JSONL tracing."""

    def __init__(
        self,
        workflow_id: str,
        steps: List[DAGStep],
        work_dir: Path,
        state_dir: Path,
        handlers: Optional[Dict[str, Callable[[DAGStep], Dict[str, Any]]]] = None,
    ) -> None:
        self.workflow_id = workflow_id
        self.steps: Dict[str, DAGStep] = {s.step_id: s for s in steps}
        self.work_dir = Path(work_dir)
        self.state_dir = Path(state_dir)
        self.handlers = handlers or {}
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoint_path = self.state_dir / "{}_checkpoint.json".format(workflow_id)
        self.trace_path = self.state_dir / "{}_trace.jsonl".format(workflow_id)

    @classmethod
    def from_json_file(
        cls,
        json_path: Path,
        work_dir: Path,
        state_dir: Path,
        handlers: Optional[Dict[str, Callable[[DAGStep], Dict[str, Any]]]] = None,
    ) -> "DAGEngineV130":
        raw = json.loads(Path(json_path).read_text(encoding="utf-8"))
        steps: List[DAGStep] = []
        for s in raw.get("steps", []):
            steps.append(
                DAGStep(
                    step_id=str(s["step_id"]),
                    description=str(s.get("description", "")),
                    command=list(s["command"]) if s.get("command") else None,
                    depends_on=list(s.get("depends_on", [])),
                    required=bool(s.get("required", True)),
                    cache_inputs=list(s.get("cache_inputs", [])),
                    timeout_sec=int(s.get("timeout_sec", 300)),
                    software=str(s.get("software", "ATSV-Core")),
                )
            )
        return cls(
            workflow_id=str(raw["workflow_id"]),
            steps=steps,
            work_dir=work_dir,
            state_dir=state_dir,
            handlers=handlers,
        )

    def topological_order(self) -> List[str]:
        indegree: Dict[str, int] = {sid: 0 for sid in self.steps}
        adj: Dict[str, List[str]] = {sid: [] for sid in self.steps}
        for sid, step in self.steps.items():
            for dep in step.depends_on:
                if dep not in self.steps:
                    raise ValueError("Step '{}' depends on unknown step '{}'".format(sid, dep))
                adj[dep].append(sid)
                indegree[sid] += 1

        q: deque = deque(sorted(sid for sid, deg in indegree.items() if deg == 0))
        order: List[str] = []
        while q:
            u = q.popleft()
            order.append(u)
            for v in sorted(adj[u]):
                indegree[v] -= 1
                if indegree[v] == 0:
                    q.append(v)

        if len(order) != len(self.steps):
            raise DAGCycleError("Cycle detected in workflow '{}'".format(self.workflow_id))
        return order

    def compute_step_fingerprint(self, step: DAGStep) -> str:
        h = hashlib.sha256()
        h.update(step.step_id.encode("utf-8"))
        h.update(json.dumps(step.command or [], sort_keys=True).encode("utf-8"))
        for rel in sorted(step.cache_inputs):
            p = (self.work_dir / rel).resolve()
            h.update(rel.encode("utf-8"))
            if p.exists() and p.is_file():
                h.update(hashlib.sha256(p.read_bytes()).digest())
            else:
                h.update(b"<missing>")
        return h.hexdigest()

    def _load_checkpoint(self) -> Dict[str, Any]:
        if self.checkpoint_path.exists():
            return json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        return {"workflow_id": self.workflow_id, "completed": {}}

    def _save_checkpoint(self, data: Dict[str, Any]) -> None:
        tmp = self.checkpoint_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.checkpoint_path)

    def _append_trace(self, event: Dict[str, Any]) -> None:
        with self.trace_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")

    def run(self, dry_run: bool = False, resume: bool = False, use_cache: bool = True) -> Dict[str, Any]:
        order = self.topological_order()
        ckpt = self._load_checkpoint() if (resume or use_cache) else {"workflow_id": self.workflow_id, "completed": {}}
        completed_map: Dict[str, Any] = ckpt.get("completed", {})

        steps_evaluated: List[Dict[str, Any]] = []
        failed_steps: List[Dict[str, Any]] = []
        aborted_by: Optional[str] = None
        skipped_due_to_dep: Set[str] = set()

        for sid in order:
            step = self.steps[sid]
            fp = self.compute_step_fingerprint(step)
            t0 = time.time()

            if aborted_by is not None or any(d in skipped_due_to_dep for d in step.depends_on):
                rec = {
                    "step_id": sid,
                    "status": "SKIPPED",
                    "required": step.required,
                    "returncode": None,
                    "cached": False,
                    "duration_s": 0.0,
                    "reason": "Blocked by upstream failure: {}".format(aborted_by),
                }
                steps_evaluated.append(rec)
                skipped_due_to_dep.add(sid)
                continue

            if dry_run:
                rec = {
                    "step_id": sid,
                    "status": "DRY_RUN",
                    "required": step.required,
                    "returncode": 0,
                    "cached": False,
                    "fingerprint": fp[:12],
                    "duration_s": 0.0,
                }
                steps_evaluated.append(rec)
                continue

            if use_cache and sid in completed_map and completed_map[sid].get("fingerprint") == fp:
                rec = {
                    "step_id": sid,
                    "status": "CACHED_PASS",
                    "required": step.required,
                    "returncode": 0,
                    "cached": True,
                    "fingerprint": fp[:12],
                    "duration_s": round(time.time() - t0, 4),
                }
                steps_evaluated.append(rec)
                self._append_trace({"workflow_id": self.workflow_id, "event": "cache_hit", "step_id": sid})
                continue

            rc = 0
            output_detail: Dict[str, Any] = {}
            if sid in self.handlers:
                try:
                    output_detail = self.handlers[sid](step) or {}
                    rc = int(output_detail.get("returncode", 0))
                except Exception as exc:
                    rc = 1
                    output_detail = {"error": str(exc)}
            elif step.command:
                cmd = [sys.executable if c == "{python}" else c for c in step.command]
                proc = subprocess.run(
                    cmd,
                    cwd=str(self.work_dir),
                    capture_output=True,
                    text=True,
                    timeout=step.timeout_sec,
                )
                rc = proc.returncode
                output_detail = {"stdout_tail": proc.stdout[-400:], "stderr_tail": proc.stderr[-400:]}

            dur = round(time.time() - t0, 4)
            passed = rc == 0
            rec = {
                "step_id": sid,
                "status": "PASS" if passed else "FAIL",
                "required": step.required,
                "returncode": rc,
                "cached": False,
                "fingerprint": fp[:12],
                "duration_s": dur,
                "detail": output_detail,
            }
            steps_evaluated.append(rec)
            self._append_trace(
                {"workflow_id": self.workflow_id, "event": "step_done", "step_id": sid, "rc": rc, "duration_s": dur}
            )

            if passed:
                completed_map[sid] = {"fingerprint": fp, "completed_at": time.time()}
                ckpt["completed"] = completed_map
                self._save_checkpoint(ckpt)
            else:
                failed_steps.append({"step_id": sid, "returncode": rc, "required": step.required})
                if step.required:
                    aborted_by = sid
                    skipped_due_to_dep.add(sid)

        overall_ok = aborted_by is None
        return {
            "workflow_id": self.workflow_id,
            "ok": overall_ok,
            "dry_run": dry_run,
            "execution_order": order,
            "steps_evaluated": steps_evaluated,
            "failed_steps": failed_steps,
            "aborted_by": aborted_by,
        }
