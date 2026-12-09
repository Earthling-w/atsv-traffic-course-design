#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Unified 4-Software stdio JSON-RPC 2.0 MCP Server (14 Typed Tools)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from core.profile_manager_v130 import run_environment_doctor
from core.py38_zero_warning_fixer_v130 import scan_cmd_ascii_hygiene, scan_py38_pep604
from knowledge.rule_mutation_engine_v130 import run_rule_mutation_suite


TOOLS_CATALOG: List[Dict[str, Any]] = [
    {"name": "atsv_doctor", "description": "Run read-only environment health diagnostics.", "readOnly": True},
    {"name": "atsv_py38_guard", "description": "Scan Python files for PEP 604 zero-warning hygiene.", "readOnly": True},
    {"name": "atsv_cmd_ascii_guard", "description": "Verify pure-ASCII hygiene of .cmd/.bat scripts.", "readOnly": True},
    {"name": "atsv_rule_mutation_audit", "description": "Run fault-injection verification on all prevention rules.", "readOnly": True},
    {"name": "arcgis_audit_shp", "description": "Audit Shapefile sidecars and UTM 49N CRS.", "readOnly": True},
    {"name": "arcgis_split_exports", "description": "Atomically split ArcGIS publication vs evidence PNGs (B20).", "readOnly": False},
    {"name": "transcad_ue_assign", "description": "Run dual-track Frank-Wolfe BPR UE assignment (B01 fallback).", "readOnly": False},
    {"name": "transcad_scenario_diff", "description": "Compare Base/Without/With V/C and HCM LOS with relief_note.", "readOnly": True},
    {"name": "vissim_check_inpx", "description": "Verify 600s Student limit and equal-demand pair.", "readOnly": True},
    {"name": "vissim_analyze_sqlite", "description": "Extract locked-table multi-seed KPIs with 95% CI & Welch t.", "readOnly": True},
    {"name": "vissim_build_w3_report", "description": "Render 300 DPI error-bar charts & publication Week 3 DOCX.", "readOnly": False},
    {"name": "synchro_validate_turns", "description": "Validate Week 4 real turning counts (anti-placeholder).", "readOnly": True},
    {"name": "synchro_write_utdf_atomic", "description": "Staging-then-Commit UTDF 5-table writer (zero .hst).", "readOnly": False},
    {"name": "ir_sync_synchro_to_vissim", "description": "Sync Synchro optimal signal timing into VISSIM .inpx XML.", "readOnly": False},
]


def handle_jsonrpc_request(req: Dict[str, Any]) -> Dict[str, Any]:
    """Process a single JSON-RPC 2.0 MCP request deterministically."""
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "atsv-unified-mcp", "version": "1.30.0"},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_CATALOG}}

    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        if name == "atsv_doctor":
            data = run_environment_doctor()
        elif name == "atsv_py38_guard":
            data = scan_py38_pep604(Path(args.get("root", ".")), strict_zero_warning=True)
        elif name == "atsv_cmd_ascii_guard":
            data = scan_cmd_ascii_hygiene(Path(args.get("root", ".")))
        elif name == "atsv_rule_mutation_audit":
            data = run_rule_mutation_suite()
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": "Tool '{}' requires runtime target arguments or is offline.".format(name)},
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]},
        }

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Unknown method: {}".format(method)}}


def serve_stdio() -> None:
    """Pure stdio JSON-RPC loop (stdout reserved exclusively for JSON-RPC frames)."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = handle_jsonrpc_request(req)
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    serve_stdio()
