# ATSV v1.51 专业级 CAD 图纸重构与报告修正 · 验收说明

- 执行日期：2026-12-19
- 工作目录：`<repo-root>`
- 解释器：`.venv\Scripts\python.exe`（Python 3.8.10）
- 套件来源：`E:\GoogleDownload\ATSV_v151_ProCAD_Engineering_Drawings_Kit.zip`（4 文件，63,728 B 原始）
- 硬约束：零覆盖保护，不改动 v1.05~v1.50 任何历史脚本/输出；v1.51 不重跑 VISSIM，全部新输出写入 `output/week3_vissim_v151/`。

## 1. 套件归档与零覆盖合入
- 原始套件归档至 `05_archive_runs/kit_import_20261219_v151/`，`SHA256SUMS.txt` 记录 4 个原始文件哈希：
  - `2daceb70…e6e6` 提示词 `01_Workbuddy_TRAE_v151_专业级CAD图纸重构提示词.md`
  - `275c64aa…73cc` `RUN_ATSV_v151_PROCAD_DRAWINGS.cmd`
  - `f94f555b…178d` `scripts/cad_pro_engine_v151.py`
  - `15514637…f50` `tests/test_atsv_v151_procad.py`
- 合入预检 6 个目标文件全部为 NEW（无覆盖）。合入 4 个套件文件 + 派生 `scripts/week3_report_v151.py`（复制自 v150，不覆盖旧脚本）。
- **套件缺陷修复（如实记录）**：套件自带 `scripts/cad_pro_engine_v151.py` 的 `repack_drawings_zip()` 使用 `zipfile.ZipFile` 但顶部未 `import zipfile`，直接运行会在打包阶段抛 `NameError`。已在合入副本顶部补 `import zipfile`（归档仍保留原始 SHA256 快照）；修复后打包正常运行。

## 2. 任务一：10 张专业级 CAD 图纸（DXF + 300 DPI PNG）
- 驱动：`scripts/cad_pro_engine_v151.py` 的 `generate_all_10_procad_drawings(out, kpi)`，KPI 来自 `output/week3_vissim_v150/ATSV_v150_Week3_KPI.json`（v1.50 新鲜 VISSIM 结果，单一真源）。
- 统一矢量场景图 `CADSheet` 同时导出 DXF 与 PNG，图层涵盖 `ROAD_CURB`（圆角缘石）、`MEDIAN`、`LANE_MARKING`（虚线）、`LANE_SOLID`、`STOP_LINE`、`CROSSWALK`（斑马线）、`ARROW`（导向箭头）、`ISLAND`、`PARKING`、`SIGNAL`（信号灯柱）、`DIMENSION`（尺寸标注）、`LEGEND`（图例）、`TITLEBLOCK`（A3 图签）、`BORDER`、`ANNOTATION`。
- 每处设施 Before/After 各一张，10 张 DXF 与 10 张 300-DPI PNG 出自同一矢量几何。视觉复核确认：开放式路口内部（无穿墙）、圆角缘石、斑马线、导向箭头齐全；F01 标注框在图界内（文字出框根治）；F04 采用中国右侧通行 WB 左转待转/左转储蓄车道。
- **门禁 `PROCAD_10_DRAWINGS_PASS`（0 失败）**。每张 DXF 实体数、文件字节数与 PNG 大小如下（门槛：实体 ≥ 80、DXF ≥ 6,000 B、PNG ≥ 80,000 B）：

| 图纸 | 实体数 | DXF 字节 | PNG 字节 |
|---|---:|---:|---:|
| F01-Before | 202 | 19,142 | 232,607 |
| F01-After  | 303 | 28,398 | 248,306 |
| F02-Before | 273 | 25,161 | 229,460 |
| F02-After  | 275 | 25,771 | 217,432 |
| F03-Before | 344 | 31,657 | 214,881 |
| F03-After  | 430 | 39,508 | 226,912 |
| F04-Before | 239 | 22,334 | 234,256 |
| F04-After  | 348 | 32,389 | 249,457 |
| F05-Before | 289 | 26,575 | 206,810 |
| F05-After  | 411 | 37,844 | 216,596 |

- `repack_drawings_zip()` → `0662-DemoStudent-Drawings.zip` 共 **22 条目**（10 DXF + 10 PNG + batch_dxf_to_dwg.scr + README），`testzip=None`。

## 任务 2：第三周报告表1 F05 笔误修正 + Pro-CAD 高清图替换
- 派生 `scripts/week3_report_v151.py`（复制 v150 扩展，不覆盖旧脚本）：复用 v150 已验证的 VISSIM 资产（manifest/build-manifest/KPI/fzp/proof 图），不重跑仿真。
- 表1 "Primary Bottleneck Mechanism" 列 F05 由 `1 -> 2 lanes/dir` 修正为 **`1 -> 3 lanes/dir`**（与 After 3 车道方案一致）；docx/pdf 全文已核验旧笔误 0 处、新表述存在。
- 第 5–9 页 F01–F05 成对设施对比图替换为 Pro-CAD 300-DPI PNG（经 `records` 指向 `drawings_10/02_Images_300DPI`）；每处设施 Before/After 同页（add_paired_facility_page），15 张图全部图随标题（`figures_kept_with_caption=15`）。
- 输出 `ATSV_v151_Week3_Design_Report.docx`（2,806,908 B）/ `.pdf`（1,268,612 B，**11 页**）。
- 门禁：`WEEK3_REPORT_GATE_PASS`、`ACADEMIC_CLEAN_PASS`（违规 0）、`DRAWING_KPI_SYNC_PASS`（失配 0）、`CAD_TEXT_SELF_CONSISTENT_PASS`（失配 0）；正式封面 + PAGE 域 + Facility Category 列齐全；VISSIM.zip 3 条目 `.mer=0`，Drawings.zip 22 条目。

## 测试与回归
- 套件定点单测 `tests/test_atsv_v151_procad.py`：**2/2 OK**（`output/ATSV_v151_unit_tests.log`）。
- 全量回归：`unittest discover -s tests -p "test_*.py"` → **463/463 OK**（175.802 s，`output/ATSV_v151_full_regression.log`）；较 v150 的 461 项新增 v151 定点 2 项，历史 461 项全部保持通过（零破坏）。

## 已知/处置项
- 套件脚本 `cad_pro_engine_v151.py` 缺 `import zipfile`（已修复合入副本，归档保留原始）；`RUN_ATSV_v151_PROCAD_DRAWINGS.cmd` 原样保留供直接使用。
- v151 不重跑 VISSIM：KPI/几何/改善门禁全部继承 v150 的 `FRESH_SIM_VERIFIED` / `IMPROVEMENT_VERIFIED` / `ALL_5_FACILITIES_IMPROVED`，本轮仅图纸与报告变更。

## 产物清单
- 脚本：`scripts/cad_pro_engine_v151.py`、`scripts/week3_report_v151.py`、`tests/test_atsv_v151_procad.py`
- 文档：`01_Workbuddy_TRAE_v151_专业级CAD图纸重构提示词.md`、`RUN_ATSV_v151_PROCAD_DRAWINGS.cmd`、本验收说明
- 输出目录 `output/week3_vissim_v151/`：`drawings_10/`（10 DXF + 10 PNG + scr + README）、`0662-DemoStudent-Drawings.zip`（22）、`0662-DemoStudent-VISSIM.zip`（3, .mer=0）、`ATSV_v151_Week3_Design_Report.docx/.pdf`、`ATSV_v151_Week3_KPI.json`、`ATSV_v151_Week3_Report_Manifest.json`、`ATSV_v151_procad_stats.json`、`charts_300dpi/`
