# ATSV v1.00 系统升级与综合治理套件总览 (v1.00)

- **当前定位版本**：`v1.00`（系统性重构与持续演进基准版本）
- **工程推进约束**：本套件所有自动化脚本、诊断探针与报告生成器仅在用户明确授权的范围内运行；**未经用户明确许可，严禁私自推进后续工程里程碑**。
- **适用环境**：Windows 11 (Build 26200) / Python 3.8.10 (`.venv`) / ArcMap 10.8 (Py2.7) / TransCAD 6.0 Demo / Synchro 11 / PTV VISSIM 2026 SP03 Student Edition。

## 1. 本次 v1.00 套件解决的核心问题

1. **彻底修复 `ATSV_Gemini双通道_现存问题咨询_20261202.md` 中的 I01–I12 缺陷**：
   - `I01` MCP 同步阻塞 → 改为后台线程池异步提交 + `gemini_job_status` 轮询。
   - `I02` 缺 Key 退出码冲突 → 统一为 `12`（`AUTH_OR_SEND`）并附带 `missing_api_key` 明细。
   - `I03` 拒答误判 → 增加“后 250 字转折词检测（`但`/`不过`/`可以`/`以下`/`however`/`but`）”，不再误杀“我无法直接读取本地文件，但可以……”。
   - `I04` HTTP 404 归类错误 → `404` 归入 `11`（`INPUT_OR_400_404`），`401/403` 归入 `12`。
   - `I05` 耗时失真 → 同时输出 `attempt_elapsed_sec` 与 `total_elapsed_sec`。
   - `I06` 截断不可见 → 为 `MAX_TOKENS` / 截断分配独立退出码 `16`（`EXIT_TRUNCATED`）。
   - `I07` 空结果码不一致 → REST 无候选与网页空回复统一为 `13`（`EXIT_TIMEOUT_OR_EMPTY`）。
   - `I08` 配额横幅漏检 → 扩展多类型 Toast/Banner/按钮禁用状态与网络 429 响应监听。
   - `I09` copy-anchor 混入提问文本 → 锚定最后一个可见复制按钮并限定仅抓取不含提问气泡的纯模型回复容器。
   - `I10` state 文件累积 → 默认 `resume=False` 时不写 state 文件，并支持 `--clean-state` 自动清理过期状态。
   - `I11` 工具名不一致 → MCP 同时注册 `gemini_consult_doc` 与别名 `gemini_ask_doc`。
   - `I12` 实跑验证缺口 → 提供 `probe_contract` 与无 Key 离线/长时仿真验证路径。
2. **消除过拟合与欠拟合（多元数据集 + 同类去重 + 多方案拟合）**：
   - 整合《交通综合设计课设说明书(3).pdf》中西安海亮新英里（HXL）真实 24 路段高峰流量、16 TAZ 分区与方式分担数据、SiouxFalls 标准路网及多时段扰动数据。
   - 使用余弦相似度（`>= 0.985`）与特征距离去重去除同类冗余样本，通过 5-Fold 交叉验证对比欠拟合基线、过拟合高次多项式与 L2 Ridge 正则化模型，使 `Train_R2 - Val_R2` 间隙收敛至 `< 0.05`。
3. **5 大根源检查探针 + 长时间真实仿真压测 + ≤10 份 `.md` 报告**：
   - 不靠猜测，通过静态+动态探针定位编码、数据守恒、拟合偏差、进程残留与协议契约问题，并由 `generate_structured_reports.py` 自动产出 **6 份结构化 `.md` 项目报告**。

## 2. 目录结构

| 路径 | 职责 |
| :--- | :--- |
| `01_TRAE_ONE_SHOT_v1.00_PROMPT.md` | 发给 TRAE 的一镜到底执行总提示词 |
| `02_OVERFITTING_UNDERFITTING_GOVERNANCE.md` | 过拟合/欠拟合治理与数据集去重技术方案 |
| `03_ROOT_CAUSE_DIAGNOSTICS_PLAN.md` | 5 大根源检查探针设计与异常排查指南 |
| `04_HXL_COURSE_DESIGN_MODEL_SPEC.md` | 西安海亮新英里（HXL）课设真实数据与模型口径 |
| `bridge/` | 升级版统一退出码、REST 客户端、异步任务管理器 |
| `sandbox_tests/gemini_submit_doc.py` | 修正 I08/I09/I10 的双通道提交器 |
| `mcp/atsv_mcp_server.py` | 异步非阻塞 17 工具统一 MCP 服务 |
| `analytics/` | 多元数据集构建、同类去重与 Ridge/CV 拟合引擎 |
| `diagnostics/root_cause_probes.py` | 5 大自动化根源检查探针 |
| `orchestrator/` | 长时间仿真压测调度器与 6 份结构化 MD 报告生成器 |
| `tests/test_atsv_v1_00_suite.py` | 全量离线与长时间压测回归测试套件 |
