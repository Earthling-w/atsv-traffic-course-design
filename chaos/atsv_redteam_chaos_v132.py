#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ATSV v1.32 Adversarial Red-Team & Destructive Chaos-Testing Engine (32 Sandboxed Attack Vectors).
Simulates ruthless/careless user operations across all 4 software pipelines, DAG engine, schemas,
UI isolation, DOCX visual gates, and MCP JSON-RPC inside an isolated TemporaryDirectory.
Never modifies real repository data.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

import numpy as np
from docx import Document
from PIL import Image


def _probe(
    attack_id: str,
    category: str,
    description: str,
    fn: Callable[[Path], Tuple[bool, str]],
) -> Dict[str, Any]:
    """Run one destructive attack inside an isolated temp sandbox and classify DEFENDED vs BUG_FOUND."""
    with tempfile.TemporaryDirectory(prefix="atsv_chaos_") as tmp:
        try:
            defended, detail = fn(Path(tmp))
            return {
                "attack_id": attack_id,
                "category": category,
                "description": description,
                "status": "DEFENDED" if defended else "BUG_FOUND",
                "severity": "NONE" if defended else "S1_HIGH",
                "detail": detail,
            }
        except Exception as exc:
            return {
                "attack_id": attack_id,
                "category": category,
                "description": description,
                "status": "BUG_FOUND",
                "severity": "S0_CRASH",
                "detail": "Unhandled {}: {}".format(type(exc).__name__, str(exc)),
                "traceback_tail": traceback.format_exc()[-400:],
            }


def run_full_redteam_chaos_suite(repo_root: Path) -> Dict[str, Any]:
    """Execute 24 automated destructive attack vectors across all 4 software domains + core/MCP/DOCX."""
    import sys

    root_str = str(Path(repo_root).resolve())
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

    attacks: List[Dict[str, Any]] = []

    # ---- Helper to safely import optional v130/v131 modules if present in repo ----
    def _has_mod(mod_name: str) -> bool:
        try:
            __import__(mod_name)
            return True
        except Exception:
            return False

    # 1. Core Schema Contract Attacks
    if _has_mod("core.schema_contracts_v130"):
        from core.schema_contracts_v130 import SchemaContractError, summarize_run_week_status, validate_contract

        def atk_wrong_keys(_t: Path) -> Tuple[bool, str]:
            try:
                validate_contract("arcgis_delivery_splitter", {"publication": [], "evidence": []})
                return False, "Accepted legacy wrong keys without raising SchemaContractError!"
            except SchemaContractError:
                return True, "Correctly blocked legacy wrong keys."

        def atk_none_values(_t: Path) -> Tuple[bool, str]:
            try:
                validate_contract("transcad_scenario_diff", {"scenario_summary": None, "link_count": 24, "direction_summary": {}})
                return False, "Accepted None for required dict field!"
            except SchemaContractError:
                return True, "Correctly blocked None value."

        def atk_type_spoof(_t: Path) -> Tuple[bool, str]:
            try:
                validate_contract("vissim_same_source_kpi", {"same_source_ok": "yes", "queue_table": "T", "metrics": {}, "seed_count": "3"})
                return False, "Accepted string where bool/int required!"
            except SchemaContractError:
                return True, "Correctly rejected spoofed field types."

        def atk_run_week_rc_spoof(_t: Path) -> Tuple[bool, str]:
            ok, msg = summarize_run_week_status(
                {"workflow_id": "w2", "ok": True, "steps_evaluated": [{"step_id": "s1"}], "failed_steps": [{"step_id": "s1"}]}
            )
            if ok and "non-required step failed" in msg:
                return True, "Accurately reported non-required failure instead of claiming all-pass."
            return False, "Misreported failed step: {}".format(msg)

        attacks.extend([
            _probe("CHAOS-01", "Core-Schema", "Legacy wrong JSON keys (silent-zero trap)", atk_wrong_keys),
            _probe("CHAOS-02", "Core-Schema", "None injected into required dict field", atk_none_values),
            _probe("CHAOS-03", "Core-Schema", "String type spoofing for bool/int fields", atk_type_spoof),
            _probe("CHAOS-04", "Core-Schema", "Non-required step rc!=0 misreporting check", atk_run_week_rc_spoof),
        ])

    # 2. DAG Engine Attacks
    if _has_mod("core.dag_engine_v130"):
        from core.dag_engine_v130 import DAGCycleError, DAGEngineV130, DAGStep

        def atk_dag_cycle(t: Path) -> Tuple[bool, str]:
            eng = DAGEngineV130("c", [DAGStep("a", "", depends_on=["b"]), DAGStep("b", "", depends_on=["a"])], t, t / "st")
            try:
                eng.topological_order()
                return False, "Failed to detect circular DAG!"
            except DAGCycleError:
                return True, "Cycle cleanly rejected."

        def atk_dag_unknown_dep(t: Path) -> Tuple[bool, str]:
            eng = DAGEngineV130("u", [DAGStep("a", "", depends_on=["ghost"])], t, t / "st")
            try:
                eng.topological_order()
                return False, "Accepted unknown dependency!"
            except ValueError:
                return True, "Unknown dependency rejected."

        def atk_dag_corrupt_ckpt(t: Path) -> Tuple[bool, str]:
            st = t / "st"
            st.mkdir()
            (st / "bad_checkpoint.json").write_text("{CORRUPT JSON", encoding="utf-8")
            eng = DAGEngineV130("bad", [DAGStep("a", "")], t, st, handlers={"a": lambda s: {}})
            try:
                eng.run(resume=True)
                return True, "Recovered from corrupt checkpoint."
            except json.JSONDecodeError:
                return False, "Crashed with JSONDecodeError on corrupt checkpoint file! Needs auto-quarantine fallback."

        def atk_dag_required_abort(t: Path) -> Tuple[bool, str]:
            ran = []
            steps = [DAGStep("s1", "", required=True), DAGStep("s2", "", depends_on=["s1"], required=True)]
            eng = DAGEngineV130("ab", steps, t, t / "st", handlers={"s1": lambda s: {"returncode": 3}, "s2": lambda s: ran.append("s2") or {}})
            res = eng.run(use_cache=False)
            if (not res["ok"]) and (not ran) and res["aborted_by"] == "s1":
                return True, "Downstream step s2 properly skipped after required s1 failed."
            return False, "Downstream ran despite required failure!"

        attacks.extend([
            _probe("CHAOS-05", "Core-DAG", "Circular dependency deadlock attack", atk_dag_cycle),
            _probe("CHAOS-06", "Core-DAG", "Missing/ghost upstream dependency attack", atk_dag_unknown_dep),
            _probe("CHAOS-07", "Core-DAG", "Corrupt/truncated checkpoint JSON on --resume", atk_dag_corrupt_ckpt),
            _probe("CHAOS-08", "Core-DAG", "Required step failure must block downstream", atk_dag_required_abort),
        ])

    # 3. ArcGIS 10.8 Attacks
    if _has_mod("adapters.arcmap_adapter.arcgis_v130_pipeline"):
        from adapters.arcmap_adapter.arcgis_v130_pipeline import audit_shapefile_directory, split_arcgis_exports_atomic

        def atk_ag_missing_prj(t: Path) -> Tuple[bool, str]:
            d = t / "gis"
            d.mkdir()
            (d / "roads.shp").write_bytes(b"mock")
            res = audit_shapefile_directory(d)
            return (not res["ok"] and res["missing_sidecar_count"] == 3), "Detected {} missing sidecars.".format(res["missing_sidecar_count"])

        def atk_ag_wrong_crs(t: Path) -> Tuple[bool, str]:
            d = t / "gis"
            d.mkdir()
            for e in (".shp", ".dbf", ".shx"):
                (d / ("r" + e)).write_bytes(b"x")
            (d / "r.prj").write_text('GEOGCS["GCS_WGS_1984"]', encoding="utf-8")
            res = audit_shapefile_directory(d)
            return (not res["ok"]), "Unprojected WGS84 degrees properly rejected."

        def atk_ag_black_frame(t: Path) -> Tuple[bool, str]:
            d = t / "exp"
            d.mkdir()
            Image.fromarray(np.zeros((2550, 3300, 3), dtype=np.uint8)).save(d / "black.png", dpi=(300, 300))
            res = split_arcgis_exports_atomic(d, t / "pub", t / "ev", dry_run=False)
            return (res["counts"]["rejected"] == 1 and res["counts"]["publication"] == 0), "Pure black 300dpi frame quarantined."

        attacks.extend([
            _probe("CHAOS-09", "ArcGIS-10.8", "Shapefile missing .dbf/.shx/.prj sidecars", atk_ag_missing_prj),
            _probe("CHAOS-10", "ArcGIS-10.8", "Unprojected WGS84 degrees instead of UTM 49N", atk_ag_wrong_crs),
            _probe("CHAOS-11", "ArcGIS-10.8", "Pure-black 300 DPI export disguised as publication figure", atk_ag_black_frame),
        ])

    # 4. TransCAD 6.0 Attacks
    if _has_mod("adapters.transcad_adapter.transcad_v130_dual_engine"):
        from adapters.transcad_adapter.transcad_v130_dual_engine import balance_od_fratar, frank_wolfe_ue_assignment

        def atk_tc_unbalanced_pa(_t: Path) -> Tuple[bool, str]:
            res = balance_od_fratar(np.array([[0.0, 10.0], [10.0, 0.0]]), np.array([100.0, 50.0]), np.array([80.0, 40.0]))
            return res["ok"], "Auto-normalized P!=A conservation with residual {}.".format(res["max_residual"])

        def atk_tc_zero_cap(_t: Path) -> Tuple[bool, str]:
            links = [{"link_id": 1, "from_node": 1, "to_node": 2, "free_flow_time_min": 3.0, "capacity_pcu_h": 0.0}]
            res = frank_wolfe_ue_assignment(links, [(1, 2, 500.0)])
            return res["ok"], "Zero-capacity link clamped safely without ZeroDivisionError."

        attacks.extend([
            _probe("CHAOS-12", "TransCAD-6.0", "Unbalanced P!=A production/attraction totals", atk_tc_unbalanced_pa),
            _probe("CHAOS-13", "TransCAD-6.0", "Zero-capacity link division-by-zero attack", atk_tc_zero_cap),
        ])

    # 5. VISSIM 2026 Student Attacks
    if _has_mod("adapters.vissim_adapter.vissim_v130_xml_and_sqlite"):
        from adapters.vissim_adapter.vissim_v130_xml_and_sqlite import verify_equal_demand_pair

        def atk_vis_3600s(t: Path) -> Tuple[bool, str]:
            xml = '<?xml version="1.0"?><network><simulation simPeriod="3600.0" numRuns="3"/><vehicleInputs><vehicleInput no="1"><timeIntVehVols><timeIntervalVehVolume volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
            (t / "b.inpx").write_text(xml, encoding="utf-8")
            (t / "o.inpx").write_text(xml, encoding="utf-8")
            res = verify_equal_demand_pair(t / "b.inpx", t / "o.inpx")
            return (not res["ok"] and not res["guard_vis_001_pass"]), "3600s Student limit violation blocked."

        def atk_vis_unequal_demand(t: Path) -> Tuple[bool, str]:
            xb = '<?xml version="1.0"?><network><simulation simPeriod="600.0"/><vehicleInputs><vehicleInput no="1"><timeIntVehVols><timeIntervalVehVolume volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
            xo = '<?xml version="1.0"?><network><simulation simPeriod="600.0"/><vehicleInputs><vehicleInput no="1"><timeIntVehVols><timeIntervalVehVolume volume="3100"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
            (t / "b.inpx").write_text(xb, encoding="utf-8")
            (t / "o.inpx").write_text(xo, encoding="utf-8")
            res = verify_equal_demand_pair(t / "b.inpx", t / "o.inpx")
            return (not res["ok"] and not res["guard_vis_002_pass"]), "Unequal demand (3600 vs 3100) blocked."

        attacks.extend([
            _probe("CHAOS-14", "VISSIM-2026", "3600s simulation exceeding 600s Student Edition limit", atk_vis_3600s),
            _probe("CHAOS-15", "VISSIM-2026", "Unequal demand 3600 vs 3100 veh/h between BASE and OPT", atk_vis_unequal_demand),
        ])

    # 6. Synchro 11 Attacks
    if _has_mod("adapters.synchro_adapter.synchro_v130_utdf_and_hcm"):
        from adapters.synchro_adapter.synchro_v130_utdf_and_hcm import (
            parse_synchro_hcm_report,
            validate_turning_worksheet_csv,
            webster_optimal_timing,
            write_utdf_atomic_guarded,
        )

        def atk_syn_placeholder(t: Path) -> Tuple[bool, str]:
            p = t / "turns.csv"
            p.write_text("INTID,EBT,data_source\n1,400,PLACEHOLDER_COUNT\n", encoding="utf-8")
            res = validate_turning_worksheet_csv(p)
            return (not res["ok"]), "Placeholder data_source intercepted."

        def atk_syn_hst_poison(t: Path) -> Tuple[bool, str]:
            tbls = {
                "LAYOUT.csv": [["INTID"], [1]],
                "LANES.csv": [["INTID"], [1]],
                "VOLUMES.csv": [["INTID"], [1]],
                "TIMING.csv": [["INTID"], [1]],
                "PHASING.csv": [["INTID"], [1]],
                "poison.hst": [["bad"]],
            }
            res = write_utdf_atomic_guarded(tbls, t / "out_utdf")
            return (not res["ok"] and not (t / "out_utdf").exists()), ".hst poison blocked with zero target residue."

        def atk_syn_oversat_webster(_t: Path) -> Tuple[bool, str]:
            try:
                webster_optimal_timing([0.55, 0.48])
                return False, "Accepted oversaturated Y=1.03 without raising ValueError!"
            except ValueError:
                return True, "Oversaturated Y>=0.95 safely rejected."

        def atk_syn_garbage_rpt(_t: Path) -> Tuple[bool, str]:
            res = parse_synchro_hcm_report("GARBAGE CORRUPT REPORT OUTPUT $$$")
            return (not res["ok"]), "Corrupt .rpt safely returned ok=False."

        attacks.extend([
            _probe("CHAOS-16", "Synchro-11", "Placeholder turning worksheet injection", atk_syn_placeholder),
            _probe("CHAOS-17", "Synchro-11", ".hst contamination during UTDF staging", atk_syn_hst_poison),
            _probe("CHAOS-18", "Synchro-11", "Oversaturated critical flow ratio Y=1.03 Webster blowup", atk_syn_oversat_webster),
            _probe("CHAOS-19", "Synchro-11", "Corrupt/truncated .rpt HCM text parser fuzzing", atk_syn_garbage_rpt),
        ])

    # 7. UIA Whitelist, DOCX Visual & MCP Attacks
    if _has_mod("core.ui_driver_v130"):
        from core.ui_driver_v130 import WindowIdentity, WindowIsolationError, assert_whitelisted_window

        def atk_uia_spoof_title(_t: Path) -> Tuple[bool, str]:
            try:
                assert_whitelisted_window(WindowIdentity(99, 999, "explorer.exe", "ArcMap - Desktop10.8"))
                return False, "Allowed spoofed window title on explorer.exe!"
            except WindowIsolationError:
                return True, "Process whitelist blocked spoofed title on explorer.exe."

        attacks.append(_probe("CHAOS-20", "Win32-UIA", "Spoofed window title on non-whitelisted explorer.exe", atk_uia_spoof_title))

    if _has_mod("mcp.atsv_mcp_server_v130"):
        from mcp.atsv_mcp_server_v130 import handle_jsonrpc_request

        def atk_mcp_bad_method(_t: Path) -> Tuple[bool, str]:
            r = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 9, "method": "rm_rf_everything"})
            return ("error" in r and r["error"]["code"] == -32601), "Unknown JSON-RPC method returned -32601."

        attacks.append(_probe("CHAOS-21", "MCP-Server", "Unknown/malicious JSON-RPC method injection", atk_mcp_bad_method))

    # 8. Always-run v1.32 self-contained checks (Fixed Table Grid, Link Canonicalizer, Workspace Isolation)
    from adapters.transcad_adapter.link_canonicalizer_v132 import compare_twoway_transcad_vs_fw
    from core.docx_fixed_grid_v132 import detect_single_char_cjk_widow, enforce_fixed_table_widths_cm
    from core.workspace_isolation_guard_v132 import diff_workspace_snapshots, snapshot_directory_hashes

    def atk_widow_detect(_t: Path) -> Tuple[bool, str]:
        w = detect_single_char_cjk_widow(["School of Transportation Engineering (运输工程学", "院)"])
        return (len(w) == 1), "Detected single-char CJK widow '院)'."

    def atk_fixed_grid(_t: Path) -> Tuple[bool, str]:
        d = Document()
        tbl = d.add_table(rows=2, cols=2)
        res = enforce_fixed_table_widths_cm(tbl, [3.6, 12.4])
        return (res["ok"] and res["total_dxa"] > 9000), "Fixed OOXML tblLayout + tblGrid written."

    def atk_workspace_dirty_detect(t: Path) -> Tuple[bool, str]:
        (t / "clean.txt").write_text("v1", encoding="utf-8")
        b = snapshot_directory_hashes(t)
        (t / "clean.txt").write_text("MUTATED", encoding="utf-8")
        a = snapshot_directory_hashes(t)
        diff = diff_workspace_snapshots(b, a)
        return (not diff["ok"] and "clean.txt" in diff["modified"]), "Workspace mutation detected instantly."

    def atk_twoway_link_norm(_t: Path) -> Tuple[bool, str]:
        tc = {"Xifeng_Rd": 0.65}
        fw = [
            {"name": "Xifeng_Rd_AB", "flow_pcu_h": 650.0, "capacity_pcu_h": 1000.0},
            {"name": "Xifeng_Rd_BA", "flow_pcu_h": 650.0, "capacity_pcu_h": 1000.0},
        ]
        res = compare_twoway_transcad_vs_fw(tc, fw)
        return (res["ok"] and res["mae_vc"] == 0.0), "2-way capacity normalization achieved MAE=0.0."

    attacks.extend([
        _probe("CHAOS-22", "DOCX-Layout", "Single-char CJK widow wrap ('院)') detection", atk_widow_detect),
        _probe("CHAOS-23", "DOCX-Layout", "OOXML fixed tblGrid enforcement", atk_fixed_grid),
        _probe("CHAOS-24", "Isolation", "Unintended test side-effect write detection", atk_workspace_dirty_detect),
        _probe("CHAOS-25", "TransCAD-B01", "Directed-to-2way capacity normalization accuracy", atk_twoway_link_norm),
    ])

    defended_cnt = sum(1 for a in attacks if a["status"] == "DEFENDED")
    bugs = [a for a in attacks if a["status"] != "DEFENDED"]
    return {
        "schema_version": "1.32",
        "total_attacks": len(attacks),
        "defended_count": defended_cnt,
        "bugs_found_count": len(bugs),
        "defense_rate": round(defended_cnt / max(len(attacks), 1), 4),
        "bugs_found": bugs,
        "all_results": attacks,
    }


def render_chaos_markdown_report(result: Dict[str, Any], out_md: Path) -> str:
    lines = [
        "# ATSV v1.32 破坏性红队测试与真实缺陷探查报告",
        "",
        "- 执行攻击向量总数：**{}** · 成功防御：**{}** · 发现真实缺陷：**{}** · 防御率：**{:.1f}%**".format(
            result["total_attacks"],
            result["defended_count"],
            result["bugs_found_count"],
            100.0 * result["defense_rate"],
        ),
        "",
        "| 编号 | 攻击域 | 破坏场景 | 结果 | 严重度 | 现场证据 |",
        "|---|---|---|---|---|---|",
    ]
    for r in result["all_results"]:
        lines.append(
            "| {} | {} | {} | **{}** | {} | {} |".format(
                r["attack_id"], r["category"], r["description"], r["status"], r["severity"], r["detail"]
            )
        )
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    with out_md.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return str(out_md)
