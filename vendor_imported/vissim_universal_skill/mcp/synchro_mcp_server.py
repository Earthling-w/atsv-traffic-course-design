# -*- coding: utf-8 -*-
"""
synchro_mcp_server.py — Lightweight Stdio JSON-RPC 2.0 MCP Server for TRAE IDE.

Zero external MCP SDK dependency (pure Python 3.8+ stdlib) so it runs out of the box
on offline Windows machines. Exposes 8 universal tools to TRAE:
  1. calibrate_ui             - Zero-human UI self-calibration for current screen/DPI/window size
  2. scaffold_project         - Create a new course design project from template (intersection/arterial/grid)
  3. build_utdf_scenario      - Generate a single/arterial/grid UTDF file (UTF-8-BOM + pure CRLF)
  4. validate_utdf            - Verify UTF-8-BOM, pure CRLF, and required UTDF sections
  5. shift_dual_ring_split    - Barrier-preserving dual-ring split shifter (P10)
  6. parse_synchro_report     - Parse LVT/HCM/Arterial/SimTraffic .txt report
  7. evaluate_traffic_metrics - Compute OCTA CSPI, Synchro PI, PCD, or Webster cycle
  8. run_project_pipeline     - Execute a full manifest.json project end-to-end unattended
"""
import json
import sys
from typing import Any, Dict, List

from adapters import registry
from core import auto_calibrator
from orchestrator import new_project, project_runner
from orchestrator.capability_contract import build_mcp_tools

# A-03: no module-level hard binding to synchro_reference; resolve per call.
_ADAPTER_NAME_DEFAULT = "synchro_reference"


def _get_adapter(name: str = _ADAPTER_NAME_DEFAULT) -> Dict[str, Any]:
    return registry.get_adapter(name)


TOOLS = [
    {
        "name": "calibrate_ui",
        "description": "Auto-calibrate Synchro 11 UI for the current monitor resolution, DPI scaling, and window size.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "config_path": {"type": "string", "default": "config/default_platform_config.json"},
                "atlas_path": {"type": "string", "default": "config/ui_atlas_normalized.json"},
                "dry_run": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "scaffold_project",
        "description": "Create a new course design project folder and manifest from template (intersection, arterial, grid).",
        "inputSchema": {
            "type": "object",
            "required": ["project_name"],
            "properties": {
                "project_name": {"type": "string"},
                "template": {"type": "string", "enum": ["intersection", "arterial", "grid"], "default": "arterial"},
            },
        },
    },
    {
        "name": "build_utdf_scenario",
        "description": "Programmatically generate a Synchro 11 UTDF .csv file (single_intersection, arterial_corridor, or grid_network).",
        "inputSchema": {
            "type": "object",
            "required": ["output_path", "topology_type"],
            "properties": {
                "output_path": {"type": "string"},
                "topology_type": {"type": "string", "enum": ["single_intersection", "arterial_corridor", "grid_network"]},
                "spacings_m": {"type": "array", "items": {"type": "number"}},
                "rows": {"type": "integer", "default": 2},
                "cols": {"type": "integer", "default": 2},
                "overrides": {"type": "object"},
            },
        },
    },
    {
        "name": "validate_utdf",
        "description": "Validate UTDF file encoding (UTF-8-BOM), line endings (pure CRLF), and required sections.",
        "inputSchema": {
            "type": "object",
            "required": ["path"],
            "properties": {"path": {"type": "string"}},
        },
    },
    {
        "name": "shift_dual_ring_split",
        "description": "Apply barrier-preserving dual-ring green split shift (+delta_sec to major D2/D6, -delta_sec to minor D4/D8).",
        "inputSchema": {
            "type": "object",
            "required": ["input_utdf", "output_utdf", "delta_sec"],
            "properties": {
                "input_utdf": {"type": "string"},
                "output_utdf": {"type": "string"},
                "delta_sec": {"type": "number"},
            },
        },
    },
    {
        "name": "parse_synchro_report",
        "description": "Parse a Synchro 11 (intersection/arterial) or SimTraffic 11 (queuing) .txt report.",
        "inputSchema": {
            "type": "object",
            "required": ["report_path", "report_type"],
            "properties": {
                "report_path": {"type": "string"},
                "report_type": {"type": "string", "enum": ["intersection", "arterial", "simtraffic"]},
                "scenario_id": {"type": "string", "default": ""},
            },
        },
    },
    {
        "name": "evaluate_traffic_metrics",
        "description": "Compute verified traffic engineering metrics: octa_cspi, synchro_pi, pcd, or webster_cycle.",
        "inputSchema": {
            "type": "object",
            "required": ["metric_type", "params"],
            "properties": {
                "metric_type": {"type": "string", "enum": ["octa_cspi", "synchro_pi", "pcd", "webster_cycle"]},
                "params": {"type": "object"},
            },
        },
    },
    {
        "name": "run_project_pipeline",
        "description": "Execute a full Synchro 11 / SimTraffic 11 course design project end-to-end from manifest.json.",
        "inputSchema": {
            "type": "object",
            "required": ["manifest_path"],
            "properties": {
                "manifest_path": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
                "resume": {"type": "boolean", "default": True},
            },
        },
    },
]


VISSIM_TOOLS = [
    {
        "name": "vissim_validate_inpx",
        "description": "Fail-closed validation of a PTV Vissim 2026 .inpx model against config/calibers.json.",
        "inputSchema": {
            "type": "object",
            "required": ["inpx_path"],
            "properties": {
                "inpx_path": {"type": "string"},
                "experiment_key": {"type": "string", "default": "default"},
            },
        },
    },
    {
        "name": "vissim_run_model",
        "description": "Run a Vissim model through the capability contract (dry_run performs zero GUI interaction).",
        "inputSchema": {
            "type": "object",
            "required": ["inpx_path"],
            "properties": {
                "inpx_path": {"type": "string"},
                "experiment_key": {"type": "string", "default": "default"},
                "dry_run": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "vissim_parse_results",
        "description": "Strictly parse Vissim .results/*.db (eval window from calibers.json) into mean ± SD metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_path": {"type": "string"},
                "results_dir": {"type": "string"},
                "mode": {"type": "string", "enum": ["vehicle", "pedestrian"], "default": "vehicle"},
            },
        },
    },
]


def dispatch_tool(name: str, args: Dict[str, Any]) -> Any:
    if name in ("vissim_validate_inpx", "vissim_run_model", "vissim_parse_results"):
        entry = registry.get_adapter_entry(
            "vissim_reference", dry_run=bool(args.get("dry_run", True))
        )
        driver = entry["driver"]
        if name == "vissim_validate_inpx":
            return driver.validate_model(
                str(args["inpx_path"]), experiment_key=str(args.get("experiment_key", "default"))
            )
        if name == "vissim_run_model":
            return driver.run_end_to_end(
                str(args["inpx_path"]), experiment_key=str(args.get("experiment_key", "default"))
            )
        return driver.parse_result(
            manifest_path=args.get("manifest_path"),
            results_dir=args.get("results_dir"),
            mode=str(args.get("mode", "vehicle")),
        )

    _adapter = _get_adapter()
    utdf_studio = _adapter["utdf_studio"]
    report_parser = _adapter["report_parser"]
    metrics_evaluator = _adapter["metrics_evaluator"]
    if name == "calibrate_ui":
        return auto_calibrator.calibrate_synchro_ui(
            config_path=args.get("config_path", "config/default_platform_config.json"),
            atlas_path=args.get("atlas_path", "config/ui_atlas_normalized.json"),
            dry_run=bool(args.get("dry_run", False)),
        )
    if name == "scaffold_project":
        return new_project.scaffold_project(
            project_name=str(args["project_name"]),
            template=str(args.get("template", "arterial")),
        )
    if name == "build_utdf_scenario":
        t = args["topology_type"]
        out = str(args["output_path"])
        ov = args.get("overrides")
        if t == "single_intersection":
            utdf_studio.generate_single_intersection(out, overrides=ov)
        elif t == "arterial_corridor":
            utdf_studio.generate_arterial_corridor(out, spacings_m=args.get("spacings_m", [350.0, 450.0, 400.0]), base_overrides=ov)
        elif t == "grid_network":
            utdf_studio.generate_grid_network(out, rows=int(args.get("rows", 2)), cols=int(args.get("cols", 2)), base_overrides=ov)
        return utdf_studio.validate_utdf_file(out)
    if name == "validate_utdf":
        return utdf_studio.validate_utdf_file(str(args["path"]))
    if name == "shift_dual_ring_split":
        return utdf_studio.shift_major_green_split(str(args["input_utdf"]), str(args["output_utdf"]), float(args["delta_sec"]))
    if name == "parse_synchro_report":
        with open(str(args["report_path"]), "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        rtype = args["report_type"]
        sc_id = str(args.get("scenario_id", ""))
        if rtype == "intersection":
            return report_parser.parse_intersection_report(txt, scenario_id=sc_id)
        if rtype == "arterial":
            return report_parser.parse_network_arterial_report(txt, scenario_id=sc_id)
        return report_parser.parse_simtraffic_queuing_report(txt, scenario_id=sc_id)
    if name == "evaluate_traffic_metrics":
        mt = args["metric_type"]
        p = args.get("params", {})
        if mt == "octa_cspi":
            return metrics_evaluator.compute_octa_cspi(p["speed_mph"], p["greens_per_red"], p["stops_per_mile"])
        if mt == "synchro_pi":
            return {"pi": metrics_evaluator.compute_synchro_pi(p["total_delay_sec"], p["total_stops"], p.get("queue_penalty_count", 0.0))}
        if mt == "pcd":
            return metrics_evaluator.compute_pcd_metrics(p["percent_on_green"], p["green_ratio_g_over_c"])
        if mt == "webster_cycle":
            return {"optimal_cycle_s": metrics_evaluator.compute_webster_cycle(p["total_lost_time_s"], p["sum_critical_flow_ratio_y"])}
        raise ValueError("Unknown metric_type: {}".format(mt))
    if name == "run_project_pipeline":
        return project_runner.run_project(
            manifest_path=str(args["manifest_path"]),
            dry_run=bool(args.get("dry_run", False)),
            resume=bool(args.get("resume", True)),
        )
    raise ValueError("Unknown tool: {}".format(name))


def handle_jsonrpc_request(req: Dict[str, Any]) -> Dict[str, Any]:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params", {}) or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "synchro11-universal-studio", "version": "3.0.0"},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": build_mcp_tools(TOOLS, include_all=True)},
        }
    if method == "tools/call":
        tname = params.get("name", "")
        targs = params.get("arguments", {}) or {}
        try:
            out = dispatch_tool(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found: {}".format(method)}}


def main() -> None:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        if "id" not in req:
            continue
        resp = handle_jsonrpc_request(req)
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
