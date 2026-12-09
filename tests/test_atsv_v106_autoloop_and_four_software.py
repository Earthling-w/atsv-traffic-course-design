# -*- coding: utf-8 -*-
"""
tests/test_atsv_v106_autoloop_and_four_software.py (Python 3.8+)
ATSV v1.06 Real End-to-End Test Suite (18 tests, zero mocks on core logic).

Verifies:
1. `core/pipeline_guard_bridge.py`: automatic pre-action blocking (`GuardBlockedError`),
   atomic `prevented_count` persistence, and `promote_and_synthesize()` closed loop.
2. `presets/catalog_runner.py`: unified v1.04+v1.05 catalog discovery, integrity check,
   and full workspace scaffolding across all 4 software.
3. Four-software v1.06 tools:
   - ArcGIS: `preset_arcgis_delivery_splitter.py` (resolving B20)
   - TransCAD: `preset_transcad_scenario_diff.py` (`Base_VC/WO_VC/WITH_VC`)
   - VISSIM: `preset_vissim_att_extractor.py` (native `$VISION` `.att` -> KPI CSV)
   - Synchro: `preset_synchro_turning_template_builder.py` (anti-placeholder gate)
"""
from __future__ import annotations

import csv
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.pipeline_guard_bridge import (
    GuardBlockedError,
    enforce_pre_action_guard,
    promote_and_synthesize,
    summarize_guard_readiness,
)
from presets.catalog_runner import (
    load_unified_catalog,
    scaffold_full_software_workspace,
    verify_catalog_integrity,
)
from presets.python.preset_arcgis_delivery_splitter import classify_and_split_arcgis_exports
from presets.python.preset_synchro_turning_template_builder import (
    init_turning_worksheet,
    validate_worksheet_to_spec,
)
from presets.python.preset_transcad_scenario_diff import analyze_transcad_scenarios
from presets.python.preset_vissim_att_extractor import extract_vissim_att_to_kpi_csv


def _find_rules_src() -> Path:
    for cand in (
        KIT_ROOT / "knowledge" / "prevention_rules.json",
        KIT_ROOT.parent / "atsv_v105_active_prevention_kit" / "knowledge" / "prevention_rules.json",
    ):
        if cand.is_file():
            return cand
    raise FileNotFoundError("Cannot locate knowledge/prevention_rules.json for test fixture")


def _make_img(path: Path, size=(2000, 1400), blank: bool = False) -> None:
    im = Image.new("RGB", size, (0, 0, 0) if blank else (245, 245, 245))
    if not blank:
        draw = ImageDraw.Draw(im)
        draw.rectangle([40, 40, size[0] // 2, size[1] // 2], fill=(20, 70, 150))
        draw.line([10, size[1] - 10, size[0] - 10, 10], fill=(190, 40, 40), width=8)
    im.save(path)


class TestAtsvV106AutoLoopAndFourSoftware(unittest.TestCase):
    def _copy_rules(self, td: Path) -> Path:
        dst = td / "prevention_rules.json"
        shutil.copy2(_find_rules_src(), dst)
        return dst

    # --- 1. Automatic Pre-Action Guard Bridge ---
    def test_01_enforce_guard_raises_on_transcad_b08_and_records_hit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "0662Map.map").write_bytes(b"HEADER tcnoproj eqc(0, 0) END")
            with self.assertRaises(GuardBlockedError) as ctx:
                enforce_pre_action_guard(rules, software="transcad", target=td, record_hits=True)
            self.assertEqual(ctx.exception.software, "transcad")
            self.assertIn("GUARD-TC-001", [r["rule_id"] for r in ctx.exception.blocked_rules])
            summary = summarize_guard_readiness(rules)
            self.assertGreaterEqual(summary["total_prevented_repeats"], 1)

    def test_02_enforce_guard_passes_clean_arcgis_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "roads.shp").write_bytes(b"SHP")
            (td / "roads.dbf").write_bytes(b"DBF")
            (td / "roads.shx").write_bytes(b"SHX")
            (td / "roads.prj").write_text('PROJCS["WGS_1984_UTM_Zone_49N"]', encoding="utf-8")
            rep = enforce_pre_action_guard(rules, software="arcgis", target=td, record_hits=True)
            self.assertTrue(rep["ok"])

    def test_03_enforce_guard_non_raising_mode_returns_blocked_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "bad.hst").write_text("HST", encoding="utf-8")
            rep = enforce_pre_action_guard(
                rules, software="synchro", target=td, record_hits=False, raise_on_block=False
            )
            self.assertFalse(rep["ok"])
            self.assertEqual([r["rule_id"] for r in rep["blocked"]], ["GUARD-SYN-001"])

    def test_04_promote_and_synthesize_closes_pitfall_to_guard_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "bad.mer").write_text("MER", encoding="utf-8")
            res = promote_and_synthesize(
                rules_path=rules,
                pitfall_id="PIT-088",
                software="vissim",
                title="Auto synthesized .mer blocker",
                check_type="forbidden_extensions",
                remediation="Remove .mer files",
                params={"extensions": [".mer"]},
                verify_target=td,
            )
            self.assertTrue(res["created"])
            self.assertFalse(res["verification"]["ok"])

    def test_05_summarize_guard_readiness_handles_missing_file(self) -> None:
        res = summarize_guard_readiness("/nonexistent/path/rules.json")
        self.assertFalse(res["ok"])

    # --- 2. Unified Presets Catalog Runner ---
    def test_06_unified_catalog_merges_v104_and_v105_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "presets" / "json").mkdir(parents=True)
            (td / "presets" / "python").mkdir(parents=True)
            (td / "presets" / "prompts").mkdir(parents=True)
            (td / "presets" / "json" / "a.template.json").write_text("{}", encoding="utf-8")
            (td / "presets" / "python" / "a.py").write_text("x=1\n", encoding="utf-8")
            (td / "presets" / "prompts" / "a.md").write_text("# A\n", encoding="utf-8")
            (td / "presets" / "manifest.json").write_text(
                json.dumps({"presets": {"arcgis": {"label": "Arc", "json_template": "presets/json/a.template.json", "py_runner": "presets/python/a.py"}}}),
                encoding="utf-8",
            )
            (td / "presets" / "manifest_v105.json").write_text(
                json.dumps({"software_presets": {"arcgis": {"prompt_templates": ["presets/prompts/a.md"], "prevention_rules": ["GUARD-ARC-001"]}}}),
                encoding="utf-8",
            )
            cat = load_unified_catalog(td)
            self.assertEqual(len(cat["software_presets"]["arcgis"]["json_templates"]), 1)
            self.assertEqual(len(cat["software_presets"]["arcgis"]["prompt_templates"]), 1)
            ver = verify_catalog_integrity(td)
            self.assertTrue(ver["ok"])
            self.assertEqual(ver["checked_files"], 3)

    def test_07_catalog_verify_catches_missing_disk_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "presets").mkdir()
            (td / "presets" / "manifest.json").write_text(
                json.dumps({"presets": {"vissim": {"json_template": "presets/json/missing.template.json", "py_runner": "presets/python/missing.py"}}}),
                encoding="utf-8",
            )
            ver = verify_catalog_integrity(td)
            self.assertFalse(ver["ok"])
            self.assertEqual(len(ver["missing_files"]), 2)

    def test_08_catalog_scaffold_copies_json_py_prompt_and_strips_template_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "presets" / "json").mkdir(parents=True)
            (td / "presets" / "python").mkdir(parents=True)
            (td / "presets" / "prompts").mkdir(parents=True)
            (td / "presets" / "json" / "syn.template.json").write_text('{"software":"Synchro"}', encoding="utf-8")
            (td / "presets" / "python" / "syn.py").write_text("x=1\n", encoding="utf-8")
            (td / "presets" / "prompts" / "syn.md").write_text("# Synchro\n", encoding="utf-8")
            (td / "presets" / "manifest_v105.json").write_text(
                json.dumps({"software_presets": {"synchro": {
                    "json_templates": ["presets/json/syn.template.json"],
                    "py_runners": ["presets/python/syn.py"],
                    "prompt_templates": ["presets/prompts/syn.md"],
                }}}),
                encoding="utf-8",
            )
            out_dir = td / "week4_ws"
            res = scaffold_full_software_workspace("synchro", out_dir, root_dir=td)
            self.assertTrue(res["ok"])
            self.assertEqual(res["created_count"], 3)
            self.assertTrue((out_dir / "syn.json").is_file())
            self.assertTrue((out_dir / "syn.py").is_file())
            self.assertTrue((out_dir / "syn.md").is_file())

    # --- 3. ArcGIS B20 Delivery Splitter ---
    def test_09_arcgis_splitter_separates_300dpi_maps_from_ws_screenshots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            src = td / "arcmap_exports"
            pub = td / "figures_300dpi"
            ev = td / "evidence_screenshots"
            src.mkdir()
            _make_img(src / "fig_arcmap_01.png", size=(3300, 2550), blank=False)
            _make_img(src / "ws_02_crs_and_topology.png", size=(504, 694), blank=False)
            rep = classify_and_split_arcgis_exports(src, pub_out_dir=pub, evidence_out_dir=ev, dry_run=False)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["counts"]["publication_figures"], 1)
            self.assertEqual(rep["counts"]["gui_evidence_screenshots"], 1)
            self.assertTrue((pub / "fig_arcmap_01.png").is_file())
            self.assertTrue((ev / "ws_02_crs_and_topology.png").is_file())

    def test_10_arcgis_splitter_rejects_blank_black_frame(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            _make_img(td / "fig_broken.png", size=(2000, 1500), blank=True)
            rep = classify_and_split_arcgis_exports(td, dry_run=True)
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["counts"]["rejected_blank"], 1)

    # --- 4. TransCAD Scenario Diff ---
    def test_11_transcad_scenario_diff_parses_base_wo_with_vc_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            csv_p = td / "All_Scenarios_Link_VC_LOS.csv"
            csv_p.write_text(
                "Road_Name,Base_VC,WO_VC,WITH_VC\n"
                "Xifeng Rd,0.62,1.08,0.82\n"
                "Xibu Dadao,0.50,0.88,0.74\n"
                "Yanhuan Rd,0.34,0.58,0.52\n",
                encoding="utf-8",
            )
            rep = analyze_transcad_scenarios(csv_p)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["scenario_summary"]["Without"]["links_vc_gt_1_00"], 1)
            self.assertEqual(rep["scenario_summary"]["With"]["links_vc_gt_1_00"], 0)
            self.assertEqual(rep["top_5_relieved_links"][0]["link"], "Xifeng Rd")
            self.assertEqual(rep["top_5_relieved_links"][0]["los_shift"], "F->D")

    def test_12_transcad_scenario_diff_reports_missing_columns_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            csv_p = td / "bad.csv"
            csv_p.write_text("Link,Flow\nL1,500\n", encoding="utf-8")
            rep = analyze_transcad_scenarios(csv_p)
            self.assertFalse(rep["ok"])
            self.assertIn("available_columns", rep)

    # --- 5. VISSIM Native .att Extractor ---
    def test_13_vissim_att_extractor_parses_semicolon_vision_format(self) -> None:
        att_content = (
            "$VISION\n"
            "* File: HXL_Xifeng_BASE.inpx\n"
            "$NODEEVALUATION:SIMRUN;TIMEINT;VEHDELAY(ALL);QLEN;SPEED(ALL);STOPS(ALL)\n"
            "1;0-600;48.5;112.0;23.4;1.7\n"
            "1;0-600;51.5;118.0;21.6;1.9\n"
            "2;0-600;52.0;120.0;22.0;1.8\n"
            "3;0-600;49.0;114.0;22.8;1.6\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            att_p = td / "base_eval.att"
            out_csv = td / "base_kpi.csv"
            att_p.write_text(att_content, encoding="utf-8")
            rep = extract_vissim_att_to_kpi_csv(att_p, out_csv=out_csv)
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["seed_count"], 3)
            self.assertTrue(out_csv.is_file())
            with out_csv.open("r", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 3)
            self.assertAlmostEqual(float(rows[0]["avg_delay_s"]), 50.0)

    def test_14_vissim_att_extractor_rejects_malformed_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            bad = td / "broken.att"
            bad.write_text("not a vissim file\n", encoding="utf-8")
            rep = extract_vissim_att_to_kpi_csv(bad)
            self.assertFalse(rep["ok"])

    # --- 6. Synchro Anti-Placeholder Worksheet ---
    def test_15_synchro_worksheet_init_marks_unverified_and_blocks_submission(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            ws = td / "week4_turns.csv"
            init_res = init_turning_worksheet(ws)
            self.assertTrue(init_res["ok"])
            val_res = validate_worksheet_to_spec(ws, out_json=td / "spec.json")
            self.assertFalse(val_res["ok"])
            self.assertFalse((td / "spec.json").exists())

    def test_16_synchro_worksheet_accepts_verified_field_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            ws = td / "verified_turns.csv"
            out_json = td / "week4_synchro_spec.json"
            header = "int_id,name,x_m,y_m,cycle_s,offset_s,data_source,EBL,EBT,EBR,WBL,WBT,WBR,NBL,NBT,NBR,SBL,SBT,SBR\n"
            row = "101,Xifeng Rd & Yanhuan Rd,303230,3784620,120,0,FieldSurvey_20261210,120,480,95,115,460,90,180,1320,140,175,1290,135\n"
            ws.write_text(header + row, encoding="utf-8")
            val_res = validate_worksheet_to_spec(ws, out_json=out_json)
            self.assertTrue(val_res["ok"], f"Unexpected failure: {val_res}")
            self.assertTrue(out_json.is_file())
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(parsed["verified_field_data"])
            self.assertEqual(parsed["intersections"][0]["volumes"]["NBT"], 1320)

    def test_17_synchro_worksheet_blocks_negative_volume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            ws = td / "neg_turns.csv"
            header = "int_id,name,x_m,y_m,cycle_s,offset_s,data_source,EBL,EBT,EBR,WBL,WBT,WBR,NBL,NBT,NBR,SBL,SBT,SBR\n"
            row = "101,Test,303230,3784620,120,0,FieldSurvey,-5,480,95,115,460,90,180,1320,140,175,1290,135\n"
            ws.write_text(header + row, encoding="utf-8")
            val_res = validate_worksheet_to_spec(ws)
            self.assertFalse(val_res["ok"])

    def test_18_v106_kit_has_zero_restricted_terms_and_zero_placeholders(self) -> None:
        """
        Scope is the v1.06 delivery itself, not the whole repository.

        The kit shipped this test with a repo-wide `rglob("*")` and a plain
        `read_text(encoding="utf-8")`. On this machine that walks 6,798 files and
        hits 3,487 undecodable ones (every `.git/objects/*` blob), so it can only
        ever crash; its first stop was `.git/hooks/sendemail-validate.sample`,
        a Git template that ships its own placeholder comments. A repo-wide wording
        audit already exists as GUARD-HYG-002 with an explicit exclusion scope, so
        this test stays on the seven files v1.06 actually delivered.
        """
        delivered = [
            "core/pipeline_guard_bridge.py",
            "presets/catalog_runner.py",
            "presets/python/preset_arcgis_delivery_splitter.py",
            "presets/python/preset_transcad_scenario_diff.py",
            "presets/python/preset_vissim_att_extractor.py",
            "presets/python/preset_synchro_turning_template_builder.py",
            "tests/test_atsv_v106_autoloop_and_four_software.py",
        ]
        restricted = [
            chr(23436) + chr(32467),
            chr(26368) + chr(32456),
            chr(25910) + chr(23614),
            chr(32456) + chr(31295),
        ]
        todo_markers = ["//" + " TO" + "DO", "#" + " TO" + "DO"]
        for rel in delivered:
            p = KIT_ROOT / rel
            self.assertTrue(p.is_file(), f"v1.06 file missing: {rel}")
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for w in restricted:
                self.assertNotIn(w, txt, f"Restricted term in {rel}")
                self.assertNotIn(w, p.name, f"Restricted term in filename {p.name}")
            for mk in todo_markers:
                self.assertNotIn(mk, txt, f"Placeholder marker in {rel}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
