#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Strict Producer/Consumer Schema Contracts (Zero-Silent-Zero Guard)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


class SchemaContractError(ValueError):
    """Raised when a cross-script JSON payload violates its required contract."""

    def __init__(self, contract_name: str, missing_keys: List[str], detail: str = "") -> None:
        self.contract_name = contract_name
        self.missing_keys = missing_keys
        msg = "Contract '{}' violated; missing/invalid keys: {}".format(
            contract_name, ", ".join(missing_keys)
        )
        if detail:
            msg = "{} ({})".format(msg, detail)
        super(SchemaContractError, self).__init__(msg)


CONTRACTS: Dict[str, Dict[str, Any]] = {
    "arcgis_delivery_splitter": {
        "required": ["counts", "publication_figures", "gui_evidence_screenshots"],
        "types": {"counts": dict, "publication_figures": list, "gui_evidence_screenshots": list},
    },
    "transcad_scenario_diff": {
        "required": ["scenario_summary", "link_count", "direction_summary"],
        "types": {"scenario_summary": dict, "link_count": int, "direction_summary": dict},
    },
    "vissim_same_source_kpi": {
        "required": ["same_source_ok", "queue_table", "metrics", "seed_count"],
        "types": {"same_source_ok": bool, "queue_table": str, "metrics": dict, "seed_count": int},
    },
    "synchro_utdf_audit": {
        "required": ["ok", "tables_verified", "hst_residual_count", "placeholder_violations"],
        "types": {"ok": bool, "tables_verified": list, "hst_residual_count": int, "placeholder_violations": int},
    },
    "run_week_result": {
        "required": ["workflow_id", "ok", "steps_evaluated", "failed_steps"],
        "types": {"workflow_id": str, "ok": bool, "steps_evaluated": list, "failed_steps": list},
    },
}


def validate_contract(contract_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate payload against a named ATSV contract; never silently default to 0."""
    if contract_name not in CONTRACTS:
        raise SchemaContractError(contract_name, ["<unknown_contract>"], "Contract not registered")
    if not isinstance(payload, dict):
        raise SchemaContractError(contract_name, ["<root>"], "Expected dict payload")

    spec = CONTRACTS[contract_name]
    missing: List[str] = []
    for key in spec["required"]:
        if key not in payload or payload[key] is None:
            missing.append(key)
    if missing:
        raise SchemaContractError(contract_name, missing)

    bad_types: List[str] = []
    for key, expected_type in spec["types"].items():
        if key in payload and not isinstance(payload[key], expected_type):
            bad_types.append("{}(expected {})".format(key, expected_type.__name__))
    if bad_types:
        raise SchemaContractError(contract_name, bad_types, "Type mismatch")

    return payload


def extract_required_path(payload: Dict[str, Any], dotted_path: str, contract_name: str) -> Any:
    """Safely extract a nested field; raises SchemaContractError instead of returning silent 0."""
    cur: Any = payload
    for part in dotted_path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise SchemaContractError(contract_name, [dotted_path], "Missing nested key")
        cur = cur[part]
    return cur


def summarize_run_week_status(run_payload: Dict[str, Any]) -> Tuple[bool, str]:
    """Accurately interpret run-week JSON without misreading missing returncode as success."""
    validate_contract("run_week_result", run_payload)
    steps = run_payload["steps_evaluated"]
    failed = run_payload["failed_steps"]
    total = len(steps)
    if run_payload["ok"] and not failed:
        return True, "{}/{} steps PASS".format(total, total)
    failed_names = ", ".join(str(x.get("step_id", x)) if isinstance(x, dict) else str(x) for x in failed)
    if run_payload["ok"] and failed:
        return True, "{}/{} steps completed (non-required step failed: {})".format(total, total, failed_names)
    return False, "{}/{} steps FAILED (blocking: {})".format(total, total, failed_names or "unknown")
