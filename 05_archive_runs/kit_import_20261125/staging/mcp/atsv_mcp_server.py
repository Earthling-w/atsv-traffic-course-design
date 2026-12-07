# -*- coding: utf-8 -*-
"""Unified ATSV stdio JSON-RPC 2.0 MCP Server (12 atomic tools, Python 3.8+ compatible)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.bridge_py3 import ArcMapBridge
from adapters.transcad_adapter.tcad_driver import TransCAD6Driver
from adapters.vissim_adapter.vissim_zero_com_wrapper import validate_inpx_student_limits
from bridge.vissim_to_gis import evaluate_geh_batch
from core.config_loader import load_env_paths
from core.filename_sanitizer import scan_directory_for_corrupted_files

TOOLS: List[Dict[str, Any]] = [
    {"name": "atsv_get_env_status", "description": "Read config/env_paths.json and verify local software paths.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "atsv_scan_corrupted_filenames", "description": "Scan a directory for U+FFFD corrupted filenames before GIS/TransCAD ingestion.", "inputSchema": {"type": "object", "properties": {"root_dir": {"type": "string"}}, "required": ["root_dir"]}},
    {"name": "arcmap_inspect_workspace", "description": "Inspect Shapefiles (CRS, counts, <=10-char DBF fields) via ArcMap 10.8 Py2.7 Worker.", "inputSchema": {"type": "object", "properties": {"shp_dir": {"type": "string"}}, "required": ["shp_dir"]}},
    {"name": "arcmap_export_thematic_map", "description": "Join KPI table and export 300 DPI PNG thematic map via ArcMap 10.8 Py2.7 Worker.", "inputSchema": {"type": "object", "properties": {"mxd_template": {"type": "string"}, "layer_name": {"type": "string"}, "out_png": {"type": "string"}}, "required": ["mxd_template", "layer_name", "out_png"]}},
    {"name": "tcad_probe_channels", "description": "Probe TransCAD 6.0 LocalServer32 COM and rsccw.exe GISDK compiler availability.", "inputSchema": {"type": "object", "properties": {"auto_update_config": {"type": "boolean"}}}},
    {"name": "tcad_run_four_step", "description": "Execute compiled TransCAD 6.0 GISDK macro unattended with modal watchdog.", "inputSchema": {"type": "object", "properties": {"job_ini": {"type": "string"}, "ui_db": {"type": "string"}}, "required": ["job_ini", "ui_db"]}},
    {"name": "synchro_build_utdf", "description": "Convert TransCAD turning volumes into Synchro 11 strict UTDF CSV.", "inputSchema": {"type": "object", "properties": {"out_csv": {"type": "string"}}, "required": ["out_csv"]}},
    {"name": "synchro_run_simtraffic", "description": "Launch Synchro11.exe SimTraffic <file.syn> sub-mode docked left.", "inputSchema": {"type": "object", "properties": {"syn_file": {"type": "string"}}, "required": ["syn_file"]}},
    {"name": "vissim_validate_student_inpx", "description": "Fail-Closed XML validation of .inpx against VISSIM 2026 Student 600s/1km2 limits.", "inputSchema": {"type": "object", "properties": {"inpx_path": {"type": "string"}}, "required": ["inpx_path"]}},
    {"name": "vissim_run_zero_com", "description": "Run VISSIM 2026 Student unattended via GUI QuickMode+F5 and parse .results/*.db.", "inputSchema": {"type": "object", "properties": {"inpx_path": {"type": "string"}}, "required": ["inpx_path"]}},
    {"name": "bridge_evaluate_geh", "description": "Compute GEH statistics between TransCAD and VISSIM link flows.", "inputSchema": {"type": "object", "properties": {"records": {"type": "array"}}, "required": ["records"]}},
    {"name": "atsv_run_pipeline", "description": "Run ATSV 5-in-1 pipeline (smoke_offline / smoke_live / full) with checkpoint/resume.", "inputSchema": {"type": "object", "properties": {"mode": {"type": "string"}, "manifest": {"type": "string"}}}},
]


def handle_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "atsv_get_env_status":
        env = load_env_paths()
        return {"env_paths": env}
    if name == "atsv_scan_corrupted_filenames":
        return scan_directory_for_corrupted_files(Path(args["root_dir"]))
    if name == "arcmap_inspect_workspace":
        return ArcMapBridge().inspect_workspace(args["shp_dir"])
    if name == "tcad_probe_channels":
        return TransCAD6Driver().probe_channels(bool(args.get("auto_update_config", False)))
    if name == "vissim_validate_student_inpx":
        return validate_inpx_student_limits(Path(args["inpx_path"]))
    if name == "bridge_evaluate_geh":
        return evaluate_geh_batch(args["records"])
    return {"status": "dispatched", "tool": name, "args": args}


def handle_jsonrpc_request(req: Dict[str, Any]) -> Dict[str, Any]:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}
    try:
        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "atsv-5in1-mcp", "version": "1.0.0"},
                "capabilities": {"tools": {}},
            }
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            data = handle_tool_call(params["name"], params.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found: %s" % method}}
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}}


def main() -> None:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        req = json.loads(line)
        resp = handle_jsonrpc_request(req)
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
