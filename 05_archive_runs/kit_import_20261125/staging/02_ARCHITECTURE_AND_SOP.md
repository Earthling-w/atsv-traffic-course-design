# ATSV 五位一体全流程自动化架构与标准作业规范 (SOP)

## 1. 总体架构与端到端数据总线

本系统在 `<repo-root>` 内统一编排 4 款异构桌面交通软件与学术报告引擎：

```mermaid
flowchart TB
    subgraph L1["Trae AI 中枢编排层 (Python 3.8.10 .venv)"]
        TB["任务书 + project_manifest.json"] --> SK["SKILL.md 有限状态机 (S0-S6)"]
        SK <--> MCP["atsv_mcp_server.py (12 原子工具)"]
        MCP --> ORCH["run_atsv_pipeline.py"]
    end

    subgraph L2["统一安全守护层 (Zero-Human Core)"]
        DG["desktop_guard.py<br/>严格进程白名单 · Per-Monitor DPI v2 · 后台弹窗看门狗"]
        FS["filename_sanitizer.py<br/>U+FFFD 损坏名拦截 · DBF 10字符校验"]
    end

    subgraph L3["四软件异构执行层"]
        ARC["ArcMap 10.8<br/>Py2.7.16 无头 Worker (arcpy)"]
        TC["TransCAD 6.0 Demo<br/>GISDK .rsc 编译宏 + LocalServer32 COM"]
        SYN["Synchro 11 & SimTraffic<br/>UTDF .csv + Synchro11.exe 子模式 GUI"]
        VIS["VISSIM 2026 SP03 Student<br/>零 COM · XML 生成/校验 · GUI 自动播放 · SQLite 解析"]
    end

    subgraph L4["数据聚合与白底三线表交付层"]
        ETL["bridge/ GEH 校验与多源聚合"]
        REP["reporting/ 300 DPI 图表 + 白底三线表 Word(<4.4MB) + LaTeX"]
    end

    ORCH ==> ARC & TC & SYN & VIS
    DG -.-> ARC & TC & SYN & VIS
    FS -.-> ARC & TC
    ARC -->|".shp/.dbf/.cpg(CP936)"| TC
    TC -->|".csv 路段/转向流量"| SYN
    SYN -->|"UTDF .csv + .txt 配时"| VIS
    VIS -->|".results/*.db -> join .csv/.dbf"| ARC
    ARC & TC & SYN & VIS --> ETL --> REP
```

## 2. 人工参与环节的全自动化替代方案

针对原流程中仍需人工介入的 5 个关键节点，本套件已全部完成自动化替代：

| 原人工操作痛点 | 自动化替代实现 | 对应模块 |
| :--- | :--- | :--- |
| **VISSIM `run_dispatcher.py` 需人工点“快速模式 + 播放”** | 自动左半屏停靠 `Vissim260.exe` → 发送 `Ctrl+Q` 开启 QuickMode → 发送 `F5` 启动仿真 → 轮询 `.results\*.db` 写入完成与文件锁释放 → 自动结束进程并切换下一种子 | `adapters/vissim_adapter/vissim_zero_com_wrapper.py` |
| **TransCAD 6.0 Demo 许可提示框 / 覆盖确认框卡死** | 后台守护线程 `ModalDialogWatchdog` 每 0.5 s 扫描白名单进程拥有的 `#32770` 弹窗，读取弹窗标题/文本记录日志，按规则自动点击 `OK/Yes/确定/是` | `core/desktop_guard.py` + `adapters/transcad_adapter/tcad_driver.py` |
| **ArcMap 10.8 (Py2.7) 与主控 (Py3.8) 手动切环境** | `bridge_py3.py` 自动剥离 Python 3 环境变量，以 UTF-8 JSON 文件信封调用 `C:\path\to\software\pycharm\python\ArcGISpython27\ArcGIS10.8\python.exe` 执行无头 `arcpy` | `adapters/arcmap_adapter/bridge_py3.py` + `arcpy_worker_py27.py` |
| **跨软件字段名截断、编码乱码、手工整理转向流量表** | `bridge/gis_to_tcad.py` 自动生成 `CP936` `.cpg` 并校验字段名 `<= 10` 位；`bridge/tcad_to_utdf.py` 直接将 TransCAD 转向流量编译为 Synchro 11 严格 UTDF `.csv` | `bridge/` 4 个转换器 |
| **手工在 Word 里调三线表边框、压缩图片控制体积** | `reporting/three_line_docx.py` 通过 OOXML 直接写入 `1.5pt / 0.75pt / 1.5pt` 纯白底三线表，并自动按目标分辨率压缩插图，强制校验体积 `< 4.4 MB` | `reporting/three_line_docx.py` |

## 3. VISSIM 2026 Student 与 TransCAD 6.0 Demo 边界门禁

- **VISSIM 2026 Student 硬门禁**（在 `vissim_zero_com_wrapper.py` 中自动前置校验）：
  - 仿真时长 `simPeriod <= 600` 秒（超限自动截断报警或拒绝执行）；
  - 路网外接矩形面积 `<= 1.0 km²`；
  - 单次 GUI 运行超时 `<= 45 min`（默认看门狗超时设 15 min）。
- **TransCAD 6.0 Demo 硬门禁**：
  - 显式锁定 `C:\path\to\software\traffic\TransCAD6.0\tcw.exe`，严禁误启动 `TransCAD4.5\tcw.exe`；
  - 对中小型课程设计路网（如 SiouxFalls 24 节点 / 12-TAZ 片区）完全适用；若路网超 Demo 上限，看门狗自动捕获弹窗文本并在状态机中标记降级提示。

## 4. 新建课程设计项目的标准作业步骤 (SOP)

1. 复制 `config/project_manifest.template.json` 到 `projects/<project_id>/project_manifest.json`，填入底图路径、TAZ/交叉口参数与对比场景（`BASE` / `OPT`）。
2. 执行单条命令全流程运行：
   ```powershell
   .\.venv\Scripts\python.exe orchestrator\run_atsv_pipeline.py --manifest projects\<project_id>\project_manifest.json --mode full
   ```
3. 查看 `05_archive_runs\<run_id>\run_state.json` 与 `06_reports_output\` 下的白底三线表 Word 与 LaTeX 成品。
