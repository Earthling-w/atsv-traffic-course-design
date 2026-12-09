# -*- coding: utf-8 -*-
"""
tests/test_atsv_v103_four_software.py
Real, non-mocked unittest suite covering ALL 4 traffic software adapters
(ArcGIS 10.8, TransCAD 6.0, VISSIM 2026 Student, Synchro 11) + Self-Learning Auto-Reflection Hook.
"""
import os
import sys
import json
import shutil
import tempfile
import unittest
import zipfile
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from adapters import (
    AdapterGateError,
    ArcGISAdapter,
    TransCADAdapter,
    verify_map_utm49n_projection,
    VISSIMAdapter,
    audit_vissim_inpx_pair,
    SynchroAdapter,
    generate_utdf_bundle,
)
from core import auto_reflection_hook as ARH

class TestFourSoftwareAdaptersAndSelfLearning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="atsv_v103_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # 1. ArcGIS Adapter: .prj/UTM49N + non-blank image gate
    def test_arcgis_prj_utm49n_and_black_frame_gate(self):
        gis_dir = os.path.join(self.tmp, "gis")
        os.makedirs(gis_dir)
        with open(os.path.join(gis_dir, "roads.shp"), "wb") as f:
            f.write(b"SHP")
        with open(os.path.join(gis_dir, "roads.prj"), "w") as f:
            f.write('PROJCS["WGS_1984_UTM_Zone_49N",AUTHORITY["EPSG","32649"]]')

        ad = ArcGISAdapter()
        self.assertTrue(ad.validate_inputs(gis_dir)["ok"])

        # Solid black image must be rejected (B03 black-frame protection)
        black_png = os.path.join(self.tmp, "black.png")
        Image.new("RGB", (1000, 800), (0, 0, 0)).save(black_png)
        with self.assertRaises(AdapterGateError) as cm:
            ad.verify_outputs([black_png])
        self.assertEqual(cm.exception.code, "ATSV-A203")

    # 2. TransCAD Adapter: B08 binary .map projection token gate
    def test_transcad_b08_map_projection_token_gate(self):
        bad_map = os.path.join(self.tmp, "bad_0662Map.map")
        with open(bad_map, "wb") as f:
            f.write(b"\x000662Mapf\x00>tcnoproj\x00proj=eqc lon_0=0 lat_0=0\x00")
        res_bad = verify_map_utm49n_projection(bad_map)
        self.assertFalse(res_bad["ok"])
        self.assertTrue(res_bad["has_tcnoproj"])

        good_map = os.path.join(self.tmp, "good_0662Map.map")
        with open(good_map, "wb") as f:
            f.write(b"\x000662Mapf\x00proj=utm zone=49 lon_0=111 datum=WGS84\x00")
        res_good = verify_map_utm49n_projection(good_map)
        self.assertTrue(res_good["ok"])

    # 3. VISSIM 2026 Student Adapter: 600s limit + equal-demand 3600=3600 + forbidden .mer
    def test_vissim_inpx_student_limit_equal_demand_and_mer_gate(self):
        def _write_inpx(fname, sim_sec, v1, v2):
            p = os.path.join(self.tmp, fname)
            xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<network>
  <simulation simPeriod="{sim_sec}" numRuns="3"/>
  <vehicleInputs>
    <vehicleInput no="1"><timeIntVehVols><timeIntervalVehVolume volume="{v1}"/></timeIntVehVols></vehicleInput>
    <vehicleInput no="2"><timeIntVehVols><timeIntervalVehVolume volume="{v2}"/></timeIntVehVols></vehicleInput>
  </vehicleInputs>
</network>"""
            with open(p, "w", encoding="utf-8") as f:
                f.write(xml)
            return p

        b_ok = _write_inpx("base.inpx", 600, 2000, 1600)
        o_ok = _write_inpx("opt.inpx", 600, 1800, 1800)
        res = audit_vissim_inpx_pair(b_ok, o_ok)
        self.assertTrue(res["ok"])
        self.assertEqual(res["equal_demand_veh_h"], 3600.0)

        # Unequal demand must FAIL
        o_mismatch = _write_inpx("opt_bad.inpx", 600, 1800, 1500)
        with self.assertRaises(AdapterGateError) as cm1:
            audit_vissim_inpx_pair(b_ok, o_mismatch)
        self.assertEqual(cm1.exception.code, "ATSV-V104")

        # Over 600s student limit must FAIL
        o_long = _write_inpx("opt_long.inpx", 900, 1800, 1800)
        with self.assertRaises(AdapterGateError) as cm2:
            audit_vissim_inpx_pair(b_ok, o_long)
        self.assertEqual(cm2.exception.code, "ATSV-V103")

        # Forbidden .mer in submission must FAIL
        sub_dir = os.path.join(self.tmp, "vissim_sub")
        os.makedirs(sub_dir)
        shutil.copy2(b_ok, os.path.join(sub_dir, "0662-DemoStudent-Base.inpx"))
        with open(os.path.join(sub_dir, "temp.mer"), "w") as f:
            f.write("raw")
        with self.assertRaises(AdapterGateError) as cm3:
            VISSIMAdapter().verify_outputs(sub_dir)
        self.assertEqual(cm3.exception.code, "ATSV-V202")

    # 4. Synchro 11 Adapter: UTDF 5-file generation + forbidden .hst gate
    def test_synchro_utdf_generation_and_hst_gate(self):
        intersections = [
            {
                "int_id": 101,
                "name": "Xifeng Rd & Xibu Dadao",
                "x_m": 303237, "y_m": 3784174, "cycle_s": 120,
                "lanes": {"EBL": 1, "EBT": 3, "EBR": 1, "NBL": 1, "NBT": 3, "NBR": 1},
                "volumes": {"EBL": 180, "EBT": 1120, "EBR": 140, "NBL": 210, "NBT": 1450, "NBR": 160},
                "splits": {"P2": 48, "P4": 34, "P6": 48, "P8": 34},
            }
        ]
        utdf_dir = os.path.join(self.tmp, "utdf_out")
        res = generate_utdf_bundle(intersections, utdf_dir)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["files"]), 5)
        for req in ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV"):
            self.assertTrue(os.path.isfile(os.path.join(utdf_dir, req)))

        # Forbidden .hst must FAIL
        syn_dir = os.path.join(self.tmp, "syn_sub")
        os.makedirs(syn_dir)
        with open(os.path.join(syn_dir, "0662-DemoStudent-Base.syn"), "w") as f:
            f.write("SYN")
        with open(os.path.join(syn_dir, "history.hst"), "w") as f:
            f.write("HST")
        with self.assertRaises(AdapterGateError) as cm:
            SynchroAdapter().verify_outputs(syn_dir)
        self.assertEqual(cm.exception.code, "ATSV-S203")

    # 5. Self-Learning Auto-Reflection Hook: capture failure -> deduplicate -> promote -> render MD
    def test_auto_reflection_capture_and_promote_cycle(self):
        pdb = os.path.join(self.tmp, "pending_lessons.json")
        kdb = os.path.join(self.tmp, "known_pitfalls.json")
        md_out = os.path.join(self.tmp, "KNOWN_PITFALLS.md")

        d1 = ARH.capture_failure_draft(pdb, "TransCAD", "validate_inputs", "ATSV-T104", "tcnoproj detected")
        d2 = ARH.capture_failure_draft(pdb, "TransCAD", "validate_inputs", "ATSV-T104", "tcnoproj detected")
        self.assertEqual(d1["draft_id"], d2["draft_id"])
        self.assertEqual(d2["occurrences"], 2)

        lesson = ARH.promote_draft_to_kb(
            pdb, kdb, d1["draft_id"],
            title="0662Map.map 缺失 UTM 49N 投影声明",
            reasoning="扫描 .map 二进制可读串发现 tcnoproj + eqc(0,0)",
            root_cause="TransCAD 首次建图未指定投影",
            verified_fix="在 Map->Properties->Projection 显式设为 WGS 1984 UTM Zone 49N (lon_0=111)",
            md_out=md_out,
        )
        self.assertEqual(lesson["id"], "PIT-001")
        self.assertEqual(lesson["hit_count"], 2)
        self.assertTrue(os.path.isfile(md_out))
        with open(md_out, "r", encoding="utf-8") as f:
            self.assertIn("PIT-001", f.read())

if __name__ == "__main__":
    unittest.main()
