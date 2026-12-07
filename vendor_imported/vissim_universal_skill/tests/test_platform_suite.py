# -*- coding: utf-8 -*-
"""
test_platform_suite.py — 通用桌面自动化套件全量离线自检（零外部软件依赖）。

覆盖：静态纯度审计、DPI/分辨率数学、窗口白名单、浏览器隔离、3 层定位、
UTDF 建模、报告解析、指标计算、看门狗、进程清理、断点续跑、适配器注册表、
Synchro/SimTraffic 驱动 dry-run、项目脚手架与端到端流水线、MCP JSON-RPC。
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from adapters import registry
from adapters.synchro_reference import metrics_evaluator, report_parser, utdf_studio
from adapters.synchro_reference.process_suite import SYNCHRO_PROCESS_SUITE, kill_synchro_suite
from adapters.synchro_reference.simtraffic_driver import ErrorMemoWatcher, SimTrafficDriver
from adapters.synchro_reference.synchro_driver import SynchroDriver
from core import adaptive_locator, auto_calibrator, browser_helper, process_cleanup, win32_core, window_docker
from core.modal_watchdog import ModalWatchdog
from core.state_machine import CheckpointState
from mcp import synchro_mcp_server
from orchestrator import new_project, project_runner

CFG = os.path.join(ROOT, "config", "default_platform_config.json")
ATLAS = os.path.join(ROOT, "config", "ui_atlas_normalized.json")

EXPECTED_SYNCHRO_8_TOOLS = {
    "calibrate_ui",
    "scaffold_project",
    "build_utdf_scenario",
    "validate_utdf",
    "shift_dual_ring_split",
    "parse_synchro_report",
    "evaluate_traffic_metrics",
    "run_project_pipeline",
}


def test_01_static_purity_no_banned_gui_lib_no_private_paths() -> None:
    gui = "pyauto" + "gui"
    banned = ("import " + gui, "from " + gui, gui + ".")
    private = ("TRAFFIC" + "_STUDY", "F:" + "\\Study", "C:" + "\\Users\\" + "Earthling")
    scanned = 0
    for pkg in ("core", "adapters", "orchestrator", "mcp"):
        for dp, _dirs, files in os.walk(os.path.join(ROOT, pkg)):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                fp = os.path.join(dp, fn)
                with open(fp, "r", encoding="utf-8") as f:
                    code = f.read()
                for b in banned:
                    assert b not in code, "Found banned dependency in " + fp
                for p in private:
                    assert p not in code, "Found private absolute path in " + fp
                scanned += 1
    assert scanned >= 15
    print("[PASS] T01 静态纯度：零受管 GUI 库依赖、零个人私有绝对路径（扫描 {} 个模块）".format(scanned))


def test_02_ctrl_a_safety_block() -> None:
    blocked = False
    try:
        win32_core.send_hotkey(win32_core.VK_CONTROL, ord("A"))
    except RuntimeError:
        blocked = True
    assert blocked, "Ctrl+A 未被拦截"
    print("[PASS] T02 Ctrl+A 安全护栏：主动阻断另存为模态死锁")


def test_03_dpi_window_dock_math() -> None:
    for wa in [(0, 0, 1366, 728), (0, 0, 1920, 1040), (0, 0, 2560, 1392), (0, 0, 3840, 2100)]:
        assert win32_core.compute_dock_rect(wa, "preserve") is None
        lh = win32_core.compute_dock_rect(wa, "left_half")
        rh = win32_core.compute_dock_rect(wa, "right_half")
        mx = win32_core.compute_dock_rect(wa, "maximized")
        cr = win32_core.compute_dock_rect(wa, "custom_ratio", [0.1, 0.05, 0.7, 0.85])
        assert lh and rh and mx and cr
        assert mx[2] == wa[2] - wa[0]
    assert win32_core.enable_dpi_awareness() in (
        "per_monitor_v2", "per_monitor_v1", "system_dpi_aware", "dpi_awareness_failed", "non_windows_noop"
    )
    print("[PASS] T03 Per-Monitor DPI v2 + 4 种分辨率/5 种停靠模式自适应数学")


def test_04_three_tier_locator_projection() -> None:
    with open(ATLAS, "r", encoding="utf-8") as f:
        atlas = json.load(f)
    for rect, dpi in [((0, 0, 1024, 700), 1.0), ((120, 40, 1400, 960), 1.25), ((0, 0, 1280, 1392), 1.5), ((200, 100, 2400, 1600), 2.0)]:
        sig = adaptive_locator.make_window_signature(rect, dpi)
        assert "@dpi" in sig
        for name, spec in atlas["synchro_ribbon_tabs"].items():
            x, y = adaptive_locator.compute_normalized_point(rect, dpi, spec)
            assert rect[0] < x < rect[2], name
            assert rect[1] < y < rect[3], name
    print("[PASS] T04 3 层自适应定位：任意窗口几何 + 100%~200% DPI 归一化投影")


def test_05_window_docker_strict_whitelist() -> None:
    with open(CFG, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    aux = cfg["aux_window_policy"]
    allowed = set(aux["allowed_process_names"])
    classes = tuple(aux["target_classes"])
    keywords = tuple(aux["target_title_keywords"])
    excl = set(aux["exclude_classes"])

    bad = [
        {"class": "TfrmSynchroMain", "title": "Fake Synchro", "process_name": "trae.exe", "rect": (0, 0, 1200, 900)},
        {"class": "Chrome_WidgetWin_1", "title": "Synchro 11 Guide - Chrome", "process_name": "chrome.exe", "rect": (0, 0, 1200, 900)},
        {"class": "CabinetWClass", "title": "Synchro", "process_name": "explorer.exe", "rect": (0, 0, 1200, 900)},
        {"class": "OpusApp", "title": "Synchro课程试验报告.docx", "process_name": "winword.exe", "rect": (0, 0, 1200, 900)},
        {"class": "TfrmSynchroMain", "title": "Synchro 11", "process_name": "", "rect": (0, 0, 1200, 900)},
    ]
    for w in bad:
        assert window_docker.is_dockable_candidate(w, classes, keywords, excl, 40000, allowed) is False, w
    good = [
        {"class": "TfrmSynchroMain", "title": "Synchro 11", "process_name": "synchro11.exe", "rect": (0, 0, 1280, 1392)},
        {"class": "TST7FrameWnd", "title": "SimTraffic 11", "process_name": "synchro11.exe", "rect": (654, 376, 1905, 1064)},
    ]
    for w in good:
        assert window_docker.is_dockable_candidate(w, classes, keywords, excl, 40000, allowed) is True, w
    assert window_docker.is_dockable_candidate(
        {"class": "#32770", "title": "Save File As", "process_name": "synchro11.exe", "rect": (100, 100, 700, 500)},
        classes, keywords, excl, 40000, allowed) is False
    print("[PASS] T05 进程白名单窗口停靠器：拒绝 TRAE/浏览器/资源管理器/Word 与无进程名伪造窗口")


def test_06_browser_new_window_isolation() -> None:
    with open(CFG, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    assert cfg["browser_policy"]["always_new_window"] is True
    assert cfg["browser_policy"]["forbid_reuse_existing_window"] is True
    res = browser_helper.open_in_new_browser_window("https://example.com/report", dry_run=True)
    assert res["ok"] and res["new_window"] is True and "--new-window" in res["cmd"]
    assert browser_helper.normalize_target_uri("README.md").startswith("file://")
    print("[PASS] T06 浏览器独立新窗口（--new-window）硬隔离策略")


def test_07_utdf_topologies_and_split_shift() -> None:
    tmp = tempfile.mkdtemp(prefix="kit_utdf_")
    try:
        files = [
            utdf_studio.generate_single_intersection(os.path.join(tmp, "single.csv")),
            utdf_studio.generate_arterial_corridor(os.path.join(tmp, "arterial.csv"), [350.0, 450.0, 400.0]),
            utdf_studio.generate_grid_network(os.path.join(tmp, "grid.csv"), rows=2, cols=2),
        ]
        for p in files:
            assert utdf_studio.validate_utdf_file(p)["ok"], p
        shifted = os.path.join(tmp, "single_shift.csv")
        res = utdf_studio.shift_major_green_split(files[0], shifted, delta_sec=4.0)
        assert res["ok"] and res["modified_rows"] == 4
        with open(shifted, "r", encoding="utf-8-sig") as f:
            assert "MaxGreen,3,15,39,12,18,15,39,12,18" in f.read()

        suite = utdf_studio.generate_exp4_corridor_suite(os.path.join(tmp, "exp4"))
        assert len(suite) == 9
        hashes = set()
        for fp in suite.values():
            assert utdf_studio.validate_utdf_file(fp)["ok"]
            with open(fp, "rb") as f:
                hashes.add(hashlib.sha256(f.read()).hexdigest())
        assert len(hashes) == 9
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] T07 UTDF 建模（单点/干线/2x2 路网、双环切分、9 组哈希互异）+ BOM/CRLF 校验")


def test_08_report_parsers() -> None:
    r1 = report_parser.parse_intersection_report(
        "Cycle Length: 120\nHCM 6th Signalized Control Delay: 53.2\nHCM 6th Signalized LOS: D\nVolume to Capacity ratio: 0.89\nApproach Delay, s/veh 44.0 46.0 62.0 64.0",
        scenario_id="S1",
    )
    assert r1["cycle_s"] == 120.0 and r1["control_delay_s"] == 53.2 and r1["los"] == "D"
    assert r1["major_delay_s"] == 45.0 and r1["minor_delay_s"] == 63.0

    r2 = report_parser.parse_network_arterial_report(
        "Total Delay (hr): 42.5\nTotal Stops: 3120\nAverage Speed (km/h): 38.4\nPerformance Index: 51.2\nArterial LOS: C",
        scenario_id="A1",
    )
    assert r2["total_delay_hr"] == 42.5 and r2["arterial_los"] == "C"

    r3 = report_parser.parse_simtraffic_queuing_report(
        "Maximum Queue (m): 38.4\n95th Queue (m): 31.2\nStorage Bay Dist (m): 20.0\nStorage Blk Time (%): 24.5\nQueuing Penalty (veh): 142\nNetwork wide Queuing Penalty: 318",
        scenario_id="E3",
    )
    assert r3["max_queue"] == 38.4 and r3["queue_95th"] == 31.2 and r3["spillback_detected"] is True

    r4 = report_parser.parse_synchro_queue_spillback(
        "%ile BackOfQ(50%), veh/ln: 4.1\nQ Serve(g_s): 18.0\nGrp Sat Flow: 1750", storage_override_m=40.0
    )
    assert "HCM 6th" in r4["method"] and r4["queue_50th_m"] == 30.75 and r4["spillback_detected"] is True
    print("[PASS] T08 统一报告解析：LVT/HCM6、干线/路网、SimTraffic 排队、HCM BackOfQ 降级链")


def test_09_metrics_calculators() -> None:
    cspi = metrics_evaluator.compute_octa_cspi(speed_mph=30.0, greens_per_red=4.0, stops_per_mile=1.0)
    assert cspi["cspi_score"] > 80.0 and cspi["tier"] == "Tier 1"
    assert metrics_evaluator.compute_synchro_pi(total_delay_sec=36000, total_stops=1800, queue_penalty_count=18) == 15.5
    assert metrics_evaluator.compute_pcd_metrics(percent_on_green=0.75, green_ratio_g_over_c=0.45)["arrival_type"] == 5
    assert metrics_evaluator.compute_webster_cycle(total_lost_time_s=16.0, sum_critical_flow_ratio_y=0.72) == 103.6
    cor = metrics_evaluator.compute_analytical_corridor_metrics(
        intersection_delays_s=[28.5, 32.0, 26.4, 30.1], spacings_m=[350.0, 450.0, 400.0], free_flow_speed_kph=50.0
    )
    assert cor["method"] == "Analytical HCM Aggregation (Fallback)" and cor["corridor_length_m"] == 1200.0
    assert cor["octa_cspi"] > 0 and cor["synchro_pi"] > 0
    print("[PASS] T09 交通指标计算：OCTA CSPI、Synchro PI、PCD、Webster、解析法干线聚合")


def test_10_modal_watchdog_and_process_cleanup() -> None:
    w = ErrorMemoWatcher(interval=0.05, dry_run=True).start()
    assert isinstance(w, ModalWatchdog)
    assert w.stop() == 0
    w2 = ModalWatchdog(["TfrmSimErrorMemoWnd"], interval=0.05, dry_run=True).start()
    assert w2.status()["running"] is True
    assert w2.stop() == 0

    assert SYNCHRO_PROCESS_SUITE == ["Synchro11.exe", "SynchroHelper.exe", "SimTraffic11.exe"]
    res = kill_synchro_suite()
    assert set(res["attempted"]) == set(SYNCHRO_PROCESS_SUITE)
    gen = process_cleanup.kill_process_suite(["definitely_not_running_xyz.exe"])
    assert gen["attempted"] == ["definitely_not_running_xyz.exe"]
    print("[PASS] T10 后台模态看门狗生命周期 + 通用进程套件清理（含 SynchroHelper.exe）")


def test_11_checkpoint_state_machine() -> None:
    tmp = tempfile.mkdtemp(prefix="kit_state_")
    try:
        sp = os.path.join(tmp, "state", "run_state.json")
        st = CheckpointState(sp, resume=False)
        assert st.is_done("S0") is False
        st.mark_done("S0")
        st.mark_failed("S1", "timeout")
        st2 = CheckpointState(sp, resume=True)
        assert st2.is_done("S0") is True and st2.state["failed_steps"]["S1"]["reason"] == "timeout"
        assert st2.summary()["completed"] == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] T11 断点续跑状态机：检查点落盘、恢复、失败记录")


def test_12_adapter_registry_and_template() -> None:
    names = registry.list_adapters()
    assert "synchro_reference" in names and "new_project_template" in names
    ad = registry.get_adapter("synchro_reference")
    for key in ("synchro_driver", "simtraffic_driver", "utdf_studio", "report_parser", "metrics_evaluator", "process_suite"):
        assert key in ad
    tpl = registry.get_adapter("new_project_template")["adapter"]
    inst = tpl.ProjectAdapterTemplate(
        os.path.join(ROOT, "adapters", "new_project_template", "config", "default_platform_config.json"),
        dry_run=True,
    )
    assert inst.launch()["ok"] and inst.import_input("x.csv")["ok"]
    assert inst.run()["ok"] and inst.export_output("y.txt")["ok"]
    assert len(tpl.MODIFICATION_POINTS) == 4
    print("[PASS] T12 适配器注册表 + 空白模板 4 处迁移点可运行")


def test_13_synchro_driver_dry_run() -> None:
    drv = SynchroDriver(CFG, ATLAS, dry_run=True)
    assert drv.import_utdf("demo.csv")["ok"]
    assert drv.utdf_to_syn("a.csv", "a.syn", lock_cycle_sec=100)["ok"]
    net = drv.export_entire_network_report("a.csv", "a_net.txt", lock_cycle_sec=110)
    assert net["ok"] and net["scope"] == "Entire Network"
    v = drv.set_cycle_and_verify(110, "dummy.txt")
    assert v["ok"] and v["observed_cycle_sec"] == 110.0
    print("[PASS] T13 Synchro 驱动 dry-run：UTDF 导入、.syn 另存、Entire Network 导出、周期回读校验")


def test_14_simtraffic_driver_dry_run() -> None:
    drv = SimTrafficDriver(CFG, ATLAS, dry_run=True)
    assert drv.resolve_launcher()["mode"] == "dry_run"
    assert drv.handle_save_changes_before_transfer("demo.syn")["ok"] is True
    res = drv.record_and_export_reports(
        syn_path="demo.syn",
        out_txt_path=os.path.join(tempfile.gettempdir(), "kit_nonexistent_sim.txt"),
        report_names=["Queuing Information", "Arterial Report"],
        num_runs=3,
    )
    assert res["ok"] and res["record_mult"]["num_runs"] == 3 and res["wait"]["save_text_enabled"] is True

    tmp = tempfile.mkdtemp(prefix="kit_hst_")
    try:
        syn = os.path.join(tmp, "E3.syn")
        hst = os.path.join(tmp, "E3-Scenario1.hst")
        s3d = os.path.join(tmp, "E3-Scenario1.s3d")
        for fp in (syn, hst, s3d):
            with open(fp, "w", encoding="utf-8") as f:
                f.write("x")
        from adapters.synchro_reference import simtraffic_driver
        assert simtraffic_driver.cleanup_stale_history_files(syn) == 2
        assert os.path.isfile(syn) and not os.path.isfile(hst) and not os.path.isfile(s3d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] T14 SimTraffic 状态机 dry-run（TRecordMult/SaveText）+ .hst/.s3d 清理")


def test_15_hardening_static_checks() -> None:
    with open(os.path.join(ROOT, "core", "win32_core.py"), "r", encoding="utf-8") as f:
        wsrc = f.read()
    assert "PostMessageW(int(btns[0][\"hwnd\"]), BM_CLICK" in wsrc
    assert "SendMessageW(int(btns[0][\"hwnd\"]), BM_CLICK" not in wsrc
    assert "WM_SETTEXT" in wsrc
    with open(os.path.join(ROOT, "adapters", "synchro_reference", "simtraffic_driver.py"), "r", encoding="utf-8") as f:
        ssrc = f.read()
    assert "TMultiRunFileList" in ssrc
    assert ">= 350" in ssrc
    assert "@(($env:ProgramData +" in ssrc
    print("[PASS] T15 防坑静态校验：BM_CLICK 异步、WM_SETTEXT 直写、TMultiRunFileList、350B 阈值")


def test_16_scaffold_and_e2e_dry_run() -> None:
    tmp = tempfile.mkdtemp(prefix="kit_e2e_")
    tpl_dir = os.path.join(ROOT, "orchestrator", "templates")
    try:
        for tpl in ("intersection", "arterial", "grid"):
            sc = new_project.scaffold_project("demo_" + tpl, tpl, tmp, tpl_dir)
            res = project_runner.run_project(sc["manifest_path"], CFG, ATLAS, dry_run=True, resume=False)
            assert res["ok"] and res["utdf_all_valid"]
            assert os.path.isfile(res["summary_csv"]) and os.path.isfile(res["chart_png"])
            assert res["report_docx"]["ok"] and res["report_docx"]["size_mb"] < 4.4
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] T16 项目脚手架 + 端到端 dry-run（3 拓扑 -> CSV + PNG + DOCX < 4.4MB）")


def test_17_mcp_jsonrpc() -> None:
    r = synchro_mcp_server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r["result"]["serverInfo"]["name"] == "synchro11-universal-studio"
    r = synchro_mcp_server.handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tools = r["result"]["tools"]
    tool_names = {t["name"] for t in tools}
    assert len(tools) >= 8, "tools/list must expose at least the 8 base Synchro tools"
    assert EXPECTED_SYNCHRO_8_TOOLS.issubset(tool_names), "missing Synchro tools: {}".format(
        sorted(EXPECTED_SYNCHRO_8_TOOLS - tool_names)
    )
    r = synchro_mcp_server.handle_jsonrpc_request({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "evaluate_traffic_metrics",
                   "arguments": {"metric_type": "synchro_pi", "params": {"total_delay_sec": 7200, "total_stops": 360}}},
    })
    assert json.loads(r["result"]["content"][0]["text"])["pi"] == 3.0
    print("[PASS] T17 Stdio JSON-RPC 2.0 MCP 握手与 8+ 工具分发")


def test_18_config_and_structure_completeness() -> None:
    required = [
        "README.md", "requirements.txt", "docs/AUTOMATION_MIGRATION_GUIDE.md",
        "config/default_platform_config.json", "config/ui_atlas_normalized.json",
        "core/win32_core.py", "core/window_docker.py", "core/browser_helper.py",
        "core/adaptive_locator.py", "core/auto_calibrator.py", "core/modal_watchdog.py",
        "core/process_cleanup.py", "core/state_machine.py",
        "adapters/synchro_reference/synchro_driver.py",
        "adapters/synchro_reference/simtraffic_driver.py",
        "adapters/new_project_template/adapter.py",
        "orchestrator/project_runner.py", "mcp/synchro_mcp_server.py", "tests/test_platform_suite.py",
    ]
    for rel in required:
        assert os.path.isfile(os.path.join(ROOT, rel)), "Missing: " + rel

    with open(CFG, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    assert cfg["safety_policy"]["forbid_ctrl_a"] is True
    assert cfg["locator_policy"]["enable_cache"] is True
    assert cfg["aux_window_policy"]["allowed_process_names"]
    private_owner = "Earth" + "ling"
    for v in cfg.values():
        if isinstance(v, str):
            assert "TRAFFIC" + "_STUDY" not in v and private_owner not in v
    print("[PASS] T18 套件结构完整性 + 配置纯净度校验（无私有绝对路径）")


def test_19_ui_atlas_schema() -> None:
    with open(ATLAS, "r", encoding="utf-8") as f:
        atlas = json.load(f)
    assert "synchro_ribbon_tabs" in atlas and "synchro_ribbon_actions" in atlas and "dialogs" in atlas
    for name, spec in atlas["synchro_ribbon_tabs"].items():
        assert "roi" in spec and "ocr" in spec, name
    with open(os.path.join(ROOT, "adapters", "new_project_template", "config", "ui_atlas_blank.json"), "r", encoding="utf-8") as f:
        blank = json.load(f)
    assert set(["main_window", "ribbon_tabs", "ribbon_actions", "dialogs"]).issubset(blank.keys())
    print("[PASS] T19 UI 图谱架构（已标定图谱 + 空白模板结构）")


def test_20_auto_calibrator_dry_run() -> None:
    cal = auto_calibrator.calibrate_app_ui(CFG, ATLAS, dock_mode_override="left_half", dry_run=True)
    assert cal["status"] == "dry_run_ok" and cal["dock_mode"] == "left_half"
    assert auto_calibrator.calibrate_synchro_ui(CFG, ATLAS, dry_run=True)["status"] == "dry_run_ok"
    print("[PASS] T20 零人工自校准器 dry-run（含通用名与 Synchro 兼容别名）")


if __name__ == "__main__":
    test_01_static_purity_no_banned_gui_lib_no_private_paths()
    test_02_ctrl_a_safety_block()
    test_03_dpi_window_dock_math()
    test_04_three_tier_locator_projection()
    test_05_window_docker_strict_whitelist()
    test_06_browser_new_window_isolation()
    test_07_utdf_topologies_and_split_shift()
    test_08_report_parsers()
    test_09_metrics_calculators()
    test_10_modal_watchdog_and_process_cleanup()
    test_11_checkpoint_state_machine()
    test_12_adapter_registry_and_template()
    test_13_synchro_driver_dry_run()
    test_14_simtraffic_driver_dry_run()
    test_15_hardening_static_checks()
    test_16_scaffold_and_e2e_dry_run()
    test_17_mcp_jsonrpc()
    test_18_config_and_structure_completeness()
    test_19_ui_atlas_schema()
    test_20_auto_calibrator_dry_run()
    print("\nALL 20/20 PLATFORM VERIFICATION TESTS PASSED!")
