# Workbuddy / TRAE 执行提示词 · ATSV v1.55 三方案精准对照与绿波信控联合优化

- 目标目录：`<repo-root>`（`.venv\Scripts\python.exe`，Python 3.8.10）
- 严守原则：**绝对零覆盖 `v1.05~v1.54`**，所有新输出写入 `output/week3_vissim_v155/`。

## 为什么升级到 v1.55（最精确的对比 + 更强的优化）
`v1.54` 虽然修掉了报告文字与单种子数据打架，但底层仍停留在「仅改几何、保留 120 s 低效无协调配时（浪费 48 s 空闲周期、相位差全为 0）」的单一对比，导致：
1. 全网改造后延误 `53.65 s` 贴在 LoS D/E 悬崖（`55.0 s`）边缘，`seed=77` 甚至触及 `55.22 s`；
2. `F04` 仍停留在 `C -> C (unchanged)`，未能突破 LoS 等级；
3. 表 2 吞吐量 `+14.0%` 与表 3 `+14.1%` 存在四舍五入口径微差；第 3、4、12 页仍有大面积留白。

## v1.55 执行步骤（严格按序）
1. **复用 `S0` 与 `S1`（无需重跑）**：直接读取 `v1.53` 已验证通过的 `S0 (Before)` 和 `S1 (After-Geom, C=120 s)` 3 种子（`42, 77, 108`）`.fzp` 与 KPI JSON。
2. **生成 `S2` 联合优化模型（几何 + Webster 配时 + 双向绿波协调）**：
   - 调用 `scripts/signal_coord_v155.py` 的 `build_s2_coordinated_inpx(v153_after_inpx, output/week3_vissim_v155/0662-DemoStudent-After.inpx)`：
     - 保持 `6,080.00 veh/h` 需求与 1-to-1 CAD 车道几何 **100% 不变**；
     - 优化三处信号机（`SC 1=F03, SC 2=F04, SC 3=F05`）为 **`C = 80 s`**（100% 周期利用率，零空闲浪费）：主干道 `SG1 = 0..44 s`（`g/C = 0.550`），支路 `SG2 = 49..75 s`（`g/C = 0.325`），各配 `3 s` 黄灯 + `2 s` 全红；
     - 基于 `F03(0 m) -> F04(350 m) -> F05(700 m)` 等间距 350 m 物理距离，施加半周期交替双向绿波相位差 **`offset = (0, 40, 0) s`**（42 km/h 车队行车时间 30 s，获得 24 s 双向对称绿波带）。
3. **前台真跑 `S2` 3 种子 VISSIM 2026 GUI（`seed = 42, 77, 108`）**：
   - 使用与 `v1.53` 相同的 `C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe` 前台 GUI 驱动，跑满 `600 s + 120 s` 预热，验证 3 份新 `.fzp` 均完整落盘。
4. **精确三方案归因统计与 300 DPI 双图生成**：
   - 调用 `scripts/precision_ablation_v155.py`：
     - 计算 `S0 -> S1 -> S2` 配对统计（精确未舍入均值比例 `%`、`Mean ± SD`、`95% CI`、配对 `t` 检验 `p` 值、Cohen's `dz`、几何贡献占比 `%` vs 信控绿波贡献占比 `%`）；
     - 提取 3 方案 `120–600 s` 每 60 s 动态车速演变曲线；
     - 渲染 `ATSV_v155_3Stage_KPI_ErrorBars.png`（带 `±SD` 误差棒）与 `ATSV_v155_GreenWave_And_TimeSeries.png`（西沣路双向绿波时空图 + 60 s 动态车速演化图）。
5. **同步 10 张 R2000 CAD 图纸副标题至 `S2` 3 种子均值**：
   - 复用 `v1.53` 0 缺陷 R2000 CAD 引擎，仅将 `After` 图纸副标题更新为 `S2` 3 种子均值 Delay/LoS，重新打包 `0662-DemoStudent-Drawings.zip`（确保第三方 DXF 审计仍为 `0` 缺陷）与 `0662-DemoStudent-VISSIM.zip`（`S0 Before.inpx` + `S2 After.inpx`，`.mer=0`）。
6. **派生 `scripts/week3_report_v155.py` 生成精排学术报告并过 `academic_audit_v155.py` 门禁**：
   - 统一全篇表格与正文使用 `precision_ablation_v155.py` 输出的精确百分比（杜绝 `14.0%` vs `14.1%` 差异）；
   - 消除第 3、4、12 页大面积留白：Figures 1–2 与 Figures 3–4 采用清晰的大尺寸双联排布，收紧第 3–4 章排版使末页充实无稀疏孤页；
   - 运行 `tests/test_atsv_v155_precision_opt.py` + 全量回归 + `audit_v155_report()`，输出 `00_ATSV_v155_三方案精准对比与绿波联合优化_验收说明.md`。
