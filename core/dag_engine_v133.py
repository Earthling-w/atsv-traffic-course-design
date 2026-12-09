#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Hardened DAG Engine: Checkpoint Quarantine, Timeout Capture & Duplicate Step Rejection."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set


class DAGCycleError(ValueError):
    """Raised when a workflow DAG contains a cycle."""


@dataclass
class DAGStepV133:
    step_id: str
    description: str
    command: Optional[List[str]] = None
    depends_on: List[str] = field(default_factory=list)
    required: bool = True
    cache_inputs: List[str] = field(default_factory=list)
    timeout_sec: int = 300
    software: str = "ATSV-Core"


class DAGEngineV133:
    """Hardened DAG executor fixing S0-05, S0-06, S0-07, and S1-14."""

    SCHEMA_VERSION = "1.33"

    def __init__(
        self,
        workflow_id: str,
        steps: List[DAGStepV133],
        work_dir: Path,
        state_dir: Path,
        handlers: Optional[Dict[str, Callable[[DAGStepV133], Dict[str, Any]]]] = None,
    ) -> None:
        self.workflow_id = workflow_id
        self.steps: Dict[str, DAGStepV133] = {}
        # Fix S1-14: strictly reject duplicate step_id instead of silent dict overwrite
        for s in steps:
            if s.step_id in self.steps:
                raise ValueError("Duplicate step_id '{}' in workflow '{}'".format(s.step_id, workflow_id))
            self.steps[s.step_id] = s
        self.work_dir = Path(work_dir)
        self.state_dir = Path(state_dir)
        self.handlers = handlers or {}
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoint_path = self.state_dir / "{}_checkpoint.json".format(workflow_id)
        self.trace_path = self.state_dir / "{}_trace.jsonl".format(workflow_id)
        self.quarantined_checkpoints: List[str] = []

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

    def compute_step_fingerprint(self, step: DAGStepV133) -> str:
        h = hashlib.sha256()
        h.update(step.step_id.encode("utf-8"))
        h.update(json.dumps(step.command or [], sort_keys=True).encode("utf-8"))
        for rel in sorted(step.cache_inputs):
            p = (self.work_dir / rel).resolve()
            h.update(rel.encode("utf-8"))
            h.update(hashlib.sha256(p.read_bytes()).digest() if (p.exists() and p.is_file()) else b"<missing>")
        return h.hexdigest()

    def _quarantine_checkpoint(self, reason: str) -> Dict[str, Any]:
        """Fix S0-05 & S0-06: quarantine corrupt or schema-drifted checkpoint instead of crashing."""
        if self.checkpoint_path.exists():
            bak = self.checkpoint_path.with_name(
                "{}.corrupt.{}.bak".format(self.checkpoint_path.name, int(time.time() * 1000))
            )
            self.checkpoint_path.replace(bak)
            self.quarantined_checkpoints.append(str(bak))
            self._append_trace({"workflow_id": self.workflow_id, "event": "checkpoint_quarantined", "reason": reason, "backup": str(bak)})
        return {"schema_version": self.SCHEMA_VERSION, "workflow_id": self.workflow_id, "completed": {}}

    def _load_checkpoint(self) -> Dict[str, Any]:
        if not self.checkpoint_path.exists():
            return {"schema_version": self.SCHEMA_VERSION, "workflow_id": self.workflow_id, "completed": {}}
        try:
            raw = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return self._quarantine_checkpoint("json_decode_error: {}".format(exc))
        if not isinstance(raw, dict):
            return self._quarantine_checkpoint("root_not_dict")
        if raw.get("workflow_id") != self.workflow_id:
            return self._quarantine_checkpoint("workflow_id_mismatch")
        comp = raw.get("completed")
        if not isinstance(comp, dict) or any(not isinstance(v, dict) for v in comp.values()):
            return self._quarantine_checkpoint("completed_schema_drift")
        return raw

    def _save_checkpoint(self, data: Dict[str, Any]) -> None:
        tmp = self.checkpoint_path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(self.checkpoint_path)

    def _append_trace(self, event: Dict[str, Any]) -> None:
        with self.trace_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")

    def run(self, dry_run: bool = False, resume: bool = False, use_cache: bool = True) -> Dict[str, Any]:
        order = self.topological_order()
        ckpt = self._load_checkpoint() if (resume or use_cache) else {"schema_version": self.SCHEMA_VERSION, "workflow_id": self.workflow_id, "completed": {}}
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
                steps_evaluated.append({"step_id": sid, "status": "SKIPPED", "required": step.required, "returncode": None, "cached": False, "duration_s": 0.0})
                skipped_due_to_dep.add(sid)
                continue

            if dry_run:
                steps_evaluated.append({"step_id": sid, "status": "DRY_RUN", "required": step.required, "returncode": 0, "cached": False, "duration_s": 0.0})
                continue

            if use_cache and sid in completed_map and completed_map[sid].get("fingerprint") == fp:
                steps_evaluated.append({"step_id": sid, "status": "CACHED_PASS", "required": step.required, "returncode": 0, "cached": True, "duration_s": round(time.time() - t0, 4)})
                continue

            rc = 0
            detail: Dict[str, Any] = {}
            if sid in self.handlers:
                try:
                    detail = self.handlers[sid](step) or {}
                    rc = int(detail.get("returncode", 0))
                except Exception as exc:
                    rc = 1
                    detail = {"error": str(exc)}
            elif step.command:
                cmd = [sys.executable if c == "{python}" else c for c in step.command]
                try:
                    proc = subprocess.run(cmd, cwd=str(self.work_dir), capture_output=True, text=True, timeout=step.timeout_sec)
                    rc = proc.returncode
                    detail = {"stdout_tail": proc.stdout[-300:], "stderr_tail": proc.stderr[-300:]}
                except subprocess.TimeoutExpired:
                    # Fix S0-07: capture timeout cleanly as FAIL rc=124 instead of crashing
                    rc = 124
                    detail = {"timeout": True, "timeout_sec": step.timeout_sec, "error": "Step timed out after {}s".format(step.timeout_sec)}
                except Exception as exc:
                    rc = 1
                    detail = {"error": str(exc)}

            dur = round(time.time() - t0, 4)
            passed = rc == 0
            steps_evaluated.append({"step_id": sid, "status": "PASS" if passed else "FAIL", "required": step.required, "returncode": rc, "cached": False, "duration_s": dur, "detail": detail})
            self._append_trace({"workflow_id": self.workflow_id, "event": "step_done", "step_id": sid, "rc": rc, "duration_s": dur})

            if passed:
                completed_map[sid] = {"fingerprint": fp, "completed_at": time.time()}
                ckpt["completed"] = completed_map
                self._save_checkpoint(ckpt)
            else:
                failed_steps.append({"step_id": sid, "returncode": rc, "required": step.required})
                if step.required:
                    aborted_by = sid
                    skipped_due_to_dep.add(sid)

        return {
            "workflow_id": self.workflow_id,
            "ok": aborted_by is None,
            "steps_evaluated": steps_evaluated,
            "failed_steps": failed_steps,
            "aborted_by": aborted_by,
            "quarantined_checkpoints": list(self.quarantined_checkpoints),
        }
