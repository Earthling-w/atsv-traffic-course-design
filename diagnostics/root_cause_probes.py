# -*- coding: utf-8 -*-
"""Five Evidence-Based Root-Cause Diagnostic Probes (v1.00)."""
from __future__ import annotations

import argparse
import ast
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

_EXCLUDED_DIRS = {
    ".venv", "vendor_imported", "05_archive_runs", "06_reports_output",
    ".screenshots", ".trae", "__pycache__", "projects", "reports_v1_00",
}


def _iter_first_party_py_files(workspace: Path):
    """Only scan first-party Python sources; skip vendored/virtualenv/archive copies."""
    for py_file in Path(workspace).rglob("*.py"):
        parts = py_file.parts
        if any(part in _EXCLUDED_DIRS or part.startswith(".staging_") for part in parts):
            continue
        yield py_file


from analytics.calibration_fitter import run_full_calibration_study
from analytics.dataset_hub import HXL_24_SEGMENTS, HXL_MODE_SPLIT_TABLE1
from bridge.gemini_exit_codes import EXIT_CODE_NAMES, EXIT_OK, EXIT_REFUSED, EXIT_TRUNCATED, classify_reply
from mcp.atsv_mcp_server import TOOLS, handle_jsonrpc_request


def probe_1_encoding_and_syntax(workspace: Path) -> Dict[str, Any]:
    bom_files: List[str] = []
    ufffd_files: List[str] = []
    syntax_errors: List[str] = []
    for py_file in _iter_first_party_py_files(workspace):
        raw = py_file.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            bom_files.append(str(py_file))
        txt = raw.decode("utf-8", errors="replace")
        if "\ufffd" in txt:
            ufffd_files.append(str(py_file))
        try:
            tree = ast.parse(txt, filename=str(py_file))
            for node in ast.walk(tree):
                if type(node).__name__ == "Match":
                    syntax_errors.append("Py3.10+ match in %s" % py_file)
        except SyntaxError as exc:
            syntax_errors.append("%s: %s" % (py_file, exc))
    passed = not bom_files and not ufffd_files and not syntax_errors
    return {"probe": "P1_Encoding_And_Syntax", "passed": passed, "bom_files": bom_files, "ufffd_files": ufffd_files, "syntax_errors": syntax_errors}


def probe_2_physics_and_conservation() -> Dict[str, Any]:
    cur_sum = round(sum(HXL_MODE_SPLIT_TABLE1["current_pct"].values()), 2)
    fut_sum = round(sum(HXL_MODE_SPLIT_TABLE1["future_pct"].values()), 2)
    # Note: in Table 1 of guidebook, future_pct sums to 107.8% (22.1+20.3+4.7+21.2+21.2+16.0+2.3=107.8%) - real data anomaly!
    seg_count = len(HXL_24_SEGMENTS)
    bad_obs = [s["road"] for s in HXL_24_SEGMENTS if s["obs_pcu"] <= 0 or s["obs_pcu"] > 10000]
    return {
        "probe": "P2_Physics_And_Conservation",
        "passed": seg_count == 24 and not bad_obs and abs(cur_sum - 100.0) < 0.01,
        "hxl_segment_count": seg_count,
        "table1_current_pct_sum": cur_sum,
        "table1_future_pct_sum": fut_sum,
        "detected_source_pdf_anomaly": "Table 1 future_pct sums to %.1f%% (must normalize before mode split)" % fut_sum if abs(fut_sum - 100.0) > 0.1 else None,
        "bad_obs": bad_obs,
    }


def probe_3_dedup_and_fit_health() -> Dict[str, Any]:
    res = run_full_calibration_study(seed=42)
    bal = res["models"]["balanced_ridge_cv"]
    dedup = res["deduplication"]
    return {
        "probe": "P3_Dedup_And_Fit_Health",
        "passed": bool(bal["fit_healthy"] and dedup["removed_count"] > 0),
        "removed_homogeneous_samples": dedup["removed_count"],
        "balanced_val_r2": bal["val_r2"],
        "balanced_test_r2": bal["test_r2"],
        "overfit_gap": bal["overfit_gap"],
    }


def probe_4_state_hygiene(workspace: Path) -> Dict[str, Any]:
    stale_states = [p for p in Path(workspace).rglob("state_*.json") if p.is_file()]
    stale_tmps = [p for p in Path(workspace).rglob("*.tmp") if p.is_file() and ".venv" not in p.parts]
    return {
        "probe": "P4_State_And_Temp_Hygiene",
        "passed": len(stale_tmps) == 0,
        "stale_state_files": len(stale_states),
        "stale_tmp_files": len(stale_tmps),
    }


def probe_5_dual_channel_and_async_mcp() -> Dict[str, Any]:
    # Verify I03 pivot refusal fix, I06 truncation code, and I11 dual MCP aliases
    c_pivot = classify_reply("我无法直接读取你的本地文件，但可以基于你贴出的日志进行分析。")
    c_refused = classify_reply("抱歉，我无法协助完成该请求。")
    c_trunc = classify_reply("part", finish_reason="MAX_TOKENS")
    tool_names = {t["name"] for t in TOOLS}
    list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    passed = (
        c_pivot["exit_code"] == EXIT_OK
        and c_refused["exit_code"] == EXIT_REFUSED
        and c_trunc["exit_code"] == EXIT_TRUNCATED
        and "gemini_consult_doc" in tool_names
        and "gemini_ask_doc" in tool_names
        and "gemini_job_status" in tool_names
        and len(list_resp["result"]["tools"]) == len(TOOLS)
        and 16 in EXIT_CODE_NAMES
    )
    return {
        "probe": "P5_Dual_Channel_And_Async_MCP",
        "passed": passed,
        "pivot_exit": c_pivot["exit_code"],
        "refused_exit": c_refused["exit_code"],
        "trunc_exit": c_trunc["exit_code"],
        "mcp_tool_count": len(TOOLS),
    }


def run_all_probes(workspace: Path, out_json: Path = None) -> Dict[str, Any]:
    probes = [
        probe_1_encoding_and_syntax(workspace),
        probe_2_physics_and_conservation(),
        probe_3_dedup_and_fit_health(),
        probe_4_state_hygiene(workspace),
        probe_5_dual_channel_and_async_mcp(),
    ]
    report = {
        "workspace": str(workspace),
        "all_passed": all(p["passed"] for p in probes),
        "passed_count": sum(1 for p in probes if p["passed"]),
        "total_probes": len(probes),
        "probes": probes,
    }
    if out_json is not None:
        out_p = Path(out_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ATSV v1.00 Root-Cause Diagnostic Probes")
    parser.add_argument("--workspace", default=str(KIT_ROOT))
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    res = run_all_probes(Path(args.workspace), Path(args.out) if args.out else None)
    print(json.dumps(res, indent=2, ensure_ascii=False))
