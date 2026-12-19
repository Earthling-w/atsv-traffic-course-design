# Workbuddy / TRAE 执行提示词 · ATSV v1.54 根除第三周报告数据打架、内部词泄露与排版断页

## 1. 背景与硬约束
- 工作目录：`<repo-root>`，解释器：`.venv\Scripts\python.exe`（Python 3.8.10）。
- **零覆盖保护**：不得修改 `v1.05~v1.53` 任何历史脚本或输出；本轮**不重跑 VISSIM、不重画 10 张 R2000 CAD 图**（`v1.53` 的 3 种子 VISSIM `.fzp` 与 0 缺陷 R2000 DXF/PNG 均已验证合格），仅派生 `scripts/week3_report_v154.py` 输出到 `output/week3_vissim_v154/`。

## 2. 必须彻底修复的 5 处 `v1.53` 报告硬伤
1. **统一单一数据口径（全部采用 3 种子均值）**：
   - 调用 `scripts/academic_audit_v154.py` 的 `build_unified_3seed_kpi_dict()`，将 `output/week3_vissim_v153/ATSV_v153_MultiSeed_KPI.json` 转为唯一数据源。
   - **表 2 `Network-wide` 行、图 15、表 3 与第 3 章正文必须 100% 一致**：全网均使用 **`833 → 950 veh (+14.1%)`、`70.21 → 53.65 s (−23.6%)`、`49.98 → 29.27 m (−41.4%)`、`95.34 → 80.65 s (−15.4%)`、`13.44 → 17.10 km/h (+27.2%)`、`E → D`**，彻底清除残留的单种子 `seed=42` 数字（`853/981`、`70.23/51.85`）。
2. **修复表 1 `F02` 行自相矛盾**：
   - `F02` 行的 `Primary Bottleneck Mechanism` 不再写死 `51.55 s`，改为动态读取 3 种子均值 **`50.57 s`**，与同行的 `Baseline Delay (s) = 50.57` 完全一致。
3. **彻底清除开发/版本/门禁泄露词**：
   - 删除第 3 页 `"In this v1.53 deep overhaul..."` 与第 12 页 `"MULTISEED_5OF5_AND_LOS_D_PASS"`；全文不得出现 `v1.xx`、`ATSV`、`_PASS`、`_FAIL`、`MULTISEED_`、`deep overhaul`。
4. **修正第 3 页不实归因**：
   - 删去 `"removing the late-weaving shockwave that previously left F04 at a razor-edge margin"`（因为 `seed=42/77` 的 KPI 与改 `lnChgDist` 前完全相同），客观表述为：`After.inpx` 连接器设置 `120 m` 主线 / `45 m` F01 换道引导距离，并通过 3 组独立随机种子（`42, 77, 108`）评估确认全网与 5 处设施均呈稳定改善。
5. **修复跨页断层，收紧至 11–12 页紧凑成稿**：
   - 第 3 页：第 2 章说明文字 + **Figure 1 & Figure 2 成对同页**（适度微调图高，避免 Figure 2 挤到第 4 页）；
   - 第 4 页：**Figure 3 & Figure 4 成对同页** + 3 行过渡说明（彻底消除 60% 空白页）；
   - 第 5–9 页：F01–F05 每处设施 Before/After 成对独占 1 页（复用 `output/week3_vissim_v153/drawings_10/02_Images_300DPI/`）；
   - 第 10 页：第 3 章开篇 + 表 2 + 图 15；
   - 第 11–12 页：3.1 节（标题设 `keep_with_next=True` 禁止孤立在页底）+ 表 3 + 分设施/全网分析 + 第 4 章交付清单，**确保总页数 `<= 12` 页且末页正文 `>= 8` 行（消灭 75% 空白尾页）**。

## 3. 硬门禁与交付
- 用 PyMuPDF 提取生成的 `ATSV_v154_Week3_Design_Report.pdf` 逐页文本，调用 `audit_report_text_and_pages()` 必须返回 **`V154_REPORT_STRICT_PASS`（`issue_count = 0`）**。
- 复制 `v1.53` 已验证的 `0662-DemoStudent-VISSIM.zip`（3 项 `.mer=0`）与 `0662-DemoStudent-Drawings.zip`（22 项、第三方 DXF 0 缺陷）到 `output/week3_vissim_v154/`，跑通单测与全量回归，输出 `00_ATSV_v154_零矛盾学术报告精修_验收说明.md`。
