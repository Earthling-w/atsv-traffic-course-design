# ATSV 五位一体交通课程设计全流程自动化套件 (v1.0 Turnkey Kit)

本套件专为你的本地实测环境定制，直接整合 **ArcMap 10.8 (Py2.7)**、**TransCAD 6.0 Demo**、**Synchro 11 (含 SimTraffic 子模式)**、**PTV VISSIM 2026 SP 03 (Student Edition 零 COM)** 与 **Trae AI IDE**，实现从原始底图与任务书输入到白底三线表双语报告交付的**无人值守端到端自动化**。

## 1. 3 分钟一键部署流程

1. 将本压缩包解压至 `<repo-root>\`（确保 `00_START_HERE_README.md` 直接位于 `<repo-root>\` 根目录）。
2. 打开 Trae AI IDE，打开工作区 `<repo-root>`。
3. 打开 `01_TRAE_ONE_SHOT_MASTER_PROMPT.md`，**全文复制发送给 Trae**。
4. Trae 将自动完成以下全链路任务（除非遇到致命阻塞，全程不中断）：
   - 基于 `C:\path\to\software\pycharm\python\3.8.10\python.exe` 初始化独立 `.venv` 并锁定依赖；
   - 以**只读安全方式**从 `<legacy-root>\Synchro` 与 `<legacy-root>\VISSIM` 同步现有成熟底座到 `ATSV\vendor_imported\`；
   - 运行 `tests\test_atsv_offline_suite.py` 验证全套模块（含白底三线表 Word `<4.4 MB`、GEH 校验、MCP 协议、Py3.8 语法、损坏文件名拦截）；
   - 使用本机 `SiouxFalls_Shapefiles` 实测 ArcMap 10.8 Python 2.7 桥接；
   - 使用本机 `SiouxFalls.dbd` 实测 TransCAD 6.0 `TransCAD.AutomationServer` LocalServer32 COM 探针与 `rsccw.exe` GISDK 编译链路；
   - 汇总全部验收结果、修复记录与最终就绪状态。

## 2. 套件核心文件导览

| 文件 / 目录 | 作用 |
| :--- | :--- |
| `01_TRAE_ONE_SHOT_MASTER_PROMPT.md` | **核心一镜到底提示词**（直接发给 Trae，含自动排错不停机协议） |
| `02_ARCHITECTURE_AND_SOP.md` | 五位一体总体架构、数据格式总线、全人工环节自动化替代说明 |
| `03_TROUBLESHOOTING_AND_RECOVERY.md` | 10 大实测风险的自愈策略与应急恢复手册 |
| `bootstrap_atsv.ps1` | Windows PowerShell 一键环境初始化与自检脚本 |
| `.trae/rules/project_rules.md` | Trae 工作区全局硬规则（白名单停靠、零 COM VISSIM、Py3.8 语法） |
| `.trae/skills/atsv-5in1-orchestrator/SKILL.md` | 五位一体状态机 SKILL（S0~S6 断点续跑 + 异常自愈） |
| `config/env_paths.json` | 固化本机审计出的全部真实软件路径与学生版限制参数 |
| `core/` | 进程白名单窗口停靠、后台弹窗自动看门狗、断点状态机、`U+FFFD` 预检 |
| `adapters/` | ArcMap Py2.7 桥、TransCAD COM+GISDK 宏、Synchro/SimTraffic 包装器、VISSIM 零 COM 自动发牌器 |
| `bridge/` | 四段跨软件格式转换总线（`GIS→TCAD→UTDF→VISSIM→GIS`）与 GEH 校验 |
| `reporting/` | 300 DPI 图表工厂 + 期刊级白底三线表 Word (`<4.4 MB`) + LaTeX `booktabs` |
| `mcp/atsv_mcp_server.py` | 12 工具统一 stdio JSON-RPC 2.0 MCP 服务 |
| `orchestrator/run_atsv_pipeline.py` | 一镜到底全流程主编排器（离线/实机/全量三模式） |
| `tests/test_atsv_offline_suite.py` | 离线全量回归测试套件 |

## 3. 安全红线（已写入代码与规则）

- **绝不破坏历史资产**：所有迁移脚本对 `<legacy-root>\Synchro`、`VISSIM`、`file` 严格执行只读复制。
- **绝不误移桌面窗口**：`core/desktop_guard.py` 强制校验进程名白名单 `["ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe"]`，Trae IDE 与浏览器窗口零干扰。
- **绝不误调 VISSIM 学生版 COM**：VISSIM 适配器强制零 COM、Fail-Closed 校验 `.inpx`（检查 `<= 600 s` 时长与 `<= 1 km²` 范围）并自动通过 GUI 快速模式运行与解析 `.results\*.db`。
