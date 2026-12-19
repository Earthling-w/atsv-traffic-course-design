# Workbuddy / TRAE 执行提示词：ATSV v1.48 彻底修复 14 秒绿灯致命配时错与学术报告洁净门禁

请按 **零覆盖原则** 将 `ATSV_v148_SignalTiming_TrueImprovement_AcademicClean_Kit.zip` 合入 `<repo-root>`（严禁覆盖 `v1.05~v1.47` 任何既有文件），并用项目 `.venv\Scripts\python.exe` 执行以下 4 项关键整改：

## 1. 根治 VISSIM 2026 遗留的 14 秒绿灯致命配时 bug（导致改善后延误反增 +6.4%、LoS 全卡在 F）
- 实测查明 `v1.47` 沿用旧模板信号控制器，导致主干道 `SG1` 在 120 s 周期内仅分配了 **14 秒绿灯（`endRed="0" endGreen="14"`，绿信比 `g/C = 11.7%`，红灯长达 106 秒！）**，把所有路口硬憋死在 LoS F。
- 对零重叠 `Before.inpx` 和 `After.inpx` 调用 `scripts/vissim_signal_and_improvement_v148.py` 中的 `patch_realistic_identical_signals_and_speeds()`：
  - 将 3 个交叉口统一设为合理城市主干道两相位固定配时：**`cycTm = 100 s`，主路 `SG1 = 0..52 s`（52 s 绿灯，`g/C = 0.52`），支路 `SG2 = 57..95 s`（38 s 绿灯，`g/C = 0.38`），黄灯 3 s、全红 2 s**；
  - **Before 与 After 保持 100% 完全相同配时**（严格遵守指导教师丁第三周“保持既有信号配时不变，只做几何/交通设计优化”的要求）；
  - 同步校准 F01/F02 改善前后的物理限速摩擦系数并清除 `.inpx` 根节点的内部开发属性。

## 2. 重新前台真实拉起 `Vissim260.exe` 跑 `F5` + `Ctrl+S` 并强制通过 `IMPROVEMENT_VERIFIED` 硬门禁
1. 先复核 Before / After 均为 `OVERLAP_PASS_ZERO`（0 重叠），同时修正 Before 几何验证图上的误标文案（Before 图必须标 `F02: Before 2 effective lanes + curb parking`，严禁把 `curb parking removed` 印在 Before 图上）。
2. 前台最大化真实拉起 `Vissim260.exe`，`Ctrl+Q` 开 QuickMode、`F5` 真跑 600 s、到达 `10:00` 后 `Ctrl+S` 存盘，提取本次新鲜 `.fzp` 与 `.results/*.db` 的全网及 F01–F05 分设施 KPI。
3. **强制调用 `verify_true_optimization_improvement()`**：必须满足全网**平均延误下降、平均排队下降、行程时间下降、平均车速上升、通过量上升或持平**（返回 `IMPROVEMENT_VERIFIED`），绝不允许再交一份“改善后全网延误反增 +6.4%、LoS 无一升级”的报告。

## 3. 第二周与第三周正式学术报告通过 `ACADEMIC_CLEAN_PASS` 洁净门禁
1. 重出 **`ATSV_v148_Week2_Rework_Report.docx/.pdf`**（合并第 4–5 页避免尾页仅剩 3 行）和 **`ATSV_v148_Week3_Design_Report.docx/.pdf`**。
2. 对两份正式作业 `.docx` 强制调用 `scripts/academic_cleanliness_gate_v148.py` 中的 `audit_docx_academic_cleanliness()`：正文与表格必须 **`ACADEMIC_CLEAN_PASS`（0 违规）**，彻底清除 `v1.46`/`v1.47`/`SHA-256`/`handoff`/`WEEK2_GATE_PASS`/`legacy`/`.json` 等内部工程调试词（技术审计信息只写入独立的 `00_ATSV_v148_验收说明.md`）。

## 4. 严格按指导教师丁 PPT 第 5 页重打干净的提交包
1. 调用 `build_clean_slide5_vissim_zip()` 重打 **`0662-DemoStudent-VISSIM.zip`**（仅包含 `0662-DemoStudent-Before.inpx`、`0662-DemoStudent-After.inpx`、`00_README.txt` 共 3 项，`.mer = 0`，不夹带内部开发 manifest）。
2. 保留 `0662-DemoStudent-Drawings.zip`（10 DXF + 10 张 300 DPI PNG + `batch_dxf_to_dwg.scr`），跑完 `v1.48` 单测与全量回归后交付验收说明。
