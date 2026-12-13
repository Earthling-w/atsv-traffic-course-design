# -*- coding: utf-8 -*-
"""
ATSV v1.39 Strict JSON-RPC 2.0 MCP Server wired to v1.39 Zero-Drift Endurance adapters.
Python 3.8.10 compatible.
"""
from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Type

from adapters.synchro_adapter.synchro_v139_endurance import write_utdf_atomic_v139
from adapters.transcad_adapter.transcad_v139_endurance import match_corridors_v139

try:
    from adapters.arcmap_adapter.arcgis_v137_soak_safe import split_arcgis_exports_v137
    from adapters.vissim_adapter.vissim_v137_soak_safe import verify_equal_demand_v137, verify_vissim_seeds_v137
    from core.hygiene_gates_v137 import gate_docx_v137, scan_py38_v137, scan_shell_ascii_v137
except Exception:
    split_arcgis_exports_v137 = None  # type: ignore
    verify_equal_demand_v137 = None  # type: ignore
    verify_vissim_seeds_v137 = None  # type: ignore
    gate_docx_v137 = None  # type: ignore
    scan_py38_v137 = None  # type: ignore
    scan_shell_ascii_v137 = None  # type: ignore


def _strict_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def _check_type(val: Any, expected: Type[Any]) -> bool:
    if expected is int:
        return isinstance(val, int) and not isinstance(val, bool)
    if expected is float:
        return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))
    if expected is bool:
        return isinstance(val, bool)
    return isinstance(val, expected)


class ATSVMCPServerV139(object):
    def __init__(self) -> None:
        self._tools: Dict[str, Dict[str, Any]] = {
            "transcad_match_corridors": {
                "fn": match_corridors_v139,
                "required": {"transcad_links": dict, "fw_links": dict},
                "optional": {"aliases": dict, "min_coverage": float, "max_mae": float, "same_dimensionality": bool},
            },
            "synchro_write_utdf": {
                "fn": write_utdf_atomic_v139,
                "required": {"tables": dict, "target_dir": str},
                "optional": {"encoding": str, "enforce_coursework_guard": bool},
            },
        }
        if split_arcgis_exports_v137 is not None:
            self._tools["arcgis_split_exports"] = {
                "fn": split_arcgis_exports_v137,
                "required": {"src_dir": str, "pub_dir": str, "evidence_dir": str},
                "optional": {"dry_run": bool, "enforce_coursework_guard": bool},
            }
        if verify_equal_demand_v137 is not None:
            self._tools["vissim_verify_equal_demand"] = {
                "fn": verify_equal_demand_v137,
                "required": {"base_inpx": str, "opt_inpx": str},
                "optional": {},
            }
        if verify_vissim_seeds_v137 is not None:
            self._tools["vissim_verify_seeds"] = {
                "fn": verify_vissim_seeds_v137,
                "required": {"results_dir": str},
                "optional": {"expected_seeds": int, "require_contiguous_ids": bool},
            }
        if gate_docx_v137 is not None:
            self._tools["docx_quality_gate"] = {
                "fn": gate_docx_v137,
                "required": {"docx_path": str},
                "optional": {"require_page_field": bool},
            }
        if scan_py38_v137 is not None:
            self._tools["hygiene_scan_py38"] = {
                "fn": scan_py38_v137,
                "required": {"root_dir": str},
                "optional": {"suffix_filter": str, "exclude_prefixes": list},
            }
        if scan_shell_ascii_v137 is not None:
            self._tools["hygiene_scan_shell_ascii"] = {
                "fn": scan_shell_ascii_v137,
                "required": {"root_dir": str},
                "optional": {"extensions": list, "exclude_prefixes": list},
            }

    def list_tools(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for name, spec in sorted(self._tools.items()):
            props = {k: {"type": t.__name__} for k, t in list(spec["required"].items()) + list(spec["optional"].items())}
            out.append({
                "name": name,
                "inputSchema": {"type": "object", "properties": props, "required": sorted(spec["required"].keys()), "additionalProperties": False},
            })
        return out

    def _error(self, req_id: Any, code: int, msg: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": msg}}

    def handle_single(self, req: Any) -> Dict[str, Any]:
        if not isinstance(req, dict):
            return self._error(None, -32600, "Invalid Request")
        req_id = req.get("id")
        method = req.get("method")
        if not isinstance(method, str):
            return self._error(req_id, -32600, "Missing method")
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "atsv-mcp-v139", "version": "1.39"}}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.list_tools()}}
        if method != "tools/call":
            return self._error(req_id, -32601, "Method not found")

        params = req.get("params")
        if not isinstance(params, dict):
            return self._error(req_id, -32602, "Invalid params")
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or tool_name not in self._tools:
            return self._error(req_id, -32602, "Unknown tool")
        if "arguments" not in params or not isinstance(params["arguments"], dict):
            return self._error(req_id, -32602, "Missing arguments")

        args: Dict[str, Any] = params["arguments"]
        spec = self._tools[tool_name]
        allowed = set(spec["required"].keys()) | set(spec["optional"].keys())
        unknown = sorted(k for k in args.keys() if k not in allowed)
        if unknown:
            return self._error(req_id, -32602, "Unknown parameter(s): %s" % ", ".join(unknown))
        for k, t in spec["required"].items():
            if k not in args or not _check_type(args[k], t):
                return self._error(req_id, -32602, "Invalid required argument '%s'" % k)
        for k, t in spec["optional"].items():
            if k in args and not _check_type(args[k], t):
                return self._error(req_id, -32602, "Invalid optional argument '%s'" % k)

        try:
            res = spec["fn"](**args)
            return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": _strict_dumps(res)}], "isError": False}}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": _strict_dumps({"ok": False, "error_code": "ATSV-MCP-RUNTIME", "detail": str(exc)})}], "isError": True}}

    def handle_json(self, raw: str) -> str:
        try:
            payload = json.loads(raw)
        except Exception:
            return _strict_dumps(self._error(None, -32700, "Parse error"))
        if isinstance(payload, list):
            return _strict_dumps([self.handle_single(item) for item in payload])
        return _strict_dumps(self.handle_single(payload))
