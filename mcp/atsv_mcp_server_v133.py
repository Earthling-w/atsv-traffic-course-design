#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Compliant Unified 4-Software JSON-RPC 2.0 MCP Server (Self-Bootstrapped, 14/14 Live Tools)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

# Fix S0-01: self-bootstrap KIT_ROOT so launching by absolute path from ANY CWD works 100%
KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.arcgis_v133_hardened import audit_shapefiles_v133, split_arcgis_exports_v133
from adapters.synchro_adapter.synchro_v133_hardened import (
    parse_synchro_hcm_report_v133,
    validate_turning_worksheet_v133,
    webster_optimal_timing_v133,
    write_utdf_atomic_v133,
)
from adapters.transcad_adapter.transcad_v133_hardened import (
    inspect_map_projection_strict_v133,
    map_corridor_with_alias_table_v133,
)
from adapters.vissim_adapter.vissim_v133_hardened import (
    verify_equal_demand_v133,
    verify_same_source_provenance_v133,
    verify_sqlite_watchdog_v133,
)
from core.hygiene_gates_v133 import gate_docx_strict_v133, scan_cmd_ascii_non_vacuous_v133, scan_py38_non_vacuous_v133


TOOLS_CATALOG: List[Dict[str, Any]] = [
    {"name": "atsv_py38_guard", "description": "Non-vacuous Py3.8 API + PEP604 scan.", "readOnly": True},
    {"name": "atsv_cmd_ascii_guard", "description": "Non-vacuous pure-ASCII .cmd scan.", "readOnly": True},
    {"name": "atsv_docx_gate", "description": "Full DOCX layout/POSIX/double-sign gate.", "readOnly": True},
    {"name": "arcgis_audit_shp", "description": "Audit Shapefile sidecars & UTM 49N (multi-encoding).", "readOnly": True},
    {"name": "arcgis_split_exports", "description": "Idempotent atomic B20 publication/evidence splitter.", "readOnly": False},
    {"name": "transcad_check_map_proj", "description": "Strict contiguous UTM 49N .map projection probe.", "readOnly": True},
    {"name": "transcad_corridor_alias_audit", "description": "Corridor alias peak-direction V/C comparison.", "readOnly": True},
    {"name": "vissim_check_inpx_pair", "description": "Safe XML 600s & equal-demand interval check.", "readOnly": True},
    {"name": "vissim_sqlite_watchdog", "description": "Real SQLite integrity + table row count watchdog.", "readOnly": True},
    {"name": "vissim_same_source_check", "description": "Real BASE/OPT SQLite same-source provenance check.", "readOnly": True},
    {"name": "synchro_validate_turns", "description": "Safe numeric + min-movement turning count validator.", "readOnly": True},
    {"name": "synchro_write_utdf_atomic", "description": "Whitelisted path-safe & formula-safe UTDF 5-table writer.", "readOnly": False},
    {"name": "synchro_webster_timing", "description": "NaN/negative-safe Webster optimal timing solver.", "readOnly": True},
    {"name": "synchro_parse_hcm_rpt", "description": "None-sentinel HCM .rpt text parser.", "readOnly": True},
]

TOOL_NAMES = {t["name"] for t in TOOLS_CATALOG}


def _dispatch_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "atsv_py38_guard":
        return scan_py38_non_vacuous_v133(Path(args.get("root", str(KIT_ROOT))), suffix_filter=str(args.get("suffix_filter", "_v133")))
    if name == "atsv_cmd_ascii_guard":
        return scan_cmd_ascii_non_vacuous_v133(Path(args.get("root", str(KIT_ROOT))))
    if name == "atsv_docx_gate":
        return gate_docx_strict_v133(Path(args["docx_path"]))
    if name == "arcgis_audit_shp":
        return audit_shapefiles_v133(Path(args["shp_dir"]))
    if name == "arcgis_split_exports":
        return split_arcgis_exports_v133(Path(args["src_dir"]), Path(args["pub_dir"]), Path(args["evidence_dir"]), dry_run=bool(args.get("dry_run", True)))
    if name == "transcad_check_map_proj":
        return inspect_map_projection_strict_v133(Path(args["map_path"]))
    if name == "transcad_corridor_alias_audit":
        return map_corridor_with_alias_table_v133(args.get("transcad_links", {}), args.get("fw_links", []), args.get("alias_map", {}))
    if name == "vissim_check_inpx_pair":
        return verify_equal_demand_v133(Path(args["base_inpx"]), Path(args["opt_inpx"]))
    if name == "vissim_sqlite_watchdog":
        return verify_sqlite_watchdog_v133(Path(args["results_dir"]), expected_seeds=int(args.get("expected_seeds", 3)))
    if name == "vissim_same_source_check":
        return verify_same_source_provenance_v133(Path(args["base_dir"]), Path(args["opt_dir"]))
    if name == "synchro_validate_turns":
        return validate_turning_worksheet_v133(Path(args["csv_path"]))
    if name == "synchro_write_utdf_atomic":
        return write_utdf_atomic_v133(args.get("utdf_tables", {}), Path(args["target_dir"]))
    if name == "synchro_webster_timing":
        return webster_optimal_timing_v133(list(args.get("critical_flow_ratios", [])))
    if name == "synchro_parse_hcm_rpt":
        return parse_synchro_hcm_report_v133(str(args.get("rpt_text", "")))
    raise KeyError(name)


def handle_single_request(req: Any) -> Optional[Dict[str, Any]]:
    """JSON-RPC 2.0 compliant handler: notifications return None; preserves id; layered error codes."""
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request: expected JSON object"}}

    is_notification = "id" not in req
    req_id = req.get("id")
    method = req.get("method")
    if not isinstance(method, str):
        return None if is_notification else {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32600, "message": "Invalid Request: missing method"}}

    # Fix S2-01: JSON-RPC 2.0 notifications MUST NOT produce any response frame
    if is_notification:
        return None

    params = req.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid params: expected object"}}

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "atsv-unified-mcp", "version": "1.33.0"}, "capabilities": {"tools": {}}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_CATALOG}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments", {})
        if not isinstance(name, str) or name not in TOOL_NAMES:
            # Fix S3-08: distinct -32602 for unknown tool name
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Unknown tool name: {}".format(name)}}
        if not isinstance(args, dict):
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Tool arguments must be an object"}}
        try:
            data = _dispatch_tool(name, args)
            return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": False, "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}}
        except KeyError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": True, "content": [{"type": "text", "text": "Missing required argument: {}".format(exc)}]}}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": True, "content": [{"type": "text", "text": "Tool execution error: {}".format(exc)}]}}

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found: {}".format(method)}}


def handle_jsonrpc_frame(payload: Any) -> Optional[Union[Dict[str, Any], List[Dict[str, Any]]]]:
    """Fix S2-02: support JSON-RPC 2.0 batch arrays cleanly."""
    if isinstance(payload, list):
        if not payload:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Empty batch"}}
        replies = [r for r in (handle_single_request(item) for item in payload) if r is not None]
        return replies if replies else None
    return handle_single_request(payload)


def serve_stdio() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_jsonrpc_frame(obj)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    serve_stdio()
