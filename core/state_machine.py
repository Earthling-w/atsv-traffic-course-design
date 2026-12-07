# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

STAGE_ORDER: List[str] = [
    "S0_INIT_MANIFEST",
    "S1_ARCMAP_BASE",
    "S2_TRANSCAD_4STEP",
    "S3_SYNCHRO_UTDF",
    "S4_VISSIM_ZERO_COM",
    "S5_ARCMAP_THEMATIC",
    "S6_REPORT_ARCHIVE",
]


class PipelineStateMachine:
    """Checkpoint/Resume state machine with bounded automatic self-healing retries."""

    def __init__(self, archive_root: Path, run_id: Optional[str] = None, max_retries: int = 2) -> None:
        self.run_id = run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = Path(archive_root) / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.run_dir / "run_state.json"
        self.max_retries = max_retries
        self.state: Dict[str, Any] = self._load_or_init()

    def _load_or_init(self) -> Dict[str, Any]:
        if self.state_file.exists():
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        init_state = {
            "run_id": self.run_id,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "status": "RUNNING",
            "stages": {s: {"status": "PENDING", "attempts": 0, "output": None, "error": None} for s in STAGE_ORDER},
            "heal_log": [],
        }
        self._persist(init_state)
        return init_state

    def _persist(self, data: Optional[Dict[str, Any]] = None) -> None:
        payload = data if data is not None else self.state
        self.state_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def run_stage(
        self,
        stage_name: str,
        fn: Callable[[], Dict[str, Any]],
        on_retry_cleanup: Optional[Callable[[int, Exception], None]] = None,
    ) -> Dict[str, Any]:
        stage_rec = self.state["stages"][stage_name]
        if stage_rec["status"] == "COMPLETED":
            return stage_rec["output"] or {}

        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 2):
            stage_rec["attempts"] = attempt
            stage_rec["status"] = "IN_PROGRESS"
            t0 = time.time()
            self._persist()
            try:
                out = fn()
                stage_rec["status"] = "COMPLETED"
                stage_rec["elapsed_sec"] = round(time.time() - t0, 2)
                stage_rec["output"] = out
                stage_rec["error"] = None
                self._persist()
                return out
            except Exception as exc:
                last_exc = exc
                stage_rec["error"] = str(exc)
                self.state["heal_log"].append({
                    "stage": stage_name,
                    "attempt": attempt,
                    "error": str(exc),
                    "trace_tail": traceback.format_exc().splitlines()[-3:],
                })
                self._persist()
                if attempt <= self.max_retries and on_retry_cleanup is not None:
                    on_retry_cleanup(attempt, exc)

        stage_rec["status"] = "FAILED"
        self.state["status"] = "FAILED"
        self._persist()
        assert last_exc is not None
        raise last_exc

    def mark_complete(self) -> None:
        self.state["status"] = "COMPLETED"
        self.state["completed_at"] = datetime.now().isoformat(timespec="seconds")
        self._persist()
