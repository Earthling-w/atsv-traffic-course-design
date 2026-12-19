# Workbuddy / TRAE 执行提示词 · ATSV v1.51 专业级交通工程 CAD 图纸重构与表 1 笔误修正

## 1. 背景与硬约束
- 工作目录：`<repo-root>`，解释器：`.venv\Scripts\python.exe`（Python 3.8.10）。
- **零覆盖保护**：不得修改或覆盖 `v1.05~v1.50` 任何历史脚本或输出目录；所有新输出写入 `output/week3_vissim_v151/`。
- `v1.50` 的 VISSIM 2026 模型（`0662-DemoStudent-VISSIM.zip`）与第二周返工报告（`ATSV_v150_Week2_Rework_Report.pdf`）已通过全部门禁，本轮聚焦修复 `v1.50` 的 **CAD 绘制质量致命伤** 与 **第三周报告表 1 笔误**。

## 2. 本轮必须执行的 3 项任务
1. **调用 `scripts/cad_pro_engine_v151.py` 重新生成全部 10 张专业级 CAD 图纸（DXF + 300 DPI PNG）**：
   - 基于 `output/week3_vissim_v150/ATSV_v150_Week3_KPI.json` 的新鲜 VISSIM KPI，调用 `generate_all_10_procad_drawings(Path("output/week3_vissim_v151/drawings_10"), kpi_path)`。
   - 必须通过 `PROCAD_10_DRAWINGS_PASS` 门禁：每张 DXF 实体数 >= 80（涵盖 `ROAD_CURB` 圆角缘石、`MEDIAN`、`LANE_MARKING` 虚线分道线、`STOP_LINE` 停止线、`CROSSWALK` 斑马线、`ARROW` 导向箭头、`SIGNAL` 信号灯柱、`DIMENSION` 尺寸标注、`LEGEND` 图例、`TITLEBLOCK` 图签），且 DXF 与 300-DPI PNG 来自同一矢量几何。
   - 消除交叉口内部"实线穿墙"错误，采用开放式路口内部 + 缘石圆角；修正 `F04` 为中国右侧通行（西向北侧内车道左转入南支路、东向南侧外车道右转入南支路）；消除 `F01 Before` 文字出框。
   - 调用 `repack_drawings_zip()` 生成 `output/week3_vissim_v151/0662-DemoStudent-Drawings.zip`（22 项：10 DXF + 10 PNG + `batch_dxf_to_dwg.scr` + `00_README.txt`）。
2. **修复第三周报告第 2 页表 1 残留笔误并重出报告**：
   - 新建 `scripts/week3_report_v151.py`（基于 `week3_report_v150.py` 复制扩展，不覆盖旧脚本）：
     - 将表 1 中 `F05` 行 `Primary Bottleneck Mechanism` 的 `(1 -> 2 lanes/dir)` 修正为 **`(1 -> 3 lanes/dir)`**。
     - 将第 5–9 页的 10 张成对设施图替换为 `output/week3_vissim_v151/drawings_10/02_Images_300DPI/` 下的 10 张 Pro-CAD 高清图。
     - 保持 11 页紧凑布局、每处设施 Before/After 同页对比、`ACADEMIC_CLEAN_PASS`（0 违规）。
   - 输出 `output/week3_vissim_v151/ATSV_v151_Week3_Design_Report.docx` 与 `.pdf`。
3. **运行测试与交付验收说明**：
   - 运行 `tests/test_atsv_v151_procad.py` 及全量回归测试；
   - 输出 `00_ATSV_v151_专业级CAD图纸重构与报告修正_验收说明.md`，如实记录每张 DXF 的实体数、文件大小与全部门禁结果。
