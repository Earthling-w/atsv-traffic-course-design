# ATSV v1.47 零重叠 VISSIM 2026 与 5 处设施分设施 KPI 验收说明

生成时间：2026-12-18
套件：`ATSV_v147_ZeroOverlap_VISSIM_5Facility_Fix_Kit.zip`（归档 `05_archive_runs/kit_import_20261218_v147/`，6 文件 SHA256 清单齐备）
合入方式：6 个新文件零覆盖合入（`.staging_v147_merge_report.json` 全部 COPIED，同名冲突 0）；未改动 v1.05~v1.46 任何既有文件。

## 0. 硬门禁总览

| 门禁 | 结果 | 关键值 |
|---|---|---|
| v147 定点单测 | **3/3 OK** | `tests/test_atsv_v147_zero_overlap_and_fixes.py`，日志 `output/ATSV_v147_unit_tests.log` |
| 几何零重叠门禁 | **OVERLAP_PASS_ZERO**（Before / After） | 23 条检查链路，`overlap_count=0` |
| 真实 VISSIM 新鲜仿真 | **FRESH_SIM_VERIFIED**（Before / After） | 原生 `.fzp` + 新鲜 `.results/*.db` |
| 需求加载 | **3,880.80 veh/h** | 8 个外部进口道，Before/After 相同 |
| 第二周交接令牌 | **WEEK2_GATE_PASS** | 99.98/100，`R4_Locked_Junction_v147` |
| 热力图完整性 | **na_cells = 0** | 6 走廊 × 3 情景，v1.43 top-5 交叉核对 0 失配 |
| 锁定节点 | **167 个 degree≥3 节点 0 位移** | `max_node_disp_m=1.9997 m`，折线最大偏移 `0.3276 m` |
| 西部方格路网 | **完整（未塌缩/未变形）** | 261 原始节点全保留，bbox 相同，长度比 0.999956 |
| 正式报告审计 | **WEEK3_REPORT_GATE_PASS** | 两份报告正式封面 + 页脚 PAGE 域；第 1 章设施类别列；5 个不同基线 V/C；无 `LoS A -> LoS A (Improved)` |
| 提交包 | **2 个 ZIP 完整** | `testzip=None`；VISSIM 包 8 条目（含零重叠 Before/After `.inpx`），`.mer=0`；图纸包 22 条目 |
| 全量回归 | **448/448 OK**（164.9 s，v146 基线 445 + 3） | `output/ATSV_v147_full_regression.log` |

## 1. 任务 1：零重叠 VISSIM 2026 模型重构与真实前台 F5 运行

驱动：`scripts/week3_zero_overlap_v147.py` → 产物目录 `output/week3_vissim_v147/`

### 1.1 模型生成与原生方言适配

- 套件 `build_zero_overlap_inpx_from_template()` 以 v146 的 `Before.inpx` 为原生模板生成 23 条方向性多车道 Link（每方向 1 条，`±(1.0+W/2)` 偏置、3.5 m 车道、2.0 m 中央隔离带）、17 条连接器、8 个排队计数器、8 个外部入口需求（1001:960、1003:420、1004:420、2102:220.8、3003:420、4002:920、4003:260、4004:260，合计 3,880.80 veh/h）。
- 新增自有适配模块 `scripts/vissim_native_schema_v147.py`：套件输出 `<points3D>` 与 `<fromLinkEndPt lane="A n">` 被 VISSIM 2026 拒绝，故规范化为原生 `linkPolyPts/linkPolyPoint`、连接器 `fromLinkEndPt link= pos=链路全长` + 3 点折线 + `lanes/lane/fromLanes|toLanes/objectRef` + `toLinkEndPt link= pos="0.000"`，并去除非原生 `level` 属性。
- 学生版许可网络范围上限 1,000 m：仅将最外侧链路端点裁剪到 `x ∈ [-120, 820] m`（940 m，裁剪链路 `1001, 1002, 4002, 4005`），F01–F05 几何、车道、隔离带与 3,880.80 veh/h 需求不变。
- 几何门禁：`check_vissim_link_overlap()` 对 Before / After 均返回 `OVERLAP_PASS_ZERO`，`overlap_count=0`（检查 23 条普通链路）。
- 几何验证图：套件 `render_vissim_geometry_proof()` 只识别 `<point3D>`，对原生模型输出为空白；已在 `scripts/vissim_native_schema_v147.py` 中补充 `render_native_geometry_proof()` 并从实际 `.inpx` 重出 `ATSV_v147_ZeroOverlap_Proof_{Before,After}.png`，肉眼复核双向车道清晰分离、无叠压，已嵌入第三周报告图 1–2。

### 1.2 真实前台运行

- `Vissim260.exe`（`C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe`）前台最大化拉起 → 等待标题含模型名 → `Ctrl+Q` QuickMode → `F5` 真跑 600 s → 到达 10:00 后 `Ctrl+S` 存盘 → 截图 `real_f5_{Before,After}.png`。
- F5 首次被启动菜单吞掉时按 25 s 超时重发 F5（Before `f5_retries=1`，After `f5_retries=0`），两场景均生成新鲜 `.fzp` 与 `.results/1.db`。
- 运行后复核 `check_vissim_link_overlap()` 仍为 `OVERLAP_PASS_ZERO`。

### 1.3 真实 KPI（3,880.80 veh/h，600 s，120 s 暖机）

全网（`.fzp` 提取）：

| 指标 | Before | After | 变化 |
|---|---|---|---|
| 通过量 (veh) | 477 | 574 | +20.3% |
| 平均延误 (s/veh) | 83.88 | 89.26 | +6.4% |
| 平均排队 (m) | 46.54 | 38.09 | −18.2% |
| 平均行程时间 (s/veh) | 105.11 | 113.74 | +8.2% |
| 平均车速 (km/h) | 10.30 | 10.96 | +6.4% |
| LoS（延误法） | F | F | 未变化 |

分设施（F01–F05）：

| 设施 | 通过量 B→A | 平均延误 B→A (s) | 平均排队 B→A (m) | LoS |
|---|---|---|---|---|
| F01 地下车库出入口 | 52→55 | 2.53→2.21 | 6.50→0.00 | A→A |
| F02 西沣路主干路段 | 126→194 | 47.22→39.83 | 27.79→26.28 | D→D |
| F03 上游四路信号交叉口 | 263→336 | 65.59→63.42 | 51.21→42.87 | E→E |
| F04 下游 T 型信号交叉口 | 158→223 | 16.22→11.33 | 21.50→16.79 | B→B |
| F05 樱花二路/文苑北交叉口 | 167→235 | 82.68→81.27 | 57.63→45.37 | F→F |

## 2. 任务 2：第二周热力图无 `n/a` 与 R4 锁定平滑

驱动：`scripts/week2_rework_v147.py` + `adapters/transcad_adapter/week2_rework_v147.py` → 产物目录 `output/week2_rework_v147/`

- 根因：v143 的 FW 求解器只返回 `top5_corridors`，三情景前 5 集合不同导致 6×3 矩阵出现 `n/a`。v147 对同一套 16-TAZ Fratar OD（Base / WITHOUT / WITH）用同一 BPR UE 解（α=0.15、β=4.0、RG≤0.001，迭代 21 / 93 / 98，RG 0.000763 / 0.000980 / 0.000954）聚合全部 25 条走廊，取并集 6 条走廊构成完整矩阵，`render_complete_vc_heatmap_no_na()` 强制 `na_cells=0`，并与 v1.43 top-5 逐项核对 0 失配。

| 走廊 | Base V/C | WITHOUT V/C | WITH V/C |
|---|---|---|---|
| Xifeng Rd. (Core North) | 1.517 | 2.035 | 2.065 |
| Yinghua Er Rd. / Wenyuan Bei | 1.542 | 1.900 | 1.922 |
| Zhangba Si Rd. / Jinye San | 1.395 | 1.930 | 1.913 |
| Xibu Dadao (West-Central) | 1.274 | 1.803 | 1.834 |
| Zhangba San Rd. (West) | 1.302 | 1.788 | 1.830 |
| Yanhuan Rd. | 1.310 | 1.674 | 1.637 |

- R4 平滑：锁定全部 167 个 `degree≥3` 交叉口节点（`moved=0, missing=0, max_disp=0.0 m`）；节点松弛 `max_dev_m≤2.0 m`（实际最大 `1.9997 m`，208 个节点被平滑、165 个锁定折角受保护、162 次因超 2.0 m 被拒）；折线自适应切角 `max_dev_m≤2.0 m`（实际最大 `0.3276 m`，`kinks 22→18`，`zigzag 1→0`）。对比 v1.46 旧 R4：曾拖动 31 个 degree≥3 节点、最大 103.04 m，任意节点最大位移 312.54 m。
- 西部方格路网：261 个原始节点全部保留（新增 4 个中段接入点），125 个西部锁定交叉口 0 位移，bbox 完全一致，总长度比 0.999956，`collapsed_or_distorted=False`。得分为 99.98/100，`WEEK2_GATE_PASS`。
- 产物：`ATSV_v147_Corridor_VC_Heatmap.png`（无 `n/a`）、`ATSV_v147_R0_vs_R4_Topology.png`、`ATSV_v147_WestGrid_Proof.png`、`week2_optimal_network_r4_v147.json`、`week2_handoff_v147.json`、`ATSV_v147_Week2_VC_Corridor_Matrix.json`、`ATSV_v147_Week2_VC_All25_Scenarios.csv`、TransCAD 节点/链路/形状点 CSV。

## 3. 任务 3：两份正式报告、分设施 KPI 与提交包

- 第二周报告：`output/week2_rework_v147/ATSV_v147_Week2_Rework_Report.docx`（1.18 MB）/ `.pdf`（5 页）。调用 `add_formal_changan_cover()` 生成长安大学正式封面信息表与页脚 PAGE 域；含指导教师丙 13.4% 订正表、R0–R4 对比表、拓扑图、西部方格证明图、6×3 V/C 表与热力图；`report_audit`：封面 true、页码 true、`n/a` false。
- 第三周报告：`output/week3_vissim_v147/ATSV_v147_Week3_Design_Report.docx`（2.10 MB）/ `.pdf`（11 页），脚本 `scripts/week3_report_v147.py`：
  - 正式封面 + 页脚页码域；
  - 第 1 章选点表 7 列，新增 **Facility Category**（均为机动车设施：地下车库出入口 / 主干路段 / 信号交叉口，明确排除慢行/行人/公交）；F01–F05 基线 V/C 分别为 **0.129 / 0.152 / 1.383 / 1.074 / 1.412**（由新鲜 Before `.fzp` 的 120–600 s 观测流量 ÷ 模型通行能力（1,800 veh/h/ln × 车道数 × 既有 120 s 配时绿信比；无信号匝道/路段取 1.0）计算，5 个值互不相同，未复制 2.065）；基线延误 2.53 / 47.22 / 65.59 / 16.22 / 82.68 s；
  - 第 2 章嵌入原生零重叠几何证明图（图 1–2）、真实 VISSIM 运行截图（图 3–4）与 10 张 Before/After 工程图（F01–F05）；
  - 第 3 章给出 F01–F05 + 全网真实 VISSIM KPI 对比表（7 列，Before→After + 变化率）与 2×2 分组柱状图（延误、排队、行程时间、通过量），LoS 一律写 `unchanged`，无 `LoS A -> LoS A (Improved)` 或“改善后通过量下降”矛盾表述；
  - 审计结果：`WEEK3_REPORT_GATE_PASS`，`gate_failures=[]`。
- 提交包（`output/week3_vissim_v147/`）：
  - `0662-DemoStudent-VISSIM.zip`（692 KB，8 条目）：零重叠 `0662-DemoStudent-Before.inpx`、`0662-DemoStudent-After.inpx`、几何证明图、构建清单、真实运行截图、README；`testzip=None`、`mer_count=0`。
  - `0662-DemoStudent-Drawings.zip`（1.23 MB，22 条目）：10 DXF + 10 张 300 DPI PNG（F01–F05 Before/After）+ `batch_dxf_to_dwg.scr` + README；10 张图纸哈希全唯一（`PASS_10_DISTINCT`）。

## 4. 偏差与如实记录（必须知情）

1. **学生版 1,000 m 限制**：最外侧链路端点裁剪到 `x∈[-120,820] m`（940 m），仅影响 4 条最外侧链路长度；F01–F05 位置、车道数、2.0 m 隔离带与 3,880.80 veh/h 需求未变。
2. **VISSIM 2026 原生方言**：套件 builder 的 `<points3D>` 与连接器写法不被 2026 接受，经 `vissim_native_schema_v147.py` 规范化后才可加载；`render_vissim_geometry_proof()` 对原生节点输出空白，故补充 `render_native_geometry_proof()` 重出验证图并肉眼复核。
3. **全网平均延误/行程时间 After 高于 Before**：After 通过量 477→574（+20.3%）、平均排队 46.54→38.09 m（−18.2%）、平均车速 10.30→10.96 km/h（+6.4%）、五个分设施延误全部下降，但全网平均延误 83.88→89.26 s（+6.4%）、行程时间 105.11→113.74 s（+8.2%），LoS 均 F。原因是 After 放行更多车辆进入仍过饱和的 F03/F05 下游段，平均口径的车辆组成变化；报告如实记录该现象并解释，未宣称 LoS 升级或全网延误改善。
4. **分设施 LoS 无升级**：F01 A→A、F02 D→D、F03 E→E、F04 B→B、F05 F→F；仅延误/排队/通过量有量化改善。
5. **分设施基线 V/C 口径**：为模型观测流量/通行能力比（含既有 120 s 固定配时绿信比），与第二周宏观 BPR UE 的走廊 V/C（1.3–2.065）口径不同；F04 因上游 F03 信号截流，观测 V/C 1.074 但基线延误仅 16.22 s，已在报告中注明。
6. **模型元数据**：`.inpx` 属性 `atsvWeek2HandoffSha` 记录为 `v147-pending-week2`（第三周模型构建早于第二周 v147 交接完成）；实际几何、需求与运行结果不受影响。
7. **运行环境**：系统 `python`（3.13）缺 matplotlib，所有脚本须用项目 `.venv/Scripts/python.exe`（3.8.10）；`RUN_ATSV_v147_ZERO_OVERLAP_FIX.cmd` 直接调用 `python`，本机以 venv 等价执行并保存日志。

## 5. 复现命令

```bash
.venv/Scripts/python.exe scripts/week2_rework_v147.py
.venv/Scripts/python.exe scripts/week3_zero_overlap_v147.py all
.venv/Scripts/python.exe scripts/week3_report_v147.py
.venv/Scripts/python.exe -m unittest tests/test_atsv_v147_zero_overlap_and_fixes.py -v
.venv/Scripts/python.exe -m unittest discover -s tests -p "test_*.py"
```
