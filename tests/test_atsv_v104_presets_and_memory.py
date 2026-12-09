# -*- coding: utf-8 -*-
"""
ATSV v1.04 Real Unit Test Suite: Presets Vault (.json + .py + scaffold) & Memory Registry
Verifies all 4 traffic software presets (ArcGIS, TransCAD, VISSIM, Synchro) end-to-end
against real temp fixtures without mocking core adapter logic.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from presets.scaffold import load_manifest, list_presets, scaffold_preset
from presets.python.preset_arcgis_gate_runner import run_arcgis_spec
from presets.python.preset_transcad_gate_runner import run_transcad_spec
from presets.python.preset_vissim_batch_audit import run_vissim_spec
from presets.python.preset_synchro_utdf_pipeline import run_synchro_spec


class TestPresetsVaultAndMemorySpace(unittest.TestCase):
    def test_01_registry_and_manifest_schema_all_four_software(self) -> None:
        reg_path = KIT_ROOT / "knowledge" / "registry.json"
        self.assertTrue(reg_path.is_file(), "knowledge/registry.json missing")
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
        self.assertIn("memory_spaces", registry)
        self.assertIn("preset_vault", registry)
        self.assertIn("four_software_matrix", registry)
        for sw in ("arcgis", "transcad", "vissim", "synchro"):
            self.assertIn(sw, registry["four_software_matrix"])

        manifest = load_manifest(KIT_ROOT)
        rows = list_presets(KIT_ROOT)
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertEqual(row["json_exists"], "True", f"Missing JSON for {row['software']}")
            self.assertEqual(row["py_exists"], "True", f"Missing PY for {row['software']}")
        self.assertEqual(manifest["vault_version"], "1.04")

    def test_02_scaffold_instantiates_all_four_software(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for sw in ("arcgis", "transcad", "vissim", "synchro"):
                out_dir = Path(tmp) / f"proj_{sw}"
                res = scaffold_preset(software=sw, out_dir=out_dir, root=KIT_ROOT)
                self.assertTrue(res["ok"])
                self.assertTrue(Path(res["spec_path"]).is_file())
                self.assertTrue(Path(res["runner_path"]).is_file())
                self.assertNotIn(".template", Path(res["spec_path"]).name)
                parsed = json.loads(Path(res["spec_path"]).read_text(encoding="utf-8"))
                self.assertIn("software", parsed)

    def test_03_arcgis_preset_runner_passes_valid_utm49n_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            shp_dir = td / "gis_utm49n"
            shp_dir.mkdir()
            (shp_dir / "roads.shp").write_bytes(b"shp")
            (shp_dir / "roads.prj").write_text(
                'PROJCS["WGS_1984_UTM_Zone_49N",GEOGCS["GCS_WGS_1984"]]',
                encoding="utf-8",
            )
            img_path = td / "fig_01.png"
            im = Image.new("RGB", (900, 600), (245, 245, 245))
            draw = ImageDraw.Draw(im)
            draw.rectangle([80, 80, 420, 480], fill=(30, 80, 160))
            draw.line([50, 500, 850, 100], fill=(200, 40, 40), width=12)
            im.save(img_path)

            spec_path = td / "arcgis_task_spec.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "software": "ArcGIS",
                        "require_utm49n_on_all_shps": True,
                        "shp_dir": str(shp_dir),
                        "export_images": [str(img_path)],
                        "quality_gate": {"min_width_px": 800, "min_gray_stddev": 2.0},
                    }
                ),
                encoding="utf-8",
            )
            rep = run_arcgis_spec(spec_path)
            self.assertTrue(rep["ok"], f"ArcGIS runner failed: {rep}")
            self.assertTrue(rep["input_gate"]["ok"])
            self.assertTrue(rep["output_gate"]["ok"])

    def test_04_transcad_preset_runner_detects_b08_and_passes_utm49n(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            model_dir = td / "0662-TransCAD-model"
            model_dir.mkdir()
            for fname in (
                "Roads.dbd",
                "Area.dbd",
                "base-year-volume.dvw",
                "target-year-WITHOUT.dvw",
                "target-year-WITH.dvw",
            ):
                (model_dir / fname).write_bytes(b"VALID_NONEMPTY_PAYLOAD")

            # Case A: B08 non-projected map fails input gate cleanly
            (model_dir / "0662Map.map").write_bytes(
                b"HEADER tcnoproj eqc(0, 0) TRAILER"
            )
            charts_dir = td / "charts"
            charts_dir.mkdir()
            for i in range(12):
                (charts_dir / f"chart_{i:02d}.png").write_bytes(b"PNGDATA")

            spec_path = td / "transcad_4step_spec.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "software": "TransCAD",
                        "model_dir": str(model_dir),
                        "charts_dir": str(charts_dir),
                        "min_charts": 12,
                        "check_map_projection_utm49n": True,
                    }
                ),
                encoding="utf-8",
            )
            bad_rep = run_transcad_spec(spec_path)
            self.assertFalse(bad_rep["ok"])
            self.assertTrue(any("UTM" in e or "tcnoproj" in e for e in bad_rep["errors"]))

            # Case B: Properly projected UTM Zone 49N map passes both gates
            (model_dir / "0662Map.map").write_bytes(
                b"HEADER utm zone=49 lon_0=111 EPSG:32649 TRAILER"
            )
            good_rep = run_transcad_spec(spec_path)
            self.assertTrue(good_rep["ok"], f"TransCAD runner failed: {good_rep}")

    def test_05_vissim_preset_runner_enforces_equal_demand_and_600s(self) -> None:
        inpx_tpl = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<network>\n"
            '  <simulation simPeriod="{period}" numRuns="3" />\n'
            "  <vehicleInputs>\n"
            '    <vehicleInput no="1"><timeIntVehVols>'
            '<timeIntervalVehVolume volume="{vol}" />'
            "</timeIntVehVols></vehicleInput>\n"
            "  </vehicleInputs>\n"
            "</network>\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            base_f = td / "BASE.inpx"
            opt_f = td / "OPT.inpx"
            sub_dir = td / "submit"
            sub_dir.mkdir()
            (sub_dir / "BASE.inpx").write_text("ok", encoding="utf-8")

            base_f.write_text(inpx_tpl.format(period="600", vol="3600"), encoding="utf-8")
            opt_f.write_text(inpx_tpl.format(period="600", vol="3600"), encoding="utf-8")

            spec_path = td / "vissim_eqdemand_spec.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "software": "VISSIM",
                        "base_inpx": str(base_f),
                        "opt_inpx": str(opt_f),
                        "submission_dir_or_zip": str(sub_dir),
                    }
                ),
                encoding="utf-8",
            )
            rep = run_vissim_spec(spec_path)
            self.assertTrue(rep["ok"], f"VISSIM runner failed: {rep}")
            self.assertAlmostEqual(rep["input_gate"]["equal_demand_veh_h"], 3600.0)
            self.assertAlmostEqual(rep["input_gate"]["base"]["total_demand_veh_h"], 3600.0)
            self.assertAlmostEqual(rep["input_gate"]["opt"]["total_demand_veh_h"], 3600.0)

    def test_06_synchro_preset_runner_generates_five_utdf_csvs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            scaf = scaffold_preset(software="synchro", out_dir=td, root=KIT_ROOT)
            rep = run_synchro_spec(scaf["spec_path"])
            self.assertTrue(rep["ok"], f"Synchro runner failed: {rep}")
            utdf_dir = Path(rep["utdf_out_dir"])
            for fname in ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV"):
                fpath = utdf_dir / fname
                self.assertTrue(fpath.is_file(), f"Missing {fname}")
                self.assertGreater(fpath.stat().st_size, 0, f"Empty {fname}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
