# Workbuddy / TRAE 执行提示词 · ATSV v1.53 深度全面重构（R2000 零缺陷 CAD + 3 种子 VISSIM + F04 裕度修复 + 学术报告升级）

## 1. 背景与硬约束
- 工作目录：`<repo-root>`，解释器：`.venv\Scripts\python.exe`（Python 3.8.10）。
- VISSIM 2026 学生版真机路径：`C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe`（学生版忽略 `-q`，必须用 `scripts/vissim_foreground_driver_v152.py` 前台拉起）。
- **零覆盖保护**：不得修改或覆盖 `v1.05~v1.52` 任何文件；全部新产物写入 `output/week3_vissim_v153/`。

## 2. 本轮 4 项深度重构任务
1. **优化 `After.inpx` 换道引导距离并执行 3 种子（`seed = 42, 77, 108`）独立真跑**：
   - 从 `v1.51` 复制 `Before.inpx` / `After.inpx` 到 `output/week3_vissim_v153/vissim_multiseed/`；
   - **严禁改动需求（6,080.0 veh/h）与固定信号配时（C=120 s，SG1 36 s，SG2 30 s）**；
   - 仅对 `After.inpx` 调用 `scripts/vissim_deep_opt_v153.py` 的 `optimize_after_connector_sorting()`（将主线展宽入口连接器 `lnChgDist` 设为 `120.0 m`，F01 设为 `45.0 m`），消除 `F04` 前后晚换道交织冲击；
   - 使用前台驱动真实运行 **`seed = 42, 77, 108`** 共 3 组 Before/After，调用 `aggregate_multiseed_kpis()` 生成 `ATSV_v153_MultiSeed_KPI.json`，检验 3 种子均值是否通过 **`MULTISEED_5OF5_AND_LOS_D_PASS`**（5/5 设施延误、排队、行程时间全降，且全网均值延误 `< 55.0 s` 稳入 LoS D）；
   - 打包干净的 `output/week3_vissim_v153/0662-DemoStudent-VISSIM.zip`（3 项，`.mer = 0`）。
2. **用 AutoCAD R2000（`AC1015`）引擎重生成全部 10 张图纸并过第三方 0 缺陷审计**：
   - 调用 `scripts/cad_r2000_engine_v153.py`（基于 3 种子均值 KPI）生成 10 张 DXF + 10 张 300-DPI PNG + 绝对路径 `batch_dxf_to_dwg.scr`；
   - 调用 `scripts/independent_audit_v152.py` 的 `audit_drawings_zip()` 验收，必须达到 **`dxf_pass = True`、`total_dxf_issues = 0`（从 50 清零）、`scr_uses_relpath = False`**。
3. **升级第三周学术报告（`ATSV_v153_Week3_Design_Report.docx/.pdf`）**：
   - 派生 `scripts/week3_report_v153.py`（不覆盖旧脚本）：
     - 表 1 明确写清 `F01` 为课程强制要求的停车场出入口与左进左出交织安全风险、`F02` 为路边停车摩擦与下游信号排队倒灌导致高延误（解释为何自由流 V/C=0.36 但轨迹延误 51.55 s）；
     - 第 2/4 节明确区分 **`Before = 18 signal heads` vs `After = 36 signal heads`**，并如实说明 `link 2002` 作为 `F04` 展宽渐变段的 4 车道衔接；
     - 第 3 章增设 **3 种子（42/77/108）均值 ± 标准差稳健性检验表**；
     - 第 5–9 页替换为 `v1.53` 10 张 R2000 高清图（每处设施 Before/After 同页对比）。
4. **单测、回归与诚实验收说明**：
   - 运行 `tests/test_atsv_v153_deep_overhaul.py` 及全量回归测试，输出 `00_ATSV_v153_深度全面重构_验收说明.md`，如实记录 3 种子均值与标准差、第三方 DXF 审计结果（0 缺陷）与全部门禁状态。
