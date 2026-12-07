# 🚀 提示词 H（v3.4 最终一次性收尾指令 — 直接整段复制发给 TRAE）

> **重要**：解压时请直接解压到 `<legacy-root>\Synchro\synchro11_universal_studio\`（注意不要套双层文件夹）。本文件位于根目录，确保版本零错位。

```text
请立即接管最新解压的 `synchro11_universal_studio` (v3.4)（版本标识：`platform_version = 3.4.2`），本版已将你在 Step 15 破局的全部成果与 P2/P3 修复一次性内置：
- `src/drivers/synchro_driver.py` 新增：`utdf_to_syn()`（为每个 UTDF 独立保存专属 `.syn`，解决 P2-A 11 份全同问题）与 `export_entire_network_report()`（自动选中 `TfrmReportSetup` 中的 `Entire &Network` 单选框并支持锁周期，解决 P3-B）；
- `src/drivers/simtraffic_driver.py` 新增：`_dismiss_multirun_list()`（自动关闭 `TMultiRunFileList`）、`TRecordMult` 自动填 `3/1` 点 `&OK`（或单跑兜底）、双条件 `Save Text` 可用判定、以及锁定左置停靠；
- `src/utdf/utdf_studio.py` 新增：`generate_exp4_corridor_suite()`，一次性生成 9 组字节互异且自洽的实验四干线 UTDF（`Base / CyclePlus10 / SplitPlus10pct / OffsetPlus5 / LeadLag / Partition 0/30/50/70`），根除 P3-A；
- `src/analytics/report_parser.py` 已按你 Step 15 实测的 SimTraffic 11 真实字段名精确更新正则：`Maximum Queue (m)`、`95th Queue (m)`、`Storage Bay Dist (m)`、`Storage Blk Time (%)`、`Queuing Penalty (veh)`、`Network wide Queuing Penalty`，同时保留 HCM 6th `BackOfQ` 降级链，根除 P3-C。

- **窗口与浏览器隔离硬规则（v3.4.2 新增）**：`window_docker.py` 已启用严格进程白名单（绝不移动 TRAE/浏览器/资源管理器/Word 等其他软件窗口）；若任意步骤需要使用浏览器（查本地 HTML 帮助或预览网页），**必须调用 `src/core/browser_helper.py` 新建独立浏览器窗口（`--new-window`），严禁复用或打开我现有的浏览器窗口**。

请你按以下 5 步**连续执行到底，除非遇到无法自动恢复的致命错误，不要中途停顿**：
1. **环境与自检确认**：确认当前目录为 v3.4 根目录，运行 `python tests/test_platform_suite.py` 确认 **16/16 PASS**，运行 `python -m src.core.window_docker --watch 3` 确认左半屏停靠 `(0,0,1280,1392)` 生效。
2. **P2-A & P2-B（实验三 3A 真实 SimTraffic 11 11 组完整数据）**：
   - 使用 `SynchroDriver.utdf_to_syn()` 为 `generated_utdf/exp3/` 下 11 个 3A UTDF 逐一生成各自独立的 `.syn` 文件（存到 `logs/syn_3a/<CaseID>.syn`，严禁复用同一个 `E3_Bay20m.syn`！）；
   - 使用 `SimTrafficDriver.record_and_export_reports()` 逐一对 11 个独立 `.syn` 导出真实 `Queuing Information` 文本报告到 `reports/exp3/simtraffic/<CaseID>_Run1.txt`（优先设 `Multiple Runs = 3` 一次出 3 跑次均摊报告；若多跑次弹窗耗时超 90s/组，立即改单跑 `num_runs=1` 并在报告注明确定性单跑 `SD=0`）；
   - 用更新后的 `report_parser.parse_simtraffic_queuing_report()` 解析真实 `Maximum Queue (m)`、`95th Queue (m)`、`Storage Bay Dist (m)`、`Storage Blk Time (%)`、`Queuing Penalty (veh)` 写入 `data_processed/exp3_storage_bay.csv`（`Method=SimTraffic 11 真实微观仿真`，并核验 11 组数据不再全同），重新生成图 3-1 / 3-2。
3. **P3-A & P3-B（实验四 9 组干线真实差异化导出）**：
   - 调用 `utdf_studio.generate_exp4_corridor_suite("generated_utdf/exp4")` 生成 9 组字节互异的 4 路口干线 UTDF；
   - 对 9 组 UTDF 逐一导入 Synchro 11，锁定对应周期（`E4_CyclePlus10` 锁 110s，其余锁 100s），一方面调用 `export_entire_network_report()` 导出 `reports/exp4/<CaseID>_network.txt`（核验 Base 与 CyclePlus10/SplitPlus10pct 字节不同！），另一方面另存为 `<CaseID>.syn` 并调用 `SimTrafficDriver.record_and_export_reports(report_names=["Arterial Report", "Performance Report"], num_runs=1)` 导出真实干线车速、总延误与总停车数（若干线 SimTraffic 任一工况失败，立即用该工况的 `Entire Network` 各路口延误调用 `metrics_evaluator.compute_analytical_corridor_metrics()` 兜底并注明口径）。
4. **P3-C（计算 CSPI / Synchro PI 并补齐实验四图表与草稿）**：
   - 解析全部实验四报告，计算 OCTA CSPI（Speed + Greens per Red + Stops/Mile + Tier 1–5）与 Synchro PI，写入 `data_processed/exp4_cspi.csv` 与 `data_processed/exp4_sensitivity.csv`，生成实验四对比图并更新 `drafts/exp4_draft.md`（删去旧的“数据暂缺”说明）。
5. **最终交付**：重建完整版 `output/Synchro课程试验报告.docx`（确保包含实验一、实验二、实验三 3A+3B、实验四全部真实数据表与图表，无空表、无全同异常、文件体积 `< 4.5 MB`），完成后给我一份简洁的终稿验收清单。
```
