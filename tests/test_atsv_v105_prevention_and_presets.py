# -*- coding: utf-8 -*-
"""
tests/test_atsv_v105_prevention_and_presets.py (Python 3.8+)
ATSV v1.05 Comprehensive Real End-to-End Test Suite (22 tests, zero mocks on core logic).

Verifies:
1. Active Prevention Guard (core/prevention_guard.py) across ALL 4 software platforms
   (ArcGIS, TransCAD, VISSIM, Synchro) + DOCX + CMD + Hygiene (both PASS & BLOCK cases).
2. Atomic `prevented_count` persistence when repeat mistakes are intercepted.
3. `synthesize_rule_from_pitfall()` auto-promotion & deduplication.
4. All 6 new v1.05 executable Python preset runners against real temp fixtures.
5. Self-Learning Telemetry Feedback Report generator (JSON + Markdown).
6. Registry v1.05, manifest_v105, all 6 new JSON templates, and 4 software prompts.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.prevention_guard import (
    load_prevention_rules,
    run_prevention_guard,
    synthesize_rule_from_pitfall,
)
from knowledge.learning_feedback_report import build_learning_feedback
from presets.python.preset_arcgis_layer_audit import audit_arcgis_layers
from presets.python.preset_chd_report_preflight import preflight_chd_report
from presets.python.preset_synchro_los_parser import audit_synchro_bundle_and_los
from presets.python.preset_transcad_od_balance_audit import audit_transcad_od_and_vc
from presets.python.preset_vissim_kpi_comparator import compare_vissim_scenarios

RULES_SRC = KIT_ROOT / "knowledge" / "prevention_rules.json"


def _make_sample_image(path: Path, blank: bool = False, size=(900, 600)) -> None:
    im = Image.new("RGB", size, (0, 0, 0) if blank else (245, 245, 245))
    if not blank:
        draw = ImageDraw.Draw(im)
        draw.rectangle([60, 60, 420, 460], fill=(25, 75, 165))
        draw.line([40, 520, 860, 90], fill=(210, 45, 45), width=10)
    im.save(path)


def _make_minimal_docx(path: Path, backslash_entry: bool = False, body_text: str = "Clean report body") -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", f"<w:document><w:body><w:p>{body_text}</w:p></w:body></w:document>")
        zf.writestr("word/media/image1.png", b"PNGDATA")
    if backslash_entry:
        # ZipInfo.__init__ rewrites os.sep to "/", so writestr("word\\document.xml")
        # silently produces a clean entry on Windows and the negative case becomes
        # vacuous. Patch the stored name bytes instead: both names are 17 bytes, so
        # every local-header and central-directory offset stays valid.
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b"word/document.xml", b"word\\document.xml"))


class TestAtsvV105PreventionAndPresets(unittest.TestCase):
    def _copy_rules(self, td: Path) -> Path:
        dst = td / "prevention_rules.json"
        shutil.copy2(RULES_SRC, dst)
        return dst

    # --- 1. Schema & Vault Integrity ---
    def test_01_prevention_rules_has_16_rules_covering_all_four_software(self) -> None:
        db = load_prevention_rules(RULES_SRC)
        self.assertGreaterEqual(len(db["rules"]), 16)
        sws = {r["software"] for r in db["rules"]}
        for req in ("arcgis", "transcad", "vissim", "synchro", "docx", "cmd", "hygiene"):
            self.assertIn(req, sws)

    def test_02_registry_and_manifest_v105_valid_json_and_all_new_files_exist(self) -> None:
        reg = json.loads((KIT_ROOT / "knowledge" / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(reg["registry_version"], "1.05")
        self.assertIn("active_prevention_rules", reg["memory_spaces"])
        manifest = json.loads((KIT_ROOT / "presets" / "manifest_v105.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["vault_version"], "1.05")
        for sw in ("arcgis", "transcad", "vissim", "synchro"):
            self.assertIn(sw, manifest["software_presets"])
            for rel in manifest["software_presets"][sw]["prompt_templates"]:
                self.assertTrue((KIT_ROOT / rel).is_file(), f"Missing prompt: {rel}")

    def test_03_all_six_new_json_templates_are_valid_json(self) -> None:
        templates = [
            "arcgis_cartography_300dpi.template.json",
            "transcad_bpr_assignment.template.json",
            "vissim_multi_seed_eval.template.json",
            "synchro_signal_timing_opt.template.json",
            "chd_report_blueprint.template.json",
            "submission_pack_manifest.template.json",
        ]
        for fn in templates:
            p = KIT_ROOT / "presets" / "json" / fn
            self.assertTrue(p.is_file(), f"Missing template {fn}")
            parsed = json.loads(p.read_text(encoding="utf-8"))
            self.assertIsInstance(parsed, dict)

    # --- 2. Active Prevention Guard: ArcGIS ---
    def test_04_guard_arcgis_blocks_missing_prj_and_sidecars_and_blank_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "roads.shp").write_bytes(b"SHP")
            _make_sample_image(td / "black.png", blank=True)
            rep = run_prevention_guard(rules, software="arcgis", target=td, record_hits=True)
            self.assertFalse(rep["ok"])
            blocked_ids = {r["rule_id"] for r in rep["blocked"]}
            self.assertIn("GUARD-ARC-001", blocked_ids)
            self.assertIn("GUARD-ARC-002", blocked_ids)
            self.assertIn("GUARD-ARC-003", blocked_ids)
            # Verify atomic prevented_count increment persisted on disk
            reloaded = load_prevention_rules(rules)
            counts = {r["rule_id"]: r["prevented_count"] for r in reloaded["rules"]}
            self.assertEqual(counts["GUARD-ARC-001"], 1)
            self.assertEqual(counts["GUARD-ARC-003"], 1)

    def test_05_guard_arcgis_passes_valid_utm49n_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "roads.shp").write_bytes(b"SHP")
            (td / "roads.dbf").write_bytes(b"DBF")
            (td / "roads.shx").write_bytes(b"SHX")
            (td / "roads.prj").write_text('PROJCS["WGS_1984_UTM_Zone_49N"]', encoding="utf-8")
            _make_sample_image(td / "chart.png", blank=False)
            rep = run_prevention_guard(rules, software="arcgis", target=td)
            self.assertTrue(rep["ok"], f"Unexpected failure: {rep}")
            self.assertEqual(rep["summary"]["passed"], 3)

    # --- 3. Active Prevention Guard: TransCAD ---
    def test_06_guard_transcad_blocks_b08_tcnoproj_and_warns_lok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "0662Map.map").write_bytes(b"HEADER tcnoproj eqc(0, 0) END")
            (td / "Roads.lok").write_bytes(b"LOCK")
            rep = run_prevention_guard(rules, software="transcad", target=td, record_hits=True)
            self.assertFalse(rep["ok"])
            self.assertEqual([r["rule_id"] for r in rep["blocked"]], ["GUARD-TC-001"])
            self.assertEqual([r["rule_id"] for r in rep["warnings"]], ["GUARD-TC-002"])

    def test_07_guard_transcad_blocks_negative_od_csv_and_passes_clean_utm49n(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "0662Map.map").write_bytes(b"HEADER utm zone=49 lon_0=111 END")
            (td / "od_bad.csv").write_text("Z,1,2\n1,0,-5\n2,10,0\n", encoding="utf-8")
            rep_bad = run_prevention_guard(rules, software="transcad", target=td)
            self.assertFalse(rep_bad["ok"])
            self.assertIn("GUARD-TC-003", {r["rule_id"] for r in rep_bad["blocked"]})

            (td / "od_bad.csv").write_text("Z,1,2\n1,0,12\n2,10,0\n", encoding="utf-8")
            rep_ok = run_prevention_guard(rules, software="transcad", target=td)
            self.assertTrue(rep_ok["ok"], f"Unexpected failure: {rep_ok}")

    # --- 4. Active Prevention Guard: VISSIM ---
    def test_08_guard_vissim_blocks_over_600s_unequal_demand_and_mer(self) -> None:
        inpx_tpl = (
            '<?xml version="1.0"?><network><simulation simPeriod="{p}" numRuns="3"/>'
            '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>'
            '<timeIntervalVehVolume volume="{v}"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            b = td / "BASE.inpx"
            o = td / "OPT.inpx"
            b.write_text(inpx_tpl.format(p="900", v="3600"), encoding="utf-8")
            o.write_text(inpx_tpl.format(p="600", v="3200"), encoding="utf-8")
            (td / "run1.mer").write_text("RAW", encoding="utf-8")
            rep = run_prevention_guard(rules, software="vissim", target=td, base_inpx=b, opt_inpx=o)
            self.assertFalse(rep["ok"])
            blocked_ids = {r["rule_id"] for r in rep["blocked"]}
            self.assertEqual(blocked_ids, {"GUARD-VIS-001", "GUARD-VIS-002", "GUARD-VIS-003"})

    def test_09_guard_vissim_passes_600s_equal_demand_zero_mer(self) -> None:
        inpx_tpl = (
            '<?xml version="1.0"?><network><simulation simPeriod="600" numRuns="3"/>'
            '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>'
            '<timeIntervalVehVolume volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            b = td / "BASE.inpx"
            o = td / "OPT.inpx"
            b.write_text(inpx_tpl, encoding="utf-8")
            o.write_text(inpx_tpl, encoding="utf-8")
            rep = run_prevention_guard(rules, software="vissim", target=td, base_inpx=b, opt_inpx=o)
            self.assertTrue(rep["ok"], f"Unexpected failure: {rep}")

    # --- 5. Active Prevention Guard: Synchro ---
    def test_10_guard_synchro_blocks_hst_and_incomplete_utdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            (td / "corridor.hst").write_text("HST", encoding="utf-8")
            (td / "LAYOUT.CSV").write_text("[Layout]\nINTID,X,Y\n101,1,2\n", encoding="utf-8")
            rep = run_prevention_guard(rules, software="synchro", target=td)
            self.assertFalse(rep["ok"])
            self.assertEqual({r["rule_id"] for r in rep["blocked"]}, {"GUARD-SYN-001", "GUARD-SYN-002"})

    def test_11_guard_synchro_passes_complete_five_utdf_zero_hst(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            for fn in ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV"):
                (td / fn).write_text("[Sec]\nA,B\n1,2\n", encoding="utf-8")
            rep = run_prevention_guard(rules, software="synchro", target=td)
            self.assertTrue(rep["ok"], f"Unexpected failure: {rep}")

    # --- 6. Active Prevention Guard: DOCX / CMD / Hygiene ---
    def test_12_guard_docx_blocks_backslash_ooxml_and_passes_posix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            bad_doc = td / "bad.docx"
            _make_minimal_docx(bad_doc, backslash_entry=True)
            rep_bad = run_prevention_guard(rules, software="docx", target=bad_doc)
            self.assertFalse(rep_bad["ok"])
            self.assertIn("GUARD-DOC-001", {r["rule_id"] for r in rep_bad["blocked"]})

            good_doc = td / "good.docx"
            _make_minimal_docx(good_doc, backslash_entry=False)
            rep_ok = run_prevention_guard(rules, software="docx", target=good_doc)
            self.assertTrue(rep_ok["ok"])

    def test_13_guard_cmd_blocks_non_ascii_bat_pit019(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            bad_cmd = td / "bad_git.cmd"
            bad_cmd.write_text("@echo off\nfor %%P in (README_中文.md) do echo %%P\n", encoding="utf-8")
            rep = run_prevention_guard(rules, software="cmd", target=bad_cmd)
            self.assertFalse(rep["ok"])
            self.assertEqual([r["rule_id"] for r in rep["blocked"]], ["GUARD-CMD-001"])

    def test_14_guard_hygiene_blocks_todo_and_restricted_terms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            bad_py = td / "sample.py"
            restricted_word = chr(23436) + chr(32467)
            bad_py.write_text(f"# TO" f"DO fix me\nx = '{restricted_word}'\n", encoding="utf-8")
            rep = run_prevention_guard(rules, software="hygiene", target=bad_py)
            self.assertFalse(rep["ok"])
            self.assertEqual({r["rule_id"] for r in rep["blocked"]}, {"GUARD-HYG-001", "GUARD-HYG-002"})

    # --- 7. Auto-Rule Synthesis ---
    def test_15_synthesize_rule_from_pitfall_creates_and_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            rules = self._copy_rules(td)
            res1 = synthesize_rule_from_pitfall(
                rules,
                pitfall_id="PIT-099",
                software="arcgis",
                title="Synthetic test rule",
                check_type="arcgis_shp_utm49n",
                remediation="Reproject",
            )
            self.assertTrue(res1["created"])
            res2 = synthesize_rule_from_pitfall(
                rules,
                pitfall_id="PIT-099",
                software="arcgis",
                title="Synthetic test rule",
                check_type="arcgis_shp_utm49n",
                remediation="Reproject",
            )
            self.assertFalse(res2["created"])
            self.assertEqual(res1["rule"]["rule_id"], res2["rule"]["rule_id"])

    # --- 8. Six New Python Preset Runners End-to-End ---
    def test_16_preset_arcgis_layer_audit_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            sdir = td / "gis"
            fdir = td / "figs"
            sdir.mkdir()
            fdir.mkdir()
            (sdir / "taz.shp").write_bytes(b"SHP")
            (sdir / "taz.dbf").write_bytes(b"DBF")
            (sdir / "taz.shx").write_bytes(b"SHX")
            (sdir / "taz.prj").write_text('PROJCS["WGS_1984_UTM_Zone_49N"]', encoding="utf-8")
            _make_sample_image(fdir / "map01.png", blank=False)
            rep = audit_arcgis_layers(sdir, figures_dir=fdir)
            self.assertTrue(rep["ok"], f"ArcGIS audit failed: {rep}")
            self.assertEqual(rep["shapefile_count"], 1)
            self.assertEqual(rep["figure_count"], 1)

    def test_17_preset_transcad_od_balance_audit_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            od = td / "od_base.csv"
            od.write_text("Zone,1,2,3\n1,0,120,80\n2,110,0,90\n3,90,80,0\n", encoding="utf-8")
            vc = td / "link_vc.csv"
            vc.write_text("Link,vc\nL1,0.42\nL2,0.88\nL3,1.08\n", encoding="utf-8")
            rep = audit_transcad_od_and_vc(od, link_vc_csv=vc)
            self.assertTrue(rep["ok"], f"TransCAD OD audit failed: {rep}")
            self.assertEqual(rep["total_productions"], 570.0)
            self.assertEqual(rep["total_attractions"], 570.0)
            self.assertEqual(rep["link_vc_summary"]["los_distribution"], {"B": 1, "D": 1, "F": 1})

    def test_18_preset_vissim_kpi_comparator_end_to_end(self) -> None:
        inpx_tpl = (
            '<?xml version="1.0"?><network><simulation simPeriod="600" numRuns="3"/>'
            '<vehicleInputs><vehicleInput no="1"><timeIntVehVols>'
            '<timeIntervalVehVolume volume="3600"/></timeIntVehVols></vehicleInput></vehicleInputs></network>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            b = td / "BASE.inpx"
            o = td / "OPT.inpx"
            b.write_text(inpx_tpl, encoding="utf-8")
            o.write_text(inpx_tpl, encoding="utf-8")
            bk = td / "base_kpi.csv"
            ok = td / "opt_kpi.csv"
            bk.write_text("seed,avg_delay_s,avg_queue_m,avg_speed_kmh,stops_per_veh\n1,50,120,22,1.8\n2,54,124,20,2.0\n", encoding="utf-8")
            ok.write_text("seed,avg_delay_s,avg_queue_m,avg_speed_kmh,stops_per_veh\n1,36,80,29,1.2\n2,38,84,27,1.4\n", encoding="utf-8")
            rep = compare_vissim_scenarios(b, o, base_kpi_csv=bk, opt_kpi_csv=ok)
            self.assertTrue(rep["ok"], f"VISSIM comparator failed: {rep}")
            self.assertEqual(rep["equal_demand_veh_h"], 3600.0)
            delay_row = next(r for r in rep["kpi_comparison"] if r["metric"] == "avg_delay_s")
            self.assertLess(delay_row["change_pct"], 0.0)

    def test_19_preset_synchro_los_parser_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            utdf = td / "utdf"
            utdf.mkdir()
            for fn in ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV"):
                (utdf / fn).write_text("[Sec]\nA,B\n101,2\n", encoding="utf-8")
            br = td / "base.txt"
            orr = td / "opt.txt"
            br.write_text("Cycle Length: 120\nHCM Control Delay: 62.5\nHCM Level of Service: E\nv/c: 0.96\n", encoding="utf-8")
            orr.write_text("Cycle Length: 110\nHCM Control Delay: 31.0\nHCM Level of Service: C\nv/c: 0.78\n", encoding="utf-8")
            rep = audit_synchro_bundle_and_los(utdf_dir=utdf, base_report=br, opt_report=orr)
            self.assertTrue(rep["ok"], f"Synchro parser failed: {rep}")
            self.assertEqual(rep["los_comparison"]["baseline"]["hcm_los"], "E")
            self.assertEqual(rep["los_comparison"]["optimized"]["hcm_los"], "C")
            self.assertAlmostEqual(rep["los_comparison"]["delay_reduction_pct"], 50.4)

    def test_20_preset_chd_report_preflight_checks_media_count_and_posix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            doc = td / "report.docx"
            _make_minimal_docx(doc, backslash_entry=False)
            fdir = td / "figs"
            fdir.mkdir()
            (fdir / "fig1.png").write_bytes(b"PNG")
            rep = preflight_chd_report(doc, figures_dir=fdir)
            self.assertTrue(rep["ok"], f"Report preflight failed: {rep}")
            # Add a second figure to trigger mismatch detection
            (fdir / "fig2.png").write_bytes(b"PNG")
            rep_bad = preflight_chd_report(doc, figures_dir=fdir)
            self.assertFalse(rep_bad["ok"])

    # --- 9. Self-Learning Telemetry Report ---
    def test_21_learning_feedback_report_generates_json_and_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            out_md = td / "feedback.md"
            out_json = td / "feedback.json"
            rep = build_learning_feedback(KIT_ROOT, out_md=out_md, out_json=out_json)
            self.assertTrue(out_md.is_file())
            self.assertTrue(out_json.is_file())
            self.assertGreaterEqual(rep["prevention_summary"]["active_rules_count"], 16)
            for sw in ("arcgis", "transcad", "vissim", "synchro"):
                self.assertGreaterEqual(rep["four_software_coverage"][sw]["active_prevention_rules"], 2)

    def test_22_self_hygiene_scan_on_entire_v105_kit(self) -> None:
        rep = run_prevention_guard(RULES_SRC, software="hygiene", target=KIT_ROOT)
        self.assertTrue(rep["ok"], f"v1.05 kit self-hygiene failed: {rep['blocked']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
