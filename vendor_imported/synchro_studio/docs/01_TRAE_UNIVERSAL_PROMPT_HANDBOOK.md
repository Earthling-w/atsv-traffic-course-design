# TRAE 万能提示词手册（零人工值守 × 任意课程设计）

以下 4 组提示词均经过结构化设计，直接整段复制发送给 TRAE 即可。所有提示词均强制要求 TRAE **持续执行、不随意暂停询问、严禁使用 `pyautogui` 和 `Ctrl+A`**。

---

## 提示词 A：首次部署、离线自检与当前屏幕自校准
> 适用场景：刚解压平台，或刚换了显示器/分辨率/DPI 缩放比例。

```text
请立即接管当前工作区 `synchro11_universal_studio`，先阅读 `.agents/skills/synchro11-universal-operator/SKILL.md` 和 `config/default_platform_config.json`。
请连续完成以下步骤，除非遇到无法自动恢复的致命错误，否则不要停下来问我：
1. 检查本机 Python 版本（应为 3.8+）与 `config/default_platform_config.json` 中的 `synchro_exe` 是否存在；如不存在请在本机常见盘符自动搜索 `Synchro11.exe` 并更新配置。
2. 运行全栈离线自检：`python tests/test_platform_suite.py`，确认全部测试 100% PASS。
3. 运行零人工界面自校准：`python -m src.core.auto_calibrator`，自动适配我当前的屏幕分辨率、DPI 缩放和 Synchro 11 窗口大小，生成 `config/ui_calibration_cache.json`。
4. 全部完成后，用简洁的中文向我汇报：自检结果、检测到的显示器工作区与 DPI 缩放、OCR 命中率，以及是否已就绪。
```

---

## 提示词 B：全新大型课程设计全自动落地（从任务书到 Word 报告）
> 适用场景：后续拿到新的交通工程课程设计任务书（PDF/Word/文本）。只需把 `【任务书路径】` 和 `【项目英文名】` 替换掉即可。

```text
请阅读 `.agents/skills/synchro11-universal-operator/SKILL.md` 和 `docs/03_COURSE_DESIGN_TEMPLATES_GUIDE.md`，现在我要基于任务书完成一个完整的 Synchro 11 / SimTraffic 11 课程设计，要求全程零人工值守一次跑完：
- 课程设计任务书路径：【在这里填任务书路径，例如 briefs/course_design_2026.pdf】
- 目标项目名称：【在这里填项目英文名，例如 chd_arterial_course_design】

请你按以下流水线连续执行，不要中途停顿：
1. 仔细解析任务书，提取：路网拓扑（单交叉口 / N 路口干线 / M×N 区域路网）、路口间距、车速、车道渠化、进口道流量、饱流率、对比方案矩阵、是否需要 SimTraffic 仿真、以及需要计算的评价指标（延误/LOS/排队溢流/OCTA CSPI/Synchro PI/PCD）。
2. 调用 `python -m src.orchestrator.new_project --name <目标项目名称> --template <intersection|arterial|grid>` 创建项目脚手架。
3. 将任务书的全部参数与多方案矩阵完整写入 `projects/<目标项目名称>/manifest.json`（如需自定义复杂参数或双环绿信比迁移，可直接调用 `src/utdf/utdf_studio.py`）。
4. 先用 `--dry-run` 验证全流程与所有 UTDF 文件的 UTF-8-BOM + 纯 CRLF 校验通过：
   `python -m src.orchestrator.project_runner --manifest projects/<目标项目名称>/manifest.json --dry-run`
5. 干跑通过后，立即去掉 `--dry-run` 启动实机零人工全自动运行：
   `python -m src.orchestrator.project_runner --manifest projects/<目标项目名称>/manifest.json`
6. 实机运行结束后，核查生成的 CSV 汇总表、高清图表以及 Word 报告（确保无 NaN、无乱码、Word 体积 < 4.4 MB），并把最终成果文件路径、核心数据对比结论发给我。
```

---

## 提示词 C：断点续跑与自动排错
> 适用场景：实机批量仿真中途因电脑弹窗、休眠或某一个方案导出超时而中断。

```text
刚才的无人值守任务在中途中断了。请你：
1. 读取 `projects/<目标项目名称>/state/run_state.json` 和最新报错日志，定位卡在哪个方案或哪个 UI 步骤。
2. 如果是窗口大小/OCR 识别漂移，先运行 `python -m src.core.auto_calibrator` 刷新当前窗口签名缓存；如果是有残留 `#32770` 或 `TfrmReportSetup` 弹窗，调用 `win32_core.close_stray_save_dialogs()` 清理。
3. 修复后直接重新执行 `python -m src.orchestrator.project_runner --manifest projects/<目标项目名称>/manifest.json`（利用断点续跑跳过已完成方案），直到整套项目与最终 Word 报告全部生成完毕再汇报。
```

---

## 提示词 D：只用现有 `.csv` UTDF 批量改参 + SimTraffic 验证
> 适用场景：老师直接发了一个基础 UTDF `.csv` 文件，要求你在其基础上做多方案敏感性分析。

```text
请以老师提供的基础 UTDF 文件 `【基础UTDF路径】` 为基准，使用 `src/utdf/utdf_studio.py` 与 `src/drivers/` 编写一个批处理脚本，自动生成以下敏感性方案并校验 UTF-8-BOM + 纯 CRLF：【列出要改的参数，例如左转展宽长度 30/45/60/75/90m，或主路绿信比 +4/+8/+12s】，随后全自动执行 Synchro 11 双原生导出与 SimTraffic 11 3 种子仿真，最终汇总为 CSV、图表和 Word 报告。严禁使用 `pyautogui` 和 `Ctrl+A`，全程不暂停。
```

---

## 提示词 E（v3.1 实战专用）：SimTraffic 快捷方式自动解析 + 3A 真实仿真 + 实验四全自动收尾
> 适用场景：本机开始菜单存在 `SimTraffic 11` 快捷方式（但安装目录无独立 `SimTraffic11.exe`），需要一键收尾实验三 3A（33 份 SimTraffic 报告）、实验四（4 路口干线）与完整终稿 Word。

```text
请立即使用最新解压的 `synchro11_universal_studio` (v3.1) 接管收尾工作。我已核实本机开始菜单 `Traffic` 中已安装 `SimTraffic 11`（`Synchro11.exe` 61 MB + `SimTraffic11_Icon.ico`），且 v3.1 已内置 Start Menu `.lnk` 快捷方式解析器、`Confirm Save Changes` 自动处理器以及 `auto_calibrator --dock-mode` 参数。

请连续执行以下 4 步，除非遇到无法自动恢复的致命错误，不要停顿：
1. 运行 `python tests/test_platform_suite.py` 确认 v3.1 全部自检 PASS，再执行 `python -m src.core.auto_calibrator --dock-mode left_half` 校准当前显示器左半屏缓存。
2. 调用 `src.drivers.simtraffic_driver.resolve_simtraffic_shortcut()` 解析本机 `SimTraffic 11` 快捷方式的真实 `TargetPath` 与 `Arguments`，同步更新 `<legacy-root>\Synchro\_kit_zero_human\src\simtraffic_auto_driver.py`，先单工况验证 `E3_Bay20m` 成功导出排队阻塞 `.txt`，再一次性无人值守跑完 3A 全部 33 份 SimTraffic 报告并生成 `data_processed/exp3_storage_bay.csv`。
3. 无需人工建网：直接用 `_kit_zero_human/src/exp4_corridor_utdf_generator.py`（或 `utdf_studio.generate_arterial_corridor`）生成的 4 路口干线 UTDF（350/450/400 m）在 Synchro 11 中自动跑完周期+10s / 绿信比+10% / 相位差+5s / Lead-Lag / Partition Network（0/30/50/70）的导出与指标解析。
4. 把 `fix_exp3_3b_phasing.py` 的相位编码逻辑合入 `exp3_3b_utdf_builder.py --mode gen-9`（根除 P27 回归），并最终重建完整版 `output/Synchro课程试验报告.docx`（包含实验一~四全部表格与高清图表，严格确保体积 < 4.5 MB），全部完成后向我汇报最终成果。
```

---

## 提示词 F（v3.2 最终收尾专用）：10 分钟 SimTraffic 提速攻坚 + 自动 Synchro 原生排队兜底 + 实验四全自动完结
> 适用场景：已确认 `"Synchro11.exe" SimTraffic "<file>.syn"` 可正常启动，按“10 分钟提速攻坚 + 超时自动兜底”策略确保今天 100% 交付完整作业报告。

```text
请覆盖解压最新 `synchro11_universal_studio` (v3.2)（已内置 Step 11 的全部实机修复：PowerShell 数组括号、`PostMessageW(BM_CLICK)` 防模态死锁、清理 `.hst/.s3d` 与自动清除 `correspond` 模态框、不调整 SimTraffic 窗体尺寸、以及 Synchro 原生 `Q50/Q95/Storage` 溢流解析器）。

请连续执行以下流程，确保今天一次收尾，不中途停顿：
1. 运行 `python tests/test_platform_suite.py` 确认 **10/10 PASS**。
2. **10 分钟 SimTraffic 提速与导出攻坚（单工况 `E3_Bay20m`）**：
   - 使用 `SimTrafficDriver.launch_directly()` 启动并清除旧 `.hst/.s3d` 与 `correspond` 弹窗（不要对 SimTraffic 调 `SetWindowPos`）。
   - 点 `Options` 标签关闭 `Graphics`（或选 `Static` 静态模式），或使用 `Home → Record Simulation` 旁的 **Multiple Runs**（`Number of Runs = 3` + 关闭图形），验证 1 轮仿真能否在 30 秒内跑完并出现 `Run Number`。
   - 点 `Reports → Create Reports`，用 `EnumChildWindows` + OCR 定位 `Queuing and Blocking` 与 `Save Text` 导出 `.txt`。若单工况打通，立刻跑完 3A 全部工况。
3. **10 分钟自动兜底授权**：
   - 若 10 分钟内 SimTraffic 仍无法提速至 <60 秒/次或 `Create Reports` 弹窗无法稳定导出，立即切换为 **Synchro 11 原生排队模型**：批量将 3A 的 11 份 UTDF 在 Synchro 11 中导出 `LVT + HCM 6th`，调用 `report_parser.parse_synchro_queue_spillback()` 提取 `Queue Length 50th / 95th`、`Storage Length` 与 `Q95/Storage` 溢流比写入 `data_processed/exp3_storage_bay.csv`（报告中如实注明分析方法）。
4. **实验四 + 终稿 Word 一次性收尾**：
   - 无需人工建网：直接用 `_kit_zero_human/src/exp4_corridor_utdf_generator.py`（或 `utdf_studio.generate_arterial_corridor`）生成的 4 路口干线 UTDF 导入 Synchro 11，自动跑完周期+10s / 绿信比+10% / 相位差+5s / Lead-Lag / Partition Network（0/30/50/70）导出与解析，补齐实验四表格与图表。
   - 合入 `fix_exp3_3b_phasing.py` 根除 P27，最终重建完整版 `output/Synchro课程试验报告.docx`（包含实验一~四全部内容且严格 `< 4.5 MB`）并汇总汇报。
```

---

## 提示词 G（v3.3 终极破局版）：`TRecordMult` 点 `&OK` 启动录制 + 左置停靠锁定 + 3A & 实验四一次收尾
> 适用场景：覆盖部署 v3.3 后，彻底打通 Step 14 P1 阻塞点（`TRecordMult` 未点 `&OK` 导致仿真根本没开始），并同步锁定左置窗体停靠、补齐实验三 3A（SimTraffic 主口径）与实验四（SimTraffic `Arterial Report` 主口径 / 透明 HCM 解析聚合兜底），全程零停顿一次跑完。

```text
请覆盖解压最新 `synchro11_universal_studio` (v3.3)，里面已经完整落盘了你在 Step 13 & Step 14 提出的全部硬验收要求与 P1 破局方案：
- **左置窗口硬约束已锁定**：新增 `src/core/window_docker.py`（过滤 0×0 `TApplication` 与 `#32770`），`config/default_platform_config.json` 已锁定 `simtraffic_dock_mode="left_half"` 与 `aux_window_policy`；
- **P1 关键根因已查明并写入 `SimTrafficDriver` 状态机**：`TRecordMult` 是多跑次输入弹窗（默认 5/1），上一轮因未点其 `&OK` 按钮才导致它挂起 120s 且仿真从未真正开始！v3.3 已内置 `handle_record_multiple_runs_dialog(num_runs=3, start_run=1)` 自动填 `3/1` 并用 `PostMessageW(BM_CLICK)` 点 `&OK`，随后执行双条件轮询（`TRecordMult` 消失 + 重开 `TfrmSimReportSetup` 后 `Save Text` 的 `IsWindowEnabled == True`）；
- **报告解析与实验四兜底已补齐**：`report_parser.py` 已内置 `parse_hcm_backofqueue()` 及 LVT→HCM 降级链；`metrics_evaluator.py` 已内置 `compute_analytical_corridor_metrics()`（透明标注 `Analytical HCM Aggregation (Fallback)`）。

请按以下顺序**连续执行到底，除非遇到无法自动恢复的致命错误，不要中途停顿**：
1. **验收自检与左置停靠**：
   - 运行 `python tests/test_platform_suite.py` 确认 **12/12 PASS**；
   - 运行 `python -m src.core.window_docker --watch 3` 确认 `count>=1` 且 Synchro/SimTraffic 客户区为左半屏 `(1,0,1279,1391)`。
2. **P1 单工况破局验证（`E3_Bay20m`）**：
   - 调用 v3.3 `SimTrafficDriver.record_and_export_reports()` 对 `E3_Bay20m.syn` 执行 `Queuing Information` + `Multiple Runs (3)` → 自动点 `TRecordMult &OK` → 等待 `Save Text` 可用 → 导出 `reports/exp3/simtraffic/E3_Bay20m_SimTraffic_3runs.txt`（确认体积 > 1 KB 且含 `Queue` 字段）。
   - 单工况通过后，立刻无人值守批量跑完 3A 全部 11 个工况（开启幂等跳过，单工况超时 180s 记录后继续不中断），并用真实 SimTraffic 排队/阻塞数据更新 `data_processed/exp3_storage_bay.csv`（保留 `Method` 列注明口径；若个别工况超时则保留现有 HCM 6th 兜底值）。
3. **实验四干线主路径 + 授权兜底**：
   - 优先对实验四 4 路口干线 `.syn` 复用同一套 `SimTrafficDriver.record_and_export_reports(report_names=["Arterial Report", "Performance Report"], num_runs=3)`，直接导出真实干线车速、总延误、总停车数并计算 OCTA CSPI 与 Synchro PI；
   - **明确授权（方案 C）**：若干线 SimTraffic 录制超时或无法产出 `Arterial Report`，我正式授权你改用 `metrics_evaluator.compute_analytical_corridor_metrics()`，基于 4 个交叉口真实的 Synchro HCM 6th 报告延误与干线间距（350/450/400 m）聚合计算干线车速、CSPI 与 PI，在 CSV 和报告中如实注明 `Method=Analytical HCM Aggregation (Fallback)`（绝不臆造数值）。
4. **最终交付**：更新全部图表与 `drafts/exp4_draft.md`，重建完整版 `output/Synchro课程试验报告.docx`（确保包含实验一~四全部数据、无空表、体积 `< 4.5 MB`），最后输出一份简洁的最终交付总结即可。
```
