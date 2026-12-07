# -*- coding: utf-8 -*-
"""ATSV v1.00 16-Tool Async Non-Blocking MCP Server (Q9 30-min job TTL + 100-cap pruning)."""
from __future__ import annotations

import json
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from bridge.gemini_api_client import ask_gemini_rest
from bridge.gemini_exit_codes import EXIT_CODE_NAMES

JOB_TTL_SEC = 1800.0  # Q9 ruling: prune finished jobs older than 30 min
JOB_MAX_RECORDS = 100

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="atsv_mcp")
_JOBS_LOCK = threading.Lock()
_JOBS: Dict[str, Dict[str, Any]] = {}

TOOLS: List[Dict[str, Any]] = [
    {"name": "atsv_get_env_status", "description": "Read v1.00 readiness & unified exit codes.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "atsv_register_mcp", "description": "Register atsv-5in1-suite in Trae mcp.json.", "inputSchema": {"type": "object", "properties": {"target": {"type": "string"}}}},
    {"name": "atsv_scan_corrupted_filenames", "description": "Scan for U+FFFD corrupted filenames.", "inputSchema": {"type": "object", "properties": {"root_dir": {"type": "string"}}, "required": ["root_dir"]}},
    {"name": "arcmap_run_week1_gis", "description": "Run HXL Week 1 ArcGIS analysis.", "inputSchema": {"type": "object", "properties": {"out_dir": {"type": "string"}}, "required": ["out_dir"]}},
    {"name": "tcad_run_week2_demand", "description": "Run HXL Week 2 TransCAD 16-TAZ demand & parking.", "inputSchema": {"type": "object", "properties": {"out_dir": {"type": "string"}}, "required": ["out_dir"]}},
    {"name": "vissim_run_week3_cad", "description": "Run HXL Week 3 VISSIM & AutoCAD DXF.", "inputSchema": {"type": "object", "properties": {"out_dir": {"type": "string"}}, "required": ["out_dir"]}},
    {"name": "synchro_run_week4_utdf", "description": "Run HXL Week 4 Synchro UTDF generation.", "inputSchema": {"type": "object", "properties": {"out_dir": {"type": "string"}}, "required": ["out_dir"]}},
    {"name": "hxl_run_real_sim_executor", "description": "Execute real desktop Synchro 11 / VISSIM 2026 HXL simulation workflow.", "inputSchema": {"type": "object", "properties": {"stage": {"type": "string"}, "project_dir": {"type": "string"}}, "required": ["stage", "project_dir"]}},
    {"name": "hxl_build_course_docx", "description": "Build HXL English Course Design DOCX report.", "inputSchema": {"type": "object", "properties": {"project_dir": {"type": "string"}}, "required": ["project_dir"]}},
    {"name": "arcmap_run_daemon_job", "description": "Invoke ArcPy 10.8 Py2.7 daemon.", "inputSchema": {"type": "object", "properties": {"action": {"type": "string"}, "params": {"type": "object"}}, "required": ["action", "params"]}},
    {"name": "tcad_run_four_step_com", "description": "Invoke TransCAD 6.0 COM (.bin/.DCB).", "inputSchema": {"type": "object", "properties": {"input_dbd": {"type": "string"}, "out_csv": {"type": "string"}}, "required": ["input_dbd", "out_csv"]}},
    {"name": "vissim_run_zero_com", "description": "Run VISSIM 2026 Student via pure-ctypes GUI.", "inputSchema": {"type": "object", "properties": {"inpx_path": {"type": "string"}}, "required": ["inpx_path"]}},
    {"name": "gemini_consult_doc", "description": "Async non-blocking Gemini REST consultation.", "inputSchema": {"type": "object", "properties": {"doc_path": {"type": "string"}, "out_path": {"type": "string"}, "model": {"type": "string"}}, "required": ["doc_path", "out_path"]}},
    {"name": "gemini_ask_doc", "description": "Compatible alias for gemini_consult_doc (Q10).", "inputSchema": {"type": "object", "properties": {"doc_path": {"type": "string"}, "out_path": {"type": "string"}, "model": {"type": "string"}}, "required": ["doc_path", "out_path"]}},
    {"name": "gemini_job_status", "description": "Poll async Gemini job status by job_id.", "inputSchema": {"type": "object", "properties": {"job_id": {"type": "string"}}, "required": ["job_id"]}},
    {"name": "atsv_run_course_probes", "description": "Run 6 course-design root-cause probes.", "inputSchema": {"type": "object", "properties": {"workspace": {"type": "string"}, "project_dir": {"type": "string"}}}},
]


def prune_expired_jobs(now_ts: float = None, ttl_sec: float = JOB_TTL_SEC, max_records: int = JOB_MAX_RECORDS) -> int:
    """Q9 ruling: prune completed/failed jobs exceeding TTL or cap."""
    now = now_ts if now_ts is not None else time.time()
    removed = 0
    with _JOBS_LOCK:
        stale_ids = [
            jid for jid, rec in _JOBS.items()
            if rec.get("status") != "running" and rec.get("finished_at") and (now - rec["finished_at"]) >= ttl_sec
        ]
        for jid in stale_ids:
            _JOBS.pop(jid, None)
            removed += 1
        if len(_JOBS) > max_records:
            finished_sorted = sorted(
                [(jid, rec.get("finished_at") or 0.0) for jid, rec in _JOBS.items() if rec.get("status") != "running"],
                key=lambda x: x[1],
            )
            for jid, _ in finished_sorted[: len(_JOBS) - max_records]:
                _JOBS.pop(jid, None)
                removed += 1
    return removed


def _run_gemini_async(job_id: str, doc_path: Path, out_path: Path, model: str) -> None:
    try:
        text = doc_path.read_text(encoding="utf-8-sig")
        code, meta = ask_gemini_rest(text, out_path, model=model, run_id=job_id)
        with _JOBS_LOCK:
            _JOBS[job_id]["status"] = "completed" if code == 0 else "finished_with_code"
            _JOBS[job_id]["exit_code"] = code
            _JOBS[job_id]["result"] = meta
            _JOBS[job_id]["finished_at"] = time.time()
    except Exception as exc:
        with _JOBS_LOCK:
            _JOBS[job_id]["status"] = "failed"
            _JOBS[job_id]["error"] = str(exc)
            _JOBS[job_id]["finished_at"] = time.time()


def handle_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    prune_expired_jobs()
    if name == "atsv_get_env_status":
        return {"version": "v1.00", "tool_count": len(TOOLS), "exit_codes": EXIT_CODE_NAMES, "job_ttl_sec": JOB_TTL_SEC}
    if name in ("gemini_consult_doc", "gemini_ask_doc"):
        job_id = "gem_" + uuid.uuid4().hex[:10]
        with _JOBS_LOCK:
            _JOBS[job_id] = {"job_id": job_id, "status": "running", "exit_code": None, "result": None, "error": None, "created_at": time.time(), "finished_at": None}
        _EXECUTOR.submit(_run_gemini_async, job_id, Path(args["doc_path"]), Path(args["out_path"]), args.get("model", "gemini-2.5-flash"))
        return {"job_id": job_id, "status": "accepted_async", "poll_tool": "gemini_job_status"}
    if name == "gemini_job_status":
        with _JOBS_LOCK:
            return dict(_JOBS.get(args["job_id"], {"job_id": args["job_id"], "status": "not_found"}))
    if name == "hxl_run_real_sim_executor":
        from course_design.hxl_real_sim_executor import execute_real_stage
        return execute_real_stage(args["stage"], Path(args["project_dir"]))
    return {"status": "dispatched", "tool": name, "args": args}


def handle_jsonrpc_request(req: Dict[str, Any]) -> Dict[str, Any]:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}
    try:
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05", "serverInfo": {"name": "atsv-v1.00-mcp", "version": "1.00"}, "capabilities": {"tools": {}}}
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
        sys.stdout.write(json.dumps(handle_jsonrpc_request(json.loads(line)), ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
