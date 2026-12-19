# ATSV · 交通仿真自动化流水线

> 长安大学交通工程专业综合课设（《交通综合设计》）的 **Agent 操作软件辅助工具**

由 AI Agent（Trae / WorkBuddy）驱动 TransCAD、Synchro、VISSIM、ArcMap 完成课设要求的交通调查数据处理、四阶段预测、信号配时、微观仿真与专题出图，把「需求预测 → 格式桥接 → 仿真 → 制图 → 报告装配」串成一条可重入、可审计、失败即停的链路，每一步都留下结构化的证据文件。

- 运行环境：Windows 10 / 11 + Python 3.8.10（核心链路零第三方依赖，报告链路按 `requirements.txt` 安装）
- 设计取向：**先证据、后结论**。任何指标必须能追到某次运行的产物文件，不允许凭经验补数
- 当前版本：**v1.55**（三方案精准对比与绿波信控联合优化；v1.43 ~ v1.55 总览见 `00_ATSV_v155_自动化流程进步_问题处理与制图能力总览.md`，护栏体系见下文「版本演进与护栏体系」）

## 定位与边界

| 项目 | 说明 |
| :--- | :--- |
| 用途 | 课设教学场景下，把重复的桌面软件操作（批量点选、参数录入、结果导出）交给 Agent 执行，人只负责方案判断与结论校核 |
| 归属 | 个人课程作业工具，非长安大学官方项目，不代表学校或任课教师的意见 |
| 数据 | 仅含课设任务书给定的西安海亮·新英里路段观测数据与 SiouxFalls 公开标准路网；**不含任何学生姓名、学号、成绩、联系方式** |
| 软件 | 不含 TransCAD / Synchro / VISSIM / ArcGIS 的安装包、授权文件或破解手段，使用者须自行取得合法授权 |
| 边界 | 桌面自动化依赖各软件具体版本的 UI 与 COM 接口，换版本可能因控件名称变化而失效，不保证通用 |

## 流水线阶段

| 阶段 | 入口 | 做什么 | 产物 |
| :--- | :--- | :--- | :--- |
| 需求预测 | `orchestrator/run_atsv_pipeline.py` | GIS 路网清洗 → TransCAD 四阶段 → 路段流量 | `projects/*/tcad_*` |
| 格式桥接 | `bridge/` | GIS ↔ TransCAD ↔ UTDF ↔ VISSIM 互转 | `*.csv` / `*.inpx` |
| 信号配时 | `orchestrator/phase3_*`、`phase4_*` | Synchro 配时与 SimTraffic 评估 | `*_summary.json` |
| 微观仿真 | `orchestrator/phase8_*`、`phase9_*` | VISSIM 批量运行、指标提取、对比图 | `figures/*.png` |
| 报告装配 | `orchestrator/phase10_*`、`reporting/` | Markdown → DOCX 排版、图表嵌入、一致性校验 | `reports_*/*.docx` |
| 质量门禁 | `release_v101/`、`submission_v101/` | OOXML 严格校验、版面门禁、提交前打包 | `*_gate.json` |

阶段之间只通过文件交接，不共享内存状态，因此每一段都能单独重跑。

## 目录

```
atsv.py            命令行根入口（preflight / gate / deliver / lesson / utdf / selftest）
adapters/          桌面软件适配层（TransCAD / Synchro / VISSIM / ArcMap）+ 统一抽象
analytics/         指标计算：GEH、延误、行程时间
bridge/            格式桥接 + Gemini 双通道
core/              配置加载、通用校验、DAG 引擎、守卫与自学习内核
ir/                跨软件规范中间表示（Canonical IR）与桥接器
chaos/             红队混沌注入、六角色 UAT 模拟器、过夜守护进程
course_design/     课设业务规则与物理门禁
diagnostics/       故障诊断与现场取证
knowledge/         坑位知识库、预防规则与规则变异引擎
orchestrator/      各阶段脚本与一镜到底编排
presets/           参数预设库（JSON 模板 + 可执行 preset + 提示词）
scripts/           验收 / 复现 / CAD 制图 / 报告构建脚本（v1.30 ~ v1.55）
workflows/         四周全流程工作流定义（JSON）
release_v101/      发布前门禁
submission_v101/   提交包装配与 OOXML 校验
reporting/         报告渲染
tests/             离线回归套件（v1.55 上游全量 473 用例）
sandbox_tests/     单点探针与真实调用脚本
config/            环境与路径配置（仓库内为虚构示例值）
```

## 快速开始

```bat
:: 1) 依赖
py -3.8 -m pip install -r requirements.txt

:: 2) 配置外部软件路径（仓库内是虚构示例值，须改成你自己的安装位置与课设信息）
notepad config\env_paths.json
notepad config\project_profile_v130.json

:: 3) 离线回归（不联网、不启动浏览器、不启动商业软件）
py -3.8 -m unittest discover -s tests -p "test_*.py"

:: 4) 单点自检
py -3.8 atsv.py selftest
```

`config/` 下所有 profile 的姓名、学号、班级、指导教师均为**虚构示例值**（`Wang Demo` / `2024000062`），仅用于让 schema 校验的格式约束成立，不代表任何真实个人；替换成自己的信息即可使用。

外部软件（TransCAD 6.0、Synchro 11、VISSIM、ArcGIS Desktop 10.8 + 32 位 Python 2.7）**不在本仓库内**，也不随仓库分发。未安装时离线回归照样跑通；涉及真实软件调用的脚本会明确报「未安装 / 未授权」，不静默降级。

## 环境变量

| 变量 | 用途 | 缺省 |
| :--- | :--- | :--- |
| `ATSV_LEGACY_ROOT` | 历史 Synchro / VISSIM 数据根目录 | 仓库目录的上一级 |
| `GEMINI_API_KEY` | 报告文案 REST 通道；未设置时回退网页通道 | 空 |

## 回归基线

在本仓库副本、Python 3.8.10、未安装任何商业软件的环境下实测：

```
Ran 373 tests in 107s

FAILED (failures=3, errors=1, skipped=6)
```

365 个用例通过。全部用例离线执行：不联网、不启动浏览器、不启动商业软件。剩余 10 个非通过项分两类，都直接源于「仓库内不含二进制资产」这一裁剪决定：

| 类别 | 数量 | 原因 |
| :--- | :--- | :--- |
| skipped | 6 | 需要 VISSIM 模型（`.inpx` / `.db`）或预排版归档 docx；二进制大件不随仓库分发，用例以明确 skip 原因退出，不伪装通过 |
| 失败 / 出错 | 4 | 3 个是前置校验类用例（母版 docx、模板 docx、本机软件路径在仓库中不存在）；1 个 `test_01_cycles_zero_respects_max_minutes` 为过夜守护进程的时序敏感用例，在开发机原目录同样失败 |

这里如实列出而非把用例改绿：门禁类用例的价值恰恰是「前提不成立时必须报错」，放宽断言等于掩盖问题。补齐二进制资产后应全数通过。

## 版本演进与护栏体系

这是一套持续加固了 38 个版本的工具链，核心变化不在功能多少，而在**失败处理方式的演化**——从「出错就停」演进到「预先拒绝危险动作」。

| 版本 | 关键动作 |
| :--- | :--- |
| v1.03 | 四软件统一适配层，自反思钩子把失败沉淀成知识库条目 |
| v1.05 ~ v1.09 | 预防守卫前置到动作执行前；参数预设库；原子暂存提交；规则健康度审计 |
| v1.30 | Canonical IR（`ir/`）统一跨软件数据表示；DAG 引擎替代线性脚本 |
| v1.32 | 红队混沌注入（`chaos/`），主动攻击自己的护栏 |
| v1.33 | 红队暴露的 43 项缺陷（8 S0 / 18 S1 / 7 S2 / 10 S3）逐类根治，内置 6 角色 × 4 软件 UAT 模拟器 |
| v1.34 | 根治 S0-09 删源风险：源/目标目录重叠即拒（`os.path.commonpath` 判定） |
| v1.35 | 用 `.atsv_managed_files.json` 托管清单替代无条件 `rmtree`，重跑只清理自己产出的文件 |
| v1.36 | 文档版面门禁收紧：数值句不再误判为标题，路径规范化 |
| v1.37 | Q-01~Q-04 清零；历史作业隔离门禁，压测绝不触碰本次课设文件 |
| v1.38 | 真正 8 小时后台过夜守护：`--detach` 原生分离、随机混沌注入、磁盘占用恒定有界 |
| v1.39 ~ v1.42 | 零漂移加固、10 秒级截断校验；四软件真实前台 GUI 六用户压测与加固关闭契约 |
| v1.43 ~ v1.44 | 四软件真实前台生命周期（限核静音、0 残留）、截图实证 `PROOF_PASS` 5/5、R2 拓扑自愈（52 交叉 + 15 零长段归零） |
| v1.45 ~ v1.48 | VISSIM 前台真跑协议（标题等待 → Ctrl+Q → F5 → Ctrl+S）、`FRESH_SIM_VERIFIED`、零重叠原生 inpx、14 s 绿灯配时修正、学术报告洁净门禁 |
| v1.49 ~ v1.50 | 6,080 veh/h 等量加载与 120 s 两相位校准、1 对 1 CAD-VISSIM 对齐（29→36 灯头、17 连接器重锚）、5/5 设施全改善 |
| v1.51 ~ v1.54 | 专业级 Pro-CAD 到 R2000 零缺陷制图引擎（第三方审计 50→0）、换路径独立重跑与 A/B 记分卡、3 种子稳健性、零矛盾报告严格门禁 |
| v1.55 | 三方案精准对比（S0/S1/S2）与绿波信控联合优化：全网延误 70.21 → 53.65 → 19.83 s（−71.8%），几何 / 信控贡献 32.9% / 67.1% |

对应的逐版说明见根目录 `00_ATSV_v1*.md`（改动清单）与 `01_Workbuddy_v1*.md`（执行提示词）；v1.43 ~ v1.55 的自动化进步、问题处理与制图能力汇总见 `00_ATSV_v155_自动化流程进步_问题处理与制图能力总览.md`。

## 文档索引

| 文档 | 内容 |
| :--- | :--- |
| `00_START_HERE_README.md` | 套件总览与文件清单 |
| `02_ARCHITECTURE_AND_SOP.md` | 整体架构与标准作业流程 |
| `02_HXL_WEEK1_TO_WEEK4_SOP.md` | 课设四周推进节奏 |
| `03_TROUBLESHOOTING_AND_RECOVERY.md` | 故障排查与恢复 |
| `04_HXL_COURSE_DESIGN_MODEL_SPEC.md` | 路网与需求数据规格 |
| `00_ATSV_v133_*.md` ~ `00_ATSV_v155_*.md` | 各版本缺陷根治清单与压测结论 |
| `00_ATSV_v155_自动化流程进步_问题处理与制图能力总览.md` | v1.43 ~ v1.55 自动化进步、问题处理、制图能力总览 |
| `planning_backlog/` | 架构矩阵与后续优化 backlog |
| `01_TRAE_ONE_SHOT_*.md` | 交给 Agent 的一次性执行提示词 |

根目录其余 `ATSV_*.md` 是各轮排查与验收的过程记录，保留下来作为设计取舍的依据。

## 样本产物

`reports_v1_00_sim_real/` 是一次真实运行的输出切片：

- `artifacts/phase9_vissim_metrics.json` —— VISSIM 指标提取结果
- `figures/fig_vissim_base_vs_opt_300dpi.png` —— 方案比选图（300 dpi）
- `md_reports_phase8/` —— 仿真阶段的可读报告

另有三份完整成品 docx 随仓库提供（`projects/`、`reports_v1_00_sim_real/`），用于版面门禁与 OOXML 校验的用例；已确认不含姓名、学号等个人信息。

`reports_phase3/` 与 `reports_arcgis_bus/` 是 v1.30 之后各阶段的实测汇报（Synchro OPT 修复、SimTraffic 排队恢复、VISSIM 2026 诊断、西安公交线网清洗与覆盖率实测），用来展示「每条结论都能落到一次运行」的记录方式。

原始工程数据（课设路网、公交 GIS 提取、VISSIM 模型）不在仓库中。

## 已知边界

- 桌面自动化依赖软件自身的 UI 与 COM 接口，同一脚本在不同版本上可能因控件名称变化而失效；`diagnostics/` 下的探针用于现场定位。
- VISSIM 学生版有路段数与仿真时长限制，脚本先校验再运行。
- 报告链路的版面门禁按 A4 页面计算，改版式需同步调整阈值。
- `chaos/overnight_daemon_v138.py` 的轮次断言对机器性能敏感：单轮耗时受磁盘与 CPU 影响，慢机器上「固定时长内至少完成 2 轮」可能不成立，属已知的测试脆弱性而非功能缺陷。

## 免责声明

本项目为课程学习产物，按「现状」提供，不承诺任何明示或默示的适用性保证。文中出现的路段流量、仿真指标取自课设任务书与学生自建的样例工程，不得用于真实工程的决策依据；因使用本仓库代码或其中数据产生的后果由使用者自行承担。

## 许可

MIT，见 `LICENSE`。
