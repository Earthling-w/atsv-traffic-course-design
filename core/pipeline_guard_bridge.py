# -*- coding: utf-8 -*-
"""
core/pipeline_guard_bridge.py (Python 3.8+)
ATSV v1.06 Automatic Pre-Action Guard Bridge & Closed-Loop Rule Synthesis.

Solves the key v1.05 operational gap:
  In v1.05, `atsv.py guard` only fired if the user remembered to invoke it manually.
  This bridge provides:
  1. `enforce_pre_action_guard(...)`: Automatic pre-flight gate invoked directly
     inside pipeline/delivery/runner workflows before executing work, raising
     `GuardBlockedError` (explicit exception, zero `assert`) whenever a `block`
     rule triggers, and atomically incrementing `prevented_count`.
  2. `promote_and_synthesize(...)`: Atomic closed loop turning a verified pitfall
     into an executable prevention rule in `knowledge/prevention_rules.json` so
     every verified fix becomes an automatic future blocker.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


class GuardBlockedError(RuntimeError):
    """Explicit exception raised when Active Prevention Guard blocks an action."""

    def __init__(self, software: str, blocked_rules: List[Dict[str, Any]], report: Dict[str, Any]):
        self.software = software
        self.blocked_rules = blocked_rules
        self.report = report
        ids = ", ".join(r.get("rule_id", "UNKNOWN") for r in blocked_rules)
        super().__init__(
            f"[ATSV-GUARD-BLOCK] ({software}) Blocked by {len(blocked_rules)} rule(s): {ids}"
        )


def enforce_pre_action_guard(
    rules_path: Path | str,
    software: str,
    target: Optional[Path | str] = None,
    base_inpx: Optional[Path | str] = None,
    opt_inpx: Optional[Path | str] = None,
    record_hits: bool = True,
    raise_on_block: bool = True,
) -> Dict[str, Any]:
    """
    Runs Active Prevention Guard prior to executing a software or delivery action.
    If any `block` severity rule triggers and `raise_on_block=True`, raises
    `GuardBlockedError` so the known mistake is stopped before execution.
    """
    from core.prevention_guard import run_prevention_guard

    report = run_prevention_guard(
        rules_path=rules_path,
        software=software,
        target=target,
        base_inpx=base_inpx,
        opt_inpx=opt_inpx,
        record_hits=record_hits,
    )
    if (not report["ok"]) and raise_on_block:
        raise GuardBlockedError(software=software, blocked_rules=report["blocked"], report=report)
    return report


def promote_and_synthesize(
    rules_path: Path | str,
    pitfall_id: str,
    software: str,
    title: str,
    check_type: str,
    remediation: str,
    severity: str = "block",
    params: Optional[Dict[str, Any]] = None,
    verify_target: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """
    Converts a verified pitfall into an executable guard rule and optionally
    immediately verifies the rule against a known target path.
    """
    from core.prevention_guard import run_prevention_guard, synthesize_rule_from_pitfall

    synth = synthesize_rule_from_pitfall(
        rules_path=rules_path,
        pitfall_id=pitfall_id,
        software=software,
        title=title,
        check_type=check_type,
        remediation=remediation,
        severity=severity,
        params=params,
    )
    verification: Optional[Dict[str, Any]] = None
    if verify_target is not None:
        verification = run_prevention_guard(
            rules_path=rules_path,
            software=software,
            target=verify_target,
            record_hits=False,
        )
    return {
        "created": synth["created"],
        "rule": synth["rule"],
        "verification": verification,
    }


def summarize_guard_readiness(rules_path: Path | str) -> Dict[str, Any]:
    rp = Path(rules_path).resolve()
    if not rp.is_file():
        return {"ok": False, "error": f"Rules file missing: {rp}"}
    db = json.loads(rp.read_text(encoding="utf-8"))
    rules = db.get("rules", [])
    by_sw: Dict[str, int] = {}
    total_hits = 0
    for r in rules:
        if not r.get("enabled", True):
            continue
        sw = str(r.get("software", "unknown")).lower()
        by_sw[sw] = by_sw.get(sw, 0) + 1
        total_hits += int(r.get("prevented_count", 0))
    return {
        "ok": True,
        "active_rules": sum(by_sw.values()),
        "rules_by_software": by_sw,
        "total_prevented_repeats": total_hits,
    }
