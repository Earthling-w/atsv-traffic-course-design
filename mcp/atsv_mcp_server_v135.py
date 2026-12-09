#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.35 Crash-Proof JSON-RPC 2.0 MCP Server: Strict Arg Type Validation & Exception Isolation (Fixes N-05)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.arcgis_v135_precision import split_arcgis_exports_v135
from adapters.synchro_adapter.synchro_v135_precision import write_utdf_atomic_v135
from adapters.transcad_adapter.transcad_v135_precision import map_corridor_v135
from adapters.vissim_adapter.vissim_v135_precision import verify_equal_demand_v135, verify_sqlite_watchdog_v135
from core.hygiene_gates_v135 import gate_docx_v135, scan_py38_v135, scan_shell_ascii_v135


TOOLS_CATALOG: List[Dict[str, Any]] = [
    {"name": "atsv_py38_guard", "readOnly": True, "required": [], "arg_types": {"root": str, "suffix_filter": str}},
    {"name": "atsv_shell_ascii_guard", "readOnly": True, "required": [], "arg_types": {"root": str}},
    {"name": "atsv_docx_gate", "readOnly": True, "required": ["docx_path"], "arg_types": {"docx_path": str}},
    {"name": "arcgis_split_exports", "readOnly": False, "required": ["src_dir", "pub_dir", "evidence_dir"], "arg_types": {"src_dir": str, "pub_dir": str, "evidence_dir": str, "dry_run": bool}},
    {"name": "transcad_corridor_alias_audit", "readOnly": True, "required": ["transcad_links", "fw_links", "alias_map"], "arg_types": {"transcad_links": dict, "fw_links": list, "alias_map": dict}},
    {"name": "vissim_check_inpx_pair", "readOnly": True, "required": ["base_inpx", "opt_inpx"], "arg_types": {"base_inpx": str, "opt_inpx": str}},
    {"name": "vissim_sqlite_watchdog", "readOnly": True, "required": ["results_dir"], "arg_types": {"results_dir": str, "expected_seeds": int}},
    {"name": "synchro_write_utdf_atomic", "readOnly": False, "required": ["utdf_tables", "target_dir"], "arg_types": {"utdf_tables": dict, "target_dir": str}},
]
TOOL_META = {t["name"]: t for t in TOOLS_CATALOG}


def _validate_arg_types(name: str, args: Dict[str, Any]) -> Optional[str]:
    schema = TOOL_META[name]["arg_types"]
    for key, expected_t in schema.items():
        if key in args:
            val = args[key]
            # In Python bool is subclass of int; reject bool when int expected
            if expected_t is int and isinstance(val, bool):
                return "Argument '{}' must be int, got bool".format(key)
            if not isinstance(val, expected_t):
                return "Argument '{}' must be {}, got {}".format(key, expected_t.__name__, type(val).__name__)
    return None


def _dispatch(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "atsv_py38_guard":
        return scan_py38_v135(Path(args.get("root", str(KIT_ROOT))), suffix_filter=args.get("suffix_filter", "_v135"))
    if name == "atsv_shell_ascii_guard":
        return scan_shell_ascii_v135(Path(args.get("root", str(KIT_ROOT))))
    if name == "atsv_docx_gate":
        return gate_docx_v135(Path(args["docx_path"]))
    if name == "arcgis_split_exports":
        return split_arcgis_exports_v135(Path(args["src_dir"]), Path(args["pub_dir"]), Path(args["evidence_dir"]), dry_run=args.get("dry_run", False))
    if name == "transcad_corridor_alias_audit":
        return map_corridor_v135(args["transcad_links"], args["fw_links"], args["alias_map"])
    if name == "vissim_check_inpx_pair":
        return verify_equal_demand_v135(Path(args["base_inpx"]), Path(args["opt_inpx"]))
    if name == "vissim_sqlite_watchdog":
        return verify_sqlite_watchdog_v135(Path(args["results_dir"]), expected_seeds=args.get("expected_seeds", 3))
    if name == "synchro_write_utdf_atomic":
        return write_utdf_atomic_v135(args["utdf_tables"], Path(args["target_dir"]))
    raise KeyError(name)


def handle_single_request(req: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    if "id" not in req:
        return None
    req_id = req.get("id")
    method = req.get("method")
    if not isinstance(method, str):
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32600, "message": "Missing method"}}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "atsv-unified-mcp", "version": "1.35.0"}, "capabilities": {"tools": {}}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": [{"name": t["name"], "readOnly": t["readOnly"], "required": t["required"]} for t in TOOLS_CATALOG]}}

    if method == "tools/call":
        raw_params = req.get("params")
        if isinstance(raw_params, list):
            if not raw_params or not isinstance(raw_params[0], str) or raw_params[0] not in TOOL_META:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid positional params"}}
            name = raw_params[0]
            if len(raw_params) == 2 and isinstance(raw_params[1], dict):
                args = raw_params[1]
            else:
                req_keys = TOOL_META[name]["required"]
                if len(raw_params) - 1 < len(req_keys):
                    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Missing required positional arguments"}}
                args = dict(zip(req_keys, raw_params[1:]))
        elif isinstance(raw_params, dict):
            name = raw_params.get("name")
            if not isinstance(name, str) or name not in TOOL_META:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Unknown tool name: {}".format(name)}}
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

        # Fix N-05: validate argument types BEFORE dispatch -> -32602; isolate any runtime exception cleanly
        type_err = _validate_arg_types(name, args)
        if type_err:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": type_err}}

        try:
            data = _dispatch(name, args)
            return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": False, "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": req_id, "result": {"isError": True, "content": [{"type": "text", "text": json.dumps({"ok": False, "error_code": "ATSV-MCP-RUNTIME", "detail": str(exc)}, ensure_ascii=False)}]}}

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found: {}".format(method)}}


def handle_jsonrpc_frame(payload: Any) -> Optional[Union[Dict[str, Any], List[Dict[str, Any]]]]:
    if isinstance(payload, list):
        if not payload:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Empty batch"}}
        replies = [r for r in (handle_single_request(it) for it in payload) if r is not None]
        return replies if replies else None
    return handle_single_request(payload)
