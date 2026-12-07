# ATSV v1.00 交通综合设计课设全流程自动化套件总览

- **当前版本定位**：`v1.00`
- **核心目标**：指挥 Workbuddy / TRAE 一次性完成 **长安大学《交通综合设计》课设全流程（Week 1–4 + Optional Task）** 的真实软件仿真、工程出图与报告生成，同时彻底解决 `ATSV_Gemini双通道_现存问题咨询_20261202.md` 中的 I01–I12 缺陷，并通过长时真实仿真与 6 维根源探针发现新的真实代码/工程问题。
- **授权边界**：严格仅执行本 `v1.00` 清单范围内的课设仿真与诊断任务；**未经用户明确许可，严禁私自推进后续工程阶段**。

## 套件模块导览（纯交通综合设计课设，无模型训练）

| 目录 / 文件 | 职责 |
| :--- | :--- |
| `01_WORKBUDDY_TRAE_ONE_SHOT_PROMPT.md` | 发给 Workbuddy / TRAE 的一镜到底课设执行提示词（含 7 份 `.md` 报告输出规范） |
| `02_HXL_WEEK1_TO_WEEK4_SOP.md` | 西安海亮新英里（HXL）Week 1–4 + 小学高峰附加任务精确参数与命名规范 |
| `03_COURSE_DESIGN_ROOT_CAUSE_PROBES.md` | 6 大面向课设真实仿真与代码的根源检查探针说明 |
| `bridge/` & `sandbox_tests/gemini_submit_doc.py` | 解决 I02–I10 的双通道统一退出码、REST 客户端与网页兜底 |
| `mcp/atsv_mcp_server.py` | 16 工具异步非阻塞 MCP 服务（解决 I01/I11，含桌面软件控制与课设生成工具） |
| `course_design/` | Week 1 (GIS)、Week 2 (TransCAD 16-TAZ 四阶段)、Week 3 (VISSIM `.inpx` + AutoCAD `.dxf`)、Week 4 (Synchro UTDF)、以及 Times New Roman 12pt 英文课设 `.docx` 生成器 |
| `orchestrator/prolonged_course_sim_runner.py` | 长时间有效真实课设仿真调度器与内存/进程遥测监控 |
| `diagnostics/course_design_probes.py` | 6 大课设根源检查探针 |
| `orchestrator/generate_course_md_reports.py` | 自动生成 7 份结构化 `.md` 项目报告（严格 `<= 10` 份） |
