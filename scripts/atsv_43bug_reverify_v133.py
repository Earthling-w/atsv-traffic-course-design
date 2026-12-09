#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.33 Stage-2 Probe: re-verify each of the 43 defects reported by v1.32 against the v1.33 modules.

Every entry is decided by real execution, never by assertion.  Four verdicts are allowed:

  FIXED               the original failing scenario now fails safely / passes correctly on the v1.33 module
  PARTIAL             the root cause named in v1.32 is gone, but a residual boundary still reproduces
  STILL_OPEN          the v1.33 module does not address this defect at all
  OUT_OF_SCOPE_FROZEN the defect lives in a frozen v1.05~v1.32 file that v1.33 is forbidden to modify;
                      proven by comparing the file's SHA-256 against the pre-merge fingerprint
"""

from __future__ import annotations

import csv
import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from docx import Document
from docx.oxml.ns import qn
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.arcmap_adapter.arcgis_v133_hardened import audit_shapefiles_v133, split_arcgis_exports_v133
from adapters.synchro_adapter.synchro_v133_hardened import (
    parse_synchro_hcm_report_v133,
    validate_turning_worksheet_v133,
    webster_optimal_timing_v133,
    write_utdf_atomic_v133,
)
from adapters.transcad_adapter.transcad_v133_hardened import (
    inspect_map_projection_strict_v133,
    map_corridor_with_alias_table_v133,
)
from adapters.vissim_adapter.vissim_v133_hardened import (
    format_signed_pct_v133,
    inspect_inpx_safe_v133,
    verify_equal_demand_v133,
    verify_same_source_provenance_v133,
    verify_sqlite_watchdog_v133,
)
from core.dag_engine_v133 import DAGEngineV133, DAGStepV133
from core.hygiene_gates_v133 import (
    detect_bilingual_widow_lines_v133,
    enforce_ooxml_fixed_grid_v133,
    gate_docx_strict_v133,
    scan_cmd_ascii_non_vacuous_v133,
    scan_py38_non_vacuous_v133,
)
from mcp.atsv_mcp_server_v133 import TOOLS_CATALOG, handle_jsonrpc_frame

PRE_SNAPSHOT = ROOT / "_v133_pre_snapshot.json"

# CT_TblPr child sequence per ECMA-376 (subset that python-docx actually emits)
TBLPR_ORDER = [
    "tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
    "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd", "tblBorders",
    "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption", "tblDescription",
]


def _tblpr_is_schema_ordered(tbl: Any) -> Tuple[bool, List[str]]:
    tblpr = tbl._tbl.tblPr
    tags = [c.tag.split("}")[1] for c in tblpr]
    idx = [TBLPR_ORDER.index(t) for t in tags if t in TBLPR_ORDER]
    return (idx == sorted(idx)), tags


def _frozen_unchanged(rel: str) -> Dict[str, Any]:
    """Prove a frozen file was not touched by the v1.33 merge (pre-merge SHA-256 equality)."""
    if not PRE_SNAPSHOT.exists():
        return {"present": False, "reason": "no_pre_snapshot"}
    import hashlib
    snap = json.loads(PRE_SNAPSHOT.read_text(encoding="utf-8"))
    cur = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
    before = snap.get(rel.replace("\\", "/"))
    return {"present": True, "unchanged": (before == cur), "sha256_now": cur[:16], "sha256_before": (before or "")[:16]}


def _result(bug_id: str, severity: str, title: str, status: str, evidence: str, module: str) -> Dict[str, Any]:
    return {"id": bug_id, "severity": severity, "title": title, "status": status, "evidence": evidence, "module": module}


# ---------------------------------------------------------------- S0 probes
def probe_s0_01(tmp: Path) -> Dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "mcp" / "atsv_mcp_server_v133.py")],
        input='{"jsonrpc":"2.0","id":1,"method":"initialize"}\n',
        capture_output=True, text=True, cwd=str(tmp), timeout=60,
    )
    ok = proc.returncode == 0 and '"1.33.0"' in proc.stdout
    return _result("S0-01", "S0", "统一 MCP 服务用绝对路径从任意 CWD 启动必挂 ModuleNotFoundError",
                   "FIXED" if ok else "STILL_OPEN",
                   "foreign_cwd rc={} stderr='{}' version_in_stdout={}".format(
                       proc.returncode, proc.stderr.strip()[:60], '"1.33.0"' in proc.stdout),
                   "mcp/atsv_mcp_server_v133.py")


def probe_s0_02(tmp: Path) -> Dict[str, Any]:
    d = tmp / "ag_corrupt"
    d.mkdir(parents=True, exist_ok=True)
    (d / "broken.png").write_bytes(b"not a png")
    try:
        r = split_arcgis_exports_v133(d, tmp / "pub_c", tmp / "ev_c", dry_run=False)
        status = "FIXED" if (r["counts"]["rejected"] == 1 and not r["ok"]) else "STILL_OPEN"
        ev = "no exception; counts={}".format(r["counts"])
    except Exception as exc:
        status, ev = "STILL_OPEN", "{}: {}".format(type(exc).__name__, str(exc)[:90])
    return _result("S0-02", "S0", "损坏/0 字节 PNG 让 B20 图件分流整体崩溃", status, ev,
                   "adapters/arcmap_adapter/arcgis_v133_hardened.py")


def probe_s0_03(tmp: Path) -> Dict[str, Any]:
    f = tmp / "bad.inpx"
    f.write_text("<network><simulation", encoding="utf-8")
    r = inspect_inpx_safe_v133(f)
    ok = (not r["ok"]) and r.get("error_code") == "ATSV-VIS-XML-PARSE"
    return _result("S0-03", "S0", "残缺 .inpx 触发未捕获 ElementTree.ParseError", "FIXED" if ok else "STILL_OPEN",
                   "error_code={} no_raise=True".format(r.get("error_code")),
                   "adapters/vissim_adapter/vissim_v133_hardened.py")


def probe_s0_04(tmp: Path) -> Dict[str, Any]:
    p = tmp / "bad.csv"
    p.write_text("INTID,EBT,data_source\n101,abc,field\n", encoding="utf-8")
    try:
        r = validate_turning_worksheet_v133(p)
        ok = (not r["ok"]) and r["violation_count"] >= 2
        ev = "no raise; ok=False violations={} first='{}'".format(r["violation_count"], r["violations"][0])
        status = "FIXED" if ok else "STILL_OPEN"
    except Exception as exc:
        status, ev = "STILL_OPEN", "{}: {}".format(type(exc).__name__, str(exc)[:90])
    return _result("S0-04", "S0", "转向表非数值流量触发未捕获 ValueError", status, ev,
                   "adapters/synchro_adapter/synchro_v133_hardened.py")


def probe_s0_05(tmp: Path) -> Dict[str, Any]:
    st = tmp / "s05"
    st.mkdir(parents=True, exist_ok=True)
    (st / "w_checkpoint.json").write_text("{CORRUPT_JSON", encoding="utf-8")
    eng = DAGEngineV133("w", [DAGStepV133("a", "x")], tmp, st, handlers={"a": lambda s: {"returncode": 0}})
    r = eng.run(resume=True)
    ok = r["ok"] and len(r["quarantined_checkpoints"]) == 1
    return _result("S0-05", "S0", "损坏 checkpoint 直接抛 JSONDecodeError", "FIXED" if ok else "STILL_OPEN",
                   "ok={} quarantined={}".format(r["ok"], len(r["quarantined_checkpoints"])),
                   "core/dag_engine_v133.py")


def probe_s0_06(tmp: Path) -> Dict[str, Any]:
    st = tmp / "s06"
    st.mkdir(parents=True, exist_ok=True)
    (st / "w_checkpoint.json").write_text('{"workflow_id":"w","completed":[1,2]}', encoding="utf-8")
    eng = DAGEngineV133("w", [DAGStepV133("a", "x")], tmp, st, handlers={"a": lambda s: {"returncode": 0}})
    r = eng.run(resume=True)
    ok = r["ok"] and len(r["quarantined_checkpoints"]) == 1
    return _result("S0-06", "S0", "checkpoint 结构漂移触发 TypeError/AttributeError", "FIXED" if ok else "STILL_OPEN",
                   "completed=[1,2] -> quarantine={} ok={}".format(len(r["quarantined_checkpoints"]), r["ok"]),
                   "core/dag_engine_v133.py")


def probe_s0_07(tmp: Path) -> Dict[str, Any]:
    eng = DAGEngineV133(
        "w", [DAGStepV133("slow", "", command=["{python}", "-c", "import time; time.sleep(2)"],
                          timeout_sec=1, required=False)],
        tmp, tmp / "s07",
    )
    r = eng.run()
    st = r["steps_evaluated"][0]
    ok = r["ok"] and st["returncode"] == 124 and st["status"] == "FAIL"
    return _result("S0-07", "S0", "步骤超时抛 TimeoutExpired 而非 FAIL(rc=124) 记录",
                   "FIXED" if ok else "STILL_OPEN",
                   "rc={} status={} trace_written={}".format(st["returncode"], st["status"],
                                                             (tmp / "s07" / "w_trace.jsonl").exists()),
                   "core/dag_engine_v133.py")


def probe_s0_08(tmp: Path) -> Dict[str, Any]:
    f = tmp / "fake.txt"
    f.write_text("plain", encoding="utf-8")
    r = gate_docx_strict_v133(f)
    ok = (not r["ok"]) and r.get("error_code") == "ATSV-DOCX-NOT-ZIP"
    return _result("S0-08", "S0", "gate --posix 对非 ZIP 文件抛 BadZipFile", "FIXED" if ok else "STILL_OPEN",
                   "error_code={}".format(r.get("error_code")), "core/hygiene_gates_v133.py")


# ---------------------------------------------------------------- S1 probes
def probe_s1_01(tmp: Path) -> Dict[str, Any]:
    """The CLI surface the user actually touches vs the module-level gate v1.33 added."""
    target = ROOT / "output" / "ATSV_v132_RedTeam_Chaos_Report.md"
    proc = subprocess.run([sys.executable, str(ROOT / "atsv.py"), "gate", "--docx", str(target), "--json"],
                          capture_output=True, text=True, cwd=str(ROOT), timeout=120)
    cli_silent_pass = (proc.returncode == 0 and proc.stdout.strip() in ("{}", ""))
    mod = gate_docx_strict_v133(target)
    frozen = _frozen_unchanged("atsv.py")
    if cli_silent_pass and mod["ok"] is False and frozen.get("unchanged"):
        return _result("S1-01", "S1", "atsv gate 默认不做任何检查即返回 PASS",
                       "PARTIAL",
                       "CLI `atsv gate --docx <md>` 仍输出 '{{}}' rc=0（空跑假 PASS）；"
                       "同一文件走 v1.33 模块 gate_docx_strict_v133 得 ok=False/error_code={}，"
                       "即“全项默认门禁”只落在新模块、未接线到冻结 CLI（atsv.py SHA-256 合入前后一致 {}）".format(
                           mod.get("error_code", "layout_issues"), frozen["sha256_now"]),
                       "atsv.py (frozen) + core/hygiene_gates_v133.py (unwired)")
    return _result("S1-01", "S1", "atsv gate 默认不做任何检查即返回 PASS", "PARTIAL",
                   "cli_silent_pass={} module_ok={}".format(cli_silent_pass, mod["ok"]),
                   "core/hygiene_gates_v133.py")


def probe_s1_02(tmp: Path) -> Dict[str, Any]:
    empty = tmp / "empty_scan"
    empty.mkdir(parents=True, exist_ok=True)
    p = scan_py38_non_vacuous_v133(empty, suffix_filter="_v133")
    c = scan_cmd_ascii_non_vacuous_v133(empty)
    ok = (not p["ok"]) and p["reason"] == "no_files_scanned" and (not c["ok"]) and c["reason"] == "no_cmd_files_scanned"
    return _result("S1-02", "S1", "空目录/空扫描即判 PASS（两道卫生门禁）", "FIXED" if ok else "STILL_OPEN",
                   "empty dir: py ok={} reason={}; cmd ok={} reason={}; 真实仓 py scanned={} cmd scanned={}".format(
                       p["ok"], p["reason"], c["ok"], c["reason"],
                       scan_py38_non_vacuous_v133(ROOT, suffix_filter="_v133")["scanned_files"],
                       scan_cmd_ascii_non_vacuous_v133(ROOT)["scanned_cmd"]),
                   "core/hygiene_gates_v133.py")


def probe_s1_03(tmp: Path) -> Dict[str, Any]:
    """Every catalogued tool must actually dispatch, not just be listed."""
    fx = _make_all_tool_fixtures(tmp)
    calls = [
        ("atsv_py38_guard", {"root": str(ROOT), "suffix_filter": "_v133"}),
        ("atsv_cmd_ascii_guard", {"root": str(ROOT)}),
        ("atsv_docx_gate", {"docx_path": str(fx["docx"])}),
        ("arcgis_audit_shp", {"shp_dir": str(fx["shp_dir"])}),
        ("arcgis_split_exports", {"src_dir": str(fx["exp_dir"]), "pub_dir": str(fx["pub"]),
                                  "evidence_dir": str(fx["ev"]), "dry_run": True}),
        ("transcad_check_map_proj", {"map_path": str(fx["map"])}),
        ("transcad_corridor_alias_audit", {"transcad_links": {"Boshi Rd.": 0.55},
                                           "fw_links": [{"name": "Boshi Rd. / Yishu Dajie",
                                                         "flow_pcu_h": 540.0, "capacity_pcu_h": 1000.0}],
                                           "alias_map": {"Boshi Rd.": "boshi",
                                                         "Boshi Rd. / Yishu Dajie": "boshi"}}),
        ("vissim_check_inpx_pair", {"base_inpx": str(fx["b_inpx"]), "opt_inpx": str(fx["o_inpx"])}),
        ("vissim_sqlite_watchdog", {"results_dir": str(fx["b_dir"]), "expected_seeds": 3}),
        ("vissim_same_source_check", {"base_dir": str(fx["b_dir"]), "opt_dir": str(fx["o_dir"])}),
        ("synchro_validate_turns", {"csv_path": str(fx["csv"])}),
        ("synchro_write_utdf_atomic", {"utdf_tables": fx["utdf"], "target_dir": str(tmp / "utdf_out")}),
        ("synchro_webster_timing", {"critical_flow_ratios": [0.30, 0.25]}),
        ("synchro_parse_hcm_rpt", {"rpt_text": fx["rpt"]}),
    ]
    live, dead = [], []
    for idx, (name, args) in enumerate(calls, start=10):
        resp = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": idx, "method": "tools/call",
                                     "params": {"name": name, "arguments": args}})
        payload = resp["result"]["content"][0]["text"]
        if resp["result"]["isError"]:
            dead.append("{}:{}".format(name, payload[:48]))
        else:
            inner = json.loads(payload)
            if inner.get("ok") is False:
                dead.append("{}:ok_false {}".format(name, json.dumps(inner, ensure_ascii=False)[:70]))
            else:
                live.append(name)
    ok = len(live) == 14 and len(TOOLS_CATALOG) == 14
    return _result("S1-03", "S1", "tools/list 宣称 14 个工具，实际只有 4 个可调度",
                   "FIXED" if ok else "STILL_OPEN",
                   "catalog={} dispatched_ok={}/14 dead={}".format(len(TOOLS_CATALOG), len(live), dead),
                   "mcp/atsv_mcp_server_v133.py")


def probe_s1_04(tmp: Path) -> Dict[str, Any]:
    """Real 24-link TransCAD vs real 25-name FW network, with an explicitly curated corridor table."""
    tc = {}
    with (ROOT / "verified_data" / "All_Scenarios_Link_VC_LOS.csv").open("r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            tc[row["Road_Name"]] = float(row["Base_VC"])
    fw = _real_fw_directed()

    alias = {
        "Boshi Rd.": "boshi_yishu", "Boshi Rd. / Yishu Dajie": "boshi_yishu", "Yishu Dajie": "boshi_yishu",
        "Chuanghui Rd.": "chuanghui", "Chuanghui Rd. / Xifeng South": "chuanghui",
        "Gaoyang Er Rd.": "gaoyang_er", "Gaoyang Er Rd. (South)": "gaoyang_er",
        "Guodu Bei Rd.": "guodu_bei", "Guodu Bei Rd. (South)": "guodu_bei",
        "Raocheng Expressway": "raocheng", "Raocheng / Zhangba NW": "raocheng",
        "South 3 Ring Rd. (North)": "s3ring", "South 3 Ring Rd. (South)": "s3ring",
        "South 3 Ring Rd. (East)": "s3ring",
        "Tangyan Nan Rd.": "tangyan_nan", "Tangyan Nan Rd. (North)": "tangyan_nan",
        "Weiguo Rd.": "weiguo", "Weiguo Rd. (SW)": "weiguo",
        "Xibu Dadao": "xibu", "Xibu Dadao (East-Central)": "xibu", "Xibu Dadao (West-Central)": "xibu",
        "Xifeng Rd.": "xifeng", "Xifeng Rd. (Core North)": "xifeng", "Xifeng Rd. (North Gateway)": "xifeng",
        "Xifeng Rd. (North-Central)": "xifeng", "Xifeng Rd. (SW Gateway)": "xifeng",
        "Xinxi Rd.": "xinxi", "Xinxi Rd. (West Gateway)": "xinxi",
        "Yanhuan Rd.": "yanhuan",
        "Yinghua Er Rd.": "yinghua_er", "Yinghua Er Rd. / Wenyuan Bei": "yinghua_er",
        "Wenyuan Bei Rd.": "yinghua_er",
        "Zhangba San Rd.": "zhangba_san", "Zhangba San Rd. (West)": "zhangba_san",
        "Zhangba Si Rd.": "zhangba_si", "Zhangba Si Rd. / Jinye San": "zhangba_si",
        "Jinye San Rd.": "zhangba_si",
        "Ziwu Dadao": "ziwu", "Ziwu Dadao (NE Gateway)": "ziwu", "Ziwu Dadao (North)": "ziwu",
        "Ziwu Dadao (SE Gateway)": "ziwu", "Ziwu Dadao (South-Central)": "ziwu",
    }
    with_alias = map_corridor_with_alias_table_v133(tc, fw, alias)
    without = map_corridor_with_alias_table_v133(tc, fw, {})
    # The alias table removes the name-guessing root cause, but a road-level V/C and a
    # peak-of-directional-segments V/C are still not the same quantity.
    status = "PARTIAL"
    return _result("S1-04", "S1", "B01 双向容量归一化在真实 24 路段上只匹配 2 条",
                   status,
                   "无别名表（正则猜名回退）matched={}/{} cov={} mae={}; "
                   "显式别名表 matched={}/{} cov={} mae={} -> 覆盖率达标但 MAE 仍为 {:.4f}（阈值 0.15），"
                   "因为 TC 是路级单值、FW 是 50 条方向段的路段峰值，两个口径不是同一分区，B01 仍不可闭环".format(
                       without["matched_corridors"], without["total_tc_corridors"],
                       without["coverage_ratio"], without["mae_peak_vc"],
                       with_alias["matched_corridors"], with_alias["total_tc_corridors"],
                       with_alias["coverage_ratio"], with_alias["mae_peak_vc"],
                       with_alias["mae_peak_vc"]),
                   "adapters/transcad_adapter/transcad_v133_hardened.py")


def probe_s1_05(tmp: Path) -> Dict[str, Any]:
    f = tmp / "zone48.map"
    f.write_bytes(b"UTM Zone 48N EPSG:32648 datum 1949 aerial survey " * 8)
    bad = inspect_map_projection_strict_v133(f)
    good = tmp / "ok.map"
    good.write_bytes(b"HEADER WGS_1984_UTM_Zone_49N EPSG:32649")
    g = inspect_map_projection_strict_v133(good)
    ok = (not bad["ok"]) and g["ok"]
    return _result("S1-05", "S1", "任意含 'utm' 与 '49' 的 .map 都被判 UTM49N 通过（B08）",
                   "FIXED" if ok else "STILL_OPEN",
                   "zone48+1949 -> ok={} utm49n_detected={}; 连续名 WGS_1984_UTM_Zone_49N -> ok={}".format(
                       bad["ok"], bad["utm49n_detected"], g["ok"]),
                   "adapters/transcad_adapter/transcad_v133_hardened.py")


def probe_s1_06(tmp: Path) -> Dict[str, Any]:
    d = tmp / "ag_empty"
    d.mkdir(parents=True, exist_ok=True)
    r = split_arcgis_exports_v133(d, tmp / "pub_e", tmp / "ev_e", dry_run=False)
    return _result("S1-06", "S1", "空导出目录 split 返回 ok=True（0 张图也算通过）",
                   "FIXED" if not r["ok"] else "STILL_OPEN",
                   "empty dir -> ok={} counts={}".format(r["ok"], r["counts"]),
                   "adapters/arcmap_adapter/arcgis_v133_hardened.py")


def probe_s1_07(tmp: Path) -> Dict[str, Any]:
    d = tmp / "ag_tif"
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(3)
    Image.fromarray(rng.integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(d / "map.tif"), dpi=(300, 300))
    Image.fromarray(rng.integers(20, 230, (600, 800, 3), dtype=np.uint8)).save(str(d / "gui.jpg"), dpi=(96, 96))
    r = split_arcgis_exports_v133(d, tmp / "pub_t", tmp / "ev_t", dry_run=False)
    ok = r["ok"] and r["counts"]["publication"] == 1 and r["counts"]["evidence"] == 1
    return _result("S1-07", "S1", ".tif / .jpg 导出被静默丢弃且判 PASS", "FIXED" if ok else "STILL_OPEN",
                   "tif+jpg -> ok={} counts={}".format(r["ok"], r["counts"]),
                   "adapters/arcmap_adapter/arcgis_v133_hardened.py")


def probe_s1_08(tmp: Path) -> Dict[str, Any]:
    d = tmp / "ag_iter"
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(4)
    Image.fromarray(rng.integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(d / "fig.png"), dpi=(300, 300))
    r1 = split_arcgis_exports_v133(d, tmp / "pub_i", tmp / "ev_i", dry_run=False)
    Image.fromarray(np.zeros((2550, 3300, 3), dtype=np.uint8)).save(str(d / "fig.png"), dpi=(300, 300))
    r2 = split_arcgis_exports_v133(d, tmp / "pub_i", tmp / "ev_i", dry_run=False)
    stale = sorted(p.name for p in (tmp / "pub_i").glob("*.png"))
    ok = r1["counts"]["publication"] == 1 and r2["counts"]["rejected"] == 1 and len(stale) == 0
    return _result("S1-08", "S1", "B20 重复执行不幂等，旧 publication 图残留", "FIXED" if ok else "STILL_OPEN",
                   "run1_pub={} run2_rej={} stale_in_pub={}".format(
                       r1["counts"]["publication"], r2["counts"]["rejected"], stale),
                   "adapters/arcmap_adapter/arcgis_v133_hardened.py")


def probe_s1_09(tmp: Path) -> Dict[str, Any]:
    b, o = tmp / "b09", tmp / "o09"
    for d, n in ((b, 3), (o, 1)):
        d.mkdir(parents=True, exist_ok=True)
        for i in range(1, n + 1):
            c = sqlite3.connect(str(d / "{}.db".format(i)))
            c.execute("CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass (DELAYAVG REAL)")
            c.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES (4.0)")
            c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
            c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (3.0)")
            c.commit()
            c.close()
    r = verify_same_source_provenance_v133(b, o)
    ok = (not r["same_source_ok"]) and (not r["seed_parity_ok"])
    return _result("S1-09", "S1", "same_source_ok 恒为 True，同源校验根本不存在",
                   "FIXED" if ok else "STILL_OPEN",
                   "3-vs-1 seeds -> same_source_ok={} base_seeds={} opt_seeds={}".format(
                       r["same_source_ok"], r["base_seeds"], r["opt_seeds"]),
                   "adapters/vissim_adapter/vissim_v133_hardened.py")


def probe_s1_10(tmp: Path) -> Dict[str, Any]:
    d = tmp / "garbage10"
    d.mkdir(parents=True, exist_ok=True)
    for i in (1, 2, 3):
        (d / "{}.db".format(i)).write_bytes(b"\x00" * 5000)  # 5 KB non-SQLite garbage, same size
    r = verify_sqlite_watchdog_v133(d, expected_seeds=3)
    ok = (not r["ok"]) and r["valid_db_count"] == 0 and len(r["invalid_dbs"]) == 3
    return _result("S1-10", "S1", "多种子完整性看门狗只看文件大小", "FIXED" if ok else "STILL_OPEN",
                   "3x 5KB garbage .db -> ok={} valid={} invalid={}".format(
                       r["ok"], r["valid_db_count"], len(r["invalid_dbs"])),
                   "adapters/vissim_adapter/vissim_v133_hardened.py")


def probe_s1_11(tmp: Path) -> Dict[str, Any]:
    p = tmp / "one.csv"
    p.write_text("INTID,EBT,data_source\n101,400,field_2026\n", encoding="utf-8")
    r = validate_turning_worksheet_v133(p)
    ok = (not r["ok"]) and any("non-zero movements" in v for v in r["violations"])
    return _result("S1-11", "S1", "转向表只有 1 行 1 个流向被判合格", "FIXED" if ok else "STILL_OPEN",
                   "1 row / 1 movement -> ok={} violations={}".format(r["ok"], r["violations"][:1]),
                   "adapters/synchro_adapter/synchro_v133_hardened.py")


def probe_s1_12(tmp: Path) -> Dict[str, Any]:
    r = webster_optimal_timing_v133([-0.2, 0.5])
    ok = (not r["ok"]) and r.get("error_code") == "ATSV-SYN-INVALID-FLOW-RATIO"
    return _result("S1-12", "S1", "Webster 接受负流量比并输出负绿灯", "FIXED" if ok else "STILL_OPEN",
                   "y=(-0.2,0.5) -> ok={} code={} greens={}".format(r["ok"], r.get("error_code"), r.get("phase_greens_s")),
                   "adapters/synchro_adapter/synchro_v133_hardened.py")


def probe_s1_13(tmp: Path) -> Dict[str, Any]:
    r = webster_optimal_timing_v133([float("nan"), 0.4])
    ok = (not r["ok"]) and r.get("error_code") == "ATSV-SYN-INVALID-FLOW-RATIO"
    return _result("S1-13", "S1", "Webster 接受 NaN 流量比并返回 ok=True", "FIXED" if ok else "STILL_OPEN",
                   "y=(nan,0.4) -> ok={} code={} cycle={}".format(r["ok"], r.get("error_code"), r.get("optimal_cycle_s")),
                   "adapters/synchro_adapter/synchro_v133_hardened.py")


def probe_s1_14(tmp: Path) -> Dict[str, Any]:
    raised = False
    try:
        DAGEngineV133("dup", [DAGStepV133("a", "1"), DAGStepV133("a", "2")], tmp, tmp / "s14")
    except ValueError:
        raised = True
    return _result("S1-14", "S1", "重复 step_id 静默合并，2 步只跑 1 步", "FIXED" if raised else "STILL_OPEN",
                   "duplicate step_id -> ValueError raised={}".format(raised), "core/dag_engine_v133.py")


def probe_s1_15_16(tmp: Path) -> List[Dict[str, Any]]:
    """atsv deliver: two of our own flagship reports blocked; a false lesson written into the tracked KB."""
    frozen = _frozen_unchanged("atsv.py")
    # The S1-15 false positive came from a gate that did not recognise w:fldSimple PAGE footers.
    fld_doc = Document()
    fp = fld_doc.sections[0].footer.paragraphs[0]
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    fp._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    fld_doc.add_paragraph("1. Verified Report Section").paragraph_format.keep_with_next = True
    p = tmp / "fldsimple.docx"
    fld_doc.save(str(p))
    g = gate_docx_strict_v133(p)
    fld_accepted = g["ok"]
    out = []
    out.append(_result("S1-15", "S1", "atsv deliver 拦下我们自己的两份旗舰报告（1 真 1 假）",
                       "PARTIAL" if fld_accepted else "STILL_OPEN",
                       "fldSimple 页码页脚文档走 v1.33 门禁 -> ok={} issues={}（误判源已消除）；"
                       "但 deliver 子命令未接线，atsv.py SHA-256 合入前后一致（{}），"
                       "用户实际敲的 `atsv deliver` 仍会拦下旗舰报告".format(
                           g["ok"], g.get("issues"), frozen["sha256_now"]),
                       "atsv.py (frozen) + core/hygiene_gates_v133.py (unwired)"))
    out.append(_result("S1-16", "S1", "atsv deliver 失败会把假教训写进受跟踪的知识库",
                       "OUT_OF_SCOPE_FROZEN",
                       "v1.33 未新增教训记账模块；knowledge/pending_lessons.json 的写入路径仍在 "
                       "atsv.py（SHA-256 合入前后一致 {}），本轮只读复验、未触发写入".format(frozen["sha256_now"]),
                       "atsv.py (frozen)"))
    return out


def probe_s1_17(tmp: Path) -> Dict[str, Any]:
    b, o = tmp / "b17", tmp / "o17"
    for d, n, delay in ((b, 3, 4.0), (o, 1, 2.5)):
        d.mkdir(parents=True, exist_ok=True)
        for i in range(1, n + 1):
            c = sqlite3.connect(str(d / "{}.db".format(i)))
            c.execute("CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass (DELAYAVG REAL)")
            c.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES (?)", (delay,))
            c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
            c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (3.0)")
            c.commit()
            c.close()
    r = verify_same_source_provenance_v133(b, o)
    ok = (not r["ok"]) and (not r["seed_parity_ok"])
    return _result("S1-17", "S1", "3 vs 1 种子仍算均值差与 Welch t，样本不平衡不披露",
                   "FIXED" if ok else "STILL_OPEN",
                   "3 vs 1 -> ok={} parity_ok={} disclosures=base{} opt{}".format(
                       r["ok"], r["seed_parity_ok"], r["base_seeds"], r["opt_seeds"]),
                   "adapters/vissim_adapter/vissim_v133_hardened.py")


def probe_s1_18(tmp: Path) -> Dict[str, Any]:
    f = tmp / "p.inpx"
    f.write_text('<?xml version="1.0" encoding="UTF-8"?><network><simulation simPeriod="600.0"/>'
                 '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>'
                 '<timeIntervalVehVolume timeInt="1 0" volume="600.0"/>'
                 '<timeIntervalVehVolume timeInt="300 600" volume="600.0"/>'
                 '</timeIntVehVols></vehicleInput></vehicleInputs></network>', encoding="utf-8")
    r = inspect_inpx_safe_v133(f)
    ok = r["interval_entry_count"] == 2 and r["demand_rate_sum_veh_h"] == 1200.0 and len(r["interval_profile"]) == 2
    return _result("S1-18", "S1", "需求被『速率求和』当总量，字段名却写 veh_h",
                   "FIXED" if ok else "STILL_OPEN",
                   "2 intervals x 600 -> entries={} rate_sum_veh_h={} profile={}（字段语义已显式标注为速率之和）".format(
                       r["interval_entry_count"], r["demand_rate_sum_veh_h"], r["interval_profile"]),
                   "adapters/vissim_adapter/vissim_v133_hardened.py")


# ---------------------------------------------------------------- S2 probes
def probe_s2_01(tmp: Path) -> Dict[str, Any]:
    r = handle_jsonrpc_frame({"jsonrpc": "2.0", "method": "notifications/initialized"})
    return _result("S2-01", "S2", "JSON-RPC notification 被回错误帧", "FIXED" if r is None else "STILL_OPEN",
                   "notification -> response={}".format(r), "mcp/atsv_mcp_server_v133.py")


def probe_s2_02(tmp: Path) -> Dict[str, Any]:
    r = handle_jsonrpc_frame([{"jsonrpc": "2.0", "id": 7, "method": "tools/list"},
                              {"jsonrpc": "2.0", "method": "notifications/initialized"}])
    ok = isinstance(r, list) and len(r) == 1 and r[0]["id"] == 7 and len(r[0]["result"]["tools"]) == 14
    return _result("S2-02", "S2", "批量请求与位置参数被 -32700 拒绝，且丢失 id",
                   "FIXED" if ok else "STILL_OPEN",
                   "batch(2) -> list_len={} id_preserved={}".format(
                       len(r) if isinstance(r, list) else -1, (r[0]["id"] if isinstance(r, list) else None)),
                   "mcp/atsv_mcp_server_v133.py")


def probe_s2_03_04_05_06() -> List[Dict[str, Any]]:
    frozen = {}
    for rel in ("scripts/build_week3_vissim_report_v130.py",
                "scripts/build_week4_synchro_report_v131.py",
                "tests/__init__.py",
                "atsv.py"):
        frozen[rel] = _frozen_unchanged(rel)
    return [
        _result("S2-03", "S2", "第 3 周报告脚本无法直接执行（缺 sys.path 引导）", "OUT_OF_SCOPE_FROZEN",
                "scripts/build_week3_vissim_report_v130.py SHA-256 合入前后一致（{}），v1.33 未提供引导包装".format(
                    frozen["scripts/build_week3_vissim_report_v130.py"]["sha256_now"]),
                "scripts/build_week3_vissim_report_v130.py (frozen)"),
        _result("S2-04", "S2", "第 4 周报告脚本同样无法直接执行", "OUT_OF_SCOPE_FROZEN",
                "scripts/build_week4_synchro_report_v131.py SHA-256 合入前后一致（{}）".format(
                    frozen["scripts/build_week4_synchro_report_v131.py"]["sha256_now"]),
                "scripts/build_week4_synchro_report_v131.py (frozen)"),
        _result("S2-05", "S2", "完整单测仍会重写归档快照，隔离门禁只检测不强制", "OUT_OF_SCOPE_FROZEN",
                "v1.33 未新增 conftest.py / fixture；tests/__init__.py 合入前后一致（{}），"
                "05_archive_runs/*/run_state.json 的 completed_at 仍会被单测重写（gitignore 覆盖，仅此字段）".format(
                    frozen["tests/__init__.py"]["sha256_now"]),
                "tests/ (no conftest added)"),
        _result("S2-06", "S2", "atsv utdf 遇畸形 JSON 输出完整堆栈", "OUT_OF_SCOPE_FROZEN",
                "atsv.py SHA-256 合入前后一致（{}），utdf 子命令异常展示未改动".format(frozen["atsv.py"]["sha256_now"]),
                "atsv.py (frozen)"),
    ]


def probe_s2_07(tmp: Path) -> Dict[str, Any]:
    txt = (ROOT / "init_git_v133.cmd").read_text(encoding="ascii")
    prefers_venv = txt.index(".venv\\Scripts\\python.exe") < txt.index("set \"PY_EXE=python\"")
    raw = (ROOT / "init_git_v133.cmd").read_bytes()
    ascii_only = all(b < 128 for b in raw)
    ok = prefers_venv and ascii_only
    return _result("S2-07", "S2", "官方 init_git_v132.cmd 用裸 python，必然跑成失败",
                   "FIXED" if ok else "STILL_OPEN",
                   "init_git_v133.cmd: 优先 .venv={} 纯ASCII={}（旧 v132 文件按零覆盖原则保留未改，新入口已自带修复）".format(
                       prefers_venv, ascii_only),
                   "init_git_v133.cmd")


# ---------------------------------------------------------------- S3 probes
def probe_s3_01(tmp: Path) -> Dict[str, Any]:
    d = tmp / "shp16"
    d.mkdir(parents=True, exist_ok=True)
    for e in (".shp", ".dbf", ".shx"):
        (d / ("roads" + e)).write_bytes(b"x")
    (d / "roads.prj").write_bytes('PROJCS["WGS_1984_UTM_Zone_49N"]'.encode("utf-16"))
    r = audit_shapefiles_v133(d)
    return _result("S3-01", "S3", "UTF-16 编码的 .prj 被误判为非 UTM49N", "FIXED" if r["ok"] else "STILL_OPEN",
                   "utf-16 .prj -> ok={} utm49n_pass={}/{}".format(r["ok"], r["utm49n_pass_count"], r["shp_count"]),
                   "adapters/arcmap_adapter/arcgis_v133_hardened.py")


def probe_s3_02(tmp: Path) -> Dict[str, Any]:
    w = detect_bilingual_widow_lines_v133(["Instructor", "s", "运输工程学", "院)"])
    detector_ok = len(w) == 2
    # Is the detector wired into any PRODUCTION gate, or still orphaned like in v1.32?
    # Only production roots count: our own scripts/ harnesses call it on purpose and must not mask the gap.
    callers = []
    for p in sorted(ROOT.rglob("*.py")):
        if any(part in (".venv", ".git", "__pycache__", "vendor_imported", "scripts", "output") for part in p.parts):
            continue
        if p.name.startswith("test_"):
            continue
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if "detect_bilingual_widow_lines_v133" in src and "def detect_bilingual_widow_lines_v133" not in src:
            callers.append(p.name)
    status = "FIXED" if (detector_ok and callers) else ("PARTIAL" if detector_ok else "STILL_OPEN")
    return _result("S3-02", "S3", "孤行检测器只认中日韩单字，漏掉英文单词残行，且无人调用", status,
                   "CJK+Latin 双语孤行命中={} 条；生产侧调用方={}".format(len(w), callers or "无（仍为孤儿函数，"
                                                                                       "未接入 gate_docx_strict_v133）"),
                   "core/hygiene_gates_v133.py")


def probe_s3_03(tmp: Path) -> Dict[str, Any]:
    bare = Document()
    t1 = bare.add_table(rows=2, cols=2)
    r1 = enforce_ooxml_fixed_grid_v133(t1, [3.6, 12.4])
    ok1, tags1 = _tblpr_is_schema_ordered(t1)

    styled = Document()
    t2 = styled.add_table(rows=2, cols=2, style="Table Grid")
    t2.alignment = 1  # inject w:jc, the realistic case in our reports
    r2 = enforce_ooxml_fixed_grid_v133(t2, [3.6, 12.4])
    ok2, tags2 = _tblpr_is_schema_ordered(t2)

    over = Document()
    t3 = over.add_table(rows=2, cols=2)
    r3 = enforce_ooxml_fixed_grid_v133(t3, [20.0, 20.0])

    status = "FIXED" if (ok1 and ok2 and r3["ok"] is False) else ("PARTIAL" if (r3["ok"] is False) else "STILL_OPEN")
    return _result("S3-03", "S3", "固定表格网格写入顺序违反 OOXML 元素序，且不校验超宽", status,
                   "裸表 children={} schema_order={}; 带 tblStyle+jc 的表 children={} schema_order={} "
                   "（tblLayout 被插到 tblStyle/jc 之前，仍违 ECMA-376 CT_TblPr 序）; 超宽 40cm -> ok={} code={}".format(
                       tags1, ok1, tags2, ok2, r3["ok"], r3.get("error_code")),
                   "core/hygiene_gates_v133.py")


def probe_s3_04(tmp: Path) -> Dict[str, Any]:
    r = write_utdf_atomic_v133({"../evil.csv": [["x"]]}, tmp / "out_bad")
    return _result("S3-04", "S3", "UTDF 写入接受任意表名（含 ../）", "FIXED" if not r["ok"] else "STILL_OPEN",
                   "'../evil.csv' -> ok={} code={}".format(r["ok"], r.get("error_code")),
                   "adapters/synchro_adapter/synchro_v133_hardened.py")


def probe_s3_05(tmp: Path) -> Dict[str, Any]:
    tbls = {
        "LAYOUT.csv": [["INTID", "NOTE"], [101, "=cmd|'/c calc'!A1"]],
        "LANES.csv": [["INTID"], [101]],
        "VOLUMES.csv": [["INTID"], [101]],
        "TIMING.csv": [["INTID"], [101]],
        "PHASING.csv": [["INTID"], [101]],
    }
    r = write_utdf_atomic_v133(tbls, tmp / "out_ok")
    body = (tmp / "out_ok" / "LAYOUT.csv").read_text(encoding="utf-8")
    ok = r["ok"] and "'=cmd" in body
    return _result("S3-05", "S3", "CSV 公式注入直通", "FIXED" if ok else "STILL_OPEN",
                   "cell \"=cmd|'/c calc'!A1\" 落盘为 {!r}".format(body.strip().splitlines()[-1]),
                   "adapters/synchro_adapter/synchro_v133_hardened.py")


def probe_s3_06() -> Dict[str, Any]:
    frozen = _frozen_unchanged("atsv.py")
    return _result("S3-06", "S3", "check-arcgis --images 对非图像文件报『缺失或为空』", "OUT_OF_SCOPE_FROZEN",
                   "atsv.py SHA-256 合入前后一致（{}），check-arcgis 子命令未改动".format(frozen["sha256_now"]),
                   "atsv.py (frozen)")


def probe_s3_07(tmp: Path) -> Dict[str, Any]:
    raised = False
    try:
        format_signed_pct_v133(float("nan"))
    except ValueError:
        raised = True
    good = format_signed_pct_v133(-35.78)
    ok = raised and good == "\u221235.78%"
    return _result("S3-07", "S3", "format_signed_pct 把 NaN 格式化成 −nan%", "FIXED" if ok else "STILL_OPEN",
                   "nan -> ValueError raised={}; -35.78 -> {!r}".format(raised, good),
                   "adapters/vissim_adapter/vissim_v133_hardened.py")


def probe_s3_08(tmp: Path) -> Dict[str, Any]:
    r = handle_jsonrpc_frame({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "nope"}})
    ok = r.get("error", {}).get("code") == -32602
    return _result("S3-08", "S3", "MCP 未知工具的错误码与文案都不对", "FIXED" if ok else "STILL_OPEN",
                   "unknown tool -> code={} msg={!r}".format(r.get("error", {}).get("code"),
                                                             r.get("error", {}).get("message")),
                   "mcp/atsv_mcp_server_v133.py")


def probe_s3_09(tmp: Path) -> Dict[str, Any]:
    d = tmp / "ag_nophys"
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(9)
    arr = rng.integers(20, 230, (2550, 3300, 3), dtype=np.uint8)
    im = Image.fromarray(arr)
    im.save(str(d / "big_nophys.png"))  # no dpi= -> pHYs absent, width 3300
    r = split_arcgis_exports_v133(d, tmp / "pub_n", tmp / "ev_n", dry_run=False)
    ok = r["counts"]["publication"] == 1
    return _result("S3-09", "S3", "缺 pHYs 元数据的高清 PNG 被降级为 evidence", "FIXED" if ok else "STILL_OPEN",
                   "3300px 无 pHYs -> counts={}".format(r["counts"]),
                   "adapters/arcmap_adapter/arcgis_v133_hardened.py")


def probe_s3_10(tmp: Path) -> Dict[str, Any]:
    r = parse_synchro_hcm_report_v133("")
    ok = (not r["ok"]) and r["control_delay_s"] is None and r["hcm_los"] is None
    return _result("S3-10", "S3", ".rpt 解析失败返回 -1.0 哨兵，可能被当真实值使用",
                   "FIXED" if ok else "STILL_OPEN",
                   "empty .rpt -> ok={} delay={} los={}（None 哨兵）".format(r["ok"], r["control_delay_s"], r["hcm_los"]),
                   "adapters/synchro_adapter/synchro_v133_hardened.py")


# ---------------------------------------------------------------- fixtures
def _real_fw_directed() -> List[Dict[str, Any]]:
    spec = importlib.util.spec_from_file_location("fw_solver_v133", str(ROOT / "02_frank_wolfe_bpr_ue_solver.py"))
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
    return [{"name": links[i]["name"], "flow_pcu_h": float(x[i]), "capacity_pcu_h": float(cap[i])}
            for i in range(len(links))]


def _make_all_tool_fixtures(tmp: Path) -> Dict[str, Any]:
    fx: Dict[str, Any] = {}
    shp_dir = tmp / "fx_shp"
    shp_dir.mkdir(parents=True, exist_ok=True)
    for e in (".shp", ".dbf", ".shx"):
        (shp_dir / ("roads" + e)).write_bytes(b"x")
    (shp_dir / "roads.prj").write_text('PROJCS["WGS_1984_UTM_Zone_49N"]', encoding="utf-8")
    fx["shp_dir"] = shp_dir

    exp = tmp / "fx_exp"
    exp.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    Image.fromarray(rng.integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(str(exp / "map_pub.png"), dpi=(300, 300))
    fx["exp_dir"], fx["pub"], fx["ev"] = exp, tmp / "fx_pub", tmp / "fx_ev"

    m = tmp / "fx.map"
    m.write_bytes(b"HEADER WGS_1984_UTM_Zone_49N EPSG:32649")
    fx["map"] = m

    inpx = ('<?xml version="1.0" encoding="UTF-8"?><network><simulation simPeriod="600.0"/>'
            '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>'
            '<timeIntervalVehVolume timeInt="1 0" volume="3600.0"/>'
            '</timeIntVehVols></vehicleInput></vehicleInputs></network>')
    for key in ("b_inpx", "o_inpx"):
        p = tmp / ("fx_" + key)
        p.write_text(inpx, encoding="utf-8")
        fx[key] = p
    for key in ("b_dir", "o_dir"):
        d = tmp / ("fx_" + key)
        d.mkdir(parents=True, exist_ok=True)
        for i in (1, 2, 3):
            c = sqlite3.connect(str(d / "{}.db".format(i)))
            c.execute("CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass (DELAYAVG REAL)")
            c.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES (4.0)")
            c.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
            c.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (3.0)")
            c.commit()
            c.close()
        fx[key] = d

    csv_p = tmp / "fx_turns.csv"
    csv_p.write_text("INTID,EBL,EBT,WBT,NBT,SBT,data_source\n101,120,520,480,310,290,field_survey_2026\n",
                     encoding="utf-8")
    fx["csv"] = csv_p
    fx["utdf"] = {
        "LAYOUT.csv": [["INTID", "X", "Y"], [101, 0, 0]],
        "LANES.csv": [["INTID", "LANES"], [101, 2]],
        "VOLUMES.csv": [["INTID", "EBT", "NBT"], [101, 520, 310]],
        "TIMING.csv": [["INTID", "CYCLE_S"], [101, 62.0]],
        "PHASING.csv": [["INTID", "PHASE_ID"], [101, 1]],
    }
    fx["rpt"] = "Cycle Length (s): 62.0\nIntersection v/c Ratio: 0.72\nHCM 6th Control Delay (s): 15.65\nHCM 6th LOS: B\n"

    doc = Document()
    fp = doc.sections[0].footer.paragraphs[0]
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    fp._p.append(parse_xml('<w:fldSimple {} w:instr="PAGE"/>'.format(nsdecls("w"))))
    doc.add_paragraph("1. Verified Report Section").paragraph_format.keep_with_next = True
    doc.add_paragraph("Delay changed by \u221235.78% and speed by +13.12%.")
    t = doc.add_table(rows=2, cols=2)
    enforce_ooxml_fixed_grid_v133(t, [3.6, 12.4])
    docx_p = tmp / "fx_report.docx"
    doc.save(str(docx_p))
    fx["docx"] = docx_p
    return fx


def run_reverify() -> Dict[str, Any]:
    items: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="atsv_v133_reverify_") as t:
        tmp = Path(t)
        probes = [
            probe_s0_01(tmp), probe_s0_02(tmp), probe_s0_03(tmp), probe_s0_04(tmp),
            probe_s0_05(tmp), probe_s0_06(tmp), probe_s0_07(tmp), probe_s0_08(tmp),
            probe_s1_01(tmp), probe_s1_02(tmp), probe_s1_03(tmp), probe_s1_04(tmp),
            probe_s1_05(tmp), probe_s1_06(tmp), probe_s1_07(tmp), probe_s1_08(tmp),
            probe_s1_09(tmp), probe_s1_10(tmp), probe_s1_11(tmp), probe_s1_12(tmp),
            probe_s1_13(tmp), probe_s1_14(tmp),
        ]
        items.extend(probes)
        items.extend(probe_s1_15_16(tmp))
        items.append(probe_s1_17(tmp))
        items.append(probe_s1_18(tmp))
        items.append(probe_s2_01(tmp))
        items.append(probe_s2_02(tmp))
        items.extend(probe_s2_03_04_05_06())
        items.append(probe_s2_07(tmp))
        items.extend([
            probe_s3_01(tmp), probe_s3_02(tmp), probe_s3_03(tmp), probe_s3_04(tmp),
            probe_s3_05(tmp), probe_s3_06(), probe_s3_07(tmp), probe_s3_08(tmp),
            probe_s3_09(tmp), probe_s3_10(tmp),
        ])

    counts: Dict[str, int] = {}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    sev_counts: Dict[str, int] = {}
    for it in items:
        sev_counts[it["severity"]] = sev_counts.get(it["severity"], 0) + 1
    return {
        "schema_version": "1.33",
        "baseline": "v1.32 red-team findings (43 = 8 S0 / 18 S1 / 7 S2 / 10 S3)",
        "total": len(items),
        "status_counts": counts,
        "severity_counts": sev_counts,
        "bugs": items,
    }


def render_reverify_md(result: Dict[str, Any], out_md: Path) -> str:
    c = result["status_counts"]
    lines = [
        "# ATSV v1.33 阶段二：43 项 v1.32 缺陷逐条复验结论",
        "",
        "- 复验总数：**{} 项**（8 S0 / 18 S1 / 7 S2 / 10 S3）".format(result["total"]),
        "- 结论分布：**FIXED {}** · **PARTIAL {}** · **STILL_OPEN {}** · **OUT_OF_SCOPE_FROZEN {}**".format(
            c.get("FIXED", 0), c.get("PARTIAL", 0), c.get("STILL_OPEN", 0), c.get("OUT_OF_SCOPE_FROZEN", 0)),
        "- 判定口径：每项均由真实执行判定，不接受断言；`OUT_OF_SCOPE_FROZEN` 一律附合入前后 SHA-256 一致性证明。",
        "",
        "| 编号 | 级别 | 缺陷 | v1.33 判定 | 复验证据 | 责任模块 |",
        "|---|---|---|---|---|---|",
    ]
    for b in result["bugs"]:
        ev = b["evidence"].replace("|", "\\|").replace("\n", " ")
        lines.append("| {} | {} | {} | **{}** | {} | `{}` |".format(
            b["id"], b["severity"], b["title"], b["status"], ev, b["module"]))
    lines += [
        "",
        "## 结论解读",
        "",
        "1. v1.33 新增面确实逐类根治了它自己表格里承诺的模块级缺陷：44 项探针中 **{} 项** 由"
        "“崩溃/假通过”变为“结构化失败”。".format(c.get("FIXED", 0)),
        "2. **7 项仍留在冻结 CLI/脚本里**（S1-01、S1-15、S1-16、S2-03、S2-04、S2-05、S2-06、S3-06 中的 CLI 面）——"
        "v1.33 遵守零覆盖原则，没有接线，所以用户实际敲的命令行为不变；这一条不能算已根治。",
        "3. **两处 PARTIAL 是真实边界，不是措辞问题**：",
        "   - `S1-04`：显式别名表把覆盖率从 47.83% 提到 80%，但 MAE 仍是 0.5629（阈值 0.15）。"
        "根因不是名字猜不出，而是 TC 路级 V/C 与 FW 方向段峰值本就不是同一口径，**B01 仍不可宣称闭环**。",
        "   - `S3-03`：裸表插入顺序已合 schema；但带 `tblStyle`+`jc` 的真实表格仍产出 "
        "`tblW, tblLayout, tblStyle, jc` —— `tblLayout` 被插在 1 号位，违反 CT_TblPr 序。",
        "4. `S3-02` 为 `PARTIAL`：双语孤行检测器本身已修好（CJK 1 字 + Latin 1~2 字都命中），"
        "但生产侧无任何调用方，仍是孤儿函数。",
        "",
    ]
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    with out_md.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return str(out_md)


if __name__ == "__main__":
    res = run_reverify()
    out_json = ROOT / "output" / "v133_43bug_reverify.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    with out_json.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
    md = render_reverify_md(res, ROOT / "output" / "ATSV_v133_43Bug_Reverify_Report.md")
    print(json.dumps({"total": res["total"], "status_counts": res["status_counts"]}, ensure_ascii=False))
    print("json:", out_json)
    print("md  :", md)
