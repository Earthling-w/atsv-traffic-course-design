# -*- coding: utf-8 -*-
"""
tests/test_atsv_v107_sqlite_and_guard_wiring.py (Python 3.8+)
ATSV v1.07 Real End-to-End Test Suite (12 tests, real sqlite3 multi-seed .db fixtures).

Verifies:
1. `preset_vissim_sqlite_kpi.py`: `--inspect` schema discovery, multi-seed `1.db/2.db/3.db`
   aggregation into clean KPI CSV, explicit `--table`/`--delay-col` overrides, missing/empty
   error handling, and full end-to-end chaining into `preset_vissim_kpi_comparator.py`.
2. `core/guard_cli_helpers.py`: `guard_target_if_available` (PASS + GuardBlockedError)
   and `maybe_synthesize_rule` closing `lesson-promote -> prevention_rules.json`.
3. `presets/manifest_v107.json` schema & hygiene audit scoped to v1.07 deliverable files.
"""
from __future__ import annotations

import csv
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

from core.guard_cli_helpers import guard_target_if_available, maybe_synthesize_rule
from core.pipeline_guard_bridge import GuardBlockedError
from presets.python.preset_vissim_kpi_comparator import compare_vissim_scenarios
from presets.python.preset_vissim_sqlite_kpi import (
    extract_vissim_sqlite_kpis,
    inspect_vissim_sqlite_dir,
)


def _find_rules_src() -> Path:
    for cand in (
        KIT_ROOT / "knowledge" / "prevention_rules.json",
        KIT_ROOT.parent / "atsv_v105_active_prevention_kit" / "knowledge" / "prevention_rules.json",
    ):
        if cand.is_file():
            return cand
    raise FileNotFoundError("Cannot locate knowledge/prevention_rules.json")


def _create_vissim_seed_db(db_path: Path, delay: float, qlen: float, speed: float, stops: float) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE NodeEvaluation (SimRun INT, TimeInt TEXT, VehDelay REAL, QLen REAL, SpeedAvg REAL, StopsAvg REAL)"
        )
        cur.execute(
            "INSERT INTO NodeEvaluation VALUES (1, '0-600', ?, ?, ?, ?)",
            (delay - 1.0, qlen - 2.0, speed + 0.5, stops - 0.1),
        )
        cur.execute(
            "INSERT INTO NodeEvaluation VALUES (1, '0-600', ?, ?, ?, ?)",
            (delay + 1.0, qlen + 2.0, speed - 0.5, stops + 0.1),
        )
        conn.commit()
    finally:
        conn.close()


class TestAtsvV107SqliteAndGuardWiring(unittest.TestCase):
    def _stage_root_with_rules(self, td: Path) -> Path:
        kb = td / "knowledge"
        kb.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_find_rules_src(), kb / "prevention_rules.json")
        return td

    def test_01_inspect_vissim_sqlite_lists_tables_rows_and_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            _create_vissim_seed_db(td / "1.db", 50.0, 120.0, 22.0, 1.8)
            _create_vissim_seed_db(td / "2.db", 52.0, 124.0, 21.0, 1.9)
            rep = inspect_vissim_sqlite_dir(td)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["db_count"], 2)
            tbl = rep["databases"][0]["tables"][0]
            self.assertEqual(tbl["table"], "NodeEvaluation")
            self.assertEqual(tbl["rows"], 2)
            self.assertIn("VehDelay", tbl["columns"])

    def test_02_inspect_empty_dir_returns_structured_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rep = inspect_vissim_sqlite_dir(tmp)
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["db_count"], 0)

    def test_03_extract_multi_seed_sqlite_writes_kpi_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            _create_vissim_seed_db(td / "1.db", 48.0, 110.0, 24.0, 1.6)
            _create_vissim_seed_db(td / "2.db", 52.0, 120.0, 22.0, 1.8)
            _create_vissim_seed_db(td / "3.db", 50.0, 115.0, 23.0, 1.7)
            out_csv = td / "base_kpi.csv"
            rep = extract_vissim_sqlite_kpis(td, out_csv=out_csv)
            self.assertTrue(rep["ok"], f"Extract failed: {rep}")
            self.assertEqual(rep["db_count"], 3)
            self.assertTrue(out_csv.is_file())
            with out_csv.open("r", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 3)
            self.assertAlmostEqual(float(rows[0]["avg_delay_s"]), 48.0)

    def test_04_extract_supports_explicit_table_and_column_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            db_p = td / "1.db"
            conn = sqlite3.connect(str(db_p))
            try:
                conn.execute("CREATE TABLE CustomEval (MetricX REAL, MetricQ REAL)")
                conn.execute("INSERT INTO CustomEval VALUES (33.5, 77.0)")
                conn.commit()
            finally:
                conn.close()
            rep = extract_vissim_sqlite_kpis(
                td, table_override="CustomEval", delay_col="MetricX", queue_col="MetricQ"
            )
            self.assertTrue(rep["ok"])
            self.assertAlmostEqual(rep["seeds"][0]["avg_delay_s"], 33.5)
            self.assertAlmostEqual(rep["seeds"][0]["avg_queue_m"], 77.0)

    def test_05_extract_unmatched_schema_fails_honestly_with_inspect_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            db_p = td / "1.db"
            conn = sqlite3.connect(str(db_p))
            try:
                conn.execute("CREATE TABLE MetaOnly (KeyName TEXT, KeyVal TEXT)")
                conn.execute("INSERT INTO MetaOnly VALUES ('ver', '2026')")
                conn.commit()
            finally:
                conn.close()
            rep = extract_vissim_sqlite_kpis(td)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("--inspect" in e for e in rep["errors"]))

    def test_06_chain_sqlite_extractor_directly_into_vissim_kpi_comparator(self) -> None:
        inpx_tpl = (
            '<?xml version="1.0"?><network><simulation simPeriod="600" numRuns="3"/>'
            '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>'
            '<timeIntervalVehVolume volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b_dir = td / "BASE.results"
            o_dir = td / "OPT.results"
            b_dir.mkdir()
            o_dir.mkdir()
            for idx in (1, 2, 3):
                _create_vissim_seed_db(b_dir / f"{idx}.db", 54.0, 130.0, 21.0, 2.0)
                _create_vissim_seed_db(o_dir / f"{idx}.db", 38.0, 85.0, 28.0, 1.3)
            b_csv = td / "base_kpi.csv"
            o_csv = td / "opt_kpi.csv"
            self.assertTrue(extract_vissim_sqlite_kpis(b_dir, out_csv=b_csv)["ok"])
            self.assertTrue(extract_vissim_sqlite_kpis(o_dir, out_csv=o_csv)["ok"])

            b_inpx = td / "BASE.inpx"
            o_inpx = td / "OPT.inpx"
            b_inpx.write_text(inpx_tpl, encoding="utf-8")
            o_inpx.write_text(inpx_tpl, encoding="utf-8")
            comp = compare_vissim_scenarios(b_inpx, o_inpx, base_kpi_csv=b_csv, opt_kpi_csv=o_csv)
            self.assertTrue(comp["ok"], f"Chained comparison failed: {comp}")
            delay_row = next(r for r in comp["kpi_comparison"] if r["metric"] == "avg_delay_s")
            self.assertAlmostEqual(delay_row["base_mean"], 54.0)
            self.assertAlmostEqual(delay_row["opt_mean"], 38.0)
            self.assertLess(delay_row["change_pct"], -25.0)

    def test_07_guard_cli_helper_blocks_synchro_hst(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            root = self._stage_root_with_rules(td / "repo")
            utdf = td / "utdf_bad"
            utdf.mkdir()
            (utdf / "corridor.hst").write_text("HST", encoding="utf-8")
            with self.assertRaises(GuardBlockedError):
                guard_target_if_available(root, "synchro", target=utdf, record_hits=True)

    def test_08_guard_cli_helper_passes_clean_utdf_five_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            root = self._stage_root_with_rules(td / "repo")
            utdf = td / "utdf_ok"
            utdf.mkdir()
            for fn in ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV"):
                (utdf / fn).write_text("[Sec]\nA,B\n101,2\n", encoding="utf-8")
            rep = guard_target_if_available(root, "synchro", target=utdf, record_hits=False)
            self.assertTrue(rep["ok"])

    def test_09_guard_cli_helper_skips_gracefully_if_rules_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rep = guard_target_if_available(tmp, "synchro", target=tmp)
            self.assertTrue(rep["ok"])
            self.assertTrue(rep.get("skipped"))

    def test_10_maybe_synthesize_rule_adds_rule_when_check_type_given(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            root = self._stage_root_with_rules(td / "repo")
            res = maybe_synthesize_rule(
                root_dir=root,
                pitfall_id="PIT-077",
                software="vissim",
                title="Synthesized from lesson-promote",
                verified_fix="Exclude .mer",
                check_type="forbidden_extensions",
                params={"extensions": [".mer"]},
            )
            self.assertIsNotNone(res)
            self.assertTrue(res["created"])

    def test_11_maybe_synthesize_rule_returns_none_when_omitted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = maybe_synthesize_rule(tmp, "PIT-078", "vissim", "Title", "Fix", check_type=None)
            self.assertIsNone(res)

    def test_12_manifest_v107_and_v107_files_hygiene_scoped(self) -> None:
        m_path = KIT_ROOT / "presets" / "manifest_v107.json"
        self.assertTrue(m_path.is_file())
        manifest = json.loads(m_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["vault_version"], "1.07")
        v107_files = [
            KIT_ROOT / "core" / "guard_cli_helpers.py",
            KIT_ROOT / "presets" / "manifest_v107.json",
            KIT_ROOT / "presets" / "python" / "preset_vissim_sqlite_kpi.py",
            KIT_ROOT / "tests" / "test_atsv_v107_sqlite_and_guard_wiring.py",
        ]
        restricted = [
            chr(23436) + chr(32467),
            chr(26368) + chr(32456),
            chr(25910) + chr(23614),
            chr(32456) + chr(31295),
        ]
        todo_markers = ["//" + " TO" + "DO", "#" + " TO" + "DO"]
        for fp in v107_files:
            self.assertTrue(fp.is_file(), f"Missing {fp}")
            txt = fp.read_text(encoding="utf-8")
            for w in restricted:
                self.assertNotIn(w, txt, f"Restricted word in {fp.name}")
            for mk in todo_markers:
                self.assertNotIn(mk, txt, f"Placeholder in {fp.name}")


    def test_13_real_2026_schema_prefers_per_vehicle_avg_over_link_totals(self) -> None:
        """
        Regression for the real `2026/BASE.results/1.db` layout: the link-segment table
        (alphabetically first, thousands of rows) carries `DELAYTOT`, while the single
        network-performance table carries the true per-vehicle `DELAYAVG / STOPSAVG`.
        Table-major matching reported 0.84 s (a per-segment total) instead of 4.57 s, and
        `QSTOPS` instead of `STOPSAVG`. Matching must be pattern-major and must reject
        totals columns.
        """
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            db_p = td / "1.db"
            conn = sqlite3.connect(str(db_p))
            try:
                conn.execute(
                    "CREATE TABLE LINKEVALSEGMENT_EvaluationTimeIntervalClass "
                    "(ARG_TIMEINTERVAL TEXT, OBJECT_ID INT, DELAYTOT REAL)"
                )
                conn.executemany(
                    "INSERT INTO LINKEVALSEGMENT_EvaluationTimeIntervalClass VALUES ('1', ?, 0.842)",
                    [(i,) for i in range(50)],
                )
                conn.execute(
                    "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
                    "(ARG_TIMEINTERVAL TEXT, ARG_VEHICLECLASS TEXT, DELAYAVG REAL, STOPSAVG REAL, "
                    "SPEEDAVG REAL, DELAYSTOPAVG REAL, DELAYTOT REAL, SUMSTOPS REAL)"
                )
                for cls, delay, stops in (("ALL", 4.5676, 0.05894), ("10", 4.5676, 0.05894)):
                    conn.execute(
                        "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass "
                        "VALUES ('1', ?, ?, ?, 35.14, 4.19, 2247.3, 29)",
                        (cls, delay, stops),
                    )
                conn.commit()
            finally:
                conn.close()

            rep = extract_vissim_sqlite_kpis(td)
            self.assertTrue(rep["ok"], f"Extract failed: {rep}")
            seed = rep["seeds"][0]
            self.assertAlmostEqual(seed["avg_delay_s"], 4.568, places=3)
            self.assertAlmostEqual(seed["stops_per_veh"], 0.059, places=3)
            self.assertAlmostEqual(seed["avg_speed_kmh"], 35.14, places=2)
            self.assertTrue(seed["_sources"]["avg_delay_s"].startswith("VEHICLENETWORK"))
            self.assertIn("DELAYAVG", seed["_sources"]["avg_delay_s"])


    def test_14_lesson_promote_cli_synthesizes_guard_rule(self) -> None:
        """
        End-to-end CLI wiring: `atsv.py lesson-promote --synthesize-check-type ...` must do
        BOTH halves (promote to known_pitfalls + write an executable GUARD rule) against the
        paths the CLI resolves. Everything is redirected into a temp root so the real
        `prevention_rules.json` ledger is never touched by the test.
        """
        import atsv  # noqa: WPS433  (heavy import kept inside the single CLI test)

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            kb = td / "knowledge"
            kb.mkdir(parents=True)
            for fn in ("pending_lessons.json", "known_pitfalls.json", "prevention_rules.json"):
                shutil.copy2(KIT_ROOT / "knowledge" / fn, kb / fn)

            real_rules_before = (KIT_ROOT / "knowledge" / "prevention_rules.json").read_bytes()

            drafts = json.loads((kb / "pending_lessons.json").read_text(encoding="utf-8"))["drafts"]
            open_draft = next(d for d in drafts if d.get("status") == "open")

            paths = {
                "root": str(td),
                "knowledge_db": str(kb / "known_pitfalls.json"),
                "knowledge_md": str(kb / "KNOWN_PITFALLS.md"),
            }
            orig_paths, orig_root = atsv.default_paths, atsv.ROOT
            atsv.default_paths = lambda root=None: dict(paths)
            atsv.ROOT = str(td)
            try:
                ns = atsv.argparse.Namespace(
                    draft_id=open_draft["draft_id"],
                    title="v1.07 CLI wiring probe",
                    reasoning="Probe reasoning",
                    root_cause="Probe root cause",
                    fix="Delete the offending file before packaging",
                    synthesize_check_type="forbidden_extensions",
                    rule_severity="block",
                )
                self.assertEqual(atsv.cmd_lesson_promote(ns), 0)
            finally:
                atsv.default_paths, atsv.ROOT = orig_paths, orig_root

            rules = json.loads((kb / "prevention_rules.json").read_text(encoding="utf-8"))
            synthesized = [r for r in rules["rules"] if r.get("title") == "v1.07 CLI wiring probe"
                           or "v1.07 CLI wiring probe" in str(r.get("remediation", ""))]
            self.assertTrue(synthesized, f"No rule synthesized: {rules['rules'][-1]}")
            self.assertEqual(synthesized[0]["check_type"], "forbidden_extensions")
            self.assertEqual(synthesized[0]["severity"], "block")

            lessons = json.loads((kb / "known_pitfalls.json").read_text(encoding="utf-8"))["lessons"]
            self.assertTrue(any(l["title"] == "v1.07 CLI wiring probe" for l in lessons))
            self.assertEqual(
                (KIT_ROOT / "knowledge" / "prevention_rules.json").read_bytes(),
                real_rules_before,
                "The real prevention ledger must not be mutated by this test",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
