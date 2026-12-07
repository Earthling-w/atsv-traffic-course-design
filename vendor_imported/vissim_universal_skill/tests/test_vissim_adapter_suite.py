"""Automated Regression Test Suite for VISSIM Full Automation (v3.0: T21–T32).

v3.0 Additions (S18 NEW-1, NEW-2, NEW-4):
- T31: Real-schema binary fixture (fixtures/sample_2026_veh_and_ped.db) verifying
  BOTH vehicle and pedestrian (Viswalk Exp7: PEDARR + TRAVTMAVG + SPEEDAVG, no DELAYAVG)
  parsing via CLI --mode pedestrian --calibers.
- T32: Real-schema binary fixture (fixtures/sample_2026_exp7_ped.inpx) verifying
  pedestrian-only auto-detection under --exp default and Exp1-Exp7 calibers alignment.
"""
from __future__ import annotations

import ast
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_THIS = Path(__file__).resolve()
FIXTURES_DIR = _THIS.parent / "fixtures"


def _detect_roots():
    """Support both unpacked pack layout and deployed project kit layout."""
    if _THIS.parent.name == "tests" and _THIS.parents[1].name == "code":
        pack_root = _THIS.parents[2]
        kit_root = pack_root / "code" / "skills" / "universal-desktop-automation"
        scripts_root = pack_root / "code" / "scripts"
        config_root = pack_root / "config"
        return kit_root, scripts_root, config_root

    kit_root = _THIS.parents[1]
    repo_root = _THIS.parents[3] if len(_THIS.parents) >= 4 else kit_root.parent
    scripts_root = repo_root / "scripts"
    config_root = (kit_root / "config") if (kit_root / "config" / "vissim_platform_config.json").exists() else (repo_root / "config")
    return kit_root, scripts_root, config_root


KIT_ROOT, SCRIPTS_ROOT, CONFIG_ROOT = _detect_roots()
for _p in (KIT_ROOT, SCRIPTS_ROOT):
    if _p.exists() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from adapters.vissim_reference.adapter import VissimAdapter, register_vissim_adapter
from orchestrator.capability_contract import (
    build_mcp_tools,
    resolve_adapter_capabilities,
    run_capability_pipeline,
)
from vissim_inpx_validator import validate_inpx
from vissim_runset_manager import RunsetManager
from vissim_sqlite_verifier import aggregate_runset_dbs, parse_single_db
from neutral_json_to_inpx import build_scenario_map, convert_neutral_json_to_inpx


VALID_INPX_XML = """<?xml version="1.0" encoding="UTF-8"?>
<network version="1100">
  <simulation simPeriod="600" numRuns="5" randSeed="42" randSeedIncr="1"/>
  <timeIntervalSets>
    <timeIntervalSet no="2"><timeInt start="0"/></timeIntervalSet>
  </timeIntervalSets>
  <evaluation>
    <vehNetPerf collectData="true" fromTime="120" toTime="600" interval="480"/>
  </evaluation>
  <links>
    <link no="1"><lanes><lane width="3.5"/></lanes></link>
    <link no="10001">
      <fromLinkEndPt link="1" pos="200"/>
      <lanes>
        <lane><fromLanes><objectRef key="1"/></fromLanes><toLanes><objectRef key="1"/></toLanes></lane>
      </lanes>
    </link>
  </links>
  <vehicleInputs>
    <vehicleInput no="1"><timeIntVehVols><timeIntVehVol volume="1200"/></timeIntVehVols></vehicleInput>
  </vehicleInputs>
  <vehicleRoutingDecisionsStatic>
    <vehicleRoutingDecisionStatic no="1">
      <vehRoutSta>
        <vehicleRouteStatic no="1" relFlow="2 0:1200.0"/>
      </vehRoutSta>
    </vehicleRoutingDecisionStatic>
  </vehicleRoutingDecisionsStatic>
</network>
"""

REAL_2026_SEMANTIC_INPX_XML = """<?xml version="1.0" encoding="UTF-8"?>
<network version="1400">
  <simulation simPeriod="600" numRuns="5" randSeed="1" randSeedIncr="1"/>
  <timeIntervalSets>
    <timeIntervalSet no="VEHICLEINPUT"><timeInts><timeInterval start="0"/></timeInts></timeIntervalSet>
    <timeIntervalSet no="VEHICLEROUTESTATIC"><timeInts><timeInterval start="0"/></timeInts></timeIntervalSet>
  </timeIntervalSets>
  <evaluation>
    <vehNetPerf collectData="true" fromTime="120" toTime="600" interval="480"/>
  </evaluation>
  <links>
    <link no="1"><lanes><lane width="3.5"/></lanes></link>
  </links>
  <vehicleInputs>
    <vehicleInput no="1"><timeIntVehVols><timeIntVehVol volume="2204"/></timeIntVehVols></vehicleInput>
  </vehicleInputs>
  <vehicleRoutingDecisionsStatic>
    <vehicleRoutingDecisionStatic no="1">
      <vehRoutSta>
        <vehicleRouteStatic no="1" relFlow="2 0:1596"/>
      </vehRoutSta>
    </vehicleRoutingDecisionStatic>
  </vehicleRoutingDecisionsStatic>
</network>
"""


def _make_fake_vissim_db(db_path: Path, speed: float, delay: float, arrived: int, interval: str = "120-600") -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE VEHICLE_NETWORKPERFORMANCE (TIMEINT TEXT, VEHCLS TEXT, SPEEDAVG REAL, DELAYAVG REAL, STOPSAVG REAL, VEHARR INTEGER)"
    )
    conn.execute("CREATE TABLE SIMULATIONRUN (RUNID INTEGER, RANDSEED INTEGER)")
    conn.execute("INSERT INTO SIMULATIONRUN VALUES (1, 42)")
    conn.execute(
        "INSERT INTO VEHICLE_NETWORKPERFORMANCE VALUES (?, 'ALL', ?, ?, 0.05, ?)",
        (interval, speed, delay, arrived),
    )
    conn.execute("CREATE TABLE _PAD (DATA TEXT)")
    conn.execute("INSERT INTO _PAD VALUES (?)", ("X" * 10000,))
    conn.commit()
    conn.close()


def _make_real_2026_dual_table_db(db_path: Path, speed: float, delay: float, arrived: int) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval "
        "(ARG_TIMEINTERVAL TEXT, DELAYLATENT REAL, DEMANDLATENT REAL, INCIDCOLL INTEGER)"
    )
    conn.execute("INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval VALUES ('1', 0.0, 0.0, 0)")
    conn.execute(
        "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
        "(ARG_TIMEINTERVAL TEXT, ARG_VEHICLECLASS TEXT, SPEEDAVG REAL, DELAYAVG REAL, STOPSAVG REAL, VEHARR INTEGER)"
    )
    conn.execute(
        "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
        "VALUES ('1', 'ALL', ?, ?, 0.0355, ?)",
        (speed, delay, arrived),
    )
    conn.execute("CREATE TABLE _PAD (DATA TEXT)")
    conn.execute("INSERT INTO _PAD VALUES (?)", ("X" * 10000,))
    conn.commit()
    conn.close()


class TestVissimAutomationSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tdir = Path(self.tmp.name)
        self.cfg_path = CONFIG_ROOT / "vissim_platform_config.json"
        self.cal_path = CONFIG_ROOT / "calibers.json"
        self.atlas_path = (
            (CONFIG_ROOT / "vissim_ui_atlas.template.json")
            if (CONFIG_ROOT / "vissim_ui_atlas.template.json").exists()
            else (CONFIG_ROOT / "vissim_ui_atlas.json")
        )
        self.inpx = self.tdir / "Exp_Test.inpx"
        self.inpx.write_text(VALID_INPX_XML, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_T21_capability_contract_and_dry_run(self) -> None:
        entry = register_vissim_adapter(
            self.cfg_path, self.cal_path, self.atlas_path, runs_root=self.tdir / "runs", dry_run=True
        )
        resolved = resolve_adapter_capabilities(entry)
        for cap in ("validate", "import", "run", "export", "parse", "cleanup"):
            self.assertTrue(resolved.has(cap))
        pipe = run_capability_pipeline(
            entry,
            stages=["validate", "import", "run"],
            context={"validate": {"inpx_path": self.inpx}, "import": {"inpx_path": self.inpx}, "run": {}},
        )
        self.assertTrue(pipe["ok"])
        self.assertTrue(str(pipe["results"]["import"]["run_dir"]).startswith(str((self.tdir / "runs").resolve())))

    def test_T22_static_ast_zero_com_scan(self) -> None:
        adapter_dir = KIT_ROOT / "adapters" / "vissim_reference"
        forbidden = {"win32com", "comtypes", "pythoncom"}
        py_files = list(adapter_dir.glob("*.py"))
        self.assertTrue(len(py_files) >= 1)
        for py_file in py_files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden)

    def test_T23_platform_config_purity(self) -> None:
        cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        raw_text = json.dumps(cfg).lower()
        for residue in ("simtraffic", "synchro", "utdf"):
            self.assertNotIn(residue, raw_text)
        self.assertFalse(cfg["use_com"])

    def test_T24_fail_closed_guarantees(self) -> None:
        adapter = VissimAdapter(
            self.cfg_path, self.cal_path, self.atlas_path, runs_root=self.tdir / "runs", dry_run=True
        )
        # S20: real atlas is calibrated now, so fail-closed must be proven on an isolated uncalibrated copy
        uncal_cfg = self.tdir / "cfg_uncalibrated.json"
        cfg_data = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        cfg_data["main_window_class"] = ""
        uncal_cfg.write_text(json.dumps(cfg_data, ensure_ascii=False), encoding="utf-8")
        uncal_atlas = self.tdir / "atlas_uncalibrated.json"
        atlas_data = json.loads(self.atlas_path.read_text(encoding="utf-8"))
        atlas_data["main_window_class"] = ""
        atlas_data["calibrated"] = False
        uncal_atlas.write_text(json.dumps(atlas_data, ensure_ascii=False), encoding="utf-8")
        uncal = VissimAdapter(
            uncal_cfg, self.cal_path, uncal_atlas, runs_root=self.tdir / "runs", dry_run=True
        )
        self.assertEqual(uncal.attach()["error_code"], "UNCALIBRATED_WINDOW_CLASS")
        with self.assertRaises(LookupError):
            adapter.get_atlas_control("nonexistent_button_key")
        self.assertFalse(adapter.export_output()["ok"])
        self.assertFalse(adapter.parse_result(results_dir=self.tdir / "empty_results")["ok"])

    def test_T25_runset_isolation_three_consecutive_reruns(self) -> None:
        cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        mgr = RunsetManager(self.tdir / "runs", cfg)
        results_dir = self.inpx.parent / f"{self.inpx.stem}.results"
        for round_idx, spd_val in enumerate((20.0, 40.0, 80.0), start=1):
            ctx = mgr.prepare_runset(self.inpx)
            if round_idx > 1:
                self.assertIsNotNone(ctx["archived_prev_results"])
            for run_no in range(1, 6):
                _make_fake_vissim_db(results_dir / f"run_{run_no}.db", speed=spd_val, delay=1.5, arrived=160)
            manifest = mgr.verify_and_seal(ctx, expected_runs=5, min_db_bytes=8192)
            self.assertTrue(manifest["ok"])
            parsed = aggregate_runset_dbs([Path(d["path"]) for d in manifest["db_files"]])
            self.assertEqual(parsed["n_runs"], 5)
            self.assertAlmostEqual(parsed["metrics"]["speed_mean"], spd_val, places=3)

    def test_T26_strict_numeric_interval_parsing(self) -> None:
        good_db = self.tdir / "good.db"
        _make_fake_vissim_db(good_db, speed=50.0, delay=2.0, arrived=160, interval="120.0 - 600.0 s")
        r_good = parse_single_db(good_db, eval_from=120.0, eval_to=600.0)
        self.assertTrue(r_good["ok"])
        bad_db = self.tdir / "warmup_polluted.db"
        _make_fake_vissim_db(bad_db, speed=45.0, delay=5.0, arrived=200, interval="0-600")
        self.assertFalse(parse_single_db(bad_db, eval_from=120.0, eval_to=600.0)["ok"])

    def test_T27_inpx_validator_catches_critical_defects(self) -> None:
        self.assertTrue(validate_inpx(self.inpx, self.cal_path)["ok"])
        bad_xml = VALID_INPX_XML.replace('simPeriod="600"', 'simPeriod="900"').replace(
            'relFlow="2 0:1200.0"', 'relFlow="31 0:1200.0"'
        ).replace(
            '<vehNetPerf collectData="true" fromTime="120" toTime="600" interval="480"/>', ""
        )
        bad_inpx = self.tdir / "bad.inpx"
        bad_inpx.write_text(bad_xml, encoding="utf-8")
        bad_res = validate_inpx(bad_inpx, self.cal_path)
        self.assertFalse(bad_res["ok"])
        joined = "\n".join(bad_res["errors"])
        self.assertIn("simPeriod", joined)
        self.assertIn("relFlow prefix '31'", joined)
        self.assertIn("vehNetPerf", joined)

    def test_T28_neutral_json_consumer_and_backup_filtering(self) -> None:
        imp_dir = self.tdir / "vissim_import"
        imp_dir.mkdir()
        (imp_dir / "exp1___backup_high_old__01.json").write_text(
            json.dumps({"scenario": "old", "lane_groups": [{"id": "1", "volume_vph": 500}]}), encoding="utf-8"
        )
        (imp_dir / "exp1_zero_vol.json").write_text(
            json.dumps({"scenario": "zero", "lane_groups": [{"id": "1", "volume_vph": 0}]}), encoding="utf-8"
        )
        valid_json = imp_dir / "exp1_valid.json"
        valid_json.write_text(
            json.dumps({"scenario": "valid_01", "nodes": [{"id": 1}], "links": [{"link_id": 1, "length_source": "utdf_link_record"}], "lane_groups": [{"id": "1", "volume_vph": 1450}]}),
            encoding="utf-8",
        )
        smap = build_scenario_map(imp_dir, self.tdir / "scenario_map.csv", self.tdir / "zero_warn.json")
        self.assertTrue(smap["ok"])
        self.assertEqual(smap["active_scenarios"], 2)
        self.assertEqual(len(smap["excluded_backups"]), 1)

    def test_T29_real_2026_dual_table_sqlite_and_calibers_cli(self) -> None:
        rdir = self.tdir / "Exp5_WV_080.results"
        for i in range(1, 6):
            _make_real_2026_dual_table_db(rdir / f"Exp5_WV_080_{i:03d}.db", speed=84.112, delay=2.526, arrived=573)
        cli = subprocess.run(
            [sys.executable, str(SCRIPTS_ROOT / "vissim_sqlite_verifier.py"), "--results-dir", str(rdir), "--calibers", str(self.cal_path)],
            capture_output=True, text=True,
        )
        self.assertEqual(cli.returncode, 0, cli.stderr + cli.stdout)
        out = json.loads(cli.stdout)
        self.assertTrue(out["ok"])
        self.assertEqual(out["n_runs"], 5)
        self.assertAlmostEqual(out["metrics"]["speed_mean"], 84.112, places=3)

    def test_T30_real_2026_semantic_inpx_neutral_schema_and_mcp_tools(self) -> None:
        sem_inpx = self.tdir / "Exp5_WV_080.inpx"
        sem_inpx.write_text(REAL_2026_SEMANTIC_INPX_XML, encoding="utf-8")
        vres = validate_inpx(sem_inpx, self.cal_path)
        self.assertTrue(vres["ok"])
        base_8 = [{"name": f"synchro_tool_{i}"} for i in range(8)]
        merged = build_mcp_tools(base_8, include_all=True)
        self.assertEqual(len(merged), 11)
        self.assertIn("vissim_validate_inpx", {t["name"] for t in merged})

    def test_T31_binary_fixture_pedestrian_and_vehicle_sqlite(self) -> None:
        """Reproduces S18 NEW-1 using pre-built binary fixture with exact 15-col 2026 pedestrian table."""
        fixture_db = FIXTURES_DIR / "sample_2026_veh_and_ped.db"
        self.assertTrue(fixture_db.exists(), f"Missing binary fixture: {fixture_db}")

        # 1. Vehicle mode on same binary DB
        v_res = parse_single_db(fixture_db, eval_from=120.0, eval_to=600.0, mode="vehicle")
        self.assertTrue(v_res["ok"], f"Vehicle parse failed: {v_res}")
        self.assertAlmostEqual(v_res["speed_avg"], 84.112, places=3)

        # 2. Pedestrian mode via CLI --mode pedestrian --calibers
        ped_dir = self.tdir / "Exp7_PlanA_Mid.results"
        ped_dir.mkdir()
        import shutil
        for i in range(1, 6):
            shutil.copy2(fixture_db, ped_dir / f"Exp7_PlanA_Mid_{i:03d}.db")

        cli = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_ROOT / "vissim_sqlite_verifier.py"),
                "--results-dir", str(ped_dir),
                "--mode", "pedestrian",
                "--calibers", str(self.cal_path),
            ],
            capture_output=True, text=True,
        )
        self.assertEqual(cli.returncode, 0, f"Pedestrian CLI failed: {cli.stderr}\n{cli.stdout}")
        out = json.loads(cli.stdout)
        self.assertTrue(out["ok"])
        self.assertEqual(out["n_runs"], 5)
        self.assertEqual(out["per_run"][0]["table"], "PEDESTRIANNETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass")
        self.assertAlmostEqual(out["metrics"]["speed_mean"], 1.32, places=2)
        self.assertAlmostEqual(out["metrics"]["travt_mean"], 15.8, places=2)
        self.assertAlmostEqual(out["metrics"]["throughput_mean"], 640 * 7.5, places=1)

    def test_T32_binary_fixture_exp7_ped_inpx_autodetect_and_calibers(self) -> None:
        """Reproduces S18 NEW-2: pedestrian .inpx passes BOTH --exp default and --exp Exp7."""
        fixture_inpx = FIXTURES_DIR / "sample_2026_exp7_ped.inpx"
        self.assertTrue(fixture_inpx.exists(), f"Missing binary fixture: {fixture_inpx}")

        res_default = validate_inpx(fixture_inpx, self.cal_path, experiment_key="default")
        self.assertTrue(res_default["ok"], f"Exp7 --exp default failed: {res_default}")
        self.assertEqual(res_default["model_type"], "pedestrian")
        self.assertEqual(res_default["effective_exp_key"], "Exp7")

        res_exp7 = validate_inpx(fixture_inpx, self.cal_path, experiment_key="Exp7")
        self.assertTrue(res_exp7["ok"], f"Exp7 --exp Exp7 failed: {res_exp7}")

        # Verify Exp1..Exp6_2 vehicle calibers pass on vehicle model with only vehNetPerf
        for exp_key in ("Exp1", "Exp2", "Exp3", "Exp4", "Exp5_1", "Exp5_2", "Exp5_3", "Exp6_1", "Exp6_2"):
            vr = validate_inpx(self.inpx, self.cal_path, experiment_key=exp_key)
            self.assertTrue(vr["ok"], f"Vehicle model failed under --exp {exp_key}: {vr}")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestVissimAutomationSuite)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
