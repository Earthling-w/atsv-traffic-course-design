# Workbuddy / TRAE 执行提示词：ATSV v1.47 彻底根治 VISSIM 路段重叠遮挡与 5 处设施脱节

请按 **零覆盖原则** 将 `ATSV_v147_ZeroOverlap_VISSIM_5Facility_Fix_Kit.zip` 合入 `<repo-root>`（严禁覆盖 `v1.05~v1.46` 任何已有文件），并严格执行以下 4 项致命问题整改：

## 1. 彻底重构零重叠 VISSIM 2026 模型（根治 `K0_EB_0/1/2` 三层叠加遮挡）
1. 以现有 VISSIM 2026 模型为原生模板，调用 `scripts/vissim_zero_overlap_builder_v147.py` 中的 `build_zero_overlap_inpx_from_template()` 重新生成 **`0662-DemoStudent-Before.inpx`** 与 **`0662-DemoStudent-After.inpx`**：
   - 每个方向仅用 **1 条规范多车道 Link**（按 `+/-(1.0 + W/2)` 精确偏置，中央留足 2.0 m 隔离带），彻底废弃原先每方向堆叠 3 条 `10.5 m / 14.0 m` 宽路段导致正反双向互叠 7–10.5 m 的错误模型；
   - **逐一落位指导教师丁要求的 5 处机动车道设施**（明确非慢行/非行人/非公交）：
     - `F01` 地下车库出入口（西沣路中段南侧，必做项）；
     - `F02` 西沣路主干路段（取消路侧占道停车，2 车道 -> 3 车道/向）；
     - `F03` 西沣路上游四路信号交叉口（2 车道 -> 3 车道展宽，保持原 120 s 信号配时）；
     - `F04` 西沣路下游信号 T 型主路口（2 车道 -> 3 车道展宽，保持原 120 s 信号配时）；
     - `F05` 樱花二路/文苑北次干路信号交叉口（1 车道 -> 2 车道对称渠化，保持原 120 s 信号配时）。
   - 将耦合需求 **`3,880.80 veh/h`** 真实加载到 8 个外部进口道（不再摊薄到 24 个 9 车道叠加输入导致 `3.99 s / LoS A` 空跑假象）。
2. **强制先过几何零重叠门禁**：调用 `check_vissim_link_overlap()` 校验 Before 与 After 均返回 **`OVERLAP_PASS_ZERO`（`overlap_count == 0`）**，并调用 `render_vissim_geometry_proof()` 输出俯视几何验证图肉眼复核无遮挡后，才允许拉起 `Vissim260.exe`。
3. 前台最大化拉起 `Vissim260.exe`，`Ctrl+Q` 开 QuickMode、`F5` 真跑 600 s、到达 `10:00` 后 `Ctrl+S` 存盘并截图（确认画面中路段清晰分离、无任何白虚线叠压），再从本次新鲜 `.fzp` 与 `.results/*.db` 调用 `extract_per_facility_fzp_kpis()` 提取 **分设施（F01–F05）+ 全网** 的真实延误、排队、行程时间、车速与 LoS。

## 2. 彻底修复第二周 V/C 热力图 `n/a` 缺失与西部路网变形
1. 从同一套 16-TAZ Fratar OD + BPR UE 分配结果补齐全部 6 条走廊 × 3 情景（Base / WITHOUT / WITH）完整 V/C，调用 `scripts/week2_heatmap_and_grid_fix_v147.py` 中的 `render_complete_vc_heatmap_no_na()` 重出热力图，强制 **`na_cells == 0`**（严禁出现灰色 `n/a`）。
2. 重跑 R4 平滑时锁定所有 `degree >= 3` 交叉口节点且将 `max_dev_m` 收紧至 `<= 2.0 m`，确保西部片区方格路网不塌缩、不变形。

## 3. 彻底升级第二周与第三周正式学术报告（长安大学规范封面 + 页码 + 设施类型与分设施 KPI）
1. 两份报告均调用 `add_formal_changan_cover()` 使用正式长安大学封面信息表与页脚页码域（修复 `v1.46` 封面空白与缺页码问题）。
2. 第三周报告第 1 章选点表必须增加 **“设施类别（Facility Category）”** 列（明确写清机动车道信号交叉口 / 主干路段 / 地下车库出入口，而非行人或非机动设施），并为 F01–F05 分别列出各自的基线 V/C 与延误指标（严禁把 `2.065` 复制粘贴到 4 行）。
3. 第三周报告第 3 章必须给出 **F01–F05 分设施 + 全网** 的改善前后真实 VISSIM KPI 对比表与分组柱状图，且严禁出现 `LoS A -> LoS A (Improved)` 或改善后通过量反而下降的矛盾表述。
4. 重新打包 `0662-DemoStudent-VISSIM.zip`（含零重叠 Before/After `.inpx`，`.mer = 0`）与 `0662-DemoStudent-Drawings.zip`，跑完 `python -m unittest tests/test_atsv_v147_zero_overlap_and_fixes.py -v` 及全量回归后交付验收说明。
