# -*- coding: utf-8 -*-
"""Unit tests for ATSV v1.54 Zero-Contradiction Academic Report Auditor."""
from __future__ import print_function

import unittest

from scripts.academic_audit_v154 import audit_report_text_and_pages, build_unified_3seed_kpi_dict


SAMPLE_MULTISEED = {
    "seed_count": 3,
    "seeds": [42, 77, 108],
    "network": {
        "network_before": {
            "throughput_veh": {"mean": 833.0, "sd": 18.68},
            "avg_delay_s": {"mean": 70.21, "sd": 1.08},
            "avg_queue_m": {"mean": 49.98, "sd": 2.39},
            "avg_travel_time_s": {"mean": 95.34, "sd": 0.95},
            "avg_speed_kmh": {"mean": 13.44, "sd": 0.22},
        },
        "network_after": {
            "throughput_veh": {"mean": 950.33, "sd": 37.17},
            "avg_delay_s": {"mean": 53.65, "sd": 1.70},
            "avg_queue_m": {"mean": 29.27, "sd": 1.16},
            "avg_travel_time_s": {"mean": 80.65, "sd": 1.89},
            "avg_speed_kmh": {"mean": 17.10, "sd": 0.28},
        },
    },
    "per_facility": {
        "Before": {
            "F01": {"veh_count": {"mean": 121.0}, "avg_delay_s": {"mean": 11.08}, "avg_queue_m": {"mean": 30.48}, "avg_tt_s": {"mean": 15.42}, "avg_speed_kmh": {"mean": 15.29}},
            "F02": {"veh_count": {"mean": 322.0}, "avg_delay_s": {"mean": 50.57}, "avg_queue_m": {"mean": 62.34}, "avg_tt_s": {"mean": 66.91}, "avg_speed_kmh": {"mean": 11.98}},
            "F03": {"veh_count": {"mean": 484.33}, "avg_delay_s": {"mean": 37.40}, "avg_queue_m": {"mean": 51.82}, "avg_tt_s": {"mean": 49.05}, "avg_speed_kmh": {"mean": 11.46}},
            "F04": {"veh_count": {"mean": 319.67}, "avg_delay_s": {"mean": 25.58}, "avg_queue_m": {"mean": 37.12}, "avg_tt_s": {"mean": 36.72}, "avg_speed_kmh": {"mean": 15.58}},
            "F05": {"veh_count": {"mean": 295.0}, "avg_delay_s": {"mean": 45.90}, "avg_queue_m": {"mean": 57.12}, "avg_tt_s": {"mean": 62.13}, "avg_speed_kmh": {"mean": 12.57}},
        },
        "After": {
            "F01": {"veh_count": {"mean": 171.67}, "avg_delay_s": {"mean": 2.13}, "avg_queue_m": {"mean": 2.17}, "avg_tt_s": {"mean": 6.32}, "avg_speed_kmh": {"mean": 33.12}},
            "F02": {"veh_count": {"mean": 404.0}, "avg_delay_s": {"mean": 33.43}, "avg_queue_m": {"mean": 37.42}, "avg_tt_s": {"mean": 48.93}, "avg_speed_kmh": {"mean": 15.77}},
            "F03": {"veh_count": {"mean": 547.67}, "avg_delay_s": {"mean": 25.95}, "avg_queue_m": {"mean": 30.82}, "avg_tt_s": {"mean": 36.93}, "avg_speed_kmh": {"mean": 14.32}},
            "F04": {"veh_count": {"mean": 395.0}, "avg_delay_s": {"mean": 22.93}, "avg_queue_m": {"mean": 27.09}, "avg_tt_s": {"mean": 34.50}, "avg_speed_kmh": {"mean": 17.04}},
            "F05": {"veh_count": {"mean": 391.33}, "avg_delay_s": {"mean": 33.24}, "avg_queue_m": {"mean": 24.51}, "avg_tt_s": {"mean": 49.57}, "avg_speed_kmh": {"mean": 15.14}},
        },
    },
}


class TestATSVv154ReportPolish(unittest.TestCase):
    def test_01_catches_all_five_v153_report_bugs(self):
        pages = [
            "Cover Page",
            "F02 0.360 50.57 D trajectory delay reaches 51.55 s",
            "In this v1.53 deep overhaul ... removing the late-weaving shockwave",
            "Table 2 Network-wide 853 -> 981 70.23 -> 51.85 MULTISEED_5OF5_AND_LOS_D_PASS",
        ] + ["Filler page"] * 8 + ["Only 3 lines\non page 13\nsparse"]
        res = audit_report_text_and_pages(pages, SAMPLE_MULTISEED)
        self.assertEqual(res["gate_status"], "V154_REPORT_STRICT_FAIL")
        joined = " | ".join(res["issues"])
        self.assertIn("INTERNAL_VERSION_TAG", joined)
        self.assertIn("INTERNAL_GATE_TOKEN", joined)
        self.assertIn("UNSUBSTANTIATED_SHOCKWAVE_CLAIM", joined)
        self.assertIn("NETWORK_SEED42_LEAK", joined)
        self.assertIn("TABLE1_F02_DELAY_MISMATCH", joined)
        self.assertIn("EXCESS_PAGE_COUNT", joined)
        self.assertIn("SPARSE_TRAILING_PAGE", joined)

    def test_02_clean_11page_3seed_report_passes_strict_gate(self):
        u = build_unified_3seed_kpi_dict(SAMPLE_MULTISEED, {})
        self.assertEqual(u["network_after"]["avg_delay_s"], 53.65)
        self.assertEqual(u["network_after"]["throughput_veh"], 950)
        self.assertEqual(u["network_after"]["los"], "D")
        clean_pages = ["Page {}\n".format(i) + "\n".join(["Line {}".format(j) for j in range(12)]) for i in range(1, 12)]
        res = audit_report_text_and_pages(clean_pages, SAMPLE_MULTISEED)
        self.assertEqual(res["gate_status"], "V154_REPORT_STRICT_PASS", res["issues"])


if __name__ == "__main__":
    unittest.main()
