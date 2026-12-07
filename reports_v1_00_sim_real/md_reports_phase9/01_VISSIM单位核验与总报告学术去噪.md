# 01 · VISSIM 排队单位核验与英文总报告学术去噪（Phase 9 / v1.00）

- 版本：`v1.00`　场景：海亮新英里（HXL）**西沣路** / 西部大道走廊
- 本轮不做仿真重跑：沿用 Phase 8 已通过的 BASE / OPT 各 3 次 600 s 原生 `.db`
- 只读保护：`<legacy-root>\Synchro`、`<legacy-root>\VISSIM`、`<legacy-root>\file` 与原始 `vissim_models/*.inpx` 全程未写入（sha256 与最新修改时间前后一致，见 §5）
- 技术边界：纯文本级 `.inpx` 处理（零 ElementTree、零 UIA、零 COM）；未联网，Gemini 桥接层维持 v1.2 冻结态

---

## 一、QLEN / QLENMAX 真实物理单位：**米（m）**

### 1.1 三条独立证据

| 证据来源 | 原文 / 取值 | 说明 |
|---|---|---|
| `<netPara>` 单位声明 | `unitLenShort="METERS"`、`unitLenLong="KILOMETERS"`、`unitLenVeryShort="MILLIMETERS"`、`unitSpeed="KILOMETERSPERHOUR"` | 网络短长度单位即米；排队长度按短长度单位输出 |
| `<evaluation>` 排队计数器配置 | `queueMaxLength="500"`、`queueMaxClear="20"`、`queueBeginSpeed="5"`、`queueEndSpeed="10"` | 500 / 20 是**距离阈值**（m），5 / 10 km/h 只是"判定为排队"的速度门限，不改变输出单位 |
| `.db` 表结构与量级 | `QUEUECOUNTER_EvaluationTimeInterval` 列为 `ARG_TIMEINTERVAL / OBJECT_ID / QLEN / QLENMAX / QSTOPS`，无车辆数列；BASE 第 1 run 的 `QLENMAX` 峰值 **7.24** | 7.24 m ≈ 1 个含车头间距的标准小客车（7.14 m）；若按"辆"理解将出现非整数且与表结构矛盾 |

结论：`QLEN` 为**时间平均排队长度**（m/计数器），`QLENMAX` 为该计数器区间内**最大排队长度**（m），`QSTOPS` 为独立的排队停车次数计数器（无量纲）。Phase 8 汇报中的 `veh` 标注系口径误记。

### 1.2 实测区间（36 个排队计数器）

| 模型 | QLEN 均值 (m) | QLEN 峰值 (m) | QLENMAX 峰值 (m) | QSTOPS 均值 |
|---|---|---|---|---|
| BASE | 0.68 | 2.35 | 7.24 | 0.81 |
| OPT | 0.32 | 3.01 | 6.96 | 0.47 |

亚米级均值不代表"几乎无排队"，而是"480 s 评估区间内、36 个计数器的时间平均"——计数器大部分时间处于非饱和状态。故报告中把排队列为**佐证性指标**，主指标为车速、单车延误与每公里延误。

### 1.3 图件同步重绘

`reports_v1_00_sim_real/figures/fig_vissim_base_vs_opt_300dpi.png` 已重绘（3960×1500 px，300 DPI，面板 (c) 纵轴改为 `queue length [m]`），并嵌入总报告 `Figure 4.2` 替换旧图；Phase 8 旧图存档于 `figures/archive_phase8/`。

---

## 二、`.inpx` 无损清洗器固化（三项系统性缺陷一次修完）

工具位置：`vissim_qa/vissim2026_inpx_permanent_sanitizer.py`（项目级包，`report_qa/` 为同批交付的报告 QA 包）。

| 接口 | 作用 |
|---|---|
| `sanitize_inpx_text_lossless(src, out)` | 三项修复一次完成，返回逐项计数、sha256、`wellformed`、`idempotent` |
| `verify_vissim_queue_unit(inpx, db)` | 单位核验并给出证据句（本次结论来源） |
| `audit_inpx_repairs(inpx)` | 只读体检：残留共享车道连接器数、`nodeEval` 是否存在、`nodeResults` 开关、`writeDatabase` 计数 |
| `compare_repairs(ref, cand)` | 两份 `.inpx` 的修复语义对比（用于对账 Phase 8 手工副本） |

### 2.1 三项修复规则

1. **连接器车道一一映射**：对"所有 `<lane>` 都引用同一上游 / 同一下游车道号"的缺陷签名，将第 *k* 个 `<lane>` 改写为上游第 *k* 车道、下游第 *k* 车道；对任何非该签名的连接器**不猜、不改**，只登记为 `ambiguous`。
2. **移除 `<nodeEval .../>`**（VISSIM 2026 SP 03 不再识别，仅产生告警），并开启原生 `<nodeResults collectData="true">`。
3. **`databaseConnection=""` 时强制 `writeDatabase="false"`**（唯一会令每次仿真"连接数据库失败 … 不能启动"的条件）。

### 2.2 实机验证（对 `vissim_models` 原件执行，仅写副本）

| 场景 | 连接器 | objectRef 改写 | nodeEval 移除 | nodeResults 开启 | writeDatabase 关闭 | 幂等 | XML 合法 |
|---|---|---|---|---|---|---|---|
| BASE | 48 / 48 | **192** | 1 | 1 | 1 | 是 | 是 |
| OPT | 48 / 48 | **288** | 1 | 1 | 1 | 是 | 是 |

- 192 / 288 与 Phase 8 手工修复记录**逐项吻合**（BASE 3 车道 × 2 向 × 48、OPT 4 车道 × 2 向 × 48）。
- 输出保留原 CRLF 与缩进，未重序列化：BASE 373,380 → 373,305 字节（差值 75 字节 = 被删的 `<nodeEval>` 行），无 BOM 增删。
- 二次执行 0 改动（幂等），确保可安全重复用于后续重建。
- 输出副本存于 `projects/hxl_course_design_v1_00/vissim_models_phase9_clean/`；`vissim_models_phase8b/` 作为**实机运行件**原样保留。

### 2.3 对账 Phase 8 副本时发现的事实

`compare_repairs(phase8b, phase9_clean)` 只在两项上有差异：

| 项目 | phase8b（实机运行件） | phase9_clean |
|---|---|---|
| `<nodeEval .../>` | **仍存在** | 已移除 |
| `<nodeResults collectData>` | `false` | `true` |

即 Phase 8 手工修复了连接器与 `writeDatabase`（两项），第三项（`nodeEval` / 节点级评估）当时判定"仅警告、不影响结论"而未处理，这正是 6 份 `.db` 中**没有节点级结果**的原因。本轮将其固化为清洗器规则，使今后重建模型不再复发；本轮不重跑，故报告不对节点级指标作任何陈述。

---

## 三、数据口径复核：车辆类重复计数（不改变任何结论方向）

Phase 8 用 `SUM(...)` 聚合 `LINKEVALSEGMENT_EvaluationTimeIntervalClass`，但该表对每个车辆类各存一份行（`ALL` / `10` / `20` / `60`；`20`、`60` 全零，`10` 与 `ALL` 完全相同），未过滤时总量被计两次。

| 指标 | Phase 8 原值 | 复核后 | 说明 |
|---|---|---|---|
| 单次总延误 BASE | 4,067 veh·s | **2,033 veh·s** | 4488 ≈ 2 × 2244；现统一加 `ARG_VEHICLECLASS='ALL'` |
| 单次总延误 OPT | 2,207 veh·s | **1,104 veh·s** | 同上 |
| 网络平均车速 BASE | 36.33 km/h | **36.32 km/h** | 舍入修正（36.3247） |
| 每公里延误 | 31.75 / 19.95 veh·s/km | 不变 | 分子分母同倍缩放 |
| 排队 / 百分比 | — | 不变 | 比值型指标 |

互校：链路级 `SUM(DELAYTOT)`=2,244 与网络级 `VEHICLENETWORKPERFORMANCEMEASUREMENT…DELAYTOT`=2,247 相差 0.14%，确认单次聚合口径正确。改善幅度不变：车速 **+13.6%**、总延误 **−45.7%**、每公里延误 **−37.2%**、平均排队 **−45.2%**、单车延误 **−37.4%**、排队停车次数 **−41.9%**。

> 该修正已回写 `md_reports_phase8/01`、`02` 的逐 run 表与均值表，并在 01 末尾追加"Phase 9 复核修正"小节留痕。

---

## 四、英文总报告第 4.2 节学术去噪

处理对象：`projects/hxl_course_design_v1_00/HXL_Integrated_Traffic_Design_Report_v1.00.docx`（原稿备份于 `_archive_pre_phase9/`）。工具：`report_qa/hxl_academic_report_sanitizer.py`。

### 4.1 清除内容（4 段 / 953 词）

| 段落 | 词数 | 性质 |
|---|---|---|
| 以 `{"stage_c_ok_count": 0, …}` 开头的 JSON 证据块 | 485 | 原始证据倾倒（470 个 run 碎片，占约 5 页版面） |
| "Phase 5 VISSIM 2026 Student status: …" | 98 | 内部排错日记 |
| "Phase 8 root-cause resolution: the Phase 6 and Phase 7 deadlock …" | 230 | 内部排错日记 |
| "Phase 8 real-machine results: …" | 140 | 内部排错日记 + 错误单位 |

同时把误置于 4.2 标题下的 **SimTraffic 95 分位说明**移回 4.1 末（该段属 4.1 内容，此前被 4.2 标题截断）。

### 4.2 重写内容（5 段 / 857 词 + 1 张三线表 + 1 张 300 DPI 图）

1. **验证条件**：VISSIM 2026 (SP 03) 学生版、600 s、种子 42/43/44、120 links / 48 connectors / 1,332 链路评估段 / 36 排队计数器 / 3 个信号控制器、850 m × 250 m 合规包络；如实写明 BASE 3,600 veh/h 与 OPT 3,168 veh/h 的需求差异，并声明以强度指标（单车延误、每公里延误）为主、绝对总量为辅。
2. **拓扑与评估前置校核**：车道一一映射规则、VISSIM 拒绝读盘的原文语义、`nodeEval` 与空数据库连接两项评估卫生，以及"六次复现全部无告警/无错误"。
3. **结果**：车速、单车延误、总延误、每公里延误、排队长度、排队停车次数，含"绝对降幅大于强度降幅源于需求差 13.3%"的解释。
4. **计量说明**：QLEN/QLENMAX 为 `unitLenShort` = METERS 的长度量、非车辆数；7.14 m ≈ 1 辆小客车；亚米均值的时间平均成因。
5. **一致性校核**：链路级与网络级延误互校 0.2% 内、种子离散区间 977–1,280 veh·s、与 Synchro 11 / SimTraffic 11 方向一致。

新增表格为白底三线表（粗顶线 + 细表头线 + 粗底线，无竖线、无深色底纹，8 行 × 4 列），单位全部随核验结果写为 m / veh·s / veh·s/km / s/veh。

### 4.3 全文排版与措辞修正

| 项目 | 处理 | 数量 |
|---|---|---|
| `%%` 转义残留（Python `%` 格式化痕迹，如 "68.3%%"） | 改为单个 `%` | 14 处 |
| "Xifeng Rd" 与 "Xifeng Road" 混用 | 统一为 **Xifeng Road** | 4 处 |
| "the Phase-3 engineering redesign"（第 4 章内部阶段标签） | 改为 "the Week-3 engineering redesign" | 1 处 |
| 双 run 拆分导致的漏替换 | 增加跨 run 文本合并重写，仅在整段命中时折叠 run | 11 段 |

### 4.4 前后对比

| 指标 | Phase 8 版 | Phase 9 版 |
|---|---|---|
| 正文词数（段落） | 4,563 | **4,471** |
| 含表格词数 | — | **4,739** |
| 页面数（PDF 实测） | 27 | **21** |
| 文件体积 | 1.969 MB | **1.717 MB** |
| 白底三线表 | 4 | **5** |
| 内嵌图（均 300 DPI） | 13 | 13 |
| 内部排错措辞 | 4 段残留 | **0** |

---

## 五、地名修正与只读保护

- "西峰路" → **西沣路（Xifeng Road）**：`md_reports_phase8/01_VISSIM2026_深层探查与实机结果.md` 首行；英文侧保持 `Xifeng Road`（沣 = fēng）。复扫 `reports_v1_00_sim_real/**/*.md`：除本汇报在"修正说明"处引用该笔误本身外，其余文件 0 处。
- 原始 `vissim_models/*.inpx`：sha256 与 mtime 前后一致（`immutability.original_models_unchanged = true`）。
- 三处只读历史目录：文件数与最新修改时间未变（Synchro 1,171 个 / 最新 2026-12-04 22:50；VISSIM 1,277 个 / 2026-11-25 15:02；file 387 个 / 2026-10-28 00:58）。

## 六、取证文件

| 文件 | 内容 |
|---|---|
| `artifacts/phase9_vissim_unit_audit.json` | 双模型 `<netPara>` / `<evaluation>` 属性、`.db` 列与统计、证据句、结论 = m |
| `artifacts/phase9_vissim_metrics.json` | 逐 run 指标（含网络级互校值）、均值、改善幅度、需求总量、图幅信息 |
| `artifacts/phase9_audit_evidence.json` | `.inpx` 修复与相位对账、单位核验、报告去噪（含基线重放）、预检结果、不可变性断言 |
| `vissim_models_phase9_clean/*.inpx` | 三项修复后的可复现副本（幂等、XML 合法） |
| `_archive_pre_phase9/*.docx` | 精修前的总报告原稿 |

> 报告内所有英文叙述、VISSIM 告警与 XML 片段均与软件原文或 `.db` 实测值对应，未作翻译改写，未引入任何替代模型或历史值。
