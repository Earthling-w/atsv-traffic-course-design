# ATSV 1000x 统一交通工程智能自动化平台总架构规划（v2.0 蓝图）

- 规划日期：2026-12-08
- 基线版本：ATSV `v1.09`（实测 290/290 单测、38 预制资产、24 条经验、16 条规则、4 套周次工作流）
- 优化条目总数：**10,192 条**原子级、去重、可执行、可验收的工程修改优化项（完整清单见 `backlog/` 目录）
- 目标软件栈：**ArcGIS 10.8**（Py2.7.16 32-bit）· **TransCAD 6.0**（COM/GISDK + 双轨求解）· **PTV VISSIM 2026 Student**（Zero-COM XML + SQLite）· **Synchro 11 / SimTraffic 11**（UTDF + Win32 UIA/ctypes）

---

## 一、深度根因诊断：为什么 v1.09 距离“真正最优的四软件全自动化”还有数量级差距？

对照你提供的 `ATSV_And_Coursework_Holistic_Report_v109.md`、`GEMINI反馈落实说明_v109_20261208.md`、`atsv_v109.md` 与 `0662-DemoStudent-VISSIM-Report-Draft.docx` 逐页实测结果，ATSV v1.09 虽然完成了从 0 到 1 的冷启动，但存在 **7 个结构性天花板**，直接导致它目前只是“事后检查脚本 + 零散适配器集合”，而不是“四软件闭环自动生产引擎”：

1. **“事后审计”多于“正向自动生产”**：当前 `workflows/week1..4.json` 仅包含 2~3 个步骤，绝大部分是在跑 `guard`、分流或后处理对比，尚未实现从原始输入到建模、求解、仿真、配时优化、出图、写报告、打包交付的正向端到端自动执行。
2. **四软件之间缺少统一的数据总线（ATSV-IR）**：ArcGIS 的 `.shp`、TransCAD 的 `.bin/.DCB/.mtx`、VISSIM 的 `.inpx` XML 与 Synchro 的 UTDF 五表仍处于“孤岛”状态，跨软件传递路网拓扑、OD/路段流量与最优信号配时仍靠手工中转，极易发生口径漂移与抄录错误。
3. **防重犯体系处于“纸面繁荣”**：16 条 `prevention_rules.json` 规则中，有 **14 条历史命中为 0**，仅 `GUARD-TC-001/002` 实际拦截过 2 次；账本 `schema_version` 仍停留在 `1.05`；且没有面向每条规则的故障变异注入测试来验证它们真的能拦住错误。
4. **跨脚本契约脆弱，频繁出现“静默零值”**：v1.09 实机暴露了多起不报错却算错的隐患（如分流器键名 `counts` 误按 `publication` 读取得到 0 张、情景对比 `scenario_summary` 误按 `scenarios` 读取导致整段消失、`run_week` 用 `not run.get("returncode")` 把第 2 周 `rc=3` 误判为全部通过）。
5. **报告交付虽过机器门禁，但视觉与学术质量仍有明显硬伤**：对 `0662-DemoStudent-VISSIM-Report-Draft.docx` 逐页实检发现 **5 处真实缺陷**：
   - 第 2 页 Table 1 的 `SQLite Source` 列发生严重单词中途强行断行与截断（`VEHICLENETW / ORKPERFORMA / NCEMEASURE`、`QUEUECOUNTE / R_EvaluationTim / eInter`）；
   - 第 2 页底部的 `3. Visual Performance Comparison (300 DPI)` 与第 4 页底部的 `4. Acceptance Verification` 均为**孤立标题（Orphan Heading）**，缺少 `keep_with_next=True`；
   - 第 5 页 Table 2 的 Check 列被直接**中途截断**（`exceeding 600 s simulation p`、`between VISSIM BASE and O`）；
   - 4 张 300 DPI 图仅为基础双柱图，标题使用 ASCII `delta` 而非标准 `Δ`，缺少多种子误差棒 / 95% 置信区间 / 散点分布与显著性检验；
   - 缺少工程方法论、结果讨论段落与结论章节（B22），尚属草稿级而非可提交学术报告。
6. **技术债与边界未彻底收口**：全仓仍残留 76 处 Py3.8 PEP 604 风格告警；6 项人工阻塞（B01 / B03 / B08 / B12 / B20 / B21）与第 4 周实测转向流量缺口尚未通过工程化手段彻底闭环。
7. **环境与业务强耦合，难以跨项目复用**：`machine_env_profile.json` 将本机路径与海亮新英里课设业务写在一起，无法一键切换服务于毕业设计、大创或科研仿真项目。

---

## 二、何谓“1000 倍提升”？五维乘数工程模型

“提升 1000 倍”不是空喊口号，而是由 **5 个可量化的工程乘数**共同相乘达成（详见 `01_Architecture_Matrix_And_1000x_KPI_Model.md`）：

$$\text{1000x 综合效能} \approx \underbrace{5\times}_{\text{跨软件IR零手工转译}} \times \underbrace{5\times}_{\text{DAG并行+缓存+QuickMode}} \times \underbrace{4\times}_{\text{全链路零返工防重犯}} \times \underbrace{2.5\times}_{\text{出版级报告与视觉自检}} \times \underbrace{4\times}_{\text{多项目/多情景/MCP复用}} = 1000\times$$

- **正向全自动闭环**：把四软件 2~3 步“检查流水线”升级为“原始数据 → ATSV-IR → 四软件原生建模/求解/仿真/优化 → 深度统计与出版级出图 → 视觉自检 DOCX/PDF → 交付 ZIP”的真生产流水线。
- **跨软件闭环耦合**：
  - `ArcGIS 10.8` 空间路网/用地/小区 → 注入 `ATSV-IR`；
  - `ATSV-IR` → 驱动 `TransCAD 6.0`（完整许可 COM/GISDK 或 Demo 双轨 Python UE）输出三情景 V/C 与边界流量；
  - `ATSV-IR` → 驱动 `Synchro 11`（UTDF 五表 + UIA 信号配时/绿波优化）输出最优周期/绿信比/相位差；
  - `TransCAD 流量 + Synchro 最优配时` → 自动编译注入 `VISSIM 2026 Student` `.inpx` XML，完成微观多种子仿真与 SQLite 深度评估。

---

## 三、十二大架构支柱与 10,192 条优化意见全景分布

| 编号 | 架构支柱 | 覆盖软件/域 | 目标路径 | 优化条目数 | 核心升级目标 |
|---|---|---|---|---:|---|
| P01 | Core DAG Orchestration & CLI | `ATSV-Core` | `atsv.py / core/ / cli/ / workflows/` | **896** | 将平铺式 600+ 行 CLI 与 2~3 步线性 JSON 升级为具备拓扑调度、内容寻址缓存、全链路事务提交与断点续跑能力的 DAG 编排内核。 |
| P02 | Canonical Transportation IR & Cross-Software Data Bus | `Cross-Software-IR` | `ir/ / adapters/unified/` | **896** | 构建四软件统一的交通工程中间表示层（ATSV-IR v2），彻底打通 ArcGIS→TransCAD→VISSIM↔Synchro 的无损数据总线与守恒校验。 |
| P03 | ArcGIS 10.8 Automation & Programmatic Cartography | `ArcGIS-10.8` | `adapters/arcmap_adapter/ / presets/arcgis/` | **896** | 将 ArcGIS 10.8 从“事后检查 .shp 与截图分流”升级为 Py2.7 持久化守护进程驱动的全自动空间建库、拓扑修复、MXD 程序化制图与 300 DPI 出图流水线。 |
| P04 | TransCAD 6.0 Automation, COM/GISDK & 4-Step Modeling | `TransCAD-6.0` | `adapters/transcad_adapter/ / presets/transcad/` | **896** | 突破 TransCAD 6.0 Demo 许可禁用 TCB 的硬限制，构建“完整许可 COM/GISDK 全自动 + Demo 许可科学双轨求解 + .map 投影修复 + 情景防误读”双模架构。 |
| P05 | PTV VISSIM 2026 Student Zero-COM XML & SQLite Analytics | `VISSIM-2026-Student` | `adapters/vissim_adapter/ / presets/vissim/` | **952** | 打造零 COM 依赖的 VISSIM 2026 Student 全栈自动化：从 `.inpx` XML 声明式编译、学生版硬红线守卫、GUI QuickMode 多种子批跑到 SQLite 深度统计分析与出版级报告闭环。 |
| P06 | Synchro 11 / SimTraffic 11 Automation & Signal Optimization | `Synchro-11` | `adapters/synchro_adapter/ / presets/synchro/` | **896** | 补齐第 4 周从“实测转向流量采集入库 → UTDF 五表原子生成 → Synchro 11 零人工配时/绿波优化 → .rpt/.lst 报告解析 → SimTraffic 验证 → VISSIM 联动”的全闭环。 |
| P07 | Win32 UIA, Per-Monitor DPI v2 & Desktop Isolation | `Windows-UI-Driver` | `core/ui_driver/` | **784** | 统一四软件所需的 Windows 桌面自动化底层：纯 ctypes/UIA、严格进程白名单隔离、Per-Monitor DPI v2、三层自适应定位与非黑帧视觉取证。 |
| P08 | Self-Learning Knowledge Graph & Active Prevention Guards | `ATSV-Knowledge` | `knowledge/ / core/prevention_guard.py / core/rule_health_auditor.py` | **840** | 打破“16 条规则中 14 条历史 0 命中、账本 schema 滞后”的纸面防重犯困局，升级为“故障自动聚类 → 规则自动合成 → 变异注入实测 → 因果图谱检索”的真自学习闭环。 |
| P09 | Publication-Grade Charts, Bilingual DOCX/PDF & Delivery Gates | `Report-Delivery` | `core/report_delivery_core.py / scripts/build_*` | **896** | 直击 `0662-DemoStudent-VISSIM-Report-Draft.docx` 实测暴露的表格单词截断、孤立标题、裸柱状图与缺讨论段落等真实痛点，打造出版级全自动学术报告流水线。 |
| P10 | Testing, Fuzzing, CI/CD & Py3.8/Py2.7 Hygiene | `Quality-Assurance` | `tests/ / core/py38_ast_guard.py / .github/` | **784** | 彻底清零全仓 76 处 Py3.8 PEP604 风格告警，杜绝 `.git/` 全仓盲扫坑，引入属性测试、变异测试、黄金夹具与四软件双轨 CI 门禁。 |
| P11 | Unified ATSV MCP Server, Gemini Bridge & Agentic Control | `Agentic-MCP-Bridge` | `mcp/ / bridge/ / prompts/` | **728** | 将单软件 8-tool Synchro MCP 扩展为覆盖四软件+工作流+知识库+报告交付的统一 ATSV MCP Server，并加固双通道 Gemini Bridge 与 TRAE/Workbuddy 无人值守协作契约。 |
| P12 | Observability, Multi-Project Profiles, Packaging & DX | `Platform-Ops` | `config/ / observability/ / packaging/` | **728** | 解耦本机环境与项目业务配置，让 ATSV 从“本次 4 周课设专用工具”跃升为可复用于毕业设计、大创科研与工程咨询的工业级交通自动化平台。 |

### 优先级与里程碑统计

- **按优先级分布**：`P0 (阻断级/必做)` **1,944** 条 · `P1 (高价值核心)` **5,945** 条 · `P2 (增强与扩展)` **2,198** 条 · `P3 (长期演进)` **105** 条。
- **按里程碑分布**：`M1 (v2.0 止血与契约收口)` **992** 条 · `M2 (v2.5 四软件正向全自动)` **3,728** 条 · `M3 (v3.0 IR 闭环与 MCP 平台化)` **3,537** 条 · `M4 (v4.0 自治科研平台)` **1,935** 条。

---

## 四、四阶段演进路线图（M1 → M4）

### M1（v2.0 — 止血、零硬伤与契约筑基）
1. **彻底修复 Week 3 DOCX 五大视觉缺陷**：重构三线表列宽与表注映射（零截断）、全标题 `keep_with_next=True`（零孤立标题）、升级 300 DPI 多种子误差棒+`Δ` 图表、补齐数据绑定讨论与结论段落（闭合 B22）。
2. **拆解 `atsv.py` 并固化跨脚本 Schema 契约**：拆入 `cli/` 子模块，清零全仓 76 处 Py3.8 风格告警，统一强类型 JSON 契约彻底消灭“静默零值”。
3. **规则库升至 v2.0 并做变异实测**：为全部 16+ 条规则补齐负样本故障注入测试，将有效验证率从 12.5% 拉到 100%，并把 PIT-022/023/024 机器规则化。
4. **一键清零 6 项现有人工阻塞**：正式执行 B20 分流、完成 B03 Layout 首验、执行 B08 投影修正、锁定 B21 排队口径、确认 B12 披露、拍板 B01 双轨策略（见 `02_Coursework_W1_to_W4_ZeroBlocker_Plan.md`）。

### M2（v2.5 — 四软件正向全自动执行引擎）
1. **DAG 编排内核升级**：实现内容寻址缓存（SHA-256）、断点续跑、全写盘 Staging-then-Commit、工作区互斥锁与结构化 JSONL 追踪。
2. **四软件深度正向驱动落地**：
   - ArcGIS 10.8：MXD 程序化符号化/Layout 排版/300 DPI 批出图 + Py2.7 崩溃自愈池；
   - TransCAD 6.0：COM/GISDK 完整许可脚本 + Demo 许可 Python Frank-Wolfe UE 双轨求解；
   - VISSIM 2026 Student：完整 `.inpx` XML 编译器 + QuickMode/F5 多种子无人值守批跑 + 统计显著性/GEH 引擎；
   - Synchro 11 / SimTraffic 11：实测转向流量导入 + UTDF 五表编译 + UIA 自动配时优化与 `.rpt/.lst` 解析。
3. **视觉巡检闭环**：集成 LibreOffice 隔离无头 PDF 转换与逐页 PNG 视觉缺陷自动扫描。

### M3（v3.0 — ATSV-IR 跨软件数据总线与统一 MCP 平台）
1. **ATSV-IR v2 无损数据总线**：打通 `ArcGIS -> TransCAD -> VISSIM <-> Synchro` 全链路双向转换、流量守恒与全局实体 ID 溯源。
2. **统一 ATSV MCP Server**：将 8-tool Synchro MCP 扩展为覆盖四软件、DAG、知识库与交付引擎的统一 Agent 控制面，升级双通道 Gemini Bridge。
3. **本机/项目双层 Profile 解耦与离线仪表板**：支持 30 秒切换至毕业设计或大创科研新项目，输出零后端静态 HTML 可观测性仪表板。

### M4（v4.0 — 自进化自治交通仿真操作系统）
1. **多情景参数网格寻优与敏感性分析**：支持自动化方案寻优（如配时方案 × 几何渠化 × 需求增长率矩阵）。
2. **故障自动聚类 → 规则自动合成 → 灰度验证**全自动自学习闭环。
3. **实验可复现性胶囊**：一键封存模型、数据、随机种子、版本指纹与学术报告，达到顶会/SCI 论文级可复现标准。

---

## 五、如何使用本 ZIP 规划包驱动下一轮实施

1. **按优先级与软件域切片**：运行包内自带的 `python3 tools/query_backlog.py --priority P0 --milestone M1 --software VISSIM-2026-Student --limit 50`，即可一键导出当前 Sprint 要落地的精确修改清单。
2. **交给 TRAE / Workbuddy 分批落地**：不要一次性塞入 10,000 条，建议按 **M1 → M2 → M3 → M4**，每次选取 1 个核心子模块（如 `P09` 报告引擎修复或 `P05` VISSIM XML 编译器）生成独立纯增量升级包，逐包实机验证、逐包回归锁死。
3. **配套文件索引**：
   - `00_ATSV_1000x_Master_Architecture_And_Roadmap.md` — 本总架构规划
   - `01_Architecture_Matrix_And_1000x_KPI_Model.md` — 1000x 效能定量拆解与架构验收指标
   - `02_Coursework_W1_to_W4_ZeroBlocker_Plan.md` — 四周课设 B01~B22 阻塞清零与 Week 4 实战方案
   - `backlog/ATSV_10000_Optimizations_Master.csv` — 全量 **10,192** 条优化项（Excel/Pandas 友好 UTF-8 BOM）
   - `backlog/ATSV_10000_Optimizations_Master.jsonl` — 全量 **10,192** 条结构化 JSONL（供脚本与 Agent 检索）
   - `backlog/by_domain/*.md` — 12 卷分域优化详单 Markdown
   - `tools/query_backlog.py` — Py3.8 兼容命令行筛选与 Sprint 任务单导出器
