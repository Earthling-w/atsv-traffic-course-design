#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Self-Learning Knowledge Graph & Rule Mutation Fault-Injection Verifier."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Dict, List


def _check_tc_proj(sample: Dict[str, Any]) -> bool:
    return "UTM_Zone_49N" in str(sample.get("projection", "")) or "32649" in str(sample.get("projection", ""))


def _check_forbidden_ext(sample: Dict[str, Any]) -> bool:
    exts = [str(e).lower() for e in sample.get("extensions", [])]
    return not any(e in (".lok", ".hst") for e in exts)


def _check_vis_600s(sample: Dict[str, Any]) -> bool:
    return 0.0 < float(sample.get("sim_period_s", 0.0)) <= 600.0


def _check_vis_equal_demand(sample: Dict[str, Any]) -> bool:
    return abs(float(sample.get("base_demand", 0.0)) - float(sample.get("opt_demand", -1.0))) <= 1e-3


def _check_vis_no_tot_col(sample: Dict[str, Any]) -> bool:
    return not str(sample.get("selected_column", "")).upper().endswith("TOT")


def _check_docx_size(sample: Dict[str, Any]) -> bool:
    return float(sample.get("docx_mb", 99.0)) < 4.4


def _check_docx_no_truncation(sample: Dict[str, Any]) -> bool:
    return int(sample.get("truncated_cells", 1)) == 0 and int(sample.get("orphan_headings", 1)) == 0


def _check_cmd_ascii(sample: Dict[str, Any]) -> bool:
    return all(ord(ch) < 128 for ch in str(sample.get("cmd_text", "")))


def _check_syn_no_placeholder(sample: Dict[str, Any]) -> bool:
    src = str(sample.get("data_source", "")).upper()
    return bool(src) and "PLACEHOLDER" not in src and "TBD" not in src


def _check_schema_no_silent_zero(sample: Dict[str, Any]) -> bool:
    required = sample.get("required_keys", [])
    payload = sample.get("payload", {})
    return all(k in payload for k in required)


MUTATION_RULES: List[Dict[str, Any]] = [
    {
        "rule_id": "GUARD-TC-001",
        "software": "transcad",
        "pitfall_id": "PIT-008",
        "checker": _check_tc_proj,
        "good_sample": {"projection": "WGS_1984_UTM_Zone_49N"},
        "bad_sample": {"projection": "tcnoproj/equc(0,0)"},
    },
    {
        "rule_id": "GUARD-TC-002",
        "software": "transcad",
        "pitfall_id": "PIT-009",
        "checker": _check_forbidden_ext,
        "good_sample": {"extensions": [".bin", ".dcb", ".map"]},
        "bad_sample": {"extensions": [".bin", ".lok"]},
    },
    {
        "rule_id": "GUARD-VIS-001",
        "software": "vissim",
        "pitfall_id": "PIT-012",
        "checker": _check_vis_600s,
        "good_sample": {"sim_period_s": 600.0},
        "bad_sample": {"sim_period_s": 3600.0},
    },
    {
        "rule_id": "GUARD-VIS-002",
        "software": "vissim",
        "pitfall_id": "PIT-013",
        "checker": _check_vis_equal_demand,
        "good_sample": {"base_demand": 3600.0, "opt_demand": 3600.0},
        "bad_sample": {"base_demand": 3600.0, "opt_demand": 3100.0},
    },
    {
        "rule_id": "GUARD-VIS-004",
        "software": "vissim",
        "pitfall_id": "PIT-022",
        "checker": _check_vis_no_tot_col,
        "good_sample": {"selected_column": "DELAYAVG"},
        "bad_sample": {"selected_column": "DELAYTOT"},
    },
    {
        "rule_id": "GUARD-SYN-001",
        "software": "synchro",
        "pitfall_id": "PIT-017",
        "checker": _check_forbidden_ext,
        "good_sample": {"extensions": [".csv"]},
        "bad_sample": {"extensions": [".csv", ".hst"]},
    },
    {
        "rule_id": "GUARD-SYN-002",
        "software": "synchro",
        "pitfall_id": "PIT-018",
        "checker": _check_syn_no_placeholder,
        "good_sample": {"data_source": "field_video_count_20261208"},
        "bad_sample": {"data_source": "PLACEHOLDER_TBD"},
    },
    {
        "rule_id": "GUARD-DOC-002",
        "software": "docx",
        "pitfall_id": "PIT-019",
        "checker": _check_docx_size,
        "good_sample": {"docx_mb": 1.84},
        "bad_sample": {"docx_mb": 4.84},
    },
    {
        "rule_id": "GUARD-DOC-003",
        "software": "docx",
        "pitfall_id": "PIT-025",
        "checker": _check_docx_no_truncation,
        "good_sample": {"truncated_cells": 0, "orphan_headings": 0},
        "bad_sample": {"truncated_cells": 2, "orphan_headings": 2},
    },
    {
        "rule_id": "GUARD-CMD-001",
        "software": "cmd",
        "pitfall_id": "PIT-020",
        "checker": _check_cmd_ascii,
        "good_sample": {"cmd_text": "@echo off\\r\\necho ATSV v1.30 OK\\r\\n"},
        "bad_sample": {"cmd_text": "@echo off\\r\\necho 中文乱码\\r\\n"},
    },
    {
        "rule_id": "GUARD-CORE-001",
        "software": "core",
        "pitfall_id": "PIT-026",
        "checker": _check_schema_no_silent_zero,
        "good_sample": {"required_keys": ["counts", "scenario_summary"], "payload": {"counts": {}, "scenario_summary": {}}},
        "bad_sample": {"required_keys": ["counts", "scenario_summary"], "payload": {"publication": []}},
    },
]


def run_rule_mutation_suite(ledger_path: Path = None) -> Dict[str, Any]:
    """Execute positive + negative fault-injection on every rule (strictly read-only on ledger)."""
    before_md5 = hashlib.md5(ledger_path.read_bytes()).hexdigest() if (ledger_path and ledger_path.exists()) else None
    results: List[Dict[str, Any]] = []
    passed = 0

    for spec in MUTATION_RULES:
        fn: Callable[[Dict[str, Any]], bool] = spec["checker"]
        good_ok = bool(fn(spec["good_sample"]))
        bad_blocked = not bool(fn(spec["bad_sample"]))
        rule_ok = good_ok and bad_blocked
        if rule_ok:
            passed += 1
        results.append(
            {
                "rule_id": spec["rule_id"],
                "software": spec["software"],
                "pitfall_id": spec["pitfall_id"],
                "good_allowed": good_ok,
                "bad_intercepted": bad_blocked,
                "ok": rule_ok,
            }
        )

    after_md5 = hashlib.md5(ledger_path.read_bytes()).hexdigest() if (ledger_path and ledger_path.exists()) else None
    return {
        "schema_version": "1.30",
        "ok": passed == len(MUTATION_RULES) and (before_md5 == after_md5),
        "total_rules_tested": len(MUTATION_RULES),
        "passed_count": passed,
        "mutation_kill_rate": round(passed / max(len(MUTATION_RULES), 1), 4),
        "ledger_untouched": before_md5 == after_md5,
        "results": results,
    }
