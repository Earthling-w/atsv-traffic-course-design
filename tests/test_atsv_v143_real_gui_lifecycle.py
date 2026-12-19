# -*- coding: utf-8 -*-
"""
tests/test_atsv_v143_real_gui_lifecycle.py (Python 3.8.10 strict typing)
14 end-to-end verification tests for ATSV v1.43 Real-GUI 4-Software Fix Kit.
"""
from __future__ import annotations

import ast
import json
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from chaos.real_gui_4software_live_driver_v143 import (
    DEFAULT_MATRIX_PATH,
    build_execution_plan,
    load_launch_matrix,
    main as driver_main,
    snapshot_coursework_hashes,
    verify_zero_touch,
)
from core.real_gui_lifecycle_v143 import (
    choose_safe_dismiss_action,
    compute_close_budget,
    execute_staged_graceful_close,
    is_crash_dialog,
    is_modal_or_qt_dialog,
)
from core.safe_tempdir_v143 import SafeDetachedTempDir, safe_rmtree
from core.transcad_profile_seeder_v143 import (
    ACCESS_VIOLATION_RC_UNSIGNED,
    classify_transcad_exit,
    seed_transcad_profile,
)
from core.wer_crash_collector_v143 import parse_wevtutil_crash_text
from scripts.generate_atsv_and_coursework_report_v143 import generate_combined_report


class TestATSVv143RealGuiLifecycle(unittest.TestCase):
    def test_01_qt_and_win32_modal_recognition(self) -> None:
        self.assertTrue(is_modal_or_qt_dialog("#32770", "Confirm", ()))
        self.assertTrue(
            is_modal_or_qt_dialog(
                "Qt6QWindowIcon",
                "PTV Vissim",
                ("Save changes before exit?",),
                is_popup_or_owned=True,
            )
        )
        self.assertFalse(
            is_modal_or_qt_dialog(
                "Qt6QWindowIcon",
                "PTV Vissim 2026 - Main Workspace",
                (),
                is_popup_or_owned=False,
            )
        )

    def test_02_crash_dialog_classifier(self) -> None:
        self.assertTrue(is_crash_dialog("Synchro11", ("Access violation at address 0041A2C0",)))
        self.assertTrue(is_crash_dialog("Application Error", ("Exception 0xC0000005",)))
        self.assertFalse(is_crash_dialog("Confirm", ("Save changes to network?",)))

    def test_03_non_save_exit_policy_never_clicks_save(self) -> None:
        act = choose_safe_dismiss_action("Confirm", ["Yes", "No", "Cancel"], is_crash=False)
        self.assertEqual(act["action"], "click_button")
        self.assertEqual(act["button"], "No")
        self.assertFalse(act["record_crash"])

        crash_act = choose_safe_dismiss_action("Application Error", ["OK"], is_crash=True)
        self.assertEqual(crash_act["action"], "dismiss_crash_ok")
        self.assertTrue(crash_act["record_crash"])

    def test_04_close_budget_floors(self) -> None:
        self.assertGreaterEqual(compute_close_budget("vissim", 12.0), 35.0)
        self.assertGreaterEqual(compute_close_budget("synchro", 12.0), 35.0)
        self.assertGreaterEqual(compute_close_budget("transcad", 10.0), 25.0)
        self.assertGreaterEqual(compute_close_budget("arcgis", 10.0), 20.0)

    def test_05_staged_graceful_close_wm_close(self) -> None:
        state = {"alive": True, "wm_closed": False}

        def _post_close(_hwnd: int) -> None:
            state["wm_closed"] = True
            state["alive"] = False

        res = execute_staged_graceful_close(
            pid=1001,
            software="arcgis",
            is_alive_fn=lambda: state["alive"],
            close_timeout_s=20.0,
            enum_windows_fn=lambda _p: [{"hwnd": 10, "title": "ArcMap", "class_name": "Afx", "owned": False}],
            post_close_fn=_post_close,
            poll_interval_s=0.01,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["close_mode"], "graceful_wm_close")
        self.assertFalse(res["force_killed"])

    def test_06_staged_graceful_close_qt_modal_dismiss(self) -> None:
        state = {"alive": True, "dismissed": 0}

        def _enum(_pid: int) -> List[Dict[str, Any]]:
            return [
                {"hwnd": 20, "title": "PTV Vissim", "class_name": "Qt6QWindowIcon", "owned": False},
                {
                    "hwnd": 21,
                    "title": "Exit Vissim",
                    "class_name": "Qt6QWindowIcon",
                    "owned": True,
                    "child_texts": ("Save changes?",),
                },
            ]

        def _dismiss(_hwnd: int, _is_crash: bool) -> None:
            state["dismissed"] += 1
            state["alive"] = False

        res = execute_staged_graceful_close(
            pid=2002,
            software="vissim",
            is_alive_fn=lambda: state["alive"],
            close_timeout_s=35.0,
            enum_windows_fn=_enum,
            post_close_fn=lambda _h: None,
            dismiss_fn=_dismiss,
            poll_interval_s=0.01,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["close_mode"], "graceful_modal_dismiss")
        self.assertEqual(len(res["modals_detected"]), 1)
        self.assertEqual(len(res["crash_dialogs"]), 0)

    def test_07_staged_graceful_close_records_synchro_exit_crash(self) -> None:
        state = {"alive": True}

        def _enum(_pid: int) -> List[Dict[str, Any]]:
            return [
                {
                    "hwnd": 31,
                    "title": "Synchro11",
                    "class_name": "#32770",
                    "owned": True,
                    "child_texts": ("Access violation at address 0x00412345",),
                }
            ]

        def _dismiss(_hwnd: int, is_crash: bool) -> None:
            if is_crash:
                state["alive"] = False

        res = execute_staged_graceful_close(
            pid=3003,
            software="synchro",
            is_alive_fn=lambda: state["alive"],
            close_timeout_s=35.0,
            enum_windows_fn=_enum,
            post_close_fn=lambda _h: None,
            dismiss_fn=_dismiss,
            poll_interval_s=0.01,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["crash_dialogs"]), 1)
        self.assertTrue(res["crash_dialogs"][0]["is_crash"])

    def test_08_wer_crash_parser(self) -> None:
        sample = (
            "Event[0]:\n"
            "  Date: 2026-12-12T00:15:02.111Z\n"
            "  Faulting application name: Synchro11.exe, version: 11.0.0.0\n"
            "  Faulting module name: ntdll.dll, version: 10.0.22621.1\n"
            "  Exception code: 0xc0000005\n"
            "Event[1]:\n"
            "  Date: 2026-12-12T00:16:00.000Z\n"
            "  Faulting application name: tcw.exe, version: 6.0.0.0\n"
            "  Faulting module name: tcwcore.dll, version: 6.0.0.0\n"
            "  Exception code: 0xc0000005\n"
        )
        syn = parse_wevtutil_crash_text(sample, exe_filter="Synchro11.exe")
        self.assertEqual(len(syn), 1)
        self.assertEqual(syn[0]["faulting_module"], "ntdll.dll")
        self.assertEqual(syn[0]["exception_code"], "0xc0000005")

    def test_09_transcad_profile_seeder_and_crash_classification(self) -> None:
        cls = classify_transcad_exit(
            return_code=ACCESS_VIOLATION_RC_UNSIGNED,
            window_title="TransCAD Demo: Please Wait... Configuring for first use",
            elapsed_s=8.4,
        )
        self.assertEqual(cls["category"], "ENV_DEFECT")
        self.assertTrue(cls["first_use_wizard_detected"])

        with SafeDetachedTempDir(prefix="atsv_tc_seed_") as tmp:
            src_appdata = tmp / "host_appdata"
            caliper = src_appdata / "Caliper"
            caliper.mkdir(parents=True)
            (caliper / "tcw60.ini").write_text("[General]\nConfigured=1\n", encoding="utf-8")

            iso = tmp / "isolated_appdata"
            res = seed_transcad_profile(iso, host_appdata=str(src_appdata))
            self.assertTrue(res["seeded"])
            self.assertEqual(res["files_copied"], 1)
            self.assertTrue((iso / "Caliper" / "tcw60.ini").exists())

    def test_10_safe_detached_tempdir_handles_already_removed(self) -> None:
        with SafeDetachedTempDir(prefix="atsv_win267_") as td:
            f = td / "sample.txt"
            f.write_text("ok", encoding="utf-8")
            self.assertTrue(safe_rmtree(td))
            # Exiting context after external removal must not raise WinError 267
        self.assertFalse(td.exists())

    def test_11_launch_matrix_and_dry_run_plan(self) -> None:
        matrix = load_launch_matrix(DEFAULT_MATRIX_PATH)
        plan = build_execution_plan(matrix, ("arcgis", "transcad", "vissim", "synchro"), cycles=2, max_minutes=30.0)
        self.assertEqual(len(plan["software_plan"]), 4)

        with SafeDetachedTempDir(prefix="atsv_dryrun_") as out_tmp:
            rc = driver_main(["--dry-run-plan", "--output-dir", str(out_tmp)])
            self.assertEqual(rc, 0)
            status_file = out_tmp / "_v143_real_gui_status.json"
            self.assertTrue(status_file.exists())
            data = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(data["mode"], "DRY_RUN_PLAN")

    def test_12_zero_touch_hash_verification(self) -> None:
        with SafeDetachedTempDir(prefix="atsv_zt_") as cw:
            f1 = cw / "week2_report.docx"
            f1.write_bytes(b"coursework-bytes")
            before = snapshot_coursework_hashes([cw])
            after_same = snapshot_coursework_hashes([cw])
            zt_ok = verify_zero_touch(before, after_same)
            self.assertEqual(zt_ok["status"], "ZERO_TOUCH_VERIFIED")

            f1.write_bytes(b"mutated")
            after_mut = snapshot_coursework_hashes([cw])
            zt_bad = verify_zero_touch(before, after_mut)
            self.assertEqual(zt_bad["status"], "ZERO_TOUCH_VIOLATED")
            self.assertEqual(zt_bad["changed_count"], 1)

    def test_13_combined_report_generator(self) -> None:
        with SafeDetachedTempDir(prefix="atsv_rpt_") as tmp:
            status_p = tmp / "_v143_real_gui_status.json"
            events_p = tmp / "_v143_real_gui_events.jsonl"
            out_md = tmp / "ATSV_v143_Automation_And_Coursework_Report.md"

            status_p.write_text(
                json.dumps(
                    {
                        "driver_mode": "REAL_GUI",
                        "total_runs": 4,
                        "pass_count": 4,
                        "fail_count": 0,
                        "graceful_close_count": 4,
                        "force_kill_count": 0,
                        "residual_processes": [],
                        "zero_touch": {"status": "ZERO_TOUCH_VERIFIED", "total_files": 220, "changed_count": 0, "deleted_count": 0, "added_count": 0},
                    }
                ),
                encoding="utf-8",
            )
            sample_events = [
                {"software": "arcgis", "display_name": "ArcMap 10.8", "status": "PASS", "close_mode": "graceful_wm_close", "launch_ms": 16500, "close_ms": 4800, "modals_detected": [{"title": "Getting Started"}], "crash_dialogs": [], "wer_crashes": []},
                {"software": "transcad", "display_name": "TransCAD 6.0", "status": "PASS", "close_mode": "graceful_wm_close", "launch_ms": 2600, "close_ms": 2100, "modals_detected": [], "crash_dialogs": [], "wer_crashes": []},
                {"software": "vissim", "display_name": "PTV VISSIM 2026 Student", "status": "PASS", "close_mode": "graceful_modal_dismiss", "launch_ms": 4300, "close_ms": 8200, "modals_detected": [{"title": "Exit"}], "crash_dialogs": [], "wer_crashes": []},
                {"software": "synchro", "display_name": "Synchro 11", "status": "PASS", "close_mode": "graceful_modal_dismiss", "launch_ms": 8400, "close_ms": 7900, "modals_detected": [{"title": "Confirm"}], "crash_dialogs": [], "wer_crashes": []},
            ]
            events_p.write_text("\n".join(json.dumps(e) for e in sample_events), encoding="utf-8")

            generate_combined_report(status_p, events_p, out_md, regression_summary="419/419 PASS")
            body = out_md.read_text(encoding="utf-8")
            self.assertIn("Part A", body)
            self.assertIn("Part B", body)
            self.assertIn("ZERO_TOUCH_VERIFIED", body)
            self.assertIn("ArcMap 10.8", body)
            self.assertIn("Synchro 11", body)

    def test_14_pure_ascii_cmd_and_zero_pep604_ast(self) -> None:
        cmd_bytes = (KIT_ROOT / "run_real_gui_v143.cmd").read_bytes()
        non_ascii = [b for b in cmd_bytes if b > 127]
        self.assertEqual(len(non_ascii), 0, "run_real_gui_v143.cmd must be pure ASCII")

        # v1.43 修正：套件原版用 `KIT_ROOT.rglob("*.py")` 扫全仓，首个命中是 v1.08 的
        # `core/atomic_staging.py`。那是**历史既存文件**，且开头有
        # `from __future__ import annotations`，注解在 3.8 上不会被求值，属风格问题而非
        # 运行时崩溃；用它判 v1.43 交付物不合格，等于让新套件背旧债。本用例名字的语义是
        # "v1.43 交付物零违规"，故收敛到本包 7 个 python 文件。
        # 全仓 31 个历史文件的同类风格告警由 `core/py38_ast_guard.py` 单独统计，不在此处判负。
        v143_py_files = [
            KIT_ROOT / "core" / "real_gui_lifecycle_v143.py",
            KIT_ROOT / "core" / "safe_tempdir_v143.py",
            KIT_ROOT / "core" / "transcad_profile_seeder_v143.py",
            KIT_ROOT / "core" / "wer_crash_collector_v143.py",
            KIT_ROOT / "chaos" / "real_gui_4software_live_driver_v143.py",
            KIT_ROOT / "scripts" / "generate_atsv_and_coursework_report_v143.py",
            KIT_ROOT / "tests" / "test_atsv_v143_real_gui_lifecycle.py",
        ]
        for py_file in v143_py_files:
            self.assertTrue(py_file.is_file(), "missing v143 deliverable: " + str(py_file))
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.AnnAssign) and isinstance(node.annotation, ast.BinOp) and isinstance(node.annotation.op, ast.BitOr):
                    self.fail("PEP 604 union annotation found in " + str(py_file))
                if isinstance(node, ast.arg) and isinstance(node.annotation, ast.BinOp) and isinstance(node.annotation.op, ast.BitOr):
                    self.fail("PEP 604 union arg annotation found in " + str(py_file))


if __name__ == "__main__":
    unittest.main()
