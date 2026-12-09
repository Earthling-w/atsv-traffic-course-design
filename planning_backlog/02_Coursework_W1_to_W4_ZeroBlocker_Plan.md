# 四周交通工程课程设计作业零阻塞收口方案（B01 ~ B22 + Week 4）

基于 `ATSV_And_Coursework_Holistic_Report_v109.md` 与 `0662-DemoStudent-VISSIM-Report-Draft.docx` 的逐页核查，当前四周课设作业距离“全部可直接提交的高分终稿”仅差以下精准收口动作：

## 一、7 项编号阻塞与缺陷的精确解法

| 编号 | 周次/软件 | 当前实测状态 | 工程级收口方案 | 验收标准 |
|---|---|---|---|---|
| **B20** | W1 / ArcGIS | `arcmap_exports/` 混装 2 交付级 + 2 取证级（仅 dry-run） | 升级 `preset_arcgis_delivery_splitter.py` 走 Staging-then-Commit 正式搬运至 `publication/` 与 `evidence/` | 交付目录仅含 2 张 3300×2550 @300 DPI 图 |
| **B03** | W1 / ArcGIS | `composite_arcmap_xtp` 与 `best_of_n=4` 未在真实 Layout 首验 | 打开 ArcMap Layout View 跑 1 次真机探针并附带非黑帧灰度方差校验留证 | 探针图非黑帧且通过视觉门禁 |
| **B08** | W2 / TransCAD | `0662Map.map` 仍为 `tcnoproj/equc`，`week2` 第 1 步 `rc=3` | 在 TransCAD GUI 将投影改为 `WGS 1984 UTM Zone 49N` 保存（1 分钟），随后重跑 `guard --software transcad` | `GUARD-TC-001` 转绿，`week2` 3/3 全绿 |
| **B01** | W2 / TransCAD | Demo 许可禁 TCB，`.dvw` 0/3 | **双轨拍板**：① 去机房完整版跑便携 GISDK 宏 1 分钟补齐 3 份 `.dvw`；或 ② 正式锁定 Exit C 交付并在 `DRAFT-002` 标 `wontfix_license_limit` | 明确闭环，不再长期悬置 |
| **B12** | W2 / TransCAD | OD `1e-6` 微调披露口径待确认 | 保持报告 3.2 与 5 节的透明披露口径，直接关闭此项 | 方法论透明、学术零风险 |
| **B21** | W3 / VISSIM | 现锁 `QUEUECOUNTER_*.QLENMAX`（3.236 → 2.368 m） | 明确拍板：干线断面评估锁 `QUEUECOUNTER`、交叉口转向评估锁 `MOVEMENT`，在报告方法论显式说明口径并在附录列对比值 | 同源锁表 + 口径透明零争议 |
| **B22** | W3 / VISSIM | `0662-DemoStudent-VISSIM-Report-Draft.docx` 为草稿且含 5 处版面缺陷 | 修复 Table 1/2 截断、加 `keep_with_next` 消孤立标题、升级误差棒+`Δ` 图表、补齐数据绑定英文讨论与结论段落 | 视觉逐页 0 缺陷，可直接提交 |

## 二、第 4 周 Synchro 11 实测转向流量与全自动闭环方案

1. **数据源闭环（非工具缺陷，属待采集数据）**：
   - 使用增强版 `week4_turning_worksheet_template.csv` 录入真实四进口道 12 流向高峰小时流量（或由 TransCAD 分配流量按比例推算并明确标注 `data_source` 来源口径，严禁留 `PLACEHOLDER`）。
2. **全自动执行链**：
   - `实测流量 CSV` → `防占位门禁` → `UTDF 五表原子生成（零 .hst 污染）` → `Synchro 11 UIA 导入与 Splits/Cycle/Offsets 自动优化` → `导出 .rpt/.lst` → `HCM LOS 深度解析` → `300 DPI 延误/排队/绿波时距图` → `CHD 规范英文报告 DOCX + PDF`。
3. **跨周亮点加分项（Synchro → VISSIM 闭环）**：
   - 将 Week 4 Synchro 11 优化得到的信号配时方案经 `ATSV-IR` 自动回灌至 Week 3 VISSIM `.inpx`，完成宏观分配（W2）→ 信号配时优化（W4）→ 微观仿真验证（W3）的真正交通工程大闭环。
