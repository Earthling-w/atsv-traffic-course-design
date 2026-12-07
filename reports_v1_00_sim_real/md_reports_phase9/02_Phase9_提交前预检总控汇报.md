# 02 · Phase 9 提交前预检总控汇报（v1.00 / 海亮新英里）

- 版本锁定 `v1.00`；本轮为质量精修与提交前预检，**未重跑任何仿真**
- 执行方式：`orchestrator/phase9_run_all.py` 一次贯通（修复 → 单位核验 → 指标重算与图件重绘 → 报告精修 → 预检 → 不可变性断言）
- 结论：**预检通过（0 项阻塞）**，全量回归 **61 / 61 PASS**

---

## 一、预检结论

| 检查项 | 阈值 / 依据 | 实测 | 结果 |
|---|---|---|---|
| 英文正文词数（段落） | ≥ 3,500 | **4,471** | 通过 |
| 含表格总词数 | 参考值 | 4,739 | 通过 |
| 文件体积 | < 4.4 MB | **1.717 MB** | 通过 |
| 正文字体 | Times New Roman | Times New Roman | 通过 |
| 正文字号 | 12 pt | 12.0 pt | 通过 |
| 行距 | 1.25 倍 | 1.25 | 通过 |
| 白底三线表 | 无深色底纹 | 5 张，深色底纹 0 | 通过 |
| 内嵌图分辨率 | 300 DPI | 13 张全部 300.0 DPI（最高 3960×1500） | 通过 |
| 内部排错措辞 | 0 处 | `Phase N` / `Save-As` / `title gate` / `dialog rescue` / JSON 证据块 = **0** | 通过 |
| 禁用词扫描 | 0 处 | 0 | 通过 |
| `*.mer` / `*.hst` | 0 个 | 0 / 0 | 通过 |
| 第 4.2 节 QLEN 单位表述 | 明确为 m 且不作辆数解读 | 已写入 METERS 证据与"非车辆数"声明 | 通过 |
| 图注 | `Figure 4.2` 存在且与图一致 | 存在，单位已改 m | 通过 |
| 旧地名 / `%%` 残留 | 0 | 0 / 0 | 通过 |

预检实现：`report_qa/hxl_academic_report_sanitizer.py::audit_course_submission_package()`（可直接作为提交闸门重复执行，退出码 2 表示未通过）。

---

## 二、全量回归

```
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
Ran 61 tests in 11.4s — OK
```

- 原有 51 项全部保持 PASS（ArcGIS / TransCAD / Synchro / SimTraffic / VISSIM / Gemini 桥接冻结态 / 格式治理）
- 新增 `tests/test_phase9_qa_and_audit_v100.py` **10 项**：三项修复计数与歧义连接器保护、二次执行幂等且 sha256 相同、真实模型 192/288 复现且原件哈希不变、QLEN 单位与 `.db` 证据、叙事与表格单位构建、报告精修幂等、跨 run 排版修正、禁用词/占位符/零 ElementTree 扫描、指标 JSON 口径、Phase 8 汇报地名与单位

---

## 三、只读保护与不可变性

| 对象 | 断言 | 结果 |
|---|---|---|
| 原始 `vissim_models/*.inpx`（BASE / OPT / P3 / SOURCE） | sha256 前后一致 | 未改动 |
| `<legacy-root>\Synchro` | 文件数与最新 mtime 前后一致（1,171 个 / 2026-12-04 22:50） | 未写入 |
| `<legacy-root>\VISSIM` | 同上（1,277 个 / 2026-11-25 15:02） | 未写入 |
| `<legacy-root>\file` | 同上（387 个 / 2026-10-28 00:58） | 未写入 |
| 进程清理 | 未启动任何交通软件 | 无需清理 |

所有写入仅三处：`vissim_models_phase9_clean/`（新副本）、总报告 `.docx`、`reports_v1_00_sim_real/` 下的图与证据 JSON。原稿另存于 `projects/hxl_course_design_v1_00/_archive_pre_phase9/`，可一键回退。

---

## 四、本轮三项交付的对应关系

| 用户要求 | 落点 | 证据 |
|---|---|---|
| 核验 QLEN 真实物理单位（m 与 veh 口径） | 结论 **m**；报告 4.2 增"计量说明"段；图 (c) 纵轴改 m | `phase9_vissim_unit_audit.json`、`fig_vissim_base_vs_opt_300dpi.png` |
| 修正"西峰路 → 西沣路"笔误 | Phase 8 汇报 01 首行；除本汇报的修正说明条目外，`reports_v1_00_sim_real/**/*.md` 0 处残留 | `grep -rn 西峰` = 0 |
| 清除 4.2 节残留排错日记 | 删除 4 段 / 953 词（含 485 词 JSON 块），重写 5 段 / 857 词 + 三线表 | `phase9_audit_evidence.json → report_polish_from_baseline` |
| 固化 48 连接器 / nodeEval / writeDatabase 清洗器 | `vissim_qa/vissim2026_inpx_permanent_sanitizer.py`（192 / 288 复现，幂等、无损） | `phase9_audit_evidence.json → inpx_repairs` |
| 全量提交前预检 | 上方 §一 表 + §二 回归 | `phase9_audit_evidence.json → submission_audit` |

附带修正（同属质量范畴，已留痕）：

1. 车辆类重复计数导致的延误总量翻倍（4,067 → 2,033 veh·s），比值型指标与改善幅度不变；
2. 全文 14 处 `%%` 转义残留、4 处 "Xifeng Rd" 混用、1 处 "Phase-3" 内部阶段标签；
3. 误置于 4.2 标题下的 SimTraffic 95 分位说明已归还 4.1。

---

## 五、仍待决策事项（需用户选择，本轮未擅自动手）

| 事项 | 现状 | 影响 | 可选处置 |
|---|---|---|---|
| OPT 需求比 BASE 低 12.0%（3,168 vs 3,600 veh/h，24 个输入逐一约 0.88 倍） | 报告已如实披露，并以单车延误（−37.4%）、每公里延误（−37.2%）作需求归一化对比 | 严格同需求对比下绝对降幅会略小于 45.7%；评审若追问"是否同流量对比"需口头说明 | ① 保持现状（已披露 + 强度指标）；② 以 3,600 veh/h 重建 OPT 并重跑 3 次（约需一次完整 VISSIM 批次），再把总延误换成同需求口径 |
| 实机运行件仍含 `<nodeEval>`，6 份 `.db` 无节点级结果 | 清洗器已能一次修好（`vissim_models_phase9_clean/`），但未重跑 | 报告未对节点级指标作任何陈述，链路/网络/排队结论完整 | ① 保持现状；② 以 `phase9_clean` 重跑一轮以取得节点级评估（同时可并入上一条同需求 OPT） |
| `.att` 属性表未产出 | 以原生 `.db` 为评估载体 | 不影响延误/车速/排队指标 | 如需逐车轨迹，另开 `vehRec` 或 `writeFile` 输出 |
| 图件宽度 | 新三联图 5.95 in（其余 12 张 5.8 in） | 视觉上等宽无感，图内文字更易读 | 如需绝对统一可一键改回 5.8 in |

---

## 六、交付清单

| 类别 | 路径 |
|---|---|
| 英文总报告 | `projects/hxl_course_design_v1_00/HXL_Integrated_Traffic_Design_Report_v1.00.docx`（4,471 词 / 1.717 MB / 5 表 / 13 图 / 21 页） |
| 可复现模型副本 | `projects/hxl_course_design_v1_00/vissim_models_phase9_clean/{BASE,OPT}.inpx` |
| 清洗器 / 报告 QA | `vissim_qa/vissim2026_inpx_permanent_sanitizer.py`、`report_qa/hxl_academic_report_sanitizer.py` |
| 驱动脚本 | `orchestrator/phase9_run_all.py`、`orchestrator/phase9_metrics_and_figure.py` |
| 单测 | `tests/test_phase9_qa_and_audit_v100.py`（10 项） |
| 图件 | `reports_v1_00_sim_real/figures/fig_vissim_base_vs_opt_300dpi.png`（300 DPI，m 单位） |
| 证据 | `reports_v1_00_sim_real/artifacts/phase9_*.json` |
| 汇报 | `reports_v1_00_sim_real/md_reports_phase9/01`、`02`（本文件） |
| 原稿备份 | `projects/hxl_course_design_v1_00/_archive_pre_phase9/*.docx` |

Gemini 桥接层维持 v1.2 冻结态，本轮未联网、未探活、未改动任何桥接配置。
