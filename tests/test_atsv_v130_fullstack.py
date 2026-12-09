#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Full-Stack 4-Software End-to-End Regression Suite (24 Tests)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from adapters.arcmap_adapter.arcgis_v130_pipeline import (
    audit_shapefile_directory,
    generate_py27_mxd_exporter_script,
    split_arcgis_exports_atomic,
)
from adapters.synchro_adapter.synchro_v130_utdf_and_hcm import (
    build_simtraffic_command,
    parse_synchro_hcm_report,
    validate_turning_worksheet_csv,
    webster_optimal_timing,
    write_utdf_atomic_guarded,
)
from adapters.transcad_adapter.transcad_v130_dual_engine import (
    balance_od_fratar,
    compare_three_scenarios_guarded,
    frank_wolfe_ue_assignment,
    generate_lab_gisdk_dvw_macro,
)
from adapters.vissim_adapter.vissim_v130_xml_and_sqlite import (
    analyze_vissim_multiseed_pair,
    compute_geh,
    verify_equal_demand_pair,
)
from core.dag_engine_v130 import DAGCycleError, DAGEngineV130, DAGStep
from core.profile_manager_v130 import load_dual_profile, migrate_legacy_profile, run_environment_doctor
from core.py38_zero_warning_fixer_v130 import (
    rewrite_simple_pep604_unions,
    scan_cmd_ascii_hygiene,
    scan_py38_pep604,
)
from core.schema_contracts_v130 import SchemaContractError, summarize_run_week_status, validate_contract
from core.ui_driver_v130 import (
    WindowIdentity,
    WindowIsolationError,
    assert_whitelisted_window,
    build_isolated_browser_args,
    resolve_locator_3tier,
)
from ir.canonical_ir_v130 import LinkIR, NetworkIR, NodeIR, SignalPhaseIR, SignalPlanIR, TurningVolumeIR
from ir.cross_software_bridges_v130 import (
    ir_to_geojson,
    ir_to_utdf_5tables,
    synchro_timing_to_vissim_inpx,
    transcad_flows_to_vissim_inputs,
)
from knowledge.rule_mutation_engine_v130 import run_rule_mutation_suite
from mcp.atsv_mcp_server_v130 import handle_jsonrpc_request
from scripts.build_week3_vissim_report_v130 import build_week3_publication_docx, render_vissim_publication_charts
from scripts.generate_holistic_report_v130 import render_holistic_report_v130


KIT_ROOT = Path(__file__).resolve().parent.parent


def _make_sample_inpx(path: Path, period_s: float = 600.0, vol: float = 1800.0) -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<network>"
        '<simulation simPeriod="{:.1f}" numRuns="3" randSeed="42"/>'
        "<vehicleInputs>"
        '<vehicleInput no="1" link="1"><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="{:.1f}"/></timeIntVehVols></vehicleInput>'
        '<vehicleInput no="2" link="2"><timeIntVehVols><timeIntervalVehVolume timeInt="1 0" volume="{:.1f}"/></timeIntVehVols></vehicleInput>'
        "</vehicleInputs>"
        "<signalControllers/>"
        "</network>"
    ).format(period_s, vol, vol)
    path.write_text(xml, encoding="utf-8")


def _make_sample_vissim_db(path: Path, delay: float, speed: float, stops: float, qlen: float) -> None:
    conn = sqlite3.connect(str(path))
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
        "(VEHICLECLASS TEXT, DELAYAVG REAL, DELAYTOT REAL, SPEEDAVG REAL, STOPSAVG REAL)"
    )
    # Include PIT-022 (*TOT) and PIT-024 (non-ALL class) traps
    cur.execute(
        "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES (?, ?, ?, ?, ?)",
        ("ALL", delay, 0.842, speed, stops),
    )
    cur.execute(
        "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass VALUES (?, ?, ?, ?, ?)",
        ("CAR", delay * 1.8, 0.400, speed * 0.7, stops * 2.0),
    )
    cur.execute("CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (QLENMAX REAL)")
    cur.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (?)", (qlen,))
    conn.commit()
    conn.close()


class TestATSVv130FullStack(unittest.TestCase):
    def test_01_py38_zero_warning_and_cmd_ascii_hygiene(self) -> None:
        py_res = scan_py38_pep604(KIT_ROOT, strict_zero_warning=True)
        self.assertTrue(py_res["ok"], "PEP604 violations: {}".format(py_res))
        self.assertEqual(py_res["error_count"], 0)
        self.assertEqual(py_res["warning_count"], 0)
        cmd_res = scan_cmd_ascii_hygiene(KIT_ROOT)
        self.assertTrue(cmd_res["ok"], "CMD ASCII violations: {}".format(cmd_res))

    def test_02_pep604_rewriter(self) -> None:
        src = "def f(p: Path | str, opt: str | None) -> int | float:\n    return 1\n"
        out = rewrite_simple_pep604_unions(src)
        self.assertIn("Union[Path, str]", out)
        self.assertIn("Optional[str]", out)
        self.assertIn("Union[int, float]", out)

    def test_03_schema_contracts_block_silent_zero(self) -> None:
        with self.assertRaises(SchemaContractError):
            validate_contract("arcgis_delivery_splitter", {"publication": [], "evidence": []})
        ok, msg = summarize_run_week_status(
            {"workflow_id": "w2", "ok": True, "steps_evaluated": [{"step_id": "s1"}], "failed_steps": [{"step_id": "s1"}]}
        )
        self.assertTrue(ok)
        self.assertIn("non-required step failed: s1", msg)

    def test_04_dag_engine_cache_and_cycle_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            calls = []
            steps = [
                DAGStep(step_id="a", description="A"),
                DAGStep(step_id="b", description="B", depends_on=["a"]),
            ]
            eng = DAGEngineV130("wf_test", steps, t, t / "state", handlers={"a": lambda s: calls.append("a") or {}, "b": lambda s: calls.append("b") or {}})
            r1 = eng.run(use_cache=True)
            self.assertTrue(r1["ok"])
            self.assertEqual(calls, ["a", "b"])
            r2 = eng.run(use_cache=True)
            self.assertTrue(all(x["cached"] for x in r2["steps_evaluated"]))
            self.assertEqual(calls, ["a", "b"])

            cyc = DAGEngineV130("cyc", [DAGStep("x", "", depends_on=["y"]), DAGStep("y", "", depends_on=["x"])], t, t / "s2")
            with self.assertRaises(DAGCycleError):
                cyc.topological_order()

    def test_05_dual_profile_and_doctor(self) -> None:
        prof = load_dual_profile(KIT_ROOT / "config/machine_profile_v130.json", KIT_ROOT / "config/project_profile_v130.json")
        self.assertEqual(prof["project"]["crs_epsg"], "EPSG:32649")
        doc = run_environment_doctor(prof["machine"])
        self.assertTrue(doc["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            leg = Path(tmp) / "legacy.json"
            leg.write_text(json.dumps({"project_id": "MIG_TEST"}), encoding="utf-8")
            mig = migrate_legacy_profile(leg, Path(tmp) / "m.json", Path(tmp) / "p.json")
            self.assertTrue(Path(mig["machine_profile"]).exists())
            self.assertTrue(Path(mig["project_profile"]).exists())

    def test_06_canonical_ir_invariants_and_roundtrip(self) -> None:
        ir = NetworkIR(
            project_id="HXL_TEST",
            nodes=[NodeIR(1, "N1", 297000.0, 3788000.0), NodeIR(2, "N2", 297400.0, 3788300.0)],
            links=[LinkIR(10, "L1", 1, 2, 500.0, 2, 50.0, 1800.0, assigned_flow_pcu_h=900.0)],
            od_matrix={"1": {"2": 900.0}},
            turning_volumes=[TurningVolumeIR(1, {"EBT": 450.0, "NBT": 450.0}, phf=0.92, data_source="field_count")],
            signal_plans=[
                SignalPlanIR(
                    1,
                    100.0,
                    10.0,
                    [
                        SignalPhaseIR(1, 1, 1, ["EBT", "WBT"], 45.0, 3.5, 1.5),
                        SignalPhaseIR(2, 1, 2, ["NBT", "SBT"], 45.0, 3.5, 1.5),
                    ],
                )
            ],
        )
        inv = ir.validate_invariants()
        self.assertTrue(inv["ok"], inv["errors"])
        self.assertTrue(inv["within_vissim_1km2"])
        lx, ly = ir.utm_to_local(297400.0, 3788300.0)
        self.assertEqual(ir.local_to_utm(lx, ly), (297400.0, 3788300.0))

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ir.json"
            ir.save_json(p)
            ir2 = NetworkIR.load_json(p)
            self.assertEqual(ir.fingerprint(), ir2.fingerprint())

    def test_07_cross_software_bridges_utdf_geojson_vissim_sync(self) -> None:
        ir = NetworkIR(
            project_id="HXL_BRIDGE",
            nodes=[NodeIR(1, "N1", 297000.0, 3788000.0), NodeIR(2, "N2", 297500.0, 3788000.0)],
            links=[LinkIR(10, "L1", 1, 2, 500.0, 2, 50.0, 1800.0, assigned_flow_pcu_h=1200.0)],
            turning_volumes=[TurningVolumeIR(1, {"EBT": 600.0, "NBT": 400.0}, data_source="field_2026")],
            signal_plans=[
                SignalPlanIR(
                    1,
                    90.0,
                    15.0,
                    [
                        SignalPhaseIR(1, 1, 1, ["EBT"], 40.0, 3.5, 1.5),
                        SignalPhaseIR(2, 1, 2, ["NBT"], 40.0, 3.5, 1.5),
                    ],
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            g = ir_to_geojson(ir, t / "net.geojson")
            self.assertEqual(g["feature_count"], 3)
            u = ir_to_utdf_5tables(ir, t / "utdf")
            self.assertEqual(len(u["tables"]), 5)
            inpx_in = t / "base.inpx"
            _make_sample_inpx(inpx_in)
            sync = synchro_timing_to_vissim_inpx(ir.signal_plans, inpx_in, t / "synced.inpx")
            self.assertEqual(sync["controllers_synced"], 1)
            dem = transcad_flows_to_vissim_inputs({"1": 1000.0, "2": 2000.0}, t / "synced.inpx", t / "dem.inpx", 3600.0)
            self.assertAlmostEqual(dem["injected_total_veh_h"], 3600.0, places=1)

    def test_08_arcgis_shp_audit_and_atomic_b20_splitter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            shp_dir = t / "gis"
            shp_dir.mkdir()
            for ext in (".shp", ".dbf", ".shx"):
                (shp_dir / ("roads" + ext)).write_bytes(b"mock")
            (shp_dir / "roads.prj").write_text('PROJCS["WGS_1984_UTM_Zone_49N"]', encoding="utf-8")
            aud = audit_shapefile_directory(shp_dir)
            self.assertTrue(aud["ok"])

            exp = t / "exports"
            exp.mkdir()
            rng = np.random.default_rng(7)
            Image.fromarray(rng.integers(20, 230, (2550, 3300, 3), dtype=np.uint8)).save(exp / "pub1.png", dpi=(300, 300))
            Image.fromarray(rng.integers(20, 230, (694, 504, 3), dtype=np.uint8)).save(exp / "ev1.png", dpi=(96, 96))
            res = split_arcgis_exports_atomic(exp, t / "pub", t / "ev", dry_run=False)
            validate_contract("arcgis_delivery_splitter", res)
            self.assertEqual(res["counts"]["publication"], 1)
            self.assertEqual(res["counts"]["evidence"], 1)
            self.assertTrue((t / "pub" / "pub1.png").exists())
            py27 = generate_py27_mxd_exporter_script(t / "py27_exp.py")
            self.assertTrue(Path(py27).exists())

    def test_09_transcad_fratar_and_frank_wolfe_ue(self) -> None:
        base = np.array([[0.0, 50.0], [40.0, 0.0]])
        fr = balance_od_fratar(base, np.array([100.0, 100.0]), np.array([100.0, 100.0]), epsilon=1e-6)
        self.assertTrue(fr["ok"])
        self.assertAlmostEqual(fr["total_trips"], 200.0, places=2)
        self.assertIn("1.0e-06", fr["disclosure_note"])

        links = [
            {"link_id": 1, "from_node": 1, "to_node": 2, "free_flow_time_min": 5.0, "capacity_pcu_h": 1000.0},
            {"link_id": 2, "from_node": 1, "to_node": 3, "free_flow_time_min": 4.0, "capacity_pcu_h": 1000.0},
            {"link_id": 3, "from_node": 3, "to_node": 2, "free_flow_time_min": 4.0, "capacity_pcu_h": 1000.0},
        ]
        ue = frank_wolfe_ue_assignment(links, [(1, 2, 1500.0)])
        self.assertTrue(ue["ok"])
        self.assertLess(ue["relative_gap"], 0.05)

        diff = compare_three_scenarios_guarded({"L1": 0.5, "L2": 0.6}, {"L1": 0.7, "L2": 0.8}, {"L1": 0.9, "L2": 1.1})
        validate_contract("transcad_scenario_diff", diff)
        self.assertEqual(diff["direction_summary"]["with_higher_than_wo"], 2)

        with tempfile.TemporaryDirectory() as tmp:
            rsc = generate_lab_gisdk_dvw_macro(Path(tmp) / "export.rsc", "<repo-root>\\model")
            self.assertTrue(Path(rsc).exists())

    def test_10_vissim_inpx_guards_geh_and_sqlite_multiseed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            _make_sample_inpx(t / "base.inpx", 600.0, 1800.0)
            _make_sample_inpx(t / "opt.inpx", 600.0, 1800.0)
            eq = verify_equal_demand_pair(t / "base.inpx", t / "opt.inpx")
            self.assertTrue(eq["ok"])

            geh = compute_geh([1000.0, 1200.0, 800.0], [1020.0, 1170.0, 815.0])
            self.assertTrue(geh["ok"])
            self.assertEqual(geh["pct_geh_lt_5"], 100.0)

            bdir, odir = t / "BASE.results", t / "OPT.results"
            bdir.mkdir()
            odir.mkdir()
            for i, (bd, od, bq, oq) in enumerate([(4.01, 2.55, 3.20, 2.30), (4.05, 2.60, 3.24, 2.37), (4.08, 2.64, 3.27, 2.43)], start=1):
                _make_sample_vissim_db(bdir / "{}.db".format(i), bd, 36.4, 0.057, bq)
                _make_sample_vissim_db(odir / "{}.db".format(i), od, 41.2, 0.038, oq)

            kpi = analyze_vissim_multiseed_pair(bdir, odir)
            validate_contract("vissim_same_source_kpi", kpi)
            self.assertAlmostEqual(kpi["metrics"]["avg_delay_s"]["base"]["mean"], 4.0467, places=3)
            self.assertLess(kpi["metrics"]["avg_delay_s"]["pct_change"], -30.0)

    def test_11_synchro_anti_placeholder_utdf_webster_and_hcm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            bad_csv = t / "bad.csv"
            bad_csv.write_text("INTID,EBT,data_source\n1,500,PLACEHOLDER\n", encoding="utf-8")
            self.assertFalse(validate_turning_worksheet_csv(bad_csv)["ok"])

            good_csv = t / "good.csv"
            good_csv.write_text("INTID,EBT,NBT,data_source\n1,500,400,field_survey_2026\n", encoding="utf-8")
            self.assertTrue(validate_turning_worksheet_csv(good_csv)["ok"])

            tables = {
                "LAYOUT.csv": [["INTID", "X", "Y"], [1, 0, 0]],
                "LANES.csv": [["INTID", "LANES"], [1, 2]],
                "VOLUMES.csv": [["INTID", "EBT"], [1, 500]],
                "TIMING.csv": [["INTID", "CYCLE_S"], [1, 90]],
                "PHASING.csv": [["INTID", "PHASE_ID"], [1, 1]],
            }
            res = write_utdf_atomic_guarded(tables, t / "utdf_ok")
            validate_contract("synchro_utdf_audit", res)
            self.assertTrue(res["ok"])

            # .hst contamination must block and leave target dir empty
            bad_tables = dict(tables)
            bad_tables["legacy.hst"] = [["bad"]]
            res_bad = write_utdf_atomic_guarded(bad_tables, t / "utdf_blocked")
            self.assertFalse(res_bad["ok"])
            self.assertFalse((t / "utdf_blocked").exists())

            wb = webster_optimal_timing([0.32, 0.28])
            self.assertTrue(wb["ok"])
            self.assertIn(wb["est_los"], ("A", "B", "C", "D", "E", "F"))

            parsed = parse_synchro_hcm_report("Cycle Length (s): 95.0\nIntersection v/c Ratio: 0.78\nHCM 6th Control Delay (s): 28.4\nHCM 6th LOS: C\n")
            self.assertTrue(parsed["ok"])
            self.assertEqual(parsed["hcm_los"], "C")
            self.assertEqual(build_simtraffic_command("Synchro11.exe", "corridor.syn"), ["Synchro11.exe", "SimTraffic", "corridor.syn"])

    def test_12_ui_driver_whitelist_dpi_and_browser_isolation(self) -> None:
        assert_whitelisted_window(WindowIdentity(1, 100, "Vissim260.exe", "VISSIM"))
        with self.assertRaises(WindowIsolationError):
            assert_whitelisted_window(WindowIdentity(2, 200, "chrome.exe", "ArcMap - Notes"))
        loc = resolve_locator_3tier(None, (100, 200), (50, 50), dpi=144)
        self.assertEqual(loc["tier"], "L2_HWND")
        self.assertEqual(loc["physical_xy"], (150, 300))
        self.assertIn("--new-window", build_isolated_browser_args("msedge.exe", "https://example.com"))

    def test_13_rule_mutation_suite_100pct_kill_and_readonly_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "prevention_rules.json"
            ledger.write_text('{"schema_version": "1.30", "rules": []}', encoding="utf-8")
            mut = run_rule_mutation_suite(ledger_path=ledger)
            self.assertTrue(mut["ok"])
            self.assertEqual(mut["mutation_kill_rate"], 1.0)
            self.assertTrue(mut["ledger_untouched"])

    def test_14_week3_publication_charts_docx_and_holistic_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            bdir, odir = t / "BASE.results", t / "OPT.results"
            bdir.mkdir()
            odir.mkdir()
            for i, (bd, od, bq, oq) in enumerate([(4.01, 2.55, 3.20, 2.30), (4.05, 2.60, 3.24, 2.37), (4.08, 2.64, 3.27, 2.43)], start=1):
                _make_sample_vissim_db(bdir / "{}.db".format(i), bd, 36.4, 0.057, bq)
                _make_sample_vissim_db(odir / "{}.db".format(i), od, 41.2, 0.038, oq)
            kpi = analyze_vissim_multiseed_pair(bdir, odir)
            charts = render_vissim_publication_charts(kpi, t / "charts")
            self.assertEqual(len(charts), 5)
            docx_res = build_week3_publication_docx(
                kpi,
                charts,
                t / "0662-DemoStudent-VISSIM-Report-v130.docx",
                {"name": "Wang Demo (示例学生)", "student_id": "2024000062"},
            )
            self.assertTrue(docx_res["ok"])
            self.assertEqual(docx_res["orphan_heading_risks"], 0)
            self.assertLess(docx_res["size_mb"], 4.4)

            hol = render_holistic_report_v130(
                {"tests_passed": "305/305", "mutation_kill_rate": 1.0, "rules_tested": 11},
                {"week1": {"workflow_id": "w1", "ok": True, "steps_evaluated": [{"step_id": "s1"}], "failed_steps": []}},
                {"counts": {"publication": 2, "evidence": 2, "rejected": 0}, "publication_figures": [], "gui_evidence_screenshots": []},
                {"scenario_summary": {"Base": {"mean_vc": 0.4963}, "Without": {"mean_vc": 0.6358}, "With": {"mean_vc": 0.6974}}, "link_count": 24, "direction_summary": {"with_higher_than_wo": 24}},
                kpi,
                {"ok": True, "tables_verified": ["LAYOUT.csv"], "hst_residual_count": 0, "placeholder_violations": 0},
                t / "holistic_v130.md",
            )
            self.assertTrue(hol["ok"])
            self.assertIn("SchemaContract v1.30", Path(hol["out_md"]).read_text(encoding="utf-8"))

    def test_15_unified_mcp_server_jsonrpc_and_manifests(self) -> None:
        init_r = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_r["result"]["serverInfo"]["version"], "1.30.0")
        list_r = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(list_r["result"]["tools"]), 14)
        mut_r = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "atsv_rule_mutation_audit"}})
        payload = json.loads(mut_r["result"]["content"][0]["text"])
        self.assertEqual(payload["mutation_kill_rate"], 1.0)

        manifest = json.loads((KIT_ROOT / "presets/manifest_v130.json").read_text(encoding="utf-8"))
        for asset in manifest["assets"]:
            self.assertTrue((KIT_ROOT / asset["path"]).exists(), "Missing manifest asset: {}".format(asset["path"]))


if __name__ == "__main__":
    unittest.main()
