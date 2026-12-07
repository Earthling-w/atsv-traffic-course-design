# -*- coding: utf-8 -*-
"""
test_platform_suite.py — Full Offline Verification Suite for Synchro 11 Universal Automation Platform v3.0.

Tests:
  1. Static audit: zero pyautogui imports across all src/ modules
  2. Safety guard: Ctrl+A raises RuntimeError in win32_core.send_hotkey
  3. Resolution, DPI (100%-200%), and arbitrary window-size adaptation math
  4. Universal UTDF Studio: Single Intersection, 4-Node Arterial, 2x2 Grid, BOM+CRLF validation, Dual-Ring Split Shifter
  5. Unified Report Parsers: LVT+HCM6 (with Major/Minor delay), Arterial/Network, SimTraffic Queuing & Spillback
  6. Traffic Engineering Calculators: OCTA CSPI, Synchro PI, PCD, Webster Cycle, Scenario Ranking
  7. Project Scaffolder + Full End-to-End Dry-Run Pipeline (UTDF -> CSV -> Chart PNG -> Word DOCX < 4.4 MB)
  8. Stdio JSON-RPC 2.0 MCP Server handshake & tool dispatch
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.analytics import metrics_evaluator, report_parser
from src.core import adaptive_locator, auto_calibrator, win32_core
from src.mcp import synchro_mcp_server
from src.orchestrator import new_project, project_runner
from src.utdf import utdf_studio


def test_1_zero_pyautogui() -> None:
    src_root = os.path.join(ROOT, "src")
    for dirpath, _dirs, files in os.walk(src_root):
        for fn in files:
            if fn.endswith(".py"):
                full = os.path.join(dirpath, fn)
                with open(full, "r", encoding="utf-8") as f:
                    code = f.read()
                assert "import pyautogui" not in code and "from pyautogui" not in code, "Found pyautogui in " + full
    print("[PASS] Test 1: Zero pyautogui imports across all src/ modules")


def test_2_ctrl_a_safety_block() -> None:
    blocked = False
    try:
        win32_core.send_hotkey(win32_core.VK_CONTROL, ord("A"))
    except RuntimeError:
        blocked = True
    assert blocked, "Ctrl+A was NOT blocked!"
    print("[PASS] Test 2: Ctrl+A safety guard actively blocks Save-As deadlock")


def test_3_resolution_dpi_adaptation() -> None:
    monitors = [
        (0, 0, 1366, 728),
        (0, 0, 1920, 1040),
        (0, 0, 2560, 1392),
        (0, 0, 3840, 2100),
    ]
    for wa in monitors:
        assert win32_core.compute_dock_rect(wa, "preserve") is None
        lh = win32_core.compute_dock_rect(wa, "left_half")
        rh = win32_core.compute_dock_rect(wa, "right_half")
        mx = win32_core.compute_dock_rect(wa, "maximized")
        cr = win32_core.compute_dock_rect(wa, "custom_ratio", [0.1, 0.05, 0.7, 0.85])
        assert lh and rh and mx and cr
        assert lh[2] >= 960 and mx[2] == wa[2] - wa[0]

    with open(os.path.join(ROOT, "config", "ui_atlas_normalized.json"), "r", encoding="utf-8") as f:
        atlas = json.load(f)

    # Test arbitrary window rects & DPI scales
    test_rects = [
        ((0, 0, 1024, 700), 1.0),
        ((120, 40, 1400, 960), 1.25),
        ((0, 0, 1280, 1392), 1.5),
        ((200, 100, 2400, 1600), 2.0),
    ]
    for rect, dpi in test_rects:
        sig = adaptive_locator.make_window_signature(rect, dpi)
        assert "@dpi" in sig
        for tab_name, spec in atlas["synchro_ribbon_tabs"].items():
            x, y = adaptive_locator.compute_normalized_point(rect, dpi, spec)
            assert rect[0] < x < rect[2], "X out of bounds for {} at {}".format(tab_name, rect)
            assert rect[1] < y < rect[3], "Y out of bounds for {} at {}".format(tab_name, rect)
    print("[PASS] Test 3: Multi-resolution (1366p/1080p/2K/4K), multi-DPI (100%-200%), arbitrary window adaptation verified")


def test_4_utdf_studio_all_topologies_and_split_shift() -> None:
    tmp = tempfile.mkdtemp(prefix="synchro_utdf_test_")
    try:
        p1 = utdf_studio.generate_single_intersection(os.path.join(tmp, "single.csv"))
        p2 = utdf_studio.generate_arterial_corridor(os.path.join(tmp, "arterial.csv"), [350.0, 450.0, 400.0])
        p3 = utdf_studio.generate_grid_network(os.path.join(tmp, "grid.csv"), rows=2, cols=2)
        for p in (p1, p2, p3):
            v = utdf_studio.validate_utdf_file(p)
            assert v["ok"], "Invalid UTDF: {}".format(v)

        p1_shift = os.path.join(tmp, "single_shift.csv")
        res = utdf_studio.shift_major_green_split(p1, p1_shift, delta_sec=4.0)
        assert res["ok"] and res["modified_rows"] == 4
        v_shift = utdf_studio.validate_utdf_file(p1_shift)
        assert v_shift["ok"]
        with open(p1_shift, "r", encoding="utf-8-sig") as f:
            txt = f.read()
        # Base MaxGreen D2=35 -> 39, D4=22 -> 18
        assert "MaxGreen,3,15,39,12,18,15,39,12,18" in txt, "Dual-ring MaxGreen shift mismatch!"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] Test 4: UTDF Studio (Single, 4-Node Arterial, 2x2 Grid, BOM+CRLF, Dual-Ring Split Shift) verified")


def test_5_report_parsers() -> None:
    sample_lvt_hcm = """
    Cycle Length: 120
    HCM 6th Signalized Control Delay: 53.2
    HCM 6th Signalized LOS: D
    Volume to Capacity ratio: 0.89
    Approach Delay, s/veh   44.0   46.0   62.0   64.0
    """
    r_int = report_parser.parse_intersection_report(sample_lvt_hcm, scenario_id="S1")
    assert r_int["cycle_s"] == 120.0
    assert r_int["control_delay_s"] == 53.2
    assert r_int["los"] == "D"
    assert r_int["major_delay_s"] == 45.0
    assert r_int["minor_delay_s"] == 63.0

    sample_art = """
    Total Delay (hr): 42.5
    Total Stops: 3120
    Average Speed (km/h): 38.4
    Performance Index: 51.2
    Queues Over Storage: 2
    Arterial LOS: C
    """
    r_art = report_parser.parse_network_arterial_report(sample_art, scenario_id="A1")
    assert r_art["total_delay_hr"] == 42.5 and r_art["arterial_los"] == "C"

    sample_sim = """
    Storage Length (m): 45
    Max Queue (m): 58.2
    95th Queue (m): 51.0
    Blocking Time (%): 14.5
    Delay / Veh (s): 61.3
    """
    r_sim = report_parser.parse_simtraffic_queuing_report(sample_sim, scenario_id="Bay45")
    assert r_sim["spillback_detected"] is True and r_sim["blocking_time_pct"] == 14.5
    print("[PASS] Test 5: Unified report parsers (LVT+HCM6, Arterial/Network, SimTraffic Queuing) verified")


def test_6_metrics_calculators() -> None:
    cspi = metrics_evaluator.compute_octa_cspi(speed_mph=30.0, greens_per_red=4.0, stops_per_mile=1.0)
    assert cspi["cspi_score"] > 80.0 and cspi["tier"] == "Tier 1"
    pi = metrics_evaluator.compute_synchro_pi(total_delay_sec=36000, total_stops=1800, queue_penalty_count=18)
    assert pi == 15.5
    pcd = metrics_evaluator.compute_pcd_metrics(percent_on_green=0.75, green_ratio_g_over_c=0.45)
    assert pcd["arrival_type"] == 5
    c0 = metrics_evaluator.compute_webster_cycle(total_lost_time_s=16.0, sum_critical_flow_ratio_y=0.72)
    assert c0 == 103.6
    print("[PASS] Test 6: Traffic engineering calculators (OCTA CSPI, Synchro PI, PCD, Webster) verified")


def test_7_scaffolder_and_e2e_dry_run() -> None:
    tmp = tempfile.mkdtemp(prefix="synchro_e2e_test_")
    cfg_path = os.path.join(ROOT, "config", "default_platform_config.json")
    atlas_path = os.path.join(ROOT, "config", "ui_atlas_normalized.json")
    tpl_dir = os.path.join(ROOT, "projects", "templates")
    try:
        for tpl in ("intersection", "arterial", "grid"):
            sc = new_project.scaffold_project(
                project_name="demo_" + tpl,
                template=tpl,
                projects_root=tmp,
                templates_dir=tpl_dir,
            )
            res = project_runner.run_project(
                manifest_path=sc["manifest_path"],
                config_path=cfg_path,
                atlas_path=atlas_path,
                dry_run=True,
                resume=False,
            )
            assert res["ok"] and res["utdf_all_valid"]
            assert os.path.isfile(res["summary_csv"])
            assert os.path.isfile(res["chart_png"])
            assert res["report_docx"]["ok"] and res["report_docx"]["size_mb"] < 4.4
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] Test 7: Scaffolder + Full E2E dry-run (Intersection, Arterial, Grid -> CSV + Chart + DOCX < 4.4MB) verified")


def test_8_mcp_server_jsonrpc() -> None:
    r_init = synchro_mcp_server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r_init["result"]["serverInfo"]["name"] == "synchro11-universal-studio"
    r_list = synchro_mcp_server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(r_list["result"]["tools"]) == 8
    r_call = synchro_mcp_server.handle_jsonrpc_request({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "evaluate_traffic_metrics",
            "arguments": {"metric_type": "synchro_pi", "params": {"total_delay_sec": 7200, "total_stops": 360}},
        },
    })
    payload = json.loads(r_call["result"]["content"][0]["text"])
    assert payload["pi"] == 3.0
    print("[PASS] Test 8: Stdio JSON-RPC 2.0 MCP server handshake & tool dispatch (8 tools) verified")



def test_9_v31_upgrades() -> None:
    from src.drivers.simtraffic_driver import SimTrafficDriver
    cfg_path = os.path.join(ROOT, "config", "default_platform_config.json")
    atlas_path = os.path.join(ROOT, "config", "ui_atlas_normalized.json")

    # 9a: auto_calibrator --dock-mode override dry-run
    cal = auto_calibrator.calibrate_synchro_ui(cfg_path, atlas_path, dock_mode_override="left_half", dry_run=True)
    assert cal["status"] == "dry_run_ok" and cal["dock_mode"] == "left_half"

    # 9b: SimTrafficDriver v3.1 launcher resolver & Save Changes handler dry-run
    drv = SimTrafficDriver(cfg_path, atlas_path, dry_run=True)
    assert drv.resolve_launcher()["mode"] == "dry_run"
    assert drv.handle_save_changes_before_transfer("demo.syn")["ok"] is True

    # 9c: Native Phase1/PermPhase1 encoding for Prot, Perm, Split (P17/P27 fix)
    tmp = tempfile.mkdtemp(prefix="synchro_v31_phasing_")
    try:
        for mode, expected_marker in [
            ("prot", "Phase1,3,5,2,,1,6,,7,4,,3,8,"),
            ("perm", "PermPhase1,3,2,,,6,,,4,,,8,,"),
            ("split", "Phase1,3,1,1,,2,2,,3,3,,4,4,"),
        ]:
            out = os.path.join(tmp, mode + ".csv")
            utdf_studio.generate_single_intersection(out, overrides={"phase_mode": mode})
            assert utdf_studio.validate_utdf_file(out)["ok"]
            with open(out, "r", encoding="utf-8-sig") as f:
                txt = f.read()
            assert expected_marker in txt, "Missing {} marker in UTDF".format(mode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] Test 9: v3.1 upgrades (dock_mode calibrator, SimTraffic shortcut/dialog handler, native Prot/Perm/Split UTDF) verified")


def test_10_v32_step11_fixes() -> None:
    from src.drivers import simtraffic_driver
    # 10a: Ensure PostMessageW(BM_CLICK) is used (no synchronous SendMessageW deadlock)
    with open(os.path.join(ROOT, "src", "core", "win32_core.py"), "r", encoding="utf-8") as f:
        wsrc = f.read()
    assert "SendMessageW(int(btns[0][\"hwnd\"]), BM_CLICK" not in wsrc
    assert "PostMessageW(int(btns[0][\"hwnd\"]), BM_CLICK" in wsrc

    # 10b: Ensure PowerShell array precedence fix is present in simtraffic_driver.py
    with open(os.path.join(ROOT, "src", "drivers", "simtraffic_driver.py"), "r", encoding="utf-8") as f:
        ssrc = f.read()
    assert "@(($env:ProgramData +" in ssrc

    # 10c: Test stale .hst/.s3d cleanup
    tmp = tempfile.mkdtemp(prefix="synchro_v32_hst_")
    try:
        syn = os.path.join(tmp, "E3_Bay20m.syn")
        hst = os.path.join(tmp, "E3_Bay20m-Scenario1.hst")
        s3d = os.path.join(tmp, "E3_Bay20m-Scenario1.s3d")
        for fp in (syn, hst, s3d):
            with open(fp, "w", encoding="utf-8") as wf:
                wf.write("x")
        removed = simtraffic_driver.cleanup_stale_history_files(syn)
        assert removed == 2 and os.path.isfile(syn) and not os.path.isfile(hst) and not os.path.isfile(s3d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 10d: Test Synchro native Q50/Q95/Storage spillback parser
    sample_q = """
    Turn Bay Length (m): 40
    Queue Length 50th (m): 32.5
    Queue Length 95th (m): 52.0
    """
    qres = report_parser.parse_synchro_queue_spillback(sample_q, scenario_id="E3_Bay40m")
    assert qres["queue_50th_m"] == 32.5 and qres["queue_95th_m"] == 52.0
    assert qres["q95_to_storage_ratio"] == 1.3 and qres["spillback_detected"] is True
    print("[PASS] Test 10: v3.2 Step-11 fixes (PostMessageW, PS array parens, .hst/.s3d cleanup, Synchro Q95 parser) verified")


def test_11_v33_window_docker_and_simtraffic_state_machine() -> None:
    from src.core import window_docker
    from src.drivers.simtraffic_driver import SimTrafficDriver
    cfg_path = os.path.join(ROOT, "config", "default_platform_config.json")
    atlas_path = os.path.join(ROOT, "config", "ui_atlas_normalized.json")

    # 11a: Config hard acceptance criteria from Step 13
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    assert cfg["window_policy"]["simtraffic_dock_mode"] == "left_half"
    assert cfg["aux_window_policy"]["enabled"] is True

    # 11b: Filter out 0x0 TApplication and #32770, accept real TST7FrameWnd
    assert window_docker.is_dockable_candidate({"class": "TApplication", "title": "SimTraffic", "rect": (0, 0, 0, 0)}) is False
    assert window_docker.is_dockable_candidate({"class": "#32770", "title": "Save File As", "rect": (100, 100, 700, 500)}) is False
    assert window_docker.is_dockable_candidate({"class": "TST7FrameWnd", "title": "SimTraffic 10", "rect": (654, 376, 1905, 1064)}) is True
    dock_res = window_docker.dock_window_family(dock_mode="left_half", watch_seconds=0.1, config_path=cfg_path, dry_run=True)
    assert dock_res["ok"] and dock_res["count"] >= 1

    # 11c: Full SimTrafficDriver v3.3 state machine dry-run (TRecordMult OK + dual-condition wait + save)
    drv = SimTrafficDriver(cfg_path, atlas_path, dry_run=True)
    res = drv.record_and_export_reports(
        syn_path="demo.syn",
        out_txt_path=os.path.join(tempfile.gettempdir(), "demo_nonexistent_v33.txt"),
        report_names=["Queuing Information", "Arterial Report"],
        num_runs=3,
        timeout_sec=180.0,
    )
    assert res["ok"] and res["record_mult"]["num_runs"] == 3 and res["wait"]["save_text_enabled"] is True
    print("[PASS] Test 11: v3.3 window_docker hard policy + SimTraffic TRecordMult/SaveText state machine verified")


def test_12_v33_hcm_backofqueue_and_corridor_fallback() -> None:
    # 12a: LVT -> HCM 6th BackOfQ degradation chain
    hcm_txt = """
    %ile BackOfQ(50%), veh/ln: 4.1
    Q Serve(g_s): 18.0
    Grp Sat Flow: 1750
    """
    qres = report_parser.parse_synchro_queue_spillback(hcm_txt, scenario_id="Bay40m", storage_override_m=40.0)
    assert "HCM 6th" in qres["method"]
    assert qres["queue_50th_m"] == 30.75
    assert qres["spillback_detected"] is True

    # 12b: Exp 4 Analytical Corridor Fallback (Plan C)
    cor = metrics_evaluator.compute_analytical_corridor_metrics(
        intersection_delays_s=[28.5, 32.0, 26.4, 30.1],
        spacings_m=[350.0, 450.0, 400.0],
        free_flow_speed_kph=50.0,
    )
    assert cor["method"] == "Analytical HCM Aggregation (Fallback)"
    assert cor["corridor_length_m"] == 1200.0 and cor["octa_cspi"] > 0 and cor["synchro_pi"] > 0
    print("[PASS] Test 12: v3.3 HCM BackOfQ fallback chain + Exp 4 analytical corridor evaluator verified")


def test_13_v34_live_simtraffic_fields_and_synchro_network_export() -> None:
    from src.drivers.synchro_driver import SynchroDriver
    cfg_path = os.path.join(ROOT, "config", "default_platform_config.json")
    atlas_path = os.path.join(ROOT, "config", "ui_atlas_normalized.json")

    # 13a: Exact Step 15 live SimTraffic 11 Queuing Information field names
    live_sim_txt = """
    Maximum Queue (m): 38.4
    95th Queue (m): 31.2
    Storage Bay Dist (m): 20.0
    Storage Blk Time (%): 24.5
    Queuing Penalty (veh): 142
    Network wide Queuing Penalty: 318
    """
    r = report_parser.parse_simtraffic_queuing_report(live_sim_txt, scenario_id="E3_Bay20m")
    assert r["max_queue"] == 38.4 and r["queue_95th"] == 31.2
    assert r["storage_length"] == 20.0 and r["blocking_time_pct"] == 24.5
    assert r["queuing_penalty_veh"] == 142.0 and r["network_queuing_penalty"] == 318.0
    assert r["spillback_detected"] is True

    # 13b: TMultiRunFileList handled in simtraffic_driver.py
    with open(os.path.join(ROOT, "src", "drivers", "simtraffic_driver.py"), "r", encoding="utf-8") as f:
        assert "TMultiRunFileList" in f.read()

    # 13c: SynchroDriver.utdf_to_syn and export_entire_network_report dry-run
    sdrv = SynchroDriver(cfg_path, atlas_path, dry_run=True)
    r_syn = sdrv.utdf_to_syn("a.csv", "a.syn", lock_cycle_sec=100)
    r_net = sdrv.export_entire_network_report("a.csv", "a_net.txt", lock_cycle_sec=110)
    assert r_syn["ok"] and r_net["ok"] and r_net["scope"] == "Entire Network"
    print("[PASS] Test 13: v3.4 live SimTraffic field parser + TMultiRunFileList + utdf_to_syn + Entire Network export verified")


def test_14_v34_exp4_corridor_suite_uniqueness_and_prompt_h() -> None:
    import hashlib
    assert os.path.isfile(os.path.join(ROOT, "00_START_HERE_PROMPT_H_V34.md"))
    tmp = tempfile.mkdtemp(prefix="synchro_v34_exp4_")
    try:
        suite = utdf_studio.generate_exp4_corridor_suite(tmp)
        assert len(suite) == 9
        hashes = set()
        for k, fp in suite.items():
            assert utdf_studio.validate_utdf_file(fp)["ok"], "Invalid Exp4 UTDF: " + k
            with open(fp, "rb") as f:
                hashes.add(hashlib.sha256(f.read()).hexdigest())
        assert len(hashes) == 9, "Expected 9 byte-distinct Exp4 UTDFs, got {}".format(len(hashes))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] Test 14: v3.4 9 byte-distinct Exp 4 corridor UTDFs (SHA-256 verified) + top-level Prompt H verified")


def test_15_v341_strict_process_whitelist_blocks_other_apps() -> None:
    from src.core import window_docker
    # Must STRICTLY REJECT TRAE, Chrome, Explorer, Word even when their titles contain "Synchro" or "SimTraffic"
    for bad_win in [
        {"class": "Chrome_WidgetWin_1", "title": "TRAE - <legacy-root>\Synchro", "process_name": "trae.exe", "rect": (0, 0, 1400, 900)},
        {"class": "Chrome_WidgetWin_1", "title": "Synchro 11 Guide - Google Chrome", "process_name": "chrome.exe", "rect": (0, 0, 1400, 900)},
        {"class": "CabinetWClass", "title": "SynchroplusSimTraffic", "process_name": "explorer.exe", "rect": (0, 0, 1200, 800)},
        {"class": "OpusApp", "title": "Synchro课程试验报告.docx - Word", "process_name": "winword.exe", "rect": (0, 0, 1200, 800)},
    ]:
        assert window_docker.is_dockable_candidate(bad_win) is False, "Incorrectly allowed non-Synchro app: " + str(bad_win)
    # Must ACCEPT genuine Synchro11.exe frames
    for good_win in [
        {"class": "TfrmSynchroMain", "title": "Synchro 11", "process_name": "synchro11.exe", "rect": (0, 0, 1280, 1392)},
        {"class": "TST7FrameWnd", "title": "SimTraffic 11 - E3_Bay20m.syn", "process_name": "synchro11.exe", "rect": (654, 376, 1905, 1064)},
    ]:
        assert window_docker.is_dockable_candidate(good_win) is True, "Rejected genuine Synchro frame: " + str(good_win)
    print("[PASS] Test 15: v3.4.1 strict process whitelist blocks TRAE/Chrome/Explorer/Word while allowing Synchro11.exe")


def test_16_v342_new_browser_window_policy() -> None:
    from src.core import browser_helper
    with open(os.path.join(ROOT, "config", "default_platform_config.json"), "r", encoding="utf-8") as f:
        cfg = json.load(f)
    assert cfg["browser_policy"]["always_new_window"] is True
    assert cfg["browser_policy"]["forbid_reuse_existing_window"] is True
    res = browser_helper.open_in_new_browser_window("https://example.com/report", dry_run=True)
    assert res["ok"] and res["new_window"] is True and "--new-window" in res["cmd"]
    local_uri = browser_helper.normalize_target_uri("README.md")
    assert local_uri.startswith("file://")
    print("[PASS] Test 16: v3.4.2 new-browser-window isolation policy (--new-window) verified")


def test_17_v35_step16_hardening() -> None:
    from src.drivers.simtraffic_driver import ErrorMemoWatcher
    from src.drivers.synchro_driver import SynchroDriver
    cfg_path = os.path.join(ROOT, "config", "default_platform_config.json")
    atlas_path = os.path.join(ROOT, "config", "ui_atlas_normalized.json")

    # 17a: kill_synchro_suite includes SynchroHelper.exe
    killed = win32_core.kill_synchro_suite()
    assert "SynchroHelper.exe" in killed and "Synchro11.exe" in killed

    # 17b: ErrorMemoWatcher lifecycle + 350B threshold
    w = ErrorMemoWatcher(interval=0.05, dry_run=True).start()
    assert w.stop() == 0
    with open(os.path.join(ROOT, "src", "drivers", "simtraffic_driver.py"), "r", encoding="utf-8") as f:
        st_code = f.read()
    assert ">= 350" in st_code and "TfrmSimErrorMemoWnd" in st_code

    # 17c: set_cycle_and_verify dry-run + v3.5 top-level guide exists
    sdrv = SynchroDriver(cfg_path, atlas_path, dry_run=True)
    vres = sdrv.set_cycle_and_verify(110, "dummy.txt")
    assert vres["ok"] and vres["observed_cycle_sec"] == 110.0
    assert os.path.isfile(os.path.join(ROOT, "00_FINAL_ACCEPTANCE_AND_V35_GUIDE.md"))
    print("[PASS] Test 17: v3.5 Step-16 hardening (kill_synchro_suite, ErrorMemoWatcher, 350B threshold, set_cycle_and_verify) verified")

if __name__ == "__main__":
    test_1_zero_pyautogui()
    test_2_ctrl_a_safety_block()
    test_3_resolution_dpi_adaptation()
    test_4_utdf_studio_all_topologies_and_split_shift()
    test_5_report_parsers()
    test_6_metrics_calculators()
    test_7_scaffolder_and_e2e_dry_run()
    test_8_mcp_server_jsonrpc()
    test_9_v31_upgrades()
    test_10_v32_step11_fixes()
    test_11_v33_window_docker_and_simtraffic_state_machine()
    test_12_v33_hcm_backofqueue_and_corridor_fallback()
    test_13_v34_live_simtraffic_fields_and_synchro_network_export()
    test_14_v34_exp4_corridor_suite_uniqueness_and_prompt_h()
    test_15_v341_strict_process_whitelist_blocks_other_apps()
    test_16_v342_new_browser_window_policy()
    test_17_v35_step16_hardening()
    print("\nALL 17/17 PLATFORM VERIFICATION TESTS PASSED!")
