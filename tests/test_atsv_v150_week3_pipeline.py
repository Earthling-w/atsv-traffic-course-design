# -*- coding: utf-8 -*-
"""ATSV v1.50 end-to-end artifact checks: 1-to-1 model, 5/5 gate, paired report pages, week-2 fix."""

import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import fitz

from scripts.vissim_1to1_cad_aligned_v150 import AFTER_LANES_BY_LINK
from scripts.vissim_zero_overlap_builder_v147 import check_vissim_link_overlap
from scripts.week3_signal_v150 import validate_references

ROOT = Path(__file__).resolve().parents[1]
W3 = ROOT / "output" / "week3_vissim_v150"
W2 = ROOT / "output" / "week2_rework_v150"


class TestATSVv150Pipeline(unittest.TestCase):
    def test_01_after_inpx_is_1to1_cad_aligned_and_zero_overlap(self):
        inpx = W3 / "0662-DemoStudent-After.inpx"
        root = ET.parse(str(inpx)).getroot()
        lanes = {lk.get("no"): len(lk.findall("./lanes/lane"))
                 for lk in root.findall("./links/link") if lk.find("fromLinkEndPt") is None}
        for lno, n in AFTER_LANES_BY_LINK.items():
            self.assertEqual(lanes[lno], n, "link %s lanes" % lno)
        self.assertEqual(len(lanes), 23)
        self.assertEqual(sum(1 for lk in root.findall("./links/link") if lk.find("fromLinkEndPt") is not None), 17)
        self.assertEqual(len(root.findall("./signalHeads/signalHead")), 36)
        self.assertEqual(len(root.findall("./queueCounters/queueCounter")), 8)
        self.assertEqual(check_vissim_link_overlap(inpx)["gate_status"], "OVERLAP_PASS_ZERO")
        self.assertEqual(validate_references(inpx)["gate_status"], "REFERENCE_ALIGNMENT_PASS")
        # identical signal plan and demand between Before and After
        broot = ET.parse(str(W3 / "0662-DemoStudent-Before.inpx")).getroot()

        def sig(r):
            return [(sc.get("cycTm"), [(sg.get("no"), sg.get("endRed"), sg.get("endGreen"), sg.get("amber"))
                                       for sg in sc.findall(".//signalGroup") if sg.get("no") in ("1", "2")])
                    for sc in r.findall("./signalControllers/signalController")]

        def dem(r):
            return [(vi.get("link"), [tv.get("volume") for tv in vi.findall(".//timeIntervalVehVolume")])
                    for vi in r.findall("./vehicleInputs/vehicleInput")]

        self.assertEqual(sig(root), sig(broot))
        self.assertEqual(dem(root), dem(broot))
        self.assertAlmostEqual(sum(float(v[0]) for _, v in dem(root)), 6080.0, places=2)
        self.assertTrue(all(sc[0] == "120" for sc in sig(root)))

    def test_02_real_vissim_run_passes_network_and_all5_facility_gates(self):
        m = json.loads((W3 / "ATSV_v150_Week3_RealVissim_Manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["fresh_sim_gate"]["gate_status"], "FRESH_SIM_VERIFIED")
        self.assertEqual(m["improvement_gate"]["gate_status"], "IMPROVEMENT_VERIFIED")
        self.assertEqual(m["all5_gate"]["gate_status"], "ALL_5_FACILITIES_IMPROVED")
        self.assertEqual(m["all5_gate"]["failure_count"], 0)
        for fid in ("F01", "F02", "F03", "F04", "F05"):
            b = m["per_facility_kpis"]["Before"][fid]
            a = m["per_facility_kpis"]["After"][fid]
            self.assertLess(a["avg_delay_s"], b["avg_delay_s"], "%s delay" % fid)
            self.assertLess(a["avg_queue_m"], b["avg_queue_m"], "%s queue" % fid)
        for scen in ("Before", "After"):
            self.assertTrue((W3 / ("real_f5_%s.png" % scen)).exists())
            self.assertGreater((W3 / ("real_f5_%s.png" % scen)).stat().st_size, 20000)

    def test_03_cad_self_consistent_and_paired_report_pages(self):
        rep = json.loads((W3 / "ATSV_v150_Week3_Report_Manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["gate"], "WEEK3_REPORT_GATE_PASS")
        self.assertEqual(rep["report_audit"]["drawing_kpi_sync_gate"]["gate_status"], "DRAWING_KPI_SYNC_PASS")
        self.assertEqual(rep["report_audit"]["cad_text_self_consistency_gate"]["gate_status"],
                         "CAD_TEXT_SELF_CONSISTENT_PASS")
        self.assertEqual(rep["report_audit"]["academic_cleanliness"]["gate_status"], "ACADEMIC_CLEAN_PASS")
        self.assertEqual(rep["zip_checks"]["vissim"]["entries"], 3)
        self.assertEqual(rep["zip_checks"]["vissim"]["mer_count"], 0)
        self.assertEqual(rep["zip_checks"]["drawings"]["entries"], 22)
        # each facility Before + After on ONE dedicated page
        doc = fitz.open(str(W3 / "ATSV_v150_Week3_Design_Report.pdf"))
        self.assertEqual(doc.page_count, 11)
        for pno in range(4, 9):
            self.assertEqual(len(doc[pno].get_images(full=True)), 2, "page %d should hold Before+After" % (pno + 1))
        f03_txt = doc[6].get_text()
        self.assertIn("F03 - Before Design Drawing", f03_txt)
        self.assertIn("F03 - After Design Drawing", f03_txt)
        # no sparse tail page (old page 12 had only 5 bullet lines)
        self.assertGreater(len(doc[10].get_text().strip()), 1500)

    def test_04_week2_report_typo_fixed_5_pages_clean(self):
        rep = json.loads((W2 / "ATSV_v150_Week2_Report_Manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["gate"], "WEEK2_REPORT_GATE_PASS")
        self.assertEqual(rep["academic_cleanliness"]["gate_status"], "ACADEMIC_CLEAN_PASS")
        doc = fitz.open(str(W2 / "ATSV_v150_Week2_Rework_Report.pdf"))
        self.assertEqual(doc.page_count, 5)
        txt = " ".join("".join(p.get_text() for p in doc).split())
        self.assertIn("max deviation from the R0 centreline 1.8381 m (mean 0.022 m)", txt)
        self.assertNotIn("mean deviation from the R0 centreline 1.8381", txt)


if __name__ == "__main__":
    unittest.main()
