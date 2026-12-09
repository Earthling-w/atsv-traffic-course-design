# GEMINI 反馈落实说明 · ATSV v1.31（2026-12-09）

> 对应提示词：`00_ATSV_v131_闭环升级与真机缺陷修复说明.md`、`01_Workbuddy_v131_四软件闭环与视觉零缺陷部署提示词.md`
> 基线：v1.30（305/305）；本轮：v1.31（**315/315**）

---

## 一、参考文件清单

**提示词与说明（2 份）**
- `00_ATSV_v131_闭环升级与真机缺陷修复说明.md`
- `01_Workbuddy_v131_四软件闭环与视觉零缺陷部署提示词.md`

**套件代码（21 个文件，纯增量落盘）**
- `core/py38_api_compat_guard_v131.py`、`core/docx_visual_lint_v131.py`
- `adapters/arcmap_adapter/b03_layout_verifier_v131.py`、`adapters/transcad_adapter/b01_b08_closure_v131.py`、`adapters/vissim_adapter/vissim_batch_runner_v131.py`、`adapters/synchro_adapter/synchro_uia_workflow_v131.py`
- `scripts/build_week3_vissim_report_v131.py`、`scripts/build_week4_synchro_report_v131.py`、`scripts/build_observability_dashboard_v131.py`
- `tests/test_atsv_v131_4software_closedloop.py`、`config/machine_profile_v131.json`、`presets/manifest_v131.json`、`init_git_v131.cmd`

**本机真实工件（所有数字的来源）**
- 第 3 周：`projects/hxl_course_design_v1_00/vissim_models_phase10_eq3600/HXL_Xifeng_BASE.results/*.db`（3 个）、`HXL_Xifeng_OPT_eq3600.results/*.db`（3 个）、同名 `.inpx`
- 第 4 周：`output/v130_field_acceptance/week4/utdf_5tables/{LAYOUT,TIMING,PHASING,LANES,VOLUMES}.CSV`、`webster_timing_v130.json`
- B03：`07_week1_arcmap_delivery/package/arcmap_exports/*.png`（4 帧）
- B08：`0662-TransCAD-model/0662Map.map`
- B01：`verified_data/All_Scenarios_Link_VC_LOS.csv`、`verified_data/OD_Base_Year_PCU.csv`、`02_frank_wolfe_bpr_ue_solver.py`

---

## 二、五项要求逐项落实

| # | 要求 | 实测结果 |
|---|---|---|
| 1 | 纯增量落盘，`git diff` 对既有稳定文件 0 改动 | 新增 14 个 `*_v131*` 文件（含 1 个自建驱动）；`git diff v1.09`（v1.30 未提交，实际基线点）**恒为空**，`git status` 被跟踪文件 **0 处修改**；6039 个基线文件 SHA-256 复核仅 2 个 `05_archive_runs/*/run_state.json` 变动（unittest 冒烟夹具自身写入的运行时状态，非源码） |
| 2 | Py3.8 API + PEP604 + ASCII 三重门禁 0 违规 | `scan_py38_api_and_syntax(suffix_filter='_v131')`：**11 文件 / 0 违规**；`scan_cmd_ascii_only`：**11 个 .cmd / 0 非 ASCII** |
| 3 | 第 3 周零缺陷 DOCX | `extract_vissim_db_v131` 逐个读 6 个真机 `.db`（`ARG_VEHICLECLASS='ALL'` 后缀匹配生效），`build_week3_docx_v131` 产出 `output/0662-DemoStudent-VISSIM-Report-v131.docx`（**0.616 MB**，**lint 0 项问题**），Word 转 PDF 逐页 6 页人工核验：**无双符号、封面 `院)` 单字断行已消失** |
| 4 | 第 4 周 Synchro 时距图 + DOCX | `build_week4_synchro_docx_v131` + `simulate_synchro_offline_replay`（6/6 状态机步骤回放通过，零 `pyautogui`、零 `Ctrl+A`）产出 `output/0662-DemoStudent-Synchro-Week4-Report-v131.docx`（**0.258 MB**，**lint 0 项问题**，3 页） |
| 5 | 看板 + 全量回归 + 反馈说明 | `output/ATSV_v131_Observability_Dashboard.html`（3,929 B，7 行阻塞项）；`unittest discover` **315/315 OK**（53.5 s）；本文件 |

**真机 KPI（等需求 3,600 veh/h、600 s、3 随机种子）**

| 指标 | BASE | OPT | Δ |
|---|---|---|---|
| 平均延误 | 4.045 s/veh | 2.598 s/veh | −35.78% |
| 最大排队 | 3.237 m | 2.368 m | −26.85% |
| 平均车速 | 36.428 km/h | 41.209 km/h | +13.12% |
| 每车停车次数 | 0.057 | 0.038 | −33.45% |

**第 4 周（真实 UTDF 流量 + 真实基线配时 vs Webster 62 s 协调方案）**

| 交叉口 | 周期 | 相位差 | 基线延误 | 优化延误 | LOS |
|---|---|---|---|---|---|
| 101 | 62.0 s | 0.0 s | 40.30 s/veh | 15.65 s/veh | D → B |
| 102 | 62.0 s | 43.2 s | 37.47 s/veh | 14.46 s/veh | D → B |

干线长 1,314.7 m，45 km/h 行程 105.2 s，折入一个 62 s 周期得 43.2 s 相位差，带宽 31.5 s，走廊平均延误 38.88 → 15.05 s/veh（−61.28%）。

---

## 三、关键决策

1. **`git diff v1.30` 的等价实现**：v1.30 从未提交（落盘即纯增量），`v1.30` 标签不存在，直接造标签会把未跟踪内容伪装成已提交。改为「`git diff v1.09 --stat` 为空 + 落盘前全仓 6039 文件 SHA-256 快照比对」，证伪能力比单条 `git diff` 更强，且不伪造历史。
2. **PEP604 门禁保持 v1.30 的作用域口径**：只对 `_v131` 新增面严格计 0，冻结的 v1.05~v1.30 遗留告警继续显式披露（`legacy_warning_count`），不清零、不改受保护文件。
3. **第 4 周延误口径**：套件只给了 `est_uniform_delay_s` 标量。为保证 BASE/OPT 可比，我用与 `webster_optimal_timing` 完全相同的 HCM d1 公式，分别代入真实基线配时（120 s / 48+30 s 绿）与 Webster 配时（62 s / 31.5+20.5 s 绿），并同一组真实临界流量比。BASE 不是编造值，是 UTDF `TIMING.CSV` 的现状方案。
4. **拒绝制造"双轨一致"假象**：TransCAD 导出 24 条具名链接（保留双向容量），FW 网络把走廊合并成 25 条并各自砍半容量。名称只能对上 2 条，MAE 0.5704 是口径差异而非求解器误差，因此 B01 **不判闭环**，只报事实与不可比原因。

---

## 四、本轮实测发现并修复的 3 个套件缺陷

| # | 缺陷 | 证据 | 修复 |
|---|---|---|---|
| 1 | 第 4 周时距图图例 `loc="upper left"` 直接压在 Int 102 的绿/红信号条上 | 首版 `page_01.png` 图例与信号条重叠 | 图例移到坐标区下方（`bbox_to_anchor=(0.5,-0.16)`），信号条 `zorder=3` 恒在最上层，绿波带先绘 |
| 2 | 第 4 周 DOCX 只有 2 张图、无讨论无结论，不构成出版级报告 | 首版 2 页，第 3 节后直接结束 | 补封面标题区（中英双语）、表 2 协调设计核验（干线长/行程时间/周期/相位差/带宽）、第 5 节机理讨论（数据绑定）、第 6 节结论与口径声明 |
| 3 | `build_week4_synchro_docx_v131` 硬取 `intersections[0]["base_cycle_s"]`，对套件自带测试的入参会 `KeyError` | 首次改完跑 `test_09` 直接 `KeyError: 'base_cycle_s'` | 全部改为 `.get()` 带缺省回退，`test_09` 恢复通过；同时给图 2 补数值标签与 30% 顶部余量 |

第 3 周报告未改动套件逻辑，只做数据对接（套件自带的 `format_signed_pct` 与 `lint_docx_publication_quality` 原样使用）。

---

## 五、诚实披露

1. **第 3 周报告留白**：6 页中第 2 页尾部、第 5 页尾部各留约 1/3 页空白。根因是图幅固定 5.6 in + 整图不拆页 + 表 2 整表不跨页的组合约束；缩小图幅可换取更紧凑分页，但会牺牲 300 DPI 图的正文可读性，取舍后保留可读性。此项不在 `lint_docx_publication_quality` 判定范围内，未作隐藏。
2. **B01 仍阻塞**：`.dvw` 实测 0/3（Demo 许可禁 TCB）。本轮只把 Python 侧 FW 收敛度量化到 `relative_gap=0.000763`，跨轨链接级一致性**不可计算**（口径不可比），未做任何"等价通过"包装。
3. **B03 部分闭环**：`select_best_of_n` 已在本机 4 帧真实 ArcMap 导出上实跑（4/4 非黑帧，最优 `ws_02_crs_and_topology.png`，锐度 17.42），存证于 `output/v131_evidence/b03_layout_best_of_n_v131.json`；ArcMap Layout 视图的人工首验仍需一次真机点击。
4. **B08 仍阻塞**：`0662Map.map` 探针 `utm49n_detected=False`、`tcnoproj_detected=True`，需在 TransCAD GUI 改投影后复验。
5. **第 4 周延误为 HCM 解析值**：非 SimTraffic 随机仿真结果。5 种子 SimTraffic 复算需要真机 GUI 运行，本轮仅完成零 `pyautogui` 的 6 步 UIA 状态机离线回放验证，报告内已写入口径声明，未把解析值称作"仿真值"。
6. **运行时状态变动**：基线哈希比对中 2 个 `05_archive_runs/*/run_state.json` 变化，是 `unittest` 冒烟用例自身写入的，属测试夹具副作用，已在上面列出而非略过。

---

## 六、交付清单

| 类型 | 路径 |
|---|---|
| 第 3 周正式报告 | `output/0662-DemoStudent-VISSIM-Report-v131.docx`（6 页 / 0.616 MB / lint 0） |
| 第 3 周排版验收 | `output/_v131_w3_pages/page_01..06.png` + 同名 PDF |
| 第 3 周图表 | `output/v131_week3/charts_300dpi/*.png`（5 张 300 DPI） |
| 第 4 周正式报告 | `output/0662-DemoStudent-Synchro-Week4-Report-v131.docx`（3 页 / 0.258 MB / lint 0） |
| 第 4 周排版验收 | `output/_v131_w4_pages/page_01..03.png` + 同名 PDF |
| 第 4 周图表 | `output/v131_week4/charts_300dpi/*.png`（时距图 + 延误对比） |
| 可观测性看板 | `output/ATSV_v131_Observability_Dashboard.html` |
| 数据载荷 | `output/week3_vissim_kpi_v131.json`、`output/week4_synchro_intersections_v131.json`、`output/v131_delivery_summary.json` |
| 证据包 | `output/v131_evidence/{b01_dual_track_audit,b03_layout_best_of_n,b08_transcad_projection}_v131.json` |
| 一键复跑 | `.venv\Scripts\python.exe scripts/run_v131_delivery.py` |
