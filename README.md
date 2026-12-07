# ATSV · 交通仿真自动化流水线

> 长安大学交通工程专业综合课设（《交通综合设计》）的 **Agent 操作软件辅助工具**

由 AI Agent（Trae / WorkBuddy）驱动 TransCAD、Synchro、VISSIM、ArcMap 完成课设要求的交通调查数据处理、四阶段预测、信号配时、微观仿真与专题出图，把「需求预测 → 格式桥接 → 仿真 → 制图 → 报告装配」串成一条可重入、可审计、失败即停的链路，每一步都留下结构化的证据文件。

- 运行环境：Windows 10 / 11 + Python 3.8.10（核心链路零第三方依赖，报告链路按 `requirements.txt` 安装）
- 设计取向：**先证据、后结论**。任何指标必须能追到某次运行的产物文件，不允许凭经验补数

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
adapters/         桌面软件适配层（TransCAD / Synchro / VISSIM / ArcMap）
analytics/        指标计算：GEH、延误、行程时间
bridge/           格式桥接 + Gemini 双通道
core/             配置加载、通用校验
course_design/    课设业务规则与物理门禁
diagnostics/      故障诊断与现场取证
orchestrator/     各阶段脚本与一镜到底编排
release_v101/     发布前门禁
submission_v101/  提交包装配与 OOXML 校验
reporting/        报告渲染
tests/            离线回归套件
sandbox_tests/    单点探针与真实调用脚本
config/           环境与路径配置
```

## 快速开始

```bat
:: 1) 依赖
py -3.8 -m pip install -r requirements.txt

:: 2) 配置外部软件路径（仓库内是占位符，须改成你自己的安装位置）
notepad config\env_paths.json

:: 3) 离线回归（不联网、不启动浏览器、不启动商业软件）
py -3.8 -m unittest discover -s tests -p "test_*.py"
```

外部软件（TransCAD 6.0、Synchro 11、VISSIM、ArcGIS Desktop 10.8 + 32 位 Python 2.7）**不在本仓库内**，也不随仓库分发。未安装时离线回归照样跑通；涉及真实软件调用的脚本会明确报「未安装 / 未授权」，不静默降级。

## 环境变量

| 变量 | 用途 | 缺省 |
| :--- | :--- | :--- |
| `ATSV_LEGACY_ROOT` | 历史 Synchro / VISSIM 数据根目录 | 仓库目录的上一级 |
| `GEMINI_API_KEY` | 报告文案 REST 通道；未设置时回退网页通道 | 空 |

## 回归基线

```
Ran 103 tests in 7.2s

OK (skipped=6)
```

全部用例离线执行：不联网、不启动浏览器、不启动商业软件。跳过的 6 个用例需要 VISSIM 模型文件或预排版归档（`.inpx` / `.db` / 历史 docx），这些二进制大件不随仓库分发，用例会以明确的 skip 原因退出，不会伪装通过。

## 文档索引

| 文档 | 内容 |
| :--- | :--- |
| `00_START_HERE_README.md` | 套件总览与文件清单 |
| `02_ARCHITECTURE_AND_SOP.md` | 整体架构与标准作业流程 |
| `02_HXL_WEEK1_TO_WEEK4_SOP.md` | 课设四周推进节奏 |
| `03_TROUBLESHOOTING_AND_RECOVERY.md` | 故障排查与恢复 |
| `04_HXL_COURSE_DESIGN_MODEL_SPEC.md` | 路网与需求数据规格 |
| `01_TRAE_ONE_SHOT_*.md` | 交给 Agent 的一次性执行提示词 |

根目录其余 `ATSV_*.md` 是各轮排查与验收的过程记录，保留下来作为设计取舍的依据。

## 样本产物

`reports_v1_00_sim_real/` 是一次真实运行的输出切片：

- `artifacts/phase9_vissim_metrics.json` —— VISSIM 指标提取结果
- `figures/fig_vissim_base_vs_opt_300dpi.png` —— 方案比选图（300 dpi）
- `md_reports_phase8/` —— 仿真阶段的可读报告

另有三份完整成品 docx 随仓库提供（`projects/`、`reports_v1_00_sim_real/`），用于版面门禁与 OOXML 校验的用例；已确认不含姓名、学号等个人信息。

原始工程数据（课设路网、公交 GIS 提取、VISSIM 模型）不在仓库中。

## 已知边界

- 桌面自动化依赖软件自身的 UI 与 COM 接口，同一脚本在不同版本上可能因控件名称变化而失效；`diagnostics/` 下的探针用于现场定位。
- VISSIM 学生版有路段数与仿真时长限制，脚本先校验再运行。
- 报告链路的版面门禁按 A4 页面计算，改版式需同步调整阈值。

## 免责声明

本项目为课程学习产物，按「现状」提供，不承诺任何明示或默示的适用性保证。文中出现的路段流量、仿真指标取自课设任务书与学生自建的样例工程，不得用于真实工程的决策依据；因使用本仓库代码或其中数据产生的后果由使用者自行承担。

## 许可

MIT，见 `LICENSE`。
