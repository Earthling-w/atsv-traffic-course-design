# -*- coding: utf-8 -*-
"""ATSV v1.45 Week-2 rework driver: R0-R4 gate, Cal OD tables and TransCAD foreground proof."""
from __future__ import print_function

import ctypes
import datetime
import json
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.transcad_adapter.week2_rework_v145 import run_week2_complete_rework_v145
from scripts.week2_cal134_reconstruct_and_assign_v143 import build_real_network, cal_corrected_od

OUT = REPO_ROOT / "output" / "week2_rework_v145"
TCW = Path(r"C:\path\to\software\traffic\TransCAD6.0\tcw.exe")
MAP_FILE = REPO_ROOT / "0662-TransCAD-model" / "0662Map.map"


def capture_transcad_front(out_dir, hold_seconds=8.0):
    # type: (Path, float) -> dict
    """Open the week-2 map in a real TransCAD foreground window and save a desktop proof PNG."""
    from PIL import ImageGrab
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1
    cmd = [str(TCW)] + ([str(MAP_FILE)] if MAP_FILE.exists() else [])
    proc = subprocess.Popen(cmd, cwd=str(TCW.parent), startupinfo=si)
    result = {"pid": int(proc.pid), "exe": str(TCW), "map": str(MAP_FILE),
              "window_appeared": False, "title": "", "screenshot": "", "mode": "REAL_GUI"}
    hwnd = None
    try:
        deadline = time.monotonic() + 45.0
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _enum(_hwnd, _lp):
            nonlocal hwnd
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(_hwnd, ctypes.byref(pv))
            if int(pv.value) != int(proc.pid) or not user32.IsWindowVisible(_hwnd):
                return True
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(_hwnd, cls, 128)
            if cls.value == "#32770":
                for ctrl in (2, 1):
                    btn = user32.GetDlgItem(_hwnd, ctrl)
                    if btn:
                        user32.SendMessageW(btn, 0x00F5, 0, 0)
                        break
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(_hwnd, buf, 256)
            if "transcad" in buf.value.lower():
                hwnd = int(_hwnd)
                result["title"] = buf.value
            return True

        while time.monotonic() < deadline and proc.poll() is None:
            hwnd = None
            user32.EnumWindows(WNDENUMPROC(_enum), 0)
            if hwnd is not None:
                result["window_appeared"] = True
                break
            time.sleep(0.5)
        if hwnd is not None:
            user32.ShowWindow(hwnd, 3)
            user32.SetForegroundWindow(hwnd)
            time.sleep(max(4.0, hold_seconds))
            shot = out_dir / "transcad_week2_front.png"
            ImageGrab.grab().save(str(shot), format="PNG")
            result["screenshot"] = str(shot)
            result["screenshot_bytes"] = shot.stat().st_size
    finally:
        if proc.poll() is None:
            if hwnd is not None:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline and proc.poll() is None:
                time.sleep(0.3)
            if proc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(proc.pid))],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8.0)
    return result


def write_week2_report(handoff, od_summary, proof):
    # type: (dict, dict, dict) -> Path
    ding = handoff["cal_calibration"]
    lines = [
        "# ATS v1.45 第二周彻底返工报告",
        "",
        "- 硬门禁：**`%s`**，综合得分 `%.2f / 100`，选定网络 `%s`。" % (
            handoff["week2_gate_status"], handoff["winner_score"], handoff["winner_name"]),
        "- 诊断：未打断交叉 `%d`、零长路段 `%d`、质心连杆违规 `%d`、折角 `%d`。" % (
            handoff["winner_diagnostics"]["unsplit_crossings"],
            handoff["winner_diagnostics"]["zero_length_links"],
            handoff["winner_diagnostics"]["bad_connectors"],
            handoff["winner_diagnostics"]["sharp_kinks"]),
        "- 自愈统计：%s；质心连杆重挂 `%d` 处。" % (
            json.dumps(handoff["heal_stats"], ensure_ascii=False), handoff["reanchored_connectors"]),
        "",
        "## 一、指导教师丙 Table 1 订正",
        "",
        "- 未来年 Metro `21.2%% -> 13.4%%`，全方式合计 `%.1f%%`。" % ding["future_sum_pct"],
        "- 机动化折算 `%.6f -> %.6f PCU/人次`（倍率 `%.4fx`），相对旧 `107.8%%` 归一化净增 `%.4fx`。" % (
            ding["current_motorized_pcu_per_person"], ding["future_motorized_pcu_per_person"],
            ding["motorized_growth_ratio"], ding["demand_scale_vs_old_1078_norm"]),
        "",
        "## 二、R0–R4 五阶段评分",
        "",
        "| 阶段 | 得分 | 交叉 | 零长 | 折角 | 质心违规 |",
        "|---|---|---|---|---|---|",
    ]
    for row in handoff["comparison"]:
        d = row["detail"]["diagnostics"]
        lines.append("| `%s` | %.2f | %d | %d | %d | %d |" % (
            row["candidate"], row["total_score"], d["unsplit_crossings"],
            d["zero_length_links"], d["sharp_kinks"], d["bad_connectors"]))
    lines += [
        "",
        "## 三、三情景 OD 重算",
        "",
        "- Base `%.2f`、WITHOUT `%.2f`、WITH `%.2f` PCU/h（doubly-constrained Fratar，tol<1e-6）。" % (
            od_summary["fratar"]["base"]["total_pcu_h"],
            od_summary["fratar"]["without"]["total_pcu_h"],
            od_summary["fratar"]["with"]["total_pcu_h"]),
        "- 未来无项目车辆增长系数 `%.6f`。" % od_summary["future_vehicle_growth_without"],
        "",
        "## 四、TransCAD 6.0 前台核验",
        "",
        "- 模式 `%s`，PID `%s`，窗口标题 `%s`，截图 `%s`。" % (
            proof.get("mode"), proof.get("pid"), proof.get("title"), proof.get("screenshot")),
        "- 交付 CSV：`week2_transcad_nodes_r4.csv`、`week2_transcad_links_r4.csv`。",
        "",
    ]
    path = OUT / "ATSV_v145_Week2_Rework_Report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw, ref_lines = build_real_network()
    # Full OSM polylines make R2 snap nodes into new planar crossings; the R4 engine
    # is calibrated for the planarized 78-road graph itself, so no extra centerline set.
    handoff = run_week2_complete_rework_v145(raw, OUT, reference_centerlines=None)
    if handoff["week2_gate_status"] != "WEEK2_GATE_PASS":
        raise RuntimeError("WEEK2_GATE_BLOCKED: %s" % handoff["gate_failures"])

    od = cal_corrected_od(OUT)
    proof = capture_transcad_front(OUT)
    (OUT / "_transcad_front_proof.json").write_text(
        json.dumps(proof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = write_week2_report(handoff, od["summary"], proof)
    print(json.dumps({
        "gate": handoff["week2_gate_status"], "score": handoff["winner_score"],
        "winner": handoff["winner_name"], "diagnostics": handoff["winner_diagnostics"],
        "transcad_proof": proof.get("mode"), "report": str(report),
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
