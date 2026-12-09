# -*- coding: utf-8 -*-
"""
ATSV v1.36 Strict JSON-RPC 2.0 MCP Server (Python 3.8.10 compatible).
Fixes N-05 residual: rejects undeclared/misspelled extra argument keys with -32602.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Tuple, Type

from adapters.arcmap_adapter.arcgis_v136_precision import split_arcgis_exports_v136
from adapters.synchro_adapter.synchro_v136_precision import write_utdf_atomic_v136
from adapters.transcad_adapter.transcad_v136_precision import match_corridors_v136
from adapters.vissim_adapter.vissim_v136_precision import (
    inspect_inpx_v136,
    verify_equal_demand_v136,
    verify_vissim_seeds_v136,
)
from core.hygiene_gates_v136 import (
    gate_docx_v136,
    scan_py38_v136,
    scan_shell_ascii_v136,
)


def _check_type(val: Any, expected: Type[Any]) -> bool:
    if expected is int:
        return isinstance(val, int) and not isinstance(val, bool)
    if expected is float:
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected is bool:
        return isinstance(val, bool)
    return isinstance(val, expected)


class ATSVMCPServerV136(object):
    """Strict schema-validated MCP server exposing 8 ATSV v1.36 tools."""

    def __init__(self) -> None:
        self._tools: Dict[str, Dict[str, Any]] = {
            "arcgis_split_exports": {
                "fn": split_arcgis_exports_v136,
                "required": {"src_dir": str, "pub_dir": str, "evidence_dir": str},
                "optional": {"dry_run": bool},
            },
            "transcad_match_corridors": {
                "fn": match_corridors_v136,
                "required": {"transcad_links": dict, "fw_links": dict},
                "optional": {
                    "aliases": dict,
                    "min_coverage": float,
                    "max_mae": float,
                    "same_dimensionality": bool,
                },
            },
            "vissim_verify_equal_demand": {
                "fn": verify_equal_demand_v136,
                "required": {"base_inpx": str, "opt_inpx": str},
                "optional": {},
            },
            "vissim_verify_seeds": {
                "fn": verify_vissim_seeds_v136,
                "required": {"results_dir": str},
                "optional": {"expected_seeds": int, "require_contiguous_ids": bool},
            },
            "synchro_write_utdf": {
                "fn": write_utdf_atomic_v136,
                "required": {"tables": dict, "target_dir": str},
                "optional": {},
            },
            "docx_quality_gate": {
                "fn": gate_docx_v136,
                "required": {"docx_path": str},
                "optional": {"require_page_field": bool, "visual_char_limit": int},
            },
            "hygiene_scan_py38": {
                "fn": scan_py38_v136,
                "required": {"root_dir": str},
                "optional": {"suffix_filter": str},
            },
            "hygiene_scan_shell_ascii": {
                "fn": scan_shell_ascii_v136,
                "required": {"root_dir": str},
                "optional": {"extensions": list},
            },
        }

    def list_tools(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for name, spec in sorted(self._tools.items()):
            props: Dict[str, Dict[str, str]] = {}
            for k, t in spec["required"].items():
                props[k] = {"type": t.__name__}
            for k, t in spec["optional"].items():
                props[k] = {"type": t.__name__}
            out.append({
                "name": name,
                "inputSchema": {
                    "type": "object",
                    "properties": props,
                    "required": sorted(spec["required"].keys()),
                    "additionalProperties": False,
                },
            })
        return out

    def _error(self, req_id: Any, code: int, msg: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": msg}}

    def handle_single(self, req: Any) -> Dict[str, Any]:
        if not isinstance(req, dict):
            return self._error(None, -32600, "Invalid Request: must be JSON object")
        req_id = req.get("id")
        method = req.get("method")
        if not isinstance(method, str):
            return self._error(req_id, -32600, "Invalid Request: missing string method")

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "atsv-mcp-v136", "version": "1.36"}},
            }
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.list_tools()}}

        if method != "tools/call":
            return self._error(req_id, -32601, "Method not found: %s" % method)

        params = req.get("params")
        if not isinstance(params, dict):
            return self._error(req_id, -32602, "Invalid params: must be object")

        tool_name = params.get("name")
        if not isinstance(tool_name, str) or tool_name not in self._tools:
            return self._error(req_id, -32602, "Unknown tool: %r" % (tool_name,))

        if "arguments" not in params or not isinstance(params["arguments"], dict):
            return self._error(req_id, -32602, "Missing required 'arguments' object")

        args: Dict[str, Any] = params["arguments"]
        spec = self._tools[tool_name]
        req_types: Dict[str, Type[Any]] = spec["required"]
        opt_types: Dict[str, Type[Any]] = spec["optional"]
        allowed_keys = set(req_types.keys()) | set(opt_types.keys())

        # N-05 residual fix: reject undeclared / misspelled extra keys
        unknown_keys = sorted(k for k in args.keys() if k not in allowed_keys)
        if unknown_keys:
            return self._error(
                req_id,
                -32602,
                "Unknown parameter(s) for tool '%s': %s" % (tool_name, ", ".join(unknown_keys)),
            )

        for k, t in req_types.items():
            if k not in args:
                return self._error(req_id, -32602, "Missing required argument '%s'" % k)
            if not _check_type(args[k], t):
                return self._error(
                    req_id,
                    -32602,
                    "Argument '%s' must be %s, got %s" % (k, t.__name__, type(args[k]).__name__),
                )

        for k, t in opt_types.items():
            if k in args and not _check_type(args[k], t):
                return self._error(
                    req_id,
                    -32602,
                    "Optional argument '%s' must be %s, got %s" % (k, t.__name__, type(args[k]).__name__),
                )

        try:
            res = spec["fn"](**args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error_code": "ATSV-MCP-RUNTIME", "detail": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            }

    def handle_json(self, raw: str) -> str:
        try:
            payload = json.loads(raw)
        except Exception:
            return json.dumps(self._error(None, -32700, "Parse error"))
        if isinstance(payload, list):
            return json.dumps([self.handle_single(item) for item in payload], ensure_ascii=False)
        return json.dumps(self.handle_single(payload), ensure_ascii=False)
