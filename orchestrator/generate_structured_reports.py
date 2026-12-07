# -*- coding: utf-8 -*-
"""Generate 6 Structured Markdown Project Reports (<= 10 .md files, strictly v1.00)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from analytics.calibration_fitter import run_full_calibration_study
from diagnostics.root_cause_probes import run_all_probes
from orchestrator.long_run_sim_harness import run_long_simulation


def generate_six_md_reports(artifacts_dir: Path, out_dir: Path) -> List[str]:
    art = Path(artifacts_dir)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    fit_path = art / "calibration_fit_summary.json"
    probe_path = art / "probe_results.json"
    sim_path = art / "long_run_sim_summary.json"

    fit = json.loads(fit_path.read_text(encoding="utf-8")) if fit_path.exists() else run_full_calibration_study(art)
    probe = json.loads(probe_path.read_text(encoding="utf-8")) if probe_path.exists() else run_all_probes(KIT_ROOT, probe_path)
    sim = json.loads(sim_path.read_text(encoding="utf-8")) if sim_path.exists() else run_long_simulation(cycles=6, max_duration_sec=20.0, out_dir=art)

    bal = fit["models"]["balanced_ridge_cv"]
    dedup = fit["deduplication"]

    reports: Dict[str, str] = {
        "01_Executive_Status_v1.00.md": "\n".join([
            "# ATSV v1.00 阶段运行状态报告",
            "",
            "- **定位版本**：`v1.00`",
            "- **根源探针通过率**：`%d / %d`" % (probe["passed_count"], probe["total_probes"]),
            "- **数据集去重**：原始 `%d` 条 → 剔除同类冗余 `%d` 条 → 保留 `%d` 条" % (dedup["raw_count"], dedup["removed_count"], dedup["kept_count"]),
            "- **拟合健康度**：`Val_R2 = %.4f`, `Test_R2 = %.4f`, `Overfit_Gap = %.4f`" % (bal["val_r2"], bal["test_r2"], bal["overfit_gap"]),
            "- **连续仿真完成轮次**：`%d / %d`（耗时 `%.3fs`）" % (sim["cycles_completed"], sim["cycles_requested"], sim["elapsed_sec"]),
            "",
            "> 本报告仅反映 `v1.00` 阶段实测状态，后续工程推进须经用户明确许可。",
        ]),
        "02_I01_I12_Fix_Verification.md": "\n".join([
            "# I01–I12 缺陷修复与验证说明 (v1.00)",
            "",
            "| 编号 | 修复模块 | 落地措施 |",
            "| :--- | :--- | :--- |",
            "| I01 | `mcp/atsv_mcp_server.py` | 后台线程池异步提交 + `gemini_job_status` 轮询 |",
            "| I02 | `bridge/gemini_api_client.py` | 缺 Key 统一归 `12` (`EXIT_SEND_OR_AUTH`) |",
            "| I03 | `bridge/gemini_exit_codes.py` | 拒答后 250 字转折词检测防误判 |",
            "| I04 | `bridge/gemini_api_client.py` | HTTP `404` 归入 `11` (`EXIT_INPUT`) |",
            "| I05 | `bridge/gemini_api_client.py` | 同时记录 `attempt_elapsed_sec` 与 `total_elapsed_sec` |",
            "| I06 | `bridge/gemini_exit_codes.py` | `MAX_TOKENS` 分配独立退出码 `16` |",
            "| I07 | 双通道统一 | 空候选与空回复统一退出码 `13` |",
            "| I08 | `sandbox_tests/gemini_submit_doc.py` | 扩展 Toast/Banner 选择器与网络 429 监听 |",
            "| I09 | `sandbox_tests/gemini_submit_doc.py` | copy-anchor 排除用户提问容器 |",
            "| I10 | `sandbox_tests/gemini_submit_doc.py` | `resume=False` 默认不写 state + `--clean-state` |",
            "| I11 | `mcp/atsv_mcp_server.py` | 同时注册 `gemini_consult_doc` 与 `gemini_ask_doc` |",
            "| I12 | `diagnostics/root_cause_probes.py` | 提供无 Key 离线验证与长时仿真路径 |",
        ]),
        "03_Dataset_Dedup_and_Fit_Report.md": "\n".join([
            "# 多元数据集去重与过拟合/欠拟合消除报告 (v1.00)",
            "",
            "## 1. 同类样本去重统计",
            "- 原始样本：`%d`，剔除同质样本：`%d`，保留异构样本：`%d`" % (dedup["raw_count"], dedup["removed_count"], dedup["kept_count"]),
            "",
            "## 2. 三模型消融对比",
            "| 模型方案 | Train R2 | Val R2 | 间隙 | 判定 |",
            "| :--- | :---: | :---: | :---: | :--- |",
            "| 欠拟合单特征线性 | %.4f | %.4f | %.4f | %s |" % (fit["models"]["underfit_linear_1f"]["train_r2"], fit["models"]["underfit_linear_1f"]["val_r2"], fit["models"]["underfit_linear_1f"]["gap"], fit["models"]["underfit_linear_1f"]["status"]),
            "| 过拟合 7 次无正则化 | %.4f | %.4f | %.4f | %s |" % (fit["models"]["overfit_poly7_unreg"]["train_r2"], fit["models"]["overfit_poly7_unreg"]["val_r2"], fit["models"]["overfit_poly7_unreg"]["gap"], fit["models"]["overfit_poly7_unreg"]["status"]),
            "| 物理交互 + 5-Fold Ridge CV | %.4f | %.4f | %.4f | %s |" % (bal["train_r2"], bal["val_r2"], bal["overfit_gap"], bal["status"]),
        ]),
        "04_HXL_Simulation_Results.md": "\n".join([
            "# 西安海亮新英里 (HXL) 多场景仿真压测报告 (v1.00)",
            "",
            "- **规范化未来小汽车出行比例**：`%.2f%%`" % (sim["table1_normalized_future_auto_share"] * 100.0),
            "- **识别最差 5 处高饱和路段**：" + ", ".join("%s (V/C=%.3f)" % (w["road"], w["vc"]) for w in sim["worst_5_facilities"]),
            "- **估算配建停车需求**：`%d` 个泊位" % sim["last_cycle_snapshot"]["parking_demand_spaces"],
            "",
            "## 末轮四场景核心指标对比",
            "| 场景 | 平均 V/C | 最大 V/C | 平均延误 (s) |",
            "| :--- | :---: | :---: | :---: |",
        ] + [
            "| %s | %.4f | %.4f | %.2f |" % (k, v["avg_vc"], v["max_vc"], v["avg_delay_s"])
            for k, v in sim["last_cycle_snapshot"]["scenarios"].items()
        ]),
        "05_Root_Cause_Probe_Findings.md": "\n".join([
            "# 5 大根源检查探针真实发现报告 (v1.00)",
            "",
            "| 探针 | 状态 | 关键发现 |",
            "| :--- | :---: | :--- |",
        ] + [
            "| %s | %s | %s |" % (p["probe"], "PASS" if p["passed"] else "FAIL", json.dumps({k: v for k, v in p.items() if k not in ("probe", "passed")}, ensure_ascii=False))
            for p in probe["probes"]
        ]),
        "06_Next_Phase_Action_Plan.md": "\n".join([
            "# 下一阶段待授权行动清单 (v1.00)",
            "",
            "1. 核查说明书 Table 1 未来年方式分担总和 `107.8%` 的归一化处理口径是否与课程指导教师确认。",
            "2. 在获得 `GEMINI_API_KEY` 后执行 1 次联网实测验证 REST 通道真实 HTTP 200 链路。",
            "3. 针对识别出的西沣路、唐延南路、西部大道等高 V/C 路段，等待用户授权后推进 Synchro 11 与 VISSIM 2026 实体路网建模。",
        ]),
    }

    written: List[str] = []
    for fname, content in reports.items():
        p = out / fname
        p.write_text(content, encoding="utf-8")
        written.append(str(p))
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate 6 Structured MD Reports for ATSV v1.00")
    parser.add_argument("--artifacts-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    files = generate_six_md_reports(Path(args.artifacts_dir), Path(args.out_dir))
    print(json.dumps({"report_count": len(files), "files": files}, indent=2, ensure_ascii=False))
