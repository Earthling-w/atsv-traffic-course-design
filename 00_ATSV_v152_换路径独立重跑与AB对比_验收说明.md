# ATSV v1.52 换路径独立重跑第三周与 A/B 严格对比 · 验收说明

- 执行日期：2026-12-19
- 工作目录：`<repo-root>`；解释器：`.venv\Scripts\python.exe`（Python 3.8.10）
- 套件来源：`E:\GoogleDownload\ATSV_v152_Independent_Rerun_And_AB_Audit_Kit.zip`（5 文件，18,971 B）
- 隔离原则：全部新产物写入 `output/week3_independent_v152/`；零覆盖 v1.05~v1.51 任何文件（已核验 v1.51 历史资产 INTACT）。
- 核心：不沿用缓存/原随机种子，改用**独立子进程 + 新随机种子 `randSeed=77` + 独立第三方审计器**重跑第三周，与 v1.51 做 A/B 逐项对比，检验改善稳健性并暴露剩余工程缺陷。**不掩盖任何不一致或未通过项。**

## 1. 套件归档、合入与缺陷修复（如实记录）
- 原始套件归档 `05_archive_runs/kit_import_20261219_v152/`（SHA256SUMS.txt 记 5 文件原始哈希）。合入预检全部 NEW，零覆盖。
- **套件缺陷 1（已修复合入副本）**：`scripts/vissim_alt_runner_v152.py` 的 `detect_vissim_exe()` 候选路径只有 C/D 盘 PTV 默认路径，缺本机真实安装 `C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe`（v1.41~v1.51 一直使用）。已在合入副本候选列表首位补该路径（归档保留原始 SHA256），否则 detect 返回空、无法重跑。
- **套件缺陷 2（已如实处置）**：`run_vissim_cli_independent()` 用 `subprocess.Popen([exe,"-q",inpx])` 期望 CLI 批处理。实测 VISSIM 2026 **学生版忽略 `-q`**：75 s 超时试跑（`output/ATSV_v152_vissim_cli_trial.log`）结果 `status=TIMEOUT, exit_code=-9, fresh_fzps=[]`，未产出任何 .fzp。据提示词指引改用前台独立进程 + 全程截图 + 监控新 .fzp（见第 3 节）。
- **工作脚本（新增，非套件）**：`scripts/vissim_foreground_driver_v152.py`（自包含前台 F5 真跑驱动）、`scripts/ab_scorecard_enhanced_v152.py`（增强设施级 A/B 审计）。历史 `scripts/week3_vissim_driver_v146.py` 两次尝试均返回 `VISSIM_WINDOW_NOT_FOUND`（诊断发现模型窗口标题需 ~28–39 s 才出现，旧驱动等待逻辑不适配），故自建健壮驱动复用已验证的窗口枚举 + 对话框处理逻辑。

## 2. 任务一：v1.51 基线 X 光片（独立审计器）
- `scripts/independent_audit_v152.py` 对 `output/week3_vissim_v151/0662-DemoStudent-Drawings.zip` 与 `0662-DemoStudent-VISSIM.zip` 全量检查，结果 `output/week3_independent_v152/v151_baseline_audit.json`。
- **DXF 审计：`total_dxf_issues=50`，`dxf_pass=False`**。10 张 DXF 每张均命中 5 类缺陷（各 10 次）：
  - `MISSING_LTYPE_DASHED_TABLE` ×10（无 LTYPE 表/DASHED 线型定义，虚线分道线在 CAD 中不合规）
  - `AC1009_WITH_INSUNITS_CONFLICT` ×10（AC1009/R12 头却写 `$INSUNITS`，版本组码冲突）
  - `MISSING_TEXT_ALIGN_72` ×10（TEXT 缺组码 72 对齐）
  - `NO_SOLID_OR_HATCH_FILL_IN_DXF` ×10（无 SOLID/HATCH 填充实体，斑马线/岛/图例仅 LINE 轮廓）
  - `NO_NATIVE_DIMENSION_ENTITIES` ×10（尺寸标注为 LINE+TEXT 模拟，无原生 DIMENSION 实体）
- `scr_uses_relpath=True`（batch_dxf_to_dwg.scr 用相对文件名——本例符合 AutoCAD 批处理从同目录打开的习惯，如实记录）。
- VISSIM zip：3 条目、`.mer=0`、Before/After 两模型（links/connectors/signal heads/queue counters/demand）审计正常。
- 结论：**v1.51 图纸虽通过 v151 自定义门禁，但未通过第三方 DXF 标准审计——这是真实遗留工程缺陷，A/B 中 B 侧沿用同一图纸故同样 50 项。**

## 3. 任务二：seed=77 独立重跑 VISSIM 2026（真实前台）
- `prepare_isolated_vissim_pair()` 从 v1.51 VISSIM.zip 复制 Before/After.inpx 到 `output/week3_independent_v152/vissim_seed77/`，`set_inpx_seed(77)` 改写 `<simulation randSeed>`，核验两模型 `randSeed=77`、`simPeriod=600`。
- 因学生版忽略 CLI `-q`（第 1 节），改用 `scripts/vissim_foreground_driver_v152.py` 真实前台拉起 `Vissim260.exe`：等窗口标题含模型名 → 最大化 → Ctrl+Q QuickMode → **真按 F5** → 监控新 `.fzp` 大小稳定 → Ctrl+S → 截图 → 关闭。
- 两场景均真跑成功（`vissim_{before,after}_run_seed77.json`）：
  - Before：pid/title=`0662-DemoStudent-Before.inpx - PTV Vissim 2026 (SP 03) - 学生版本`，`title_wait_s=28.4`，quickmode/f5/ctrl_s 全 true，截图 `real_f5_Before_seed77.png`，新鲜 fzp `0662-DemoStudent-Before_001.fzp` **24,482,402 B**（mtime 02:23:34 > launch 02:22:08）。
  - After：title 含 After 模型名，`title_wait_s=33.4`，全 true，截图 `real_f5_After_seed77.png`，新鲜 fzp `0662-DemoStudent-After_001.fzp` **24,474,864 B**（mtime 02:25:08 > launch 02:24:03）。
  - 截图肉眼复核：VISSIM 2026 真实窗口、路网几何清晰加载，非旧缓存。
- KPI 提取（与 v1.50/v1.51 相同函数）：全网 `parse_vissim_fzp_kpis`，分设施 `extract_per_facility_fzp_kpis`（free_flow=50 km/h），写入 `ATSV_v152_Seed77_KPI.json`。
  - 全网 Before 830 veh / 71.28 s / 52.46 m / 96.36 s / 13.28 km/h / E → After 961 veh / 55.22 s / 30.61 m / 82.52 s / 16.90 km/h / E（throughput +15.8%、delay −22.5%、queue −41.7%）。
  - 分设施 Before→After：F01 13.14→2.32 s / 34.32→0.00 m（B→A）；F02 49.88→33.60 / 61.58→38.62（D→C）；F03 37.81→25.44 / 52.08→30.24（D→C）；F04 25.23→25.17 / 37.02→31.21（C→C，**无倒挂**）；F05 49.07→34.45 / 64.28→26.17（D→C）。

## 4. 任务三：A/B 严格对比记分卡
- `build_ab_scorecard()` 生成 `AB_Scorecard_v151_vs_v152.md/.json`；`scripts/ab_scorecard_enhanced_v152.py` 追加设施级稳健性审计 `AB_Facility_Robustness.json`。
- **核心结论：`ROBUST_5_OF_5_IMPROVED`** —— seed=77 独立重跑下 5/5 设施延误与排队全部改善（A 侧 all5=True，B 侧 all5=True，F04 inversion=False）。全网改善量级与 v1.51 接近（throughput +15.8% vs +15.0%，delay −22.5% vs −26.2%，queue −41.7% vs −42.4%），方向一致、稳健。
- **A/B 差异（如实记录）**：
  - 网络 After 绝对 KPI：throughput 981→961（−20）、delay 51.85→55.22（+3.37 s）、queue 28.67→30.61（+1.94 m）、speed 17.42→16.90（−0.52），均因随机种子不同产生的正常波动，改善方向未变。
  - **波动标红（设施级改善幅度差 >10 百分点，2 项）**：
    - F01 排队改善幅度 A +82.7% vs B +100.0%（+17.3 pp）——B 侧 After 排队采样为 0（RIRO 右进右出后无排队点），达到上限。
    - F04 排队改善幅度 A +27.4% vs B +15.7%（−11.7 pp）——F04 改善幅度在 seed77 下较小（延误仅 −0.06 s），但**仍为正向、无倒挂**。
  - 分设施 LoS：A 侧 F01 B→A、F02 D→C、F03 D→C、F04 C→C、F05 D→C；B 侧完全一致，无 LoS 倒挂。
  - DXF 标准审计：A/B 各 50 项缺陷、`dxf_pass=False`、scr 相对路径 True（见第 2 节，B 沿用 A 图纸）。

## 5. 单测与全量回归
- 套件定点单测 `tests/test_atsv_v152_independent.py`：**3/3 OK**（`output/ATSV_v152_unit_tests.log`）。
- 全量回归：`unittest discover -s tests -p "test_*.py"` → **466/466 OK**（182.935 s，`output/ATSV_v152_full_regression.log`；较 v151 的 463 项新增 v152 定点 3 项，历史全部保持通过，零破坏）。

## 6. 结论与已知项
- **改善结论稳健**：换独立路径 + 新种子 seed77 后，全网与 5/5 设施改善方向全部保持、F04 无倒挂；A/B 差异均为随机波动，已逐项如实列示。
- **真实遗留工程缺陷（未修复，A/B 均存在）**：v1.51 的 10 张 DXF 未通过第三方 DXF 标准审计（5 类共 50 项）——LTYPE/DASHED 表、AC1009+INSUNITS 冲突、TEXT 对齐组码 72、SOLID/HATCH 填充、原生 DIMENSION 实体。若课程/评审要求符合 AutoCAD R12 以上标准，需在后续版本重构 DXF 导出器（本轮按“不掩盖、不擅自改动 v1.51”原则如实报告，未修改历史图纸）。
- 零覆盖保护：v1.05~v1.51 历史脚本与输出未改动。

## 产物清单
- 脚本：`scripts/independent_audit_v152.py`、`scripts/vissim_alt_runner_v152.py`（修复 detect 路径）、`scripts/vissim_foreground_driver_v152.py`（新增）、`scripts/ab_scorecard_enhanced_v152.py`（新增）、`tests/test_atsv_v152_independent.py`。
- 文档：`01_Workbuddy_TRAE_v152_换路径重跑第三周与AB严格对比提示词.md`、`RUN_ATSV_v152_INDEPENDENT_RERUN.cmd`、本验收说明。
- 输出 `output/week3_independent_v152/`：`v151_baseline_audit.json`、`vissim_seed77/`（seed77 模型 + 真跑 fzp/.layx/.results）、`0662-DemoStudent-Drawings.zip`（22）、`seed77_models.zip`（3, .mer=0）、`ATSV_v152_Seed77_KPI.json`、`AB_Scorecard_v151_vs_v152.md/.json`、`AB_Facility_Robustness.json`、`real_f5_{Before,After}_seed77.png`、`vissim_{before,after}_run_seed77.json`、运行日志。
