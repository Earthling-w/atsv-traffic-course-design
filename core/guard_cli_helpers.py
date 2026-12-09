# -*- coding: utf-8 -*-
"""
core/guard_cli_helpers.py (Python 3.8+)
ATSV v1.07 Lightweight CLI Wiring Helpers for Active Prevention & Rule Synthesis.

Allows `atsv.py` to wire:
1. `cmd_lesson_promote --synthesize-check-type <check_type>` -> automatically creates
   a matching executable prevention rule in `knowledge/prevention_rules.json`.
2. `cmd_utdf` / `cmd_check_vissim` -> invokes `enforce_pre_action_guard` cleanly
   without duplicating rule-path lookup logic or editing `core/prevention_guard.py`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional


def rules_file_for_root(root_dir: Path | str) -> Path:
    return Path(root_dir).resolve() / "knowledge" / "prevention_rules.json"


def guard_target_if_available(
    root_dir: Path | str,
    software: str,
    target: Optional[Path | str] = None,
    base_inpx: Optional[Path | str] = None,
    opt_inpx: Optional[Path | str] = None,
    record_hits: bool = True,
) -> Dict[str, Any]:
    """
    Runs `enforce_pre_action_guard` when `knowledge/prevention_rules.json` exists.
    Raises `GuardBlockedError` on `block` violations.
    """
    from core.pipeline_guard_bridge import enforce_pre_action_guard

    rp = rules_file_for_root(root_dir)
    if not rp.is_file():
        return {"ok": True, "skipped": True, "reason": f"Rules file missing: {rp}"}
    return enforce_pre_action_guard(
        rules_path=rp,
        software=software,
        target=target,
        base_inpx=base_inpx,
        opt_inpx=opt_inpx,
        record_hits=record_hits,
        raise_on_block=True,
    )


def maybe_synthesize_rule(
    root_dir: Path | str,
    pitfall_id: str,
    software: str,
    title: str,
    verified_fix: str,
    check_type: Optional[str] = None,
    severity: str = "block",
    params: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    When `check_type` is supplied during `lesson-promote`, promotes the verified
    pitfall straight into an executable `GUARD-*` rule via `promote_and_synthesize`.
    """
    if not check_type:
        return None
    rp = rules_file_for_root(root_dir)
    if not rp.is_file():
        return None
    from core.pipeline_guard_bridge import promote_and_synthesize

    return promote_and_synthesize(
        rules_path=rp,
        pitfall_id=pitfall_id,
        software=software,
        title=title,
        check_type=check_type,
        remediation=verified_fix,
        severity=severity,
        params=params,
    )
