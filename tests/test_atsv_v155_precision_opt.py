# -*- coding: utf-8 -*-
"""Unit tests for ATSV v1.55 Precision 3-Stage Factorial Optimization & Statistical Kit."""
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.signal_coord_v155 import (
    build_s2_coordinated_inpx,
    compute_green_wave_bandwidth,
    CYCLE_S,
)
from scripts.precision_ablation_v155 import (
    compute_3stage_ablation,
    two_tailed_t_pvalue,
    render_3stage_kpi_chart,
    render_greenwave_and_timeseries_chart,
)
from scripts.academic_audit_v155 import audit_v155_report


SAMPLE_INPX = """<?xml version="1.0" encoding="UTF-8"?>
<network atsvVersion="v1.53">
  <signalControllers>
    <signalController no="1" name="K0" cycTm="120" offset="0" type="FIXEDTIMESIMPLE">
      <sgs>
        <signalGroup no="1" endRed="0" endGreen="36" amber="3"/>
        <signalGroup no="2" endRed="42" endGreen="72" amber="3"/>
        <signalGroup no="6" endRed="68" endGreen="96" amber="3"/>
      </sgs>
    </signalController>
    <signalController no="2" name="K1" cycTm="120" offset="0" type="FIXEDTIMESIMPLE">
      <sgs>
        <signalGroup no="1" endRed="0" endGreen="36" amber="3"/>
        <signalGroup no="2" endRed="42" endGreen="72" amber="3"/>
      </sgs>
    </signalController>
    <signalController no="3" name="K2" cycTm="120" offset="0" type="FIXEDTIMESIMPLE">
      <sgs>
        <signalGroup no="1" endRed="0" endGreen="36" amber="3"/>
        <signalGroup no="2" endRed="42" endGreen="72" amber="3"/>
      </sgs>
    </signalController>
  </signalControllers>
  <signalHeads><signalHead no="1"/></signalHeads>
</network>
"""


class TestATSVv155PrecisionOpt(unittest.TestCase):
    def test_01_s2_signal_coordination_xml_and_green_wave_math(self):
        bw = compute_green_wave_bandwidth(80.0, 44.0, (0.0, 40.0, 0.0), (350.0, 350.0), 42.0)
        self.assertTrue(bw["symmetric_two_way"])
        self.assertGreaterEqual(bw["eb_corridor_bw_s"], 20.0)
        self.assertAlmostEqual(bw["eb_corridor_bw_s"], bw["wb_corridor_bw_s"], delta=0.2)

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "s1.inpx"
            dst = Path(td) / "s2.inpx"
            src.write_text(SAMPLE_INPX, encoding="utf-8")
            res = build_s2_coordinated_inpx(src, dst)
            self.assertEqual(res["cycle_s"], CYCLE_S)
            self.assertEqual(res["sg1_green_s"], 44)
            self.assertEqual(res["sg2_green_s"], 26)
            self.assertEqual(res["clamped_unused_sgs"], 1)

            root = ET.parse(str(dst)).getroot()
            self.assertNotIn("atsvVersion", root.attrib)
            offs = {sc.attrib["no"]: int(sc.attrib["offset"]) for sc in root.findall("./signalControllers/signalController")}
            self.assertEqual(offs, {"1": 0, "2": 40, "3": 0})
            for sg in root.findall(".//signalGroup"):
                self.assertLessEqual(int(sg.attrib["endGreen"]), CYCLE_S)

    def test_02_3stage_ablation_paired_stats_and_charts(self):
        # Analytical df=2 t-test check: t=4.3027 -> p ~ 0.05
        self.assertAlmostEqual(two_tailed_t_pvalue(4.30265, 2), 0.05, delta=0.0005)

        def _mk(scale):
            return {
                s: {
                    "network": {
                        "veh_count": (830 + s * 0.1) * (1.0 / scale),
                        "avg_delay_s": (70.0 + (s % 5) * 0.4) * scale,
                        "avg_queue_m": 50.0 * scale,
                        "avg_tt_s": 95.0 * scale,
                        "avg_speed_kmh": 13.5 / scale,
                    },
                    "per_facility": {
                        f: {
                            "veh_count": 300.0 / scale,
                            "avg_delay_s": 35.0 * scale,
                            "avg_queue_m": 40.0 * scale,
                            "avg_tt_s": 50.0 * scale,
                            "avg_speed_kmh": 15.0 / scale,
                        }
                        for f in ("F01", "F02", "F03", "F04", "F05")
                    },
                }
                for s in (42, 77, 108)
            }

        ab = compute_3stage_ablation(_mk(1.0), _mk(0.76), _mk(0.45))
        self.assertEqual(ab["gate_status"], "V155_3STAGE_OPT_PASS")
        self.assertTrue(ab["s2_network_los_c_or_better"])
        d_blk = ab["network"]["avg_delay_s"]
        self.assertAlmostEqual(d_blk["geom_share_pct"] + d_blk["signal_share_pct"], 100.0, delta=0.2)
        self.assertLess(d_blk["s0_to_s2"]["p_value"], 0.01)

        with tempfile.TemporaryDirectory() as td:
            p1 = render_3stage_kpi_chart(ab, Path(td) / "c1.png")
            ts = [{"bin_start_s": b, "mean_speed_kmh": 14.0 + b * 0.01} for b in range(120, 600, 60)]
            p2 = render_greenwave_and_timeseries_chart(ts, ts, ts, Path(td) / "c2.png")
            self.assertTrue(p1.exists() and p1.stat().st_size > 10000)
            self.assertTrue(p2.exists() and p2.stat().st_size > 10000)

    def test_03_academic_audit_v155(self):
        bad = ["Page 1\nv1.55 ATSV MULTISEED_PASS 853 981 51.55"]
        r_bad = audit_v155_report(bad)
        self.assertEqual(r_bad["gate_status"], "V155_REPORT_STRICT_FAIL")
        self.assertGreaterEqual(r_bad["issue_count"], 5)

        good_page = "\n".join([
            "S0 Baseline vs S1 Geometry-Only vs S2 Full Optimization",
            "Paired t-test p = 0.0012; network throughput +24.8%.",
        ] + [f"Clean technical line {i}" for i in range(12)])
        r_good = audit_v155_report([good_page], expected_net_pct_str="+24.8%")
        self.assertEqual(r_good["gate_status"], "V155_REPORT_STRICT_PASS")


if __name__ == "__main__":
    unittest.main()
