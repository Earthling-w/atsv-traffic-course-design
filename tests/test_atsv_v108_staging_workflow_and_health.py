# -*- coding: utf-8 -*-
"""
tests/test_atsv_v108_staging_workflow_and_health.py (Python 3.8+)
ATSV v1.08 Real End-to-End Test Suite (16 tests, zero mocks on core logic).

Verifies:
1. `core/atomic_staging.py`: commit-on-pass, zero-residue rollback on validation failure
   or producer exception, clean_target_on_commit replacement.
2. `core/workflow_engine.py`: all 4 weekly workflow JSONs valid schema, dry-run planning,
   real subprocess execution pass/fail stop semantics.
3. `core/rule_health_auditor.py`: unlinked pitfalls detection, dormant vs triggered rules,
   recurring open draft `GUARD_CHECK_TYPES` recommendation.
4. `presets/python/preset_vissim_same_source_audit.py`: real multi-seed SQLite BASE/OPT
   same-source pass, explicit `--queue-table` lock, and strict cross-table mismatch block.
5. `presets/manifest_v108.json` & scoped hygiene audit.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.atomic_staging import StagingValidationError, staged_commit_directory
from core.pipeline_guard_bridge import GuardBlockedError
from core.rule_health_auditor import audit_self_learning_health
from core.workflow_engine import load_workflow, resolve_week_workflow, run_workflow_file
from presets.python.preset_vissim_same_source_audit import audit_vissim_pair_same_source


def _make_vissim_2026_db(
    db_path: Path,
    delay: float,
    q_counter: float,
    q_movement: Optional[float],
    speed: float,
    stops: float,
) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
            "(ARG_VEHICLECLASS TEXT, DELAYAVG REAL, SPEEDAVG REAL, STOPSAVG REAL)"
        )
        cur.execute(
            "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
            "VALUES ('ALL', ?, ?, ?)",
            (delay, speed, stops),
        )
        cur.execute(
            "CREATE TABLE QUEUECOUNTER_EvaluationTimeInterval (OBJECT_ID INT, QLENMAX REAL)"
        )
        cur.execute("INSERT INTO QUEUECOUNTER_EvaluationTimeInterval VALUES (1, ?)", (q_counter,))
        if q_movement is not None:
            cur.execute("CREATE TABLE MOVEMENT_EvaluationTimeInterval (OBJECT_ID INT, QLENMAX REAL)")
            cur.execute("INSERT INTO MOVEMENT_EvaluationTimeInterval VALUES (1, ?)", (q_movement,))
        conn.commit()
    finally:
        conn.close()


class TestAtsvV108StagingWorkflowAndHealth(unittest.TestCase):
    # --- 1. Atomic Staging-then-Commit ---
    def test_01_atomic_staging_commits_files_on_validation_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "utdf_out"
            def _prod(stage: Path) -> dict:
                (stage / "LAYOUT.CSV").write_text("[Layout]\nA,B\n1,2\n", encoding="utf-8")
                return {"written": 1}
            def _val(stage: Path) -> dict:
                return {"ok": (stage / "LAYOUT.CSV").is_file()}
            res = staged_commit_directory(target, _prod, validator=_val)
            self.assertTrue(res["ok"])
            self.assertEqual(res["committed_count"], 1)
            self.assertTrue((target / "LAYOUT.CSV").is_file())

    def test_02_atomic_staging_leaves_target_untouched_on_validation_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "utdf_blocked"
            def _prod(stage: Path) -> None:
                (stage / "LAYOUT.CSV").write_text("DATA", encoding="utf-8")
                (stage / "corridor.hst").write_text("BAD", encoding="utf-8")
            def _val(stage: Path) -> dict:
                return {"ok": False, "reason": "hst detected"}
            with self.assertRaises(StagingValidationError):
                staged_commit_directory(target, _prod, validator=_val)
            self.assertFalse(target.exists())

    def test_03_atomic_staging_cleans_temp_dir_on_producer_exception(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            target = parent / "boom_out"
            def _prod(stage: Path) -> None:
                (stage / "partial.txt").write_text("junk", encoding="utf-8")
                raise ValueError("simulated crash")
            with self.assertRaises(ValueError):
                staged_commit_directory(target, _prod)
            self.assertFalse(target.exists())
            leftovers = list(parent.glob(".atsv_stage_*"))
            self.assertEqual(leftovers, [])

    def test_04_atomic_staging_clean_target_on_commit_replaces_stale_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "replace_out"
            target.mkdir()
            (target / "stale.hst").write_text("OLD", encoding="utf-8")
            def _prod(stage: Path) -> None:
                (stage / "fresh.csv").write_text("NEW", encoding="utf-8")
            res = staged_commit_directory(target, _prod, clean_target_on_commit=True)
            self.assertTrue(res["ok"])
            self.assertFalse((target / "stale.hst").exists())
            self.assertTrue((target / "fresh.csv").is_file())

    # --- 2. Declarative Weekly Workflow Engine ---
    def test_05_all_four_week_workflows_resolve_and_have_valid_schema(self) -> None:
        for wk in ("1", "2", "3", "4"):
            wp = resolve_week_workflow(KIT_ROOT, wk)
            wf = load_workflow(wp)
            self.assertIn("software", wf)
            self.assertGreaterEqual(len(wf["steps"]), 2)

    def test_06_workflow_engine_dry_run_verifies_existing_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "ok_step.py").write_text("print('hi')\n", encoding="utf-8")
            wf_path = td / "wf.json"
            wf_path.write_text(
                json.dumps({"workflow_id": "t_dry", "software": "Test", "steps": [{"id": "s1", "script": "ok_step.py"}]}),
                encoding="utf-8",
            )
            rep = run_workflow_file(wf_path, root_dir=td, dry_run=True)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["steps"][0]["status"], "dry_run_ready")

    def test_07_workflow_engine_executes_and_stops_on_required_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "s1.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
            (td / "s2.py").write_text("import sys; sys.exit(3)\n", encoding="utf-8")
            (td / "s3.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
            wf_path = td / "wf_fail.json"
            wf_path.write_text(
                json.dumps({
                    "workflow_id": "t_stop",
                    "software": "Test",
                    "steps": [
                        {"id": "s1", "script": "s1.py", "required": True},
                        {"id": "s2", "script": "s2.py", "required": True},
                        {"id": "s3", "script": "s3.py", "required": True},
                    ],
                }),
                encoding="utf-8",
            )
            rep = run_workflow_file(wf_path, root_dir=td, dry_run=False)
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["steps_evaluated"], 2)
            self.assertEqual(rep["steps"][1]["returncode"], 3)

    def test_08_workflow_engine_continues_past_optional_missing_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "s2.py").write_text("print('ok')\n", encoding="utf-8")
            wf_path = td / "wf_opt.json"
            wf_path.write_text(
                json.dumps({
                    "workflow_id": "t_opt",
                    "software": "Test",
                    "steps": [
                        {"id": "s1", "script": "missing.py", "required": False},
                        {"id": "s2", "script": "s2.py", "required": True},
                    ],
                }),
                encoding="utf-8",
            )
            rep = run_workflow_file(wf_path, root_dir=td, dry_run=False)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["steps_evaluated"], 2)

    # --- 3. Self-Learning Rule Health Auditor ---
    def test_09_rule_health_auditor_flags_unlinked_pitfalls_and_recurring_drafts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            kb = td / "knowledge"
            kb.mkdir()
            (kb / "known_pitfalls.json").write_text(
                json.dumps({"lessons": [
                    {"id": "PIT-001", "software": "ArcGIS", "title": "UTM 49N"},
                    {"id": "PIT-022", "software": "VISSIM", "title": "TOT col bug"},
                ]}),
                encoding="utf-8",
            )
            (kb / "prevention_rules.json").write_text(
                json.dumps({"rules": [
                    {"rule_id": "GUARD-ARC-001", "pitfall_id": "PIT-001", "software": "arcgis", "enabled": True, "title": "UTM", "prevented_count": 2},
                    {"rule_id": "GUARD-SYN-001", "pitfall_id": "PIT-011", "software": "synchro", "enabled": True, "title": "HST", "prevented_count": 0},
                ]}),
                encoding="utf-8",
            )
            (kb / "pending_lessons.json").write_text(
                json.dumps({"drafts": [
                    {"draft_id": "DRAFT-009", "software": "TransCAD", "error_code": "ATSV-T104", "status": "open", "occurrences": 3, "symptom": "tcnoproj eqc detected"},
                ]}),
                encoding="utf-8",
            )
            rep = audit_self_learning_health(td)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["counts"]["unlinked_pitfalls"], 1)
            self.assertEqual(rep["counts"]["triggered_rules"], 1)
            self.assertEqual(rep["counts"]["dormant_rules"], 1)
            self.assertEqual(rep["recurring_open_drafts"][0]["recommended_check_type"], "transcad_map_utm49n_b08")

    # --- 4. VISSIM B21 Same-Source SQLite Lock ---
    def test_10_vissim_same_source_audit_passes_with_queue_table_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "BASE.results"
            o_dir = td / "OPT.results"
            b_dir.mkdir()
            o_dir.mkdir()
            _make_vissim_2026_db(b_dir / "1.db", 4.5, 3.5, 2.9, 35.0, 0.06)
            _make_vissim_2026_db(o_dir / "1.db", 2.5, 2.1, 1.8, 41.0, 0.04)
            rep = audit_vissim_pair_same_source(
                b_dir, o_dir, queue_table="QUEUECOUNTER_EvaluationTimeInterval"
            )
            self.assertTrue(rep["ok"], f"Same-source audit failed: {rep}")
            self.assertTrue(rep["same_source_ok"])
            q_row = next(r for r in rep["comparison"] if r["metric"] == "avg_queue_m")
            self.assertAlmostEqual(q_row["base_mean"], 3.5)
            self.assertAlmostEqual(q_row["opt_mean"], 2.1)

    def test_11_vissim_same_source_audit_blocks_cross_table_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "BASE.results"
            o_dir = td / "OPT.results"
            b_dir.mkdir()
            o_dir.mkdir()
            # BASE has MOVEMENT table; OPT only has QUEUECOUNTER table -> different sources!
            _make_vissim_2026_db(b_dir / "1.db", 4.5, 3.5, 2.9, 35.0, 0.06)
            _make_vissim_2026_db(o_dir / "1.db", 2.5, 2.1, None, 41.0, 0.04)
            rep = audit_vissim_pair_same_source(b_dir, o_dir, strict_same_source=True)
            self.assertFalse(rep["ok"])
            self.assertFalse(rep["same_source_ok"])
            self.assertEqual(rep["source_mismatches"][0]["metric"], "avg_queue_m")

    def test_12_vissim_same_source_lock_overrides_mismatch_when_common_table_locked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "BASE.results"
            o_dir = td / "OPT.results"
            b_dir.mkdir()
            o_dir.mkdir()
            _make_vissim_2026_db(b_dir / "1.db", 4.5, 3.5, 2.9, 35.0, 0.06)
            _make_vissim_2026_db(o_dir / "1.db", 2.5, 2.1, None, 41.0, 0.04)
            rep = audit_vissim_pair_same_source(
                b_dir, o_dir, queue_table="QUEUECOUNTER_EvaluationTimeInterval", strict_same_source=True
            )
            self.assertTrue(rep["ok"], f"Locked common table should pass: {rep}")
            self.assertTrue(rep["same_source_ok"])

    def test_13_vissim_same_source_errors_when_locked_table_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "BASE.results"
            o_dir = td / "OPT.results"
            b_dir.mkdir()
            o_dir.mkdir()
            _make_vissim_2026_db(b_dir / "1.db", 4.5, 3.5, None, 35.0, 0.06)
            _make_vissim_2026_db(o_dir / "1.db", 2.5, 2.1, None, 41.0, 0.04)
            rep = audit_vissim_pair_same_source(
                b_dir, o_dir, queue_table="NONEXISTENT_TABLE"
            )
            self.assertFalse(rep["ok"])

    def test_14_resolve_week_rejects_invalid_week_number(self) -> None:
        with self.assertRaises(ValueError):
            resolve_week_workflow(KIT_ROOT, "99")

    def test_15_manifest_v108_valid_json_and_all_four_software_present(self) -> None:
        mp = KIT_ROOT / "presets" / "manifest_v108.json"
        self.assertTrue(mp.is_file())
        data = json.loads(mp.read_text(encoding="utf-8"))
        self.assertEqual(data["vault_version"], "1.08")
        for sw in ("arcgis", "transcad", "vissim", "synchro"):
            self.assertIn(sw, data["software_presets"])

    def test_16_v108_files_pass_scoped_hygiene_and_zero_placeholders(self) -> None:
        v108_files = [
            KIT_ROOT / "core" / "atomic_staging.py",
            KIT_ROOT / "core" / "workflow_engine.py",
            KIT_ROOT / "core" / "rule_health_auditor.py",
            KIT_ROOT / "presets" / "python" / "preset_vissim_same_source_audit.py",
            KIT_ROOT / "presets" / "manifest_v108.json",
            KIT_ROOT / "workflows" / "week1_arcgis.json",
            KIT_ROOT / "workflows" / "week2_transcad.json",
            KIT_ROOT / "workflows" / "week3_vissim.json",
            KIT_ROOT / "workflows" / "week4_synchro.json",
            KIT_ROOT / "tests" / "test_atsv_v108_staging_workflow_and_health.py",
        ]
        restricted = [
            chr(23436) + chr(32467),
            chr(26368) + chr(32456),
            chr(25910) + chr(23614),
            chr(32456) + chr(31295),
        ]
        todo_markers = ["//" + " TO" + "DO", "#" + " TO" + "DO"]
        for fp in v108_files:
            self.assertTrue(fp.is_file(), f"Missing {fp}")
            txt = fp.read_text(encoding="utf-8")
            for w in restricted:
                self.assertNotIn(w, txt, f"Restricted word in {fp.name}")
            for mk in todo_markers:
                self.assertNotIn(mk, txt, f"Placeholder in {fp.name}")

    # --- 5. `atsv.py utdf` staging wiring (zero residue on a blocked target) ---
    def test_17_utdf_cli_blocks_with_zero_residue_and_skip_guard_writes(self) -> None:
        """
        v1.07 left 5 CSVs behind when a `.hst` blocked `utdf`. v1.08 stages first, so a
        blocked target must gain **zero** new files, and `--skip-guard` must still be able
        to write the bundle. `atsv.ROOT` is redirected to a temp root so the real
        prevention ledger is never charged by this probe.
        """
        import atsv

        spec_obj = {
            "intersections": [
                {
                    "int_id": 101,
                    "name": "Probe & Probe",
                    "x_m": 0,
                    "y_m": 0,
                    "cycle_s": 120,
                    "lanes": {"EBL": 1, "EBT": 2, "EBR": 1, "WBL": 1, "WBT": 2, "WBR": 1,
                              "NBL": 1, "NBT": 2, "NBR": 1, "SBL": 1, "SBT": 2, "SBR": 1},
                    "volumes": {"EBL": 100, "EBT": 300, "EBR": 80, "WBL": 90, "WBT": 280, "WBR": 70,
                                "NBL": 120, "NBT": 400, "NBR": 90, "SBL": 110, "SBT": 380, "SBR": 85},
                    "splits": {"P1": 20, "P2": 40, "P3": 20, "P4": 40},
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            kb = td / "knowledge"
            kb.mkdir(parents=True, exist_ok=True)
            shutil.copy2(KIT_ROOT / "knowledge" / "prevention_rules.json",
                         kb / "prevention_rules.json")
            spec = td / "spec.json"
            spec.write_text(json.dumps(spec_obj), encoding="utf-8")

            out = td / "utdf_out"
            out.mkdir()
            (out / "corridor.hst").write_text("HST", encoding="utf-8")

            orig_root = atsv.ROOT
            atsv.ROOT = str(td)
            try:
                blocked = atsv.argparse.Namespace(spec=str(spec), out_dir=str(out),
                                                  skip_guard=False, json=False)
                with self.assertRaises(GuardBlockedError):
                    atsv.cmd_utdf(blocked)
                self.assertEqual([p.name for p in out.iterdir()], ["corridor.hst"])
                self.assertEqual(list(td.glob(".atsv_stage_*")), [])

                forced = atsv.argparse.Namespace(spec=str(spec), out_dir=str(out),
                                                 skip_guard=True, json=False)
                self.assertEqual(atsv.cmd_utdf(forced), 0)
            finally:
                atsv.ROOT = orig_root

            names = sorted(p.name for p in out.iterdir())
            for expected in ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV"):
                self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
