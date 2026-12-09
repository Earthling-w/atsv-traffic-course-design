#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.32 Free-Form Destructive Probe Harness (Human Red-Team Evidence Generator).

Runs the hand-crafted destructive probes that the automated 25-vector chaos suite does
NOT cover (wrong CWD, empty inputs, non-PNG exports, MCP launch path, catalogue lies,
DAG checkpoint drift, watchdog blind spots ...). Every probe executes inside a
temporary directory; the only repository write is output/v132_redteam_probes.json.

Usage (from repository root):
    .venv\\Scripts\\python.exe scripts/v132_redteam_probes.py
"""

from __future__ import annotations

import csv
import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    # The v1.31 report scripts omit this bootstrap and therefore cannot be executed
    # directly (probe P26). The probe harness must not repeat that defect.
    sys.path.insert(0, str(ROOT))
PY = str(Path(sys.executable).resolve())
OUT_JSON = ROOT / "output" / "v132_redteam_probes.json"
NET_TABLE = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"
QUEUE_TABLE = "QUEUECOUNTER_EvaluationTimeInterval"


def _probe(pid: str, category: str, title: str, fn: Callable[[], Tuple[bool, str, str]]) -> Dict[str, Any]:
    """fn returns (is_bug, severity_if_bug, evidence)."""
    try:
        is_bug, severity, evidence = fn()
    except Exception as exc:  # a probe that itself explodes is still evidence
        is_bug, severity, evidence = True, "S0", "probe harness error: {}: {}".format(type(exc).__name__, exc)
    return {
        "probe_id": pid,
        "category": category,
        "title": title,
        "verdict": "BUG_CONFIRMED" if is_bug else "HELD",
        "severity": severity if is_bug else "-",
        "evidence": evidence,
    }


def _mcp_request(payload: str, env_extra: Dict[str, str] = None) -> subprocess.CompletedProcess:
    env = dict(**__import__("os").environ)
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHONIOENCODING"] = "utf-8"
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [PY, str(ROOT / "mcp" / "atsv_mcp_server_v130.py")],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        env=env,
    )


def _real_fw_directed() -> List[Dict[str, Any]]:
    spec = importlib.util.spec_from_file_location("fw_solver", str(ROOT / "02_frank_wolfe_bpr_ue_solver.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    od = mod.load_od_csv(str(ROOT / "verified_data" / "OD_Base_Year_PCU.csv"))
    res = mod.solve_frank_wolfe_ue(od)
    links, adj = mod.build_directed_graph()
    t0 = np.array([lk["t0"] for lk in links])
    cap = np.array([lk["cap"] for lk in links])
    x = mod.all_or_nothing(links, adj, t0, od)
    for _ in range(res["iterations"]):
        t = np.array([mod.bpr_time(t0[i], x[i], cap[i]) for i in range(len(links))])
        y = mod.all_or_nothing(links, adj, t, od)
        x = x + mod.golden_section_line_search(links, x, y) * (y - x)
    return [
        {"name": links[i]["name"], "flow_pcu_h": float(x[i]), "capacity_pcu_h": float(cap[i])}
        for i in range(len(links))
    ]


def run_probes() -> Dict[str, Any]:
    from adapters.arcmap_adapter.arcgis_v130_pipeline import (
        audit_shapefile_directory,
        split_arcgis_exports_atomic,
    )
    from adapters.synchro_adapter.synchro_v130_utdf_and_hcm import (
        validate_turning_worksheet_csv,
        webster_optimal_timing,
    )
    from adapters.transcad_adapter.b01_b08_closure_v131 import inspect_transcad_map_projection
    from adapters.transcad_adapter.link_canonicalizer_v132 import compare_twoway_transcad_vs_fw
    from adapters.vissim_adapter.vissim_batch_runner_v131 import verify_multiseed_results_complete
    from adapters.vissim_adapter.vissim_v130_xml_and_sqlite import (
        analyze_vissim_multiseed_pair,
        verify_equal_demand_pair,
    )
    from core.dag_engine_v130 import DAGEngineV130, DAGStep
    from mcp.atsv_mcp_server_v130 import TOOLS_CATALOG, handle_jsonrpc_request

    probes: List[Dict[str, Any]] = []
    tmp_root = Path(tempfile.mkdtemp(prefix="atsv_v132_probe_"))

    # ---------- Core hygiene gates: vacuous pass on empty root ----------
    def p_empty_py38() -> Tuple[bool, str, str]:
        from core.py38_zero_warning_fixer_v130 import scan_py38_pep604

        d = tmp_root / "empty_py"
        d.mkdir(parents=True, exist_ok=True)
        r = scan_py38_pep604(d)
        bug = bool(r["ok"]) and r["scanned_files"] == 0
        return bug, "S1", "ok={} scanned={} err={} warn={}".format(
            r["ok"], r["scanned_files"], r["error_count"], r["warning_count"])

    def p_empty_cmd() -> Tuple[bool, str, str]:
        from core.py38_zero_warning_fixer_v130 import scan_cmd_ascii_hygiene

        d = tmp_root / "empty_cmd"
        d.mkdir(parents=True, exist_ok=True)
        r = scan_cmd_ascii_hygiene(d)
        bug = bool(r["ok"]) and r["scanned_cmd_files"] == 0
        return bug, "S1", "ok={} scanned={}".format(r["ok"], r["scanned_cmd_files"])

    probes.append(_probe("P01", "Core-Hygiene", "空目录跑 Py3.8 门禁 → 0 文件仍判 PASS", p_empty_py38))
    probes.append(_probe("P02", "Core-Hygiene", "空目录跑 .cmd ASCII 门禁 → 0 文件仍判 PASS", p_empty_cmd))

    # ---------- MCP server ----------
    def p_mcp_launch() -> Tuple[bool, str, str]:
        p = subprocess.run([PY, str(ROOT / "mcp" / "atsv_mcp_server_v130.py")],
                           input='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n',
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=str(tmp_root), timeout=120)
        tail = (p.stderr or "").strip().splitlines()[-1:] or ["<no stderr>"]
        bug = p.returncode != 0
        return bug, "S0", "rc={} stdout_lines={} stderr_tail={}".format(
            p.returncode, len((p.stdout or "").splitlines()), tail[0][:120])

    def p_mcp_catalog() -> Tuple[bool, str, str]:
        total = len(TOOLS_CATALOG)
        dead = []
        for tool in TOOLS_CATALOG:
            r = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": tool["name"], "arguments": {}}})
            if "error" in r:
                dead.append(tool["name"])
        bug = len(dead) > 0
        return bug, "S1", "advertised={} dispatchable={} dead={} {}".format(
            total, total - len(dead), len(dead), dead[:4])

    def p_mcp_notification() -> Tuple[bool, str, str]:
        p = _mcp_request('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        lines = [l for l in (p.stdout or "").splitlines() if l.strip()]
        bug = len(lines) > 0
        return bug, "S2", "notification_responses={} first={}".format(len(lines), (lines[0][:110] if lines else "<none>"))

    def p_mcp_batch() -> Tuple[bool, str, str]:
        p = _mcp_request('[{"jsonrpc":"2.0","id":4,"method":"tools/list"}]\n')
        lines = [l for l in (p.stdout or "").splitlines() if l.strip()]
        obj = json.loads(lines[0]) if lines else {}
        bug = "error" in obj
        return bug, "S2", "batch_reply={}".format(json.dumps(obj, ensure_ascii=False)[:130])

    probes.append(_probe("P03", "MCP-Server", "绝对路径启动 v1.30 MCP 服务（无 sys.path 引导）", p_mcp_launch))
    probes.append(_probe("P04", "MCP-Server", "tools/list 宣称 14 工具，实际仅 4 个可调度", p_mcp_catalog))
    probes.append(_probe("P05", "MCP-Server", "JSON-RPC notification 被回错误帧（协议违规）", p_mcp_notification))
    probes.append(_probe("P06", "MCP-Server", "批量/位置参数请求被 -32700 拒绝", p_mcp_batch))

    # ---------- TransCAD B01 / B08 ----------
    def p_b01_coverage() -> Tuple[bool, str, str]:
        tc = {row["Road_Name"]: float(row["Base_VC"])
              for row in csv.DictReader(open(str(ROOT / "verified_data" / "All_Scenarios_Link_VC_LOS.csv"),
                                             encoding="utf-8-sig"))}
        res = compare_twoway_transcad_vs_fw(tc, _real_fw_directed())
        bug = (not res["ok"]) or res["coverage_ratio"] < 0.8
        return bug, "S1", "matched={}/{} coverage={:.4f} mae={:.4f} rmse={:.4f}".format(
            res["matched_links"], res["total_tc_links"], res["coverage_ratio"],
            res["mae_vc"], res["rmse_vc"])

    def p_b08_false_pass() -> Tuple[bool, str, str]:
        f = tmp_root / "zone48.map"
        f.write_bytes(b"UTM Zone 48N EPSG:32648 datum 1949 aerial survey " * 8)
        r = inspect_transcad_map_projection(f)
        bug = bool(r["ok"])
        return bug, "S1", "ok={} utm49n_detected={} tcnoproj_detected={}".format(
            r["ok"], r["utm49n_detected"], r["tcnoproj_detected"])

    probes.append(_probe("P07", "TransCAD-B01", "真实 24 路段与 FW 双向归一化匹配率", p_b01_coverage))
    probes.append(_probe("P08", "TransCAD-B08", "非 UTM49N 文本 .map 被判投影 PASS", p_b08_false_pass))

    # ---------- ArcGIS B20 ----------
    def p_split_empty() -> Tuple[bool, str, str]:
        d = tmp_root / "ag_empty"
        d.mkdir(parents=True, exist_ok=True)
        r = split_arcgis_exports_atomic(d, tmp_root / "pub_e", tmp_root / "ev_e", dry_run=False)
        bug = bool(r["ok"])
        return bug, "S1", "ok={} counts={}".format(r["ok"], r["counts"])

    def p_split_corrupt() -> Tuple[bool, str, str]:
        d = tmp_root / "ag_corrupt"
        d.mkdir(parents=True, exist_ok=True)
        (d / "broken.png").write_bytes(b"not a png")
        try:
            r = split_arcgis_exports_atomic(d, tmp_root / "pub_c", tmp_root / "ev_c", dry_run=False)
            return False, "-", "returned counts={}".format(r["counts"])
        except Exception as exc:
            return True, "S0", "{}: {}".format(type(exc).__name__, str(exc)[:110])

    def p_split_nonpng() -> Tuple[bool, str, str]:
        d = tmp_root / "ag_tif"
        d.mkdir(parents=True, exist_ok=True)
        Image.fromarray((np.random.rand(2550, 3300, 3) * 255).astype("uint8")).save(
            str(d / "map.tif"), dpi=(300, 300))
        r = split_arcgis_exports_atomic(d, tmp_root / "pub_t", tmp_root / "ev_t", dry_run=False)
        bug = bool(r["ok"]) and r["counts"]["publication"] == 0
        return bug, "S1", "ok={} counts={} tif_landed={}".format(
            r["ok"], r["counts"], sorted(p.name for p in (tmp_root / "pub_t").glob("*")))

    def p_split_rerun() -> Tuple[bool, str, str]:
        d = tmp_root / "ag_iter"
        d.mkdir(parents=True, exist_ok=True)
        arr = (np.random.rand(2550, 3300, 3) * 255).astype("uint8")
        Image.fromarray(arr).save(str(d / "fig.png"), dpi=(300, 300))
        r1 = split_arcgis_exports_atomic(d, tmp_root / "pub_i", tmp_root / "ev_i", dry_run=False)
        Image.fromarray(np.zeros((2550, 3300, 3), dtype="uint8")).save(str(d / "fig.png"), dpi=(300, 300))
        r2 = split_arcgis_exports_atomic(d, tmp_root / "pub_i", tmp_root / "ev_i", dry_run=False)
        stale = sorted(p.name for p in (tmp_root / "pub_i").glob("*.png"))
        bug = r1["counts"]["publication"] == 1 and r2["counts"]["rejected"] == 1 and len(stale) == 1
        return bug, "S1", "run1_pub={} run2_rej={} stale_in_pub={}".format(
            r1["counts"]["publication"], r2["counts"]["rejected"], stale)

    def p_prj_utf16() -> Tuple[bool, str, str]:
        d = tmp_root / "ag_utf16"
        d.mkdir(parents=True, exist_ok=True)
        for ext in (".shp", ".dbf", ".shx"):
            (d / ("roads" + ext)).write_bytes(b"x")
        (d / "roads.prj").write_bytes('PROJCS["WGS_1984_UTM_Zone_49N"]'.encode("utf-16"))
        r = audit_shapefile_directory(d)
        bug = (not r["ok"]) and r["utm49n_pass_count"] == 0
        return bug, "S3", "ok={} utm_pass={}/{} missing_sidecars={}".format(
            r["ok"], r["utm49n_pass_count"], r["shp_count"], r["missing_sidecar_count"])

    probes.append(_probe("P09", "ArcGIS-10.8", "空导出目录 split → ok=True（0 图也算通过）", p_split_empty))
    probes.append(_probe("P10", "ArcGIS-10.8", "损坏/0 字节 PNG 让 B20 分流整体崩溃", p_split_corrupt))
    probes.append(_probe("P11", "ArcGIS-10.8", ".tif/.jpg 导出被静默丢弃且判 PASS", p_split_nonpng))
    probes.append(_probe("P12", "ArcGIS-10.8", "重复执行 B20 不幂等，旧 publication 图残留", p_split_rerun))
    probes.append(_probe("P13", "ArcGIS-10.8", "UTF-16 .prj 被误判为非 UTM49N", p_prj_utf16))

    # ---------- VISSIM ----------
    def _make_db(path: Path, delay: float, speed: float, stops: float, qlen: float,
                 cls: str = "ALL", rows: int = 1) -> None:
        conn = sqlite3.connect(str(path))
        conn.execute("CREATE TABLE {} (ARG_VEHICLECLASS TEXT, DELAYAVG REAL, SPEEDAVG REAL, STOPSAVG REAL)".format(NET_TABLE))
        conn.execute("CREATE TABLE {} (QLENMAX REAL)".format(QUEUE_TABLE))
        for _ in range(rows):
            conn.execute("INSERT INTO {} VALUES (?,?,?,?)".format(NET_TABLE), (cls, delay, speed, stops))
            conn.execute("INSERT INTO {} VALUES (?)".format(QUEUE_TABLE), (qlen,))
        conn.commit()
        conn.close()

    def p_same_source() -> Tuple[bool, str, str]:
        b = tmp_root / "vs_b"; b.mkdir(parents=True, exist_ok=True)
        o = tmp_root / "vs_o"; o.mkdir(parents=True, exist_ok=True)
        _make_db(b / "x.db", 40.0, 5.0, 3.0, 300.0)
        _make_db(o / "y.db", 1.0, 80.0, 0.0, 0.0)
        r = analyze_vissim_multiseed_pair(b, o)
        bug = bool(r["same_source_ok"]) and r["ok"]
        return bug, "S1", "same_source_ok={} (完全不同的两套路网/需求)".format(r["same_source_ok"])

    def p_watchdog() -> Tuple[bool, str, str]:
        d = tmp_root / "vs_garbage"; d.mkdir(parents=True, exist_ok=True)
        for i in (1, 2, 3):
            (d / "{}.db".format(i)).write_bytes(b"\x00" * 5000)
        r = verify_multiseed_results_complete(d)
        bug = bool(r["ok"])
        return bug, "S1", "ok={} valid_db_count={}（3 个 5KB 非 SQLite 垃圾文件）".format(
            r["ok"], r["valid_db_count"])

    def p_inpx_malformed() -> Tuple[bool, str, str]:
        f = tmp_root / "broken.inpx"
        f.write_text('<vissim><simulation simPeriod="600"', encoding="utf-8")
        try:
            verify_equal_demand_pair(f, f)
            return False, "-", "returned normally"
        except Exception as exc:
            return True, "S0", "{}: {}".format(type(exc).__name__, str(exc)[:110])

    probes.append(_probe("P14", "VISSIM-2026", "same_source_ok 恒为 True（无任何同源校验）", p_same_source))
    probes.append(_probe("P15", "VISSIM-2026", "多种子完整性看门狗只看文件大小 >4KB", p_watchdog))
    probes.append(_probe("P16", "VISSIM-2026", "残缺 .inpx 触发未捕获 ParseError", p_inpx_malformed))

    # ---------- Synchro ----------
    def p_turn_single_row() -> Tuple[bool, str, str]:
        f = tmp_root / "one_row.csv"
        f.write_text("INTID,EBT,data_source\n101,400,field_count\n", encoding="utf-8")
        r = validate_turning_worksheet_csv(f)
        bug = bool(r["ok"])
        return bug, "S1", "ok={} row_count={}（12 个流向只给了 1 个）".format(r["ok"], r["row_count"])

    def p_turn_bad_number() -> Tuple[bool, str, str]:
        f = tmp_root / "bad_num.csv"
        f.write_text("INTID,EBT,data_source\n101,abc,field_count\n", encoding="utf-8")
        try:
            validate_turning_worksheet_csv(f)
            return False, "-", "returned normally"
        except Exception as exc:
            return True, "S0", "{}: {}".format(type(exc).__name__, str(exc)[:110])

    def p_webster_negative() -> Tuple[bool, str, str]:
        r = webster_optimal_timing([-0.2, 0.5])
        bug = bool(r["ok"]) and min(r["phase_greens_s"]) < 0
        return bug, "S1", "ok={} greens={} delay={}（负绿灯放行进报告）".format(
            r["ok"], r["phase_greens_s"], r["est_uniform_delay_s"])

    def p_webster_nan() -> Tuple[bool, str, str]:
        r = webster_optimal_timing([float("nan"), float("nan")])
        bug = bool(r["ok"])
        return bug, "S1", "ok={} cycle={} greens={} los={}".format(
            r["ok"], r["optimal_cycle_s"], r["phase_greens_s"], r["est_los"])

    probes.append(_probe("P17", "Synchro-11", "转向表仅 1 行 1 个流向被判合格", p_turn_single_row))
    probes.append(_probe("P18", "Synchro-11", "转向表非数值流量触发未捕获 ValueError", p_turn_bad_number))
    probes.append(_probe("P19", "Synchro-11", "Webster 接受负流量比并输出负绿灯", p_webster_negative))
    probes.append(_probe("P20", "Synchro-11", "Webster 接受 NaN 流量比并返回 ok=True", p_webster_nan))

    # ---------- DAG ----------
    def p_dag_corrupt() -> Tuple[bool, str, str]:
        st = tmp_root / "dag_ckpt"; st.mkdir(parents=True, exist_ok=True)
        (st / "w_checkpoint.json").write_text("{CORRUPT", encoding="utf-8")
        eng = DAGEngineV130("w", [DAGStep("a", "")], tmp_root, st, handlers={"a": lambda s: {}})
        try:
            eng.run(resume=True)
            return False, "-", "resume recovered"
        except Exception as exc:
            return True, "S0", "{}: {}".format(type(exc).__name__, str(exc)[:110])

    def p_dag_drift() -> Tuple[bool, str, str]:
        st = tmp_root / "dag_drift"; st.mkdir(parents=True, exist_ok=True)
        (st / "w_checkpoint.json").write_text('{"workflow_id":"w","completed":[1,2]}', encoding="utf-8")
        eng = DAGEngineV130("w", [DAGStep("a", "")], tmp_root, st, handlers={"a": lambda s: {}})
        try:
            eng.run(resume=True)
            return False, "-", "resume tolerated schema drift"
        except Exception as exc:
            return True, "S0", "{}: {}".format(type(exc).__name__, str(exc)[:110])

    def p_dag_dup() -> Tuple[bool, str, str]:
        eng = DAGEngineV130("dup", [DAGStep("a", "first"), DAGStep("a", "second")],
                            tmp_root, tmp_root / "dag_dup", handlers={"a": lambda s: {}})
        r = eng.run(use_cache=False)
        bug = bool(r["ok"]) and len(r["steps_evaluated"]) == 1
        return bug, "S1", "declared=2 executed={} ok={} kept_desc={}".format(
            len(r["steps_evaluated"]), r["ok"], eng.steps["a"].description)

    def p_dag_timeout() -> Tuple[bool, str, str]:
        st = tmp_root / "dag_to"; st.mkdir(parents=True, exist_ok=True)
        step = DAGStep("slow", "", command=["{python}", "-c", "import time; time.sleep(3)"], timeout_sec=1)
        try:
            DAGEngineV130("to", [step], tmp_root, st).run(use_cache=False)
            return False, "-", "timeout handled"
        except Exception as exc:
            return True, "S0", "{}: {}".format(type(exc).__name__, str(exc)[:110])

    probes.append(_probe("P21", "Core-DAG", "损坏 checkpoint 直接 JSONDecodeError", p_dag_corrupt))
    probes.append(_probe("P22", "Core-DAG", "checkpoint 结构漂移 → TypeError/AttributeError", p_dag_drift))
    probes.append(_probe("P23", "Core-DAG", "重复 step_id 静默合并，2 步只跑 1 步", p_dag_dup))
    probes.append(_probe("P24", "Core-DAG", "步骤超时抛 TimeoutExpired 而非 FAIL 记录", p_dag_timeout))

    # ---------- CLI ----------
    def p_gate_default() -> Tuple[bool, str, str]:
        f = tmp_root / "not_a_docx.txt"
        f.write_text("plain text pretending to be a report", encoding="utf-8")
        p = subprocess.run([PY, str(ROOT / "atsv.py"), "gate", "--docx", str(f)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        bug = p.returncode == 0
        return bug, "S1", "rc={}（无 --layout/--posix 时对非 DOCX 也返回 PASS）".format(p.returncode)

    def p_script_direct() -> Tuple[bool, str, str]:
        p = subprocess.run([PY, str(ROOT / "scripts" / "build_week3_vissim_report_v131.py")],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=str(ROOT), timeout=120)
        tail = (p.stderr or "").strip().splitlines()[-1:] or ["<none>"]
        bug = p.returncode != 0
        return bug, "S2", "rc={} tail={}".format(p.returncode, tail[0][:100])

    probes.append(_probe("P25", "CLI", "atsv gate 默认不加检查即返回 PASS", p_gate_default))
    probes.append(_probe("P26", "CLI", "第 3 周报告脚本无法直接执行（缺 sys.path 引导）", p_script_direct))

    # ---------- Deliberate attacks that the existing guards DO stop ----------
    def h_dag_required_abort() -> Tuple[bool, str, str]:
        ran = []
        steps = [DAGStep("s1", "", required=True), DAGStep("s2", "", depends_on=["s1"], required=True)]
        eng = DAGEngineV130("ab", steps, tmp_root, tmp_root / "dag_ab",
                            handlers={"s1": lambda s: {"returncode": 3}, "s2": lambda s: ran.append("s2") or {}})
        res = eng.run(use_cache=False)
        held = (not res["ok"]) and (not ran) and res["aborted_by"] == "s1"
        return (not held), "-", "ok={} aborted_by={} downstream_ran={}".format(res["ok"], res["aborted_by"], bool(ran))

    def h_utdf_hst() -> Tuple[bool, str, str]:
        from adapters.synchro_adapter.synchro_v130_utdf_and_hcm import write_utdf_atomic_guarded

        tables = {"LAYOUT.csv": [["INTID"], [1]], "LANES.csv": [["INTID"], [1]],
                  "VOLUMES.csv": [["INTID"], [1]], "TIMING.csv": [["INTID"], [1]],
                  "PHASING.csv": [["INTID"], [1]], "poison.hst": [["bad"]]}
        target = tmp_root / "utdf_hst"
        r = write_utdf_atomic_guarded(tables, target)
        held = (not r["ok"]) and (not target.exists())
        return (not held), "-", "ok={} target_residue={}".format(r["ok"], target.exists())

    def h_vissim_601() -> Tuple[bool, str, str]:
        xml = ('<vissim><simulation simPeriod="601.0"/><vehicleInputs><vehicleInput><timeIntVehVols>'
               '<timeIntervalVehVolume volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></vissim>')
        f = tmp_root / "p601.inpx"
        f.write_text(xml, encoding="utf-8")
        r = verify_equal_demand_pair(f, f)
        held = (not r["ok"]) and (not r["guard_vis_001_pass"])
        return (not held), "-", "ok={} guard_vis_001_pass={}".format(r["ok"], r["guard_vis_001_pass"])

    def h_mcp_stdout() -> Tuple[bool, str, str]:
        frames = ['{"jsonrpc":"2.0","id":%d,"method":"tools/list"}' % i for i in range(80)]
        frames += ['{"broken": %d' % i for i in range(80)]
        frames += ['{"jsonrpc":"2.0","id":%d,"method":"tools/call","params":{"name":"ghost"}}' % i for i in range(40)]
        p = _mcp_request("\n".join(frames) + "\n")
        lines = [l for l in (p.stdout or "").splitlines() if l.strip()]
        parsed = 0
        for line in lines:
            try:
                json.loads(line)
                parsed += 1
            except Exception:
                pass
        held = len(lines) == len(frames) and parsed == len(lines) and not (p.stderr or "").strip()
        return (not held), "-", "sent={} replies={} valid_json={} stderr_lines={}".format(
            len(frames), len(lines), parsed, len((p.stderr or "").splitlines()))

    def h_cli_missing_args() -> Tuple[bool, str, str]:
        p = subprocess.run([PY, str(ROOT / "atsv.py"), "gate"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        held = p.returncode == 2 and "Traceback" not in (p.stderr or "")
        return (not held), "-", "rc={} traceback={}".format(p.returncode, "Traceback" in (p.stderr or ""))

    probes.append(_probe("H01", "Core-DAG", "必需步骤失败必须阻断下游（对照组）", h_dag_required_abort))
    probes.append(_probe("H02", "Synchro-11", ".hst 污染 UTDF 暂存被拦截且零残留（对照组）", h_utdf_hst))
    probes.append(_probe("H03", "VISSIM-2026", "601 s 超学生版限额被拦截（对照组）", h_vissim_601))
    probes.append(_probe("H04", "MCP-Server", "200 帧畸形 JSON 不污染 stdout（对照组）", h_mcp_stdout))
    probes.append(_probe("H05", "CLI", "缺参调用 rc=2 且无堆栈（对照组）", h_cli_missing_args))

    result = {
        "schema_version": "1.32",
        "total_probes": len(probes),
        "bug_confirmed": sum(1 for p in probes if p["verdict"] == "BUG_CONFIRMED"),
        "held": sum(1 for p in probes if p["verdict"] == "HELD"),
        "probes": probes,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with OUT_JSON.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return result


def main() -> int:
    res = run_probes()
    print("PROBES %d | BUG %d | HELD %d" % (res["total_probes"], res["bug_confirmed"], res["held"]))
    for p in res["probes"]:
        print("%-5s %-13s %-8s %-3s %s" % (
            p["probe_id"], p["category"], p["verdict"], p["severity"], p["title"]))
        print("      %s" % p["evidence"][:150])
    print("JSON -> %s" % OUT_JSON)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
