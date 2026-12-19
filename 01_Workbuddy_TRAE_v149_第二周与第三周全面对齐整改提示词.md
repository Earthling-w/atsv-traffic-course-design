# Workbuddy / TRAE 执行提示词：ATSV v1.49 第二周与第三周全面对齐整改

请按 **零覆盖原则** 将 `ATSV_v149_Week2_And_Week3_Submission_Ready_Kit.zip` 合入 `<repo-root>`（严禁覆盖 `v1.05~v1.48` 任何既有文件），并用项目 `.venv\Scripts\python.exe` 执行以下 4 项全面对齐整改：

## 1. 第三周：按真实高峰饱和流量与三/四相位合理配时重跑 VISSIM（根治 Before 全是 LoS A/B）
1. 基于 `v1.48` 零重叠 `Before.inpx` 与 `After.inpx`，调用 `scripts/vissim_peak_saturation_v149.py` 中的 `calibrate_peak_saturation_inpx()`：
   - 将 3 个路口设为真实主干道受保护多相位固定配时：**`C = 120 s`，主路直行 `SG1 = 0..36 s`（`g/C = 0.30`）、支路 `SG2 = 42..72 s`（`g/C = 0.25`），黄灯 3 s**，且 **Before 与 After 100% 保持相同配时**；
   - 将 Cal 13.4% 订正后的高峰进口道需求（合计 `6,080.0 veh/h`）**等量**加载到 Before 与 After 8 个进口道，使改善前真实落入高饱和拥堵区间（LoS D–F），改善后几何展宽与渠化带来明显可观的延误/排队下降与 LoS 提升；
   - 核验 `check_vissim_link_overlap()` 仍为 `OVERLAP_PASS_ZERO`（0 重叠）。
2. 前台最大化拉起 `Vissim260.exe`，`Ctrl+Q` 开 QuickMode、`F5` 真跑 600 s、到达 `10:00` 后 `Ctrl+S` 存盘，提取新鲜 `.fzp` / `.db` 的全网及 F01–F05 分设施 KPI，并强制通过 `verify_true_optimization_improvement()`（`IMPROVEMENT_VERIFIED`）。

## 2. 第三周：10 张 CAD 图纸副标题与 VISSIM 实测 LoS 100% 动态同步（根治图文矛盾）
1. 严禁在 CAD 图纸里写死 `(LoS E)` / `(LoS B/C)`！
2. 调用 `scripts/cad_kpi_sync_v149.py` 中的 `build_synced_drawing_subtitles()`，读取本次新鲜 `ATSV_v149_Week3_KPI.json`，将每处设施实测的 `Delay` 与 `LoS` 动态写入 10 张 `.dxf` 与 10 张 300 DPI `.png` 副标题中，并强制通过 **`verify_drawing_kpi_sync()`（`DRAWING_KPI_SYNC_PASS`，0 失配）**。
3. 重打 `0662-DemoStudent-Drawings.zip`（10 DXF + 10 PNG + `batch_dxf_to_dwg.scr` + README）与洁净的 `0662-DemoStudent-VISSIM.zip`（仅 3 项，`.mer = 0`）。

## 3. 第二周：彻底修好第 3 页图 2 拉扁变形与第 2 页图 1/图注分页
1. 调用 `scripts/week2_visual_and_layout_fix_v149.py` 中的 `render_west_grid_tight_bbox()` 重绘西部方格路网证明图，强制 `xlim = [302750, 303250]`、`ylim = [3783680, 3784680]`、`aspect='equal'`（彻底消除 4,000 m 空白拉扁）。
2. 在第二周报告中补充一页紧凑的 **四阶段交通预测核心汇总表（16-TAZ 产生/吸引总量与三情景 OD 平衡汇总）**，并用 `add_figure_kept_with_caption()` 确保图 1 与图注同页不分离。

## 4. 两份报告排版精修与全套洁净门禁
1. 第三周报告第 10 页 KPI 表格中所有负百分比改用 `format_nonbreaking_pct()`（`−` 不换行负号），杜绝 `-` 和数字跨行折断；所有插图均调用 `add_figure_kept_with_caption()` 防图文分离。
2. 两份正式作业报告（`ATSV_v149_Week2_Rework_Report.docx/.pdf`、`ATSV_v149_Week3_Design_Report.docx/.pdf`）均须通过 `audit_docx_academic_cleanliness()`（`ACADEMIC_CLEAN_PASS`，0 工程调试词）。
3. 跑完 `v1.49` 定点单测与全量回归后交付验收说明。
