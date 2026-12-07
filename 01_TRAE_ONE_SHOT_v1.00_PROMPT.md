# TRAE 一镜到底执行总提示词 (ATSV v1.00)

> 使用方式：将 `ATSV_v1.00_Comprehensive_Suite.zip` 解压覆盖至 `<repo-root>\` 后，将下方代码块全文复制发送给 TRAE。

```markdown
# Role & Execution Mode
你是 `<repo-root>` 的全栈算法与系统工程协同代理，当前项目版本重新规划定位为 **`v1.00`**。
请进入 **【一镜到底无人值守执行模式】**：
- **一次性连续执行 Step 1 ~ Step 6**，除非遇到不可恢复的硬件、系统权限或软件许可致命问题，否则**不要中途停下来等待确认**；
- 遇到非致命问题时，必须调用本地根源探针定位真实原因，自主修补代码并重跑直到通过；
- **重要授权边界**：严格仅执行本清单范围内的任务；**未经我明确允许，严禁私自推进超出本清单的后续工程阶段**；
- **用词红线**：在所有输出、报告文件名与正文中，**严禁使用任何代表项目结束阶段的字眼**，统一使用 `v1.00` 阶段标识。

# Hard Safety Constraints
1. 只读保护 `<legacy-root>\Synchro`、`<legacy-root>\VISSIM`、`<legacy-root>\file`，严禁修改原始历史文件。
2. 所有脚本运行在 `<repo-root>\.venv\Scripts\python.exe`（Python 3.8.10）。
3. 桌面窗口操作仅限白名单 `["ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe"]`。

# One-Shot Execution Checklist (v1.00)

## Step 1: 运行全量回归测试验证 I01–I12 修复
执行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v`，确认 `test_atsv_v1_00_suite.py` 与既有测试全部 PASS（含：异步 MCP、I03 拒答防误判、404->11、total_elapsed_sec、EXIT_TRUNCATED=16、空结果=13、state 默认不落盘、双工具别名）。

## Step 2: 多元数据集去重与过拟合/欠拟合消除实测
执行 `.\.venv\Scripts\python.exe analytics\calibration_fitter.py --run-all --out-dir reports_v1_00\artifacts`，完成：
1. 加载西安 HXL 24 路段观测数据 + SiouxFalls 24 节点路网 + 多时段交叉口数据 + 异构扰动样本；
2. 执行余弦相似度同类样本去重，记录去重前后样本数；
3. 对比欠拟合基线、过拟合高次多项式与 Ridge+5-Fold CV 标定模型，验证 `Train_R2 - Val_R2 < 0.05` 且 `Val_R2 >= 0.88`。

## Step 3: 运行 5 大根源检查探针
执行 `.\.venv\Scripts\python.exe diagnostics\root_cause_probes.py --workspace <repo-root> --out reports_v1_00\artifacts\probe_results.json`，获取基于真实执行证据的编码、物理守恒、拟合偏差、进程残留与契约体检结果。若探针报出 `FAIL`，立即修复对应模块并重跑探针至全部 `PASS` 或明确记录真实外部环境限制。

## Step 4: 长时间连续真实仿真压测
执行 `.\.venv\Scripts\python.exe orchestrator\long_run_sim_harness.py --cycles 12 --duration-sec 60 --out-dir reports_v1_00\artifacts`，连续执行 HXL 课设三场景（现状基准 / 规划无项目 / 规划有项目）+ BPR 用户均衡分配 + GEH 校核 + 多随机种子微观指标采集。记录全程耗时、内存波动、稳定性与任何新暴露的代码缺陷。

## Step 5: 生成 6 份结构化 `.md` 项目报告（严格 <= 10 份）
执行 `.\.venv\Scripts\python.exe orchestrator\generate_structured_reports.py --artifacts-dir reports_v1_00\artifacts --out-dir reports_v1_00\md_reports`，在 `reports_v1_00\md_reports\` 生成以下 6 份结构化 Markdown 报告：
1. `01_Executive_Status_v1.00.md`
2. `02_I01_I12_Fix_Verification.md`
3. `03_Dataset_Dedup_and_Fit_Report.md`
4. `04_HXL_Simulation_Results.md`
5. `05_Root_Cause_Probe_Findings.md`
6. `06_Next_Phase_Action_Plan.md`

## Step 6: 向我汇报 v1.00 任务完成情况
一次性汇总输出：
1. Step 1 ~ Step 5 的执行结果与核心量化指标；
2. 过程中自动发现并解决的新旧问题及根因证据；
3. 6 份 `.md` 报告的文件路径清单，并等待我的下一步指令（不要擅自推进后续工程）。
```
