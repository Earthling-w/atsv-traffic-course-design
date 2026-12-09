#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 DAG Engine: Recursive Directory Cache Fingerprinting (Fixes S2-10) + Quarantine + Timeout."""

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


@dataclass
class DAGStepV134:
    step_id: str
    description: str
    command: Optional[List[str]] = None
    depends_on: List[str] = field(default_factory=list)
    required: bool = True
    cache_inputs: List[str] = field(default_factory=list)
    timeout_sec: int = 300


class DAGEngineV134:
    """DAG engine with recursive directory hashing so changing files inside cache_inputs dirs invalidates cache."""

    def __init__(
        self,
        workflow_id: str,
        steps: List[DAGStepV134],
        work_dir: Path,
        state_dir: Path,
        handlers: Optional[Dict[str, Callable[[DAGStepV134], Dict[str, Any]]]] = None,
    ) -> None:
        self.workflow_id = workflow_id
        self.steps: Dict[str, DAGStepV134] = {}
        for s in steps:
            if s.step_id in self.steps:
                raise ValueError("Duplicate step_id '{}'".format(s.step_id))
            self.steps[s.step_id] = s
        self.work_dir = Path(work_dir)
        self.state_dir = Path(state_dir)
        self.handlers = handlers or {}
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoint_path = self.state_dir / "{}_checkpoint.json".format(workflow_id)
        self.quarantined_checkpoints: List[str] = []

    def compute_step_fingerprint(self, step: DAGStepV134) -> str:
        """Fix S2-10: recursively hash files inside directories; distinguish <absent> vs <empty_dir>."""
        h = hashlib.sha256()
        h.update(step.step_id.encode("utf-8"))
        h.update(json.dumps(step.command or [], sort_keys=True).encode("utf-8"))
        for rel in sorted(step.cache_inputs):
            p = (self.work_dir / rel).resolve()
            h.update(rel.encode("utf-8"))
            if p.is_file():
                h.update(b"<file>")
                h.update(hashlib.sha256(p.read_bytes()).digest())
            elif p.is_dir():
                h.update(b"<dir>")
                files = sorted(f for f in p.rglob("*") if f.is_file())
                if not files:
                    h.update(b"<empty_dir>")
                for f in files:
                    h.update(f.relative_to(p).as_posix().encode("utf-8"))
                    h.update(hashlib.sha256(f.read_bytes()).digest())
            else:
                h.update(b"<absent>")
        return h.hexdigest()

    def _load_checkpoint(self) -> Dict[str, Any]:
        if not self.checkpoint_path.exists():
            return {"schema_version": "1.34", "workflow_id": self.workflow_id, "completed": {}}
        try:
            raw = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("workflow_id") != self.workflow_id or not isinstance(raw.get("completed"), dict):
                raise ValueError("checkpoint schema drift")
            return raw
        except Exception:
            bak = self.checkpoint_path.with_name("{}.corrupt.{}.bak".format(self.checkpoint_path.name, int(time.time() * 1000)))
            self.checkpoint_path.replace(bak)
            self.quarantined_checkpoints.append(str(bak))
            return {"schema_version": "1.34", "workflow_id": self.workflow_id, "completed": {}}

    def _save_checkpoint(self, data: Dict[str, Any]) -> None:
        tmp = self.checkpoint_path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(self.checkpoint_path)

    def run(self, resume: bool = False, use_cache: bool = True) -> Dict[str, Any]:
        indegree: Dict[str, int] = {sid: 0 for sid in self.steps}
        adj: Dict[str, List[str]] = {sid: [] for sid in self.steps}
        for sid, st in self.steps.items():
            for dep in st.depends_on:
                adj[dep].append(sid)
                indegree[sid] += 1
        q: deque = deque(sorted(sid for sid, d in indegree.items() if d == 0))
        order: List[str] = []
        while q:
            u = q.popleft()
            order.append(u)
            for v in sorted(adj[u]):
                indegree[v] -= 1
                if indegree[v] == 0:
                    q.append(v)

        ckpt = self._load_checkpoint() if (resume or use_cache) else {"schema_version": "1.34", "workflow_id": self.workflow_id, "completed": {}}
        comp = ckpt["completed"]
        out_steps: List[Dict[str, Any]] = []
        aborted: Optional[str] = None
        for sid in order:
            step = self.steps[sid]
            fp = self.compute_step_fingerprint(step)
            if aborted is not None:
                out_steps.append({"step_id": sid, "status": "SKIPPED", "cached": False, "returncode": None})
                continue
            if use_cache and sid in comp and isinstance(comp[sid], dict) and comp[sid].get("fingerprint") == fp:
                out_steps.append({"step_id": sid, "status": "CACHED_PASS", "cached": True, "returncode": 0})
                continue
            rc = 0
            if sid in self.handlers:
                res = self.handlers[sid](step) or {}
                rc = int(res.get("returncode", 0))
            elif step.command:
                cmd = [sys.executable if c == "{python}" else c for c in step.command]
                try:
                    rc = subprocess.run(cmd, cwd=str(self.work_dir), capture_output=True, text=True, timeout=step.timeout_sec).returncode
                except subprocess.TimeoutExpired:
                    rc = 124
            out_steps.append({"step_id": sid, "status": "PASS" if rc == 0 else "FAIL", "cached": False, "returncode": rc})
            if rc == 0:
                comp[sid] = {"fingerprint": fp, "completed_at": time.time()}
                self._save_checkpoint(ckpt)
            elif step.required:
                aborted = sid
        return {"workflow_id": self.workflow_id, "ok": aborted is None, "steps_evaluated": out_steps, "quarantined_checkpoints": list(self.quarantined_checkpoints)}
