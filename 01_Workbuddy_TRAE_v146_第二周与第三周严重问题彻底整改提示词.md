# Workbuddy / TRAE 执行提示词：ATSV v1.46 第二周与第三周严重问题彻底整改

请按 **零覆盖原则** 将 `ATSV_v146_Week2_And_Week3_RootCause_Fix_Kit.zip` 解压合入 `<repo-root>`（严禁修改或覆盖 `v1.05~v1.45` 任何已有文件），并严格逐项整改以下 4 大严重问题，全部通过硬门禁后再交付：

## 1. 第二周彻底整改（解决折角 0 分、偏差失真、缺少正式报告与实景路网图）
1. 调用 `adapters/transcad_adapter/week2_rework_v146.py` 中的 `smooth_polylines_adaptive()` 对第一周 78 条真实 UTM49N 路网执行自适应折角平滑，将 `sharp_kinks` 压降至 0–1 处，使 `smoothness >= 85/100`、`R4` 综合分 `>= 95/100`，并真实计算相对原始 R0 路网的 `mean_centerline_dev_m`。
2. 在前台真实打开 `TransCAD 6.0` 并导入 `week2_transcad_nodes_r4.csv` / `week2_transcad_links_r4.csv` 留存实景截图，同时用 Python 绘制清晰的 **R0 vs R4 路网拓扑对比图** 与 **Base / WITHOUT / WITH 走廊 V/C 热力图**。
3. 调用 `generate_week2_academic_docx()` 生成正式可提交的 **`ATSV_v146_Week2_Rework_Report.docx`** 及对应 **`.pdf`**（不再只交 35 行 Markdown 日志）。

## 2. 第三周 VISSIM 2026 真跑出数（彻底根治 `NO_SQLITE_OUTPUT_FOUND`）
1. 对 `0662-DemoStudent-Before.inpx` 和 `0662-DemoStudent-After.inpx` 调用 `scripts/vissim_xml_and_kpi_v146.py` 中的 `sanitize_and_enable_native_outputs_inpx()`：
   - **删除非法 `<nodeEval>` 标签**，消除 VISSIM 2026 启动弹窗警告；
   - 等比例按 `1.078x` 更新 24 个 `timeIntervalVehVolume`（`3600 -> 3880.8 veh/h`）；
   - **原生开启 `<vehRec writeFile="true" resolution="1">`**（输出 `SIMSEC;NO;LANE\LINK\NO;LANE\INDEX;POS;SPEED` 到 `.fzp` 直出文件）。
2. 前台最大化真实拉起 `Vissim260.exe`，`Ctrl+Q` 开 QuickMode，`F5` 真跑完 `600 s`，仿真到达 `10:00` 后发送 **`Ctrl+S`** 触发数据库落盘并等待 5 秒再退出。
3. 调用 `verify_fresh_vissim_output()` 校验新鲜原生输出（优先 `.results/*.db`，或本次刚生成的 `*.fzp` 直出轨迹文件，严格卡死 `mtime > launch_epoch` 且需求 `!= 3600`），提取真实 **延误、平均/最大排队长度、通行时间、平均车速、通过量与 LoS**。严禁复用旧 3600 数据，严禁编造数字。

## 3. 第三周 10 张工程级 CAD 图纸重绘（彻底根治 F03/F04/F05 套模板复制粘贴与文字遮挡）
1. 调用 `scripts/cad_engineering_drawings_v146.py` 中的 `generate_all_10_distinct_drawings()` 重出 F01–F05 前后共 10 张 `.dxf` + 10 张 300 DPI `.png`：
   - F01：7.0 m 无控开口 -> 45 m 减速渐变段 + 物理右进右出导流岛；
   - F02：4 车道 + 路侧占道停车 -> 取消停车恢复双向 6 车道 + 2.0 m 中央分隔带；
   - F03：上游四路十字路口共享直左 -> 4 车道展宽 + 60 m 左转专用道 + 右转导流岛；
   - F04：下游斜交 T 型路口 25 m 短展宽 -> 65 m 延长左转道 + 右转减速车道 + 行人二次过街岛；
   - F05：樱花二路/文苑北次干路 7.0 m 双向两车道 -> 对称 3 车道渠化（1L+1T+1TR，45 m 渐变段）。
2. 必须通过 `PASS_10_DISTINCT` 门禁（10 张 DXF 与 10 张 PNG 哈希全唯一，肉眼核查 0 文字压线）。

## 4. 第三周正式学术报告与提交包重构（严禁把程序调试日志当作业报告）
1. 调用 `scripts/week3_academic_report_v146.py` 生成 **`ATSV_v146_Week3_Design_Report.docx`** 及 **`.pdf`**：
   - 严格对齐指导教师丁 PPT 第 5 页三项要求：**a. 5 处设施选点依据（LoS/V/C 排序表）；b. 10 张前后独立工程对比图；c. 基于本次真跑 3880.8 veh/h VISSIM 输出的延误/排队/通行时间/车速量化对比表与柱状图**。
   - 正文彻底清除 `STALE_OR_UNRUN_FAIL`、`sha256`、`handoff token`、`KPI BLOCKER` 等内部开发调试术语。
2. 重新打包 `0662-DemoStudent-VISSIM.zip`（含清洗并耦合后的 Before/After `.inpx`，确保 `.mer = 0`）与 `0662-DemoStudent-Drawings.zip`（10 DXF + 10 张 300 DPI PNG + `batch_dxf_to_dwg.scr`）。
3. 跑完 `python -m unittest tests/test_atsv_v146_rootcause_fixes.py -v` 及全量回归测试后输出验收说明。
