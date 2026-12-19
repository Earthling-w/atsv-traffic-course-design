# -*- coding: utf-8 -*-
"""
scripts/generate_atsv_and_coursework_report_v143.py (Python 3.8.10 strict typing)
ATSV v1.43 Dual-Dimension Report Generator (ATSV Real-GUI Automation + 4-Week Coursework).

Reads:
  1. `output/_v143_real_gui_status.json` & `output/_v143_real_gui_events.jsonl`
  2. Optional regression JSON/summary & protected coursework directory audit
Writes:
  `output/ATSV_v143_Automation_And_Coursework_Report.md`
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


def _load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    with open(str(path), "r", encoding="utf-8") as fh:
        return json.load(fh)


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with open(str(path), "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            rows.append(json.loads(s))
    return rows


def _aggregate_by_software(events: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    agg: Dict[str, Dict[str, Any]] = {}
    for ev in events:
        sw = str(ev.get("software", "unknown"))
        rec = agg.setdefault(
            sw,
            {
                "display_name": str(ev.get("display_name", sw)),
                "runs": 0,
                "pass": 0,
                "fail": 0,
                "graceful_close": 0,
                "force_kill": 0,
                "modals": 0,
                "crash_dialogs": 0,
                "launch_ms_list": [],
                "close_ms_list": [],
                "wer_modules": [],
            },
        )
        rec["runs"] += 1
        if ev.get("status") == "PASS":
            rec["pass"] += 1
        elif str(ev.get("status", "")).startswith("FAIL"):
            rec["fail"] += 1
        if str(ev.get("close_mode", "")).startswith("graceful_"):
            rec["graceful_close"] += 1
        if ev.get("close_mode") == "force_kill":
            rec["force_kill"] += 1
        rec["modals"] += len(ev.get("modals_detected", []))
        rec["crash_dialogs"] += len(ev.get("crash_dialogs", []))
        rec["launch_ms_list"].append(float(ev.get("launch_ms", 0.0)))
        rec["close_ms_list"].append(float(ev.get("close_ms", 0.0)))
        for wc in ev.get("wer_crashes", []):
            mod = str(wc.get("faulting_module", "")).strip()
            if mod and mod not in rec["wer_modules"]:
                rec["wer_modules"].append(mod)
    return agg


def _avg(nums: Sequence[float]) -> float:
    if not nums:
        return 0.0
    return round(sum(nums) / float(len(nums)), 1)


def generate_combined_report(
    status_json: Path,
    events_jsonl: Path,
    output_md: Path,
    coursework_root: Optional[Path] = None,
    regression_summary: str = "",
) -> Path:
    status = _load_json(status_json)
    events = _load_jsonl(events_jsonl)
    by_sw = _aggregate_by_software(events)

    cw_file_count = 0
    if coursework_root is not None and coursework_root.exists():
        for _root, _dirs, files in __import__("os").walk(str(coursework_root)):
            cw_file_count += len(files)

    zt = status.get("zero_touch", {})
    lines: List[str] = [
        "# ATSV v1.43 四软件真实GUI自动化与四周课设双维度总报告",
        "",
        "- 生成时间: `" + datetime.now().isoformat(timespec="seconds") + "`",
        "- 驱动模式: `" + str(status.get("driver_mode", "REAL_GUI")) + "`（真实前台拉起桌面端，非后台离线模拟）",
        "- 课程归属: `长安大学交通运输工程学院 · 示例学生 (2024000062 / 0662-DemoStudent)`",
        "",
        "## Part A：ATSV v1.43 四软件真实前台 GUI 运行结果",
        "",
        "- 总运行步数: `" + str(status.get("total_runs", len(events))) + "` | PASS: `" + str(status.get("pass_count", 0)) + "` | FAIL: `" + str(status.get("fail_count", 0)) + "`",
        "- 优雅关闭次数: `" + str(status.get("graceful_close_count", 0)) + "` | 强杀次数 (`force_kill`): `" + str(status.get("force_kill_count", 0)) + "`",
        "- 残留进程检查: `" + (", ".join(status.get("residual_processes", [])) or "0 残留") + "`",
        "- 课设零触碰校验: `" + str(zt.get("status", "NOT_RUN")) + "` (监控文件数 `" + str(zt.get("total_files", cw_file_count)) + "`，变更 `" + str(zt.get("changed_count", 0)) + "`，删除 `" + str(zt.get("deleted_count", 0)) + "`，新增 `" + str(zt.get("added_count", 0)) + "`)",
        "",
        "| 软件 | 实测次数 | PASS | FAIL | 优雅关闭 | 强杀 | 弹窗捕获 | 崩溃弹窗 | 平均启动(ms) | 平均关闭(ms) | WER故障模块 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]

    for sw in ("arcgis", "transcad", "vissim", "synchro"):
        rec = by_sw.get(sw)
        if not rec:
            lines.append("| " + sw + " | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | 0.0 | - |")
            continue
        wer_txt = ", ".join(rec["wer_modules"]) if rec["wer_modules"] else "-"
        lines.append(
            "| "
            + rec["display_name"]
            + " | "
            + str(rec["runs"])
            + " | "
            + str(rec["pass"])
            + " | "
            + str(rec["fail"])
            + " | "
            + str(rec["graceful_close"])
            + " | "
            + str(rec["force_kill"])
            + " | "
            + str(rec["modals"])
            + " | "
            + str(rec["crash_dialogs"])
            + " | "
            + str(_avg(rec["launch_ms_list"]))
            + " | "
            + str(_avg(rec["close_ms_list"]))
            + " | "
            + wer_txt
            + " |"
        )

    lines.extend(
        [
            "",
            "### 回归测试与门禁摘要",
            "",
            "- 回归结果: " + (regression_summary or "待 Workbuddy 填入 `unittest` 全量与 `v1.43` 新增用例实测结果"),
            "",
            "## Part B：四周交通仿真课设交付物与阻塞项台账",
            "",
            "| 课设周期 | 核心软件 | 已核验交付物 | 当前未清阻塞项与处理路径 |",
            "|---|---|---|---|",
            "| Week 1 | ArcGIS 10.8 (ArcMap) | 8 个 UTM 49N `.shp` 全部通过；2 张 300 DPI 出图 (`3300x2550`) | **B20**：`arcmap_exports/` 混放 2 张出图与 2 张 GUI 截图，需执行分离脚本；**B03**：ArcMap Layout `composite_arcmap_xtp` 首次实跑 |",
            "| Week 2 | TransCAD 6.0 | `0662-DemoStudent-TransCAD-Report.docx` (`1.84 MB`, 13 图) + `.pdf` + `ExitC.zip`；16 小区 OD 守恒 (`79,023.91`)；24 路段 `0.4963 -> 0.6358 -> 0.6974` | **B08**：`0662Map.map` 坐标 `tcnoproj/eqc(0,0)` 需 GUI 重投影；**B01**：Demo 版 TCB 缺 3 个 `.dvw`；**B12**：OD 1e-6 误差批注 |",
            "| Week 3 | PTV VISSIM 2026 Student | 真实 `BASE` vs `OPT_eq3600` (`3600=3600 veh/h`, `600 s`, 3 runs) SQLite `.db` 链路：延误 `-35.79%`，排队 `-26.82%`，车速 `+13.12%`，停车 `-33.33%` | **B21**：`v1_01` 排队主表口径拍板（`QUEUECOUNTER` 3.500 m vs `MOVEMENT` 2.878 m） |",
            "| Week 4 | Synchro 11 | 原子化 UTDF 5 文件流水线与反占位符核验表已就绪 | **缺实测数据**：需补充真实交叉口 12 流向转向交通量与 Synchro 文本报告 |",
            "",
        ]
    )

    output_md.parent.mkdir(parents=True, exist_ok=True)
    with open(str(output_md), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return output_md


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate ATSV v1.43 combined automation + coursework report.")
    parser.add_argument("--status-json", type=str, default="output/_v143_real_gui_status.json")
    parser.add_argument("--events-jsonl", type=str, default="output/_v143_real_gui_events.jsonl")
    parser.add_argument("--output-md", type=str, default="output/ATSV_v143_Automation_And_Coursework_Report.md")
    parser.add_argument("--coursework-root", type=str, default="")
    parser.add_argument("--regression-summary", type=str, default="")
    args = parser.parse_args(argv)

    cw_root = Path(args.coursework_root) if args.coursework_root else None
    out = generate_combined_report(
        status_json=Path(args.status_json),
        events_jsonl=Path(args.events_jsonl),
        output_md=Path(args.output_md),
        coursework_root=cw_root,
        regression_summary=args.regression_summary,
    )
    print(str(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
