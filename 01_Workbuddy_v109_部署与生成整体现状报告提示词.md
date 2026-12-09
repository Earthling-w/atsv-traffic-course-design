# 给 Workbuddy 的 ATSV v1.09 增量部署与整体现状报告生成提示词

当前仓库基线为 `v1.08`（275/275 单测全绿，tag 干净）。请按**纯增量、零覆盖**原则部署附件 `ATSV_v109_CourseworkIntegration_And_HealthAudit_Kit.zip`，完成第 3 周 VISSIM 实测出图与报告试跑，并**必须返回一份同时覆盖 ATSV 自动化与四周课程设计作业的整体现状报告 Markdown**。

---

## 一、零覆盖红线

严禁修改或回退你在 v1.05 ~ v1.08 实机修正过的任何核心与适配器文件：
- `core/prevention_guard.py`、`core/pipeline_guard_bridge.py`、`core/guard_cli_helpers.py`、`core/atomic_staging.py`、`core/workflow_engine.py`、`core/rule_health_auditor.py`
- `presets/python/preset_vissim_sqlite_kpi.py`、`presets/python/preset_vissim_same_source_audit.py`、`presets/python/preset_transcad_scenario_diff.py`
- `knowledge/prevention_rules.json`、`presets/catalog_runner.py`、`presets/manifest*.json`

---

## 二、增量落盘清单（5 个全新源码/配置/测试文件）

1. `core/py38_ast_guard.py`（Python 3.8 AST 类型注解门禁）
2. `scripts/build_week3_vissim_charts_and_report.py`（第 3 周 VISSIM 300 DPI 图表 + 英文 Word 报告生成器）
3. `scripts/generate_holistic_status_report.py`（ATSV 自动化 + 四周课设整体现状报告生成器）
4. `presets/manifest_v109.json`
5. `tests/test_atsv_v109_week3_and_holistic.py`（12 项端到端单测）

---

## 三、两处轻量修补（仅修补你在 v1.07/v1.08 反馈中已点名的已知小缺陷）

1. **`knowledge/learning_feedback_report.py`**：将硬编码的标题版本号 `ATSV v1.06 自学习…` 改为动态读取版本（或更新为当前版本），不再滞后。
2. **补录 v1.07 真机经验**：用 `run_atsv.cmd atsv.py lesson` 把你在 v1.07 发现的 VISSIM SQLite `*TOT` 合计列误匹配、全 NULL 列回退与 `ALL` 车型重复计数经验正式记入 `known_pitfalls.json` 并同步渲染 `KNOWN_PITFALLS.md`。

---

## 四、本轮必须实机跑通的任务与整体报告要求

1. **单测回归**：
   - `run_atsv.cmd -m unittest tests.test_atsv_v109_week3_and_holistic -v`（预期 12/12 OK）
   - `run_atsv.cmd -m unittest discover -s tests -q`（预期 287/287 OK）
2. **第 3 周 VISSIM 真实数据出图与报告试产**：
   - `run_atsv.cmd scripts/build_week3_vissim_charts_and_report.py --base-results projects/hxl_course_design_v1_00/vissim_models_phase10_eq3600/HXL_Xifeng_BASE.results --opt-results projects/hxl_course_design_v1_00/vissim_models_phase10_eq3600/HXL_Xifeng_OPT_eq3600.results --queue-table QUEUECOUNTER_EvaluationTimeInterval --charts-dir output/week3_charts_300dpi --out-docx output/0662-DemoStudent-VISSIM-Report-Draft.docx`
   - 紧接着执行 `run_atsv.cmd atsv.py gate --docx output/0662-DemoStudent-VISSIM-Report-Draft.docx --layout --posix` 与 `run_atsv.cmd atsv.py guard --software docx --target output/0662-DemoStudent-VISSIM-Report-Draft.docx`，验证版面、POSIX 与体积全绿（测试若不保留草稿，请将实测数据记入报告后清理或保留至 `output/` 供审阅）。
3. **生成“ATSV 自动化 + 课设作业”整体现状报告 MD（核心交付）**：
   - 执行：`run_atsv.cmd scripts/generate_holistic_status_report.py --root . --out-md output/ATSV_And_Coursework_Holistic_Report_v109.md`
   - 请在你的回复与 `output/ATSV_And_Coursework_Holistic_Report_v109.md` 中完整呈现：
     - ATSV 自动化平台现状（单测总数、四软件适配器与预制件、16 条防重犯规则与真实拦截次数、4 个周次工作流实跑状态）；
     - 第 1~4 周课设作业逐周现状（已完成产物、实测指标、缺失数据与人工阻塞 B01/B03/B08/B12/B20/B21）。
4. 使用纯 ASCII 批处理 `init_git_v109.cmd` 固化版本并打上 `v1.09` 标签。
