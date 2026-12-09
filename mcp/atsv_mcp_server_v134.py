#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.34 MCP Server: dry_run=False Write Default (S2-11), Array Params (S3-11) & Required -32602 (S3-14)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.arcgis_v134_safe import split_arcgis_exports_v134
from adapters.synchro_adapter.synchro_v134_safe import write_utdf_atomic_v134
from adapters.transcad_adapter.transcad_v134_safe import map_corridor_casefold_v134
from adapters.vissim_adapter.vissim_v134_safe import verify_equal_demand_v134, verify_sqlite_watchdog_strict_v134
from core.hygiene_gates_v134 import gate_docx_v134, scan_py38_v134, scan_shell_ascii_v134


TOOLS_CATALOG: List[Dict[str, Any]] = [
    {"name": "atsv_py38_guard", "readOnly": True, "required": []},
    {"name": "atsv_shell_ascii_guard", "readOnly": True, "required": []},
    {"name": "atsv_docx_gate", "readOnly": True, "required": ["docx_path"]},
    {"name": "arcgis_split_exports", "readOnly": False, "required": ["src_dir", "pub_dir", "evidence_dir"]},
    {"name": "transcad_corridor_alias_audit", "readOnly": True, "required": ["transcad_links", "fw_links", "alias_map"]},
    {"name": "vissim_check_inpx_pair", "readOnly": True, "required": ["base_inpx", "opt_inpx"]},
    {"name": "vissim_sqlite_watchdog", "readOnly": True, "required": ["results_dir"]},
    {"name": "synchro_write_utdf_atomic", "readOnly": False, "required": ["utdf_tables", "target_dir"]},
]
TOOL_META = {t["name"]: t for t in TOOLS_CATALOG}


def _dispatch(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "atsv_py38_guard":
        return scan_py38_v134(Path(args.get("root", str(KIT_ROOT))), suffix_filter=str(args.get("suffix_filter", "_v134")))
    if name == "atsv_shell_ascii_guard":
        return scan_shell_ascii_v134(Path(args.get("root", str(KIT_ROOT))))
    if name == "atsv_docx_gate":
        return gate_docx_v134(Path(args["docx_path"]))
    if name == "arcgis_split_exports":
        # Fix S2-11: write tool defaults dry_run=False matching readOnly=False!
        return split_arcgis_exports_v134(Path(args["src_dir"]), Path(args["pub_dir"]), Path(args["evidence_dir"]), dry_run=bool(args.get("dry_run", False)))
    if name == "transcad_corridor_alias_audit":
        return map_corridor_casefold_v134(args["transcad_links"], args["fw_links"], args["alias_map"])
    if name == "vissim_check_inpx_pair":
        return verify_equal_demand_v134(Path(args["base_inpx"]), Path(args["opt_inpx"]))
    if name == "vissim_sqlite_watchdog":
        return verify_sqlite_watchdog_strict_v134(Path(args["results_dir"]), expected_seeds=int(args.get("expected_seeds", 3)))
    if name == "synchro_write_utdf_atomic":
        return write_utdf_atomic_v134(args["utdf_tables"], Path(args["target_dir"]))
    raise KeyError(name)


def handle_single_request(req: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    is_notif = "id" not in req
    req_id = req.get("id")
    method = req.get("method")
    if is_notif:
        return None
    if not isinstance(method, str):
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32600, "message": "Missing method"}}

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "atsv-unified-mcp", "version": "1.34.0"}, "capabilities": {"tools": {}}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_CATALOG}}

    if method == "tools/call":
        raw_params = req.get("params")
        # Fix S3-11: support JSON-RPC 2.0 array-style positional params: [tool_name, args_dict_or_list]
        if isinstance(raw_params, list):
            if not raw_params or not isinstance(raw_params[0], str):
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid positional params"}}
            name = raw_params[0]
            if name not in TOOL_META:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Unknown tool name: {}".format(name)}}
            if len(raw_params) == 2 and isinstance(raw_params[1], dict):
                args = raw_params[1]
            else:
                req_keys = TOOL_META[name]["required"]
                pos_vals = raw_params[1:]
                if len(pos_vals) < len(req_keys):
                    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Missing required positional arguments"}}
                args = dict(zip(req_keys, pos_vals))
        elif isinstance(raw_params, dict):
            name = raw_params.get("name")
            if not isinstance(name, str) or name not in TOOL_META:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Unknown tool name: {}".format(name)}}
            # Fix S3-14: missing 'arguments' when required fields exist -> -32602 instead of silent {}!
            if "arguments" not in raw_params and TOOL_META[name]["required"]:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Missing required 'arguments' object"}}
            args = raw_params.get("arguments", {})
            if not isinstance(args, dict):
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "arguments must be an object"}}
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid params"}}

        missing = [k for k in TOOL_META[name]["required"] if k not in args]
        if missing:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Missing required arguments: {}".format(", ".join(missing))}}

        data = _dispatch(name, args)
        return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": False, "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}}

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found: {}".format(method)}}


def handle_jsonrpc_frame(payload: Any) -> Optional[Union[Dict[str, Any], List[Dict[str, Any]]]]:
    if isinstance(payload, list):
        if not payload:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Empty batch"}}
        replies = [r for r in (handle_single_request(it) for it in payload) if r is not None]
        return replies if replies else None
    return handle_single_request(payload)
