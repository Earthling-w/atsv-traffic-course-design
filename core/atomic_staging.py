# -*- coding: utf-8 -*-
"""
core/atomic_staging.py (Python 3.8+)
ATSV v1.08 Staging-then-Commit Atomic Directory Writer.

Solves the v1.07 `utdf` partial-write artifact issue:
  Instead of writing outputs directly into `target_dir` and running validation
  afterwards (leaving dirty files behind on gate failure), callers write into an
  isolated temporary staging directory, run `validator(staging_dir)`, and only
  commit files into `target_dir` if validation succeeds. If any exception or gate
  failure occurs, staging is cleaned up and `target_dir` remains completely untouched.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, Optional


class StagingValidationError(RuntimeError):
    """Explicit exception raised when a staged output fails its pre-commit gate."""

    def __init__(self, message: str, detail: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.detail = detail or {}


def staged_commit_directory(
    target_dir: Path | str,
    producer: Callable[[Path], Any],
    validator: Optional[Callable[[Path], Dict[str, Any]]] = None,
    clean_target_on_commit: bool = False,
) -> Dict[str, Any]:
    """
    Executes `producer(staging_dir)` in a sibling temp directory, validates via
    `validator(staging_dir)` (which must return a dict with `ok: True` or raise),
    and commits generated files into `target_dir` only on PASS.
    """
    tdir = Path(target_dir).resolve()
    tdir.parent.mkdir(parents=True, exist_ok=True)
    stage_path = Path(tempfile.mkdtemp(prefix=f".atsv_stage_{tdir.name}_", dir=str(tdir.parent)))

    try:
        prod_result = producer(stage_path)
        val_result: Optional[Dict[str, Any]] = None
        if validator is not None:
            val_result = validator(stage_path)
            if isinstance(val_result, dict) and not val_result.get("ok", True):
                raise StagingValidationError(
                    f"Staged output failed validation for {tdir.name}",
                    detail=val_result,
                )

        if clean_target_on_commit and tdir.exists():
            shutil.rmtree(tdir)
        tdir.mkdir(parents=True, exist_ok=True)

        committed: list = []
        for item in sorted(stage_path.rglob("*")):
            rel = item.relative_to(stage_path)
            dst = tdir / rel
            if item.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dst)
                committed.append(rel.as_posix())

        return {
            "ok": True,
            "target_dir": str(tdir),
            "committed_files": committed,
            "committed_count": len(committed),
            "producer_result": prod_result,
            "validation_result": val_result,
        }
    finally:
        if stage_path.exists():
            shutil.rmtree(stage_path, ignore_errors=True)
