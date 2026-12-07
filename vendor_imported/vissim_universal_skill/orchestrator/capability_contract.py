"""Capability-based adapter contract + dynamic MCP tool list builder (v2.0).

Resolves S16 A-02, A-03 and S17 P1-2 (ISSUE-06: dynamic MCP tools/list without
breaking existing Synchro tools).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

STANDARD_CAPABILITIES = (
    "validate",
    "import",
    "run",
    "export",
    "parse",
    "cleanup",
)

VISSIM_MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "vissim_validate_inpx",
        "description": "Fail-closed XML validation for PTV Vissim 2026 .inpx models against calibers.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "inpx_path": {"type": "string"},
                "experiment_key": {"type": "string", "default": "default"},
            },
            "required": ["inpx_path"],
        },
    },
    {
        "name": "vissim_run_model",
        "description": "Run a Vissim 2026 model with isolated runset archiving and 5-gate verification.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "inpx_path": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["inpx_path"],
        },
    },
    {
        "name": "vissim_parse_results",
        "description": "Parse verified Vissim 2026 SQLite .db results from a run_manifest.json or results_dir.",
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


def build_mcp_tools(
    base_synchro_tools: List[Dict[str, Any]],
    active_adapter: Optional[str] = None,
    include_all: bool = True,
) -> List[Dict[str, Any]]:
    """Dynamically compose MCP tools/list so VISSIM tools are discoverable (S17 P1-2)."""
    if active_adapter == "synchro_reference" and not include_all:
        return list(base_synchro_tools)
    if active_adapter == "vissim_reference" and not include_all:
        return list(VISSIM_MCP_TOOLS)
    seen = {t["name"] for t in base_synchro_tools}
    merged = list(base_synchro_tools)
    for vt in VISSIM_MCP_TOOLS:
        if vt["name"] not in seen:
            merged.append(vt)
            seen.add(vt["name"])
    return merged


@dataclass
class CapabilityResolution:
    adapter_name: str
    capabilities: Dict[str, Callable[..., Any]] = field(default_factory=dict)
    driver: Any = None
    legacy_modules: Dict[str, Any] = field(default_factory=dict)

    def has(self, cap: str) -> bool:
        return cap in self.capabilities and callable(self.capabilities[cap])

    def invoke(self, cap: str, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        if not self.has(cap):
            return {
                "ok": False,
                "error_code": "CAPABILITY_UNSUPPORTED",
                "adapter": self.adapter_name,
                "capability": cap,
                "message": f"Adapter '{self.adapter_name}' does not provide capability '{cap}'.",
            }
        return self.capabilities[cap](*args, **kwargs)


def resolve_adapter_capabilities(adapter_entry: Dict[str, Any]) -> CapabilityResolution:
    """Normalize either a modern capability-based adapter or a legacy Synchro entry."""
    name = str(adapter_entry.get("_name", "unknown"))

    if isinstance(adapter_entry.get("capabilities"), dict):
        caps = {k: v for k, v in adapter_entry["capabilities"].items() if callable(v)}
        driver = adapter_entry.get("driver") or adapter_entry.get("adapter")
        return CapabilityResolution(adapter_name=name, capabilities=caps, driver=driver)

    driver = adapter_entry.get("adapter") or adapter_entry.get("vissim_driver")
    if driver is not None:
        method_map = {
            "validate": getattr(driver, "validate_model", None),
            "import": getattr(driver, "import_network", None),
            "run": getattr(driver, "run_simulation", None),
            "export": getattr(driver, "export_output", None),
            "parse": getattr(driver, "parse_result", None),
            "cleanup": getattr(driver, "cleanup", None),
        }
        caps = {k: fn for k, fn in method_map.items() if callable(fn)}
        if caps:
            return CapabilityResolution(adapter_name=name, capabilities=caps, driver=driver)

    legacy_keys = ("synchro_driver", "simtraffic_driver", "utdf_studio", "report_parser", "metrics_evaluator")
    legacy = {k: adapter_entry[k] for k in legacy_keys if k in adapter_entry}
    caps = {}
    if "synchro_driver" in legacy:
        sd = legacy["synchro_driver"]
        if callable(getattr(sd, "import_utdf", None)):
            caps["import"] = sd.import_utdf
        if callable(getattr(sd, "run_simulation", None)):
            caps["run"] = sd.run_simulation
    if "report_parser" in legacy and callable(getattr(legacy["report_parser"], "parse", None)):
        caps["parse"] = legacy["report_parser"].parse

    return CapabilityResolution(
        adapter_name=name,
        capabilities=caps,
        driver=legacy.get("synchro_driver"),
        legacy_modules=legacy,
    )


def run_capability_pipeline(
    adapter_entry: Dict[str, Any],
    stages: List[str],
    context: Dict[str, Any],
    *,
    fail_fast: bool = True,
) -> Dict[str, Any]:
    """Execute an ordered list of capability stages with strict fail-closed semantics."""
    resolved = resolve_adapter_capabilities(adapter_entry)
    results: Dict[str, Any] = {}
    failures: List[Dict[str, Any]] = []

    for stage in stages:
        res = resolved.invoke(stage, **context.get(stage, {}))
        results[stage] = res
        if not isinstance(res, dict) or not res.get("ok", False):
            failures.append({"stage": stage, "result": res})
            if fail_fast:
                break

    return {
        "ok": len(failures) == 0,
        "adapter": resolved.adapter_name,
        "stages_executed": list(results.keys()),
        "results": results,
        "failures": failures,
    }
