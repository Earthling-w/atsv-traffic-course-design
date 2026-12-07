# 02 · Phase 8 总控汇报（v1.00）

- 版本：`v1.00`　场景：海亮新英里（HXL）
- 执行顺序：前置回归 → Step 1 只读核查 → Step 2 实机复测 → Step 3 同步总报告
- 桥接层：Gemini v1.2 保持冻结态，本轮未联网、未探活

## 一、三步执行状态

| Step | 内容 | 状态 | 关键结果 |
|---|---|---|---|
| 前置 | 项目全量回归 + Phase 8 套件自测 | 通过 | 项目 51/51 PASS，套件 3/3 PASS |
| Step 1 | `.inpx` 只读深度核查、伴随文件拷贝、无损开评估 | 完成 | 伴随文件引用为 0；评估开关 14+18 项无损翻转 |
| Step 2 | `&显示` 揭示告警 + 合法 `.inpx` 单次保存放行 `F5` | 完成 | 两类模型各 3 次 600 s 仿真全部产出 `.db` |
| Step 3 | 总报告第 4.2 节同步 + 300 DPI 图件 | 完成 | 4,563 词、1.969 MB、13 图、4 表 |

## 二、Phase 8 与前几轮结论的关系

前几轮把问题定位在“弹窗层”：未点 `&忽略`、`另存为` 注入 `.att`、标题门禁误拦。这些修复确实有效，但**都不足以让仿真跑起来**，因为真正的阻断在数据层：

1. 两份 `.inpx` 的 **48 个连接器全部**把三条车道写成同一条上下游车道引用，VISSIM 判定 10 条车道错误后直接“文件无法读取”，路网根本没有建立；
2. 修复车道后，`<vehTravTmRawData writeDatabase="true">` 又让第 1 次运行以“连接数据库失败”中止，按 `.err` 原文提示关闭数据库写出后，仿真正常完成；
3. `nodeEval` 只是警告，元素被忽略，不阻断加载。

换言之：Phase 5/6/7 的负数结果是**数据缺陷的表现**，不是弹窗处理失败。此前“无新鲜评估文件”的判断成立，但不构成 VISSIM 无法使用的结论。

## 三、修复内容与作用范围

| 项目 | 位置 | 改动 |
|---|---|---|
| 连接器车道引用 | `vissim_models_phase8b/*.inpx` | 第 k 车道 → 上游 k / 下游 k，BASE 192 行、OPT 288 行 |
| 数据库写出 | 同上 | 唯一一处 `writeDatabase="true"` → `"false"` |
| 评估开关 | 同上 | `collectData` 14 处、`writeFile` 18 处无损翻转 |
| 原始模型 | `vissim_models/*.inpx` | 未改动 |

改动全部为文本级，未使用 ElementTree 重序列化，XML 声明、缩进、元素顺序与 BOM 保持逐字节一致；`vissim_models_phase8` 保留未修车道的对照副本，`phase8b` 为修复副本。

## 四、实机结果

| 指标（3 run 均值） | BASE | OPT | 变化 |
|---|---|---|---|
| 网络平均车速 | 36.32 km/h | 41.28 km/h | +13.6% |
| 单次总延误 | 2,033 veh·s | 1,104 veh·s | −45.7% |
| 每公里延误 | 31.75 veh·s/km | 19.95 veh·s/km | −37.2% |
| 单车平均延误 | 4.18 s/veh | 2.61 s/veh | −37.4% |
| 平均排队长度 QLEN | 0.61 m | 0.34 m | −45.2% |
| 最大排队长度 QLENMAX | 7.14 m | 7.05 m | +1.2% |
| 平均排队停车次数 QSTOPS | 0.80 | 0.46 | −41.9% |

- 结果文件：`HXL_Xifeng_BASE.results/{1,2,3}.db`、`HXL_Xifeng_OPT.results/{1,2,3}.db`（各 311–315 KB）
- 图件：`reports_v1_00_sim_real/figures/fig_vissim_base_vs_opt_300dpi.png`（3960×1500 px，300 DPI）
- 数据来源：VISSIM 原生结果表 `LINKEVALSEGMENT_EvaluationTimeIntervalClass`、`QUEUECOUNTER_EvaluationTimeInterval`，无替代模型、无历史值填充

## 五、总报告同步

第 4.2 节新增两段与一张三联图：

1. 根因段：12 条告警原文摘引（共享 From/To-lanes、升序缺口、文件无法读取）、48 个连接器的系统性缺陷、修复规则与改动行数、`nodeEval` 与数据库写出的后续阻断点；
2. 结果段：三 run 的车速、总延误、每公里延误、平均排队及改善百分比，注明全部取自原生 `.db`；
3. 图件与图注：`Figure 4.2`，三联对比。

同时把 Phase 5 段落末尾补一句“阻断根因已在 Phase 8 定位并修复”，使历史负结果与本次正结果不产生矛盾。

核验（Phase 8 时点）：正文 **4,563 词**、**1.969 MB**、**13 张内嵌图**、**4 张白底三线表**、Times New Roman 12 pt / 1.25 倍行距。

> Phase 9 复核：第 4.2 节的内部排错段落已清除并改写为规范学术英文，同时新增第 5 张白底三线表（VISSIM 三 run 均值对比，排队单位 m）；当前正文 **4,471 词**、**1.717 MB**、**5 张表**、**13 张图**。详见 `md_reports_phase9/`。

## 六、仍待跟进

| 事项 | 状态 | 影响 |
|---|---|---|
| `nodeEval` 元素不被 2026 识别 | 实机副本仍含该元素 | 6 份 `.db` 无节点级结果；链路级、网络级、排队指标完整（Phase 9 已将其固化为清洗器规则） |
| `.att` 未产出 | 本轮以 `.db` 为评估载体 | 不影响延误/车速/排队结论；若需逐车轨迹需另开 `vehRec` 文件写出 |
| OPT 第 3 run 延误偏高 | 1,276 vs 977 / 1,058 veh·s | 随机种子（42/43/44）波动，三 run 均值已覆盖；如需更窄置信区间可增跑 |
| 原始 `.inpx` 车道缺陷 | 仅在副本内修复 | 若后续以原件重建模型，需重新执行同一修复 |

## 七、交付物

- `reports_v1_00_sim_real/md_reports_phase8/01_VISSIM2026_深层探查与实机结果.md`
- `reports_v1_00_sim_real/md_reports_phase8/02_Phase8_总控汇报.md`
- `reports_v1_00_sim_real/figures/fig_vissim_base_vs_opt_300dpi.png`
- 总报告：`projects/hxl_course_design_v1_00/HXL_Integrated_Traffic_Design_Report_v1.00.docx`（第 4.2 节已同步）
