# Workbuddy / TRAE 执行提示词：ATSV v1.50 彻底消除图文内部矛盾、F04 改善倒挂与跨页对比断裂

请按 **零覆盖原则** 将 `ATSV_v150_Full_5of5_Improvement_And_CAD_VISSIM_1to1_Kit.zip` 合入 `<repo-root>`（严禁覆盖 `v1.05~v1.49` 任何既有文件），并用 `.venv\Scripts\python.exe` 执行以下 4 项收口整改：

## 1. 第三周 VISSIM `After.inpx` 与 CAD 图纸 1 对 1 车道对齐（根治 F04 倒挂与 F05 车道数不一致）
1. 基于 `v1.49` 的 `Before.inpx` 与 `After.inpx` 复制至 `output/week3_vissim_v150/`，对 `After.inpx` 调用 `scripts/vissim_1to1_cad_aligned_v150.py` 中的 `upgrade_after_inpx_1to1_cad_aligned()`：
   - **F01 After**：升至 **2 车道**（RIRO + 45 m 辅助加减速车道），消除通过量小幅波动；
   - **F04 After**：升至 **4 车道/向**（3 直行 + 65 m 延长左转/右转减速车道），充分吸收上游 F03 展宽后释放的额外车流，彻底根治 `v1.49` 中 F04 延误 `+0.7%`、排队 `+5.8%` 的倒挂；
   - **F05 After**：升至 **3 车道/向**（与图纸 F05 `Symmetric 3-Lane Approaches (1L+1T+1TR)` 实现 100% 1 对 1 对齐）；
   - 保持 `C = 120 s`（SG1 36 s / SG2 30 s）固定配时与 `6,080.0 veh/h` 需求在 Before / After 中 **100% 完全一致**，并同步更新连接器起止车道引用，通过 **`OVERLAP_PASS_ZERO`（0 重叠）** 硬门禁。
2. 前台最大化真实拉起 `Vissim260.exe`，`Ctrl+Q` 开 QuickMode、`F5` 真跑 600 s、`Ctrl+S` 存盘，提取新鲜 `.fzp` / `.db` KPI，强制同时通过 `IMPROVEMENT_VERIFIED`（全网改善）与 **`verify_all_5_facilities_improved()`（`ALL_5_FACILITIES_IMPROVED`，5/5 处设施延误与排队全部下降，0 倒挂）**。

## 2. 彻底消除 CAD 图纸内部文案自相矛盾（根治 F03 同图内“2-Lane vs 3-Lane”打架）
1. 用 `scripts/cad_text_consistency_v150.py` 中的 `CONSISTENT_CALLOUT_TEXTS` 替换各图内部标注框文案：
   - `F03 Before` 统一为 `2-Lane`（删除红框里残留的 `3-Lane Approach`）；
   - `F03 After` 统一为 `3-Lane`（删除绿框里残留的 `4-Lane Widened Approach`）；
   - `F04 After` 标为 `4-Lane Widened Approach`；`F05 After` 标为 `Symmetric 3-Lane Approaches`；
   - 副标题继续由本次新鲜 `ATSV_v150_Week3_KPI.json` 动态生成，同时通过 **`CAD_TEXT_SELF_CONSISTENT_PASS`** 与 **`DRAWING_KPI_SYNC_PASS`** 双门禁。

## 3. 第三周报告排版精修（每处设施 Before + After 同页上下对比，消除尾页稀疏）
1. 10 张 CAD 图纸改用 `add_paired_facility_page()`：**F01–F05 每处设施独占 1 页，上方 Before、下方 After 同页直观对比**（彻底消除 `v1.49` 第 5–10 页把每处设施前后劈成两页的问题）。
2. 紧凑排布第 3 章与第 4 章，消除第 12 页仅剩 5 行要点的稀疏尾页，全报告保持 `ACADEMIC_CLEAN_PASS`（0 工程调试词）。
3. 重打洁净的 `0662-DemoStudent-VISSIM.zip`（3 项，`.mer = 0`）与 `0662-DemoStudent-Drawings.zip`（22 项，10 图全唯一）。

## 4. 第二周报告细微笔误修正
- 修正第二周报告第 2 页正文的一处笔误：将 `mean deviation from the R0 centreline 1.8381 m` 改为 `max deviation from the R0 centreline 1.8381 m (mean 0.022 m)`，使其与表 2 的 `Mean Dev = 0.022 m` 完全一致，重出 `ATSV_v150_Week2_Rework_Report.docx/.pdf`（保持 5 页、`ACADEMIC_CLEAN_PASS`）。
