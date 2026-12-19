# Workbuddy / TRAE 执行提示词 · ATSV v1.52 换路径独立重跑第三周作业与 A/B 严格对比

## 1. 目标与隔离原则
- 工作目录：`<repo-root>`，解释器：`.venv\Scripts\python.exe`（Python 3.8.10）。
- **完全隔离**：所有新运行写入 `output/week3_independent_v152/`，严禁修改或覆盖 `v1.05~v1.51` 任何文件。
- **核心思路**：不沿用 `v1.50/v1.51` 的缓存或原随机种子，改用**独立子进程 + 新随机种子（`randSeed=77`）+ 独立第三方审计器**重跑第三周，并与 `v1.51` 做逐项 A/B 对比，检验改善结论是否稳健、以及找出所有剩余工程缺陷。

## 2. 必须执行的 4 个步骤
1. **用独立审计器给 `v1.51` 拍“基线 X 光片”**：
   - 调用 `scripts/independent_audit_v152.py` 对 `output/week3_vissim_v151/0662-DemoStudent-Drawings.zip` 与 `0662-DemoStudent-VISSIM.zip` 做全量检查。
   - 如实记录 `MISSING_LTYPE_DASHED_TABLE`、`AC1009_WITH_INSUNITS_CONFLICT`、`MISSING_TEXT_ALIGN_72`、`NO_SOLID_OR_HATCH_FILL_IN_DXF`、`NO_NATIVE_DIMENSION_ENTITIES` 与 `scr_uses_relpath`。
2. **用独立路径 + 新随机种子（`randSeed=77`）重跑 VISSIM 2026**：
   - 调用 `scripts/vissim_alt_runner_v152.py` 的 `prepare_isolated_vissim_pair()` 将 `v1.51`（即 `v1.50`）的 `Before/After.inpx` 复制到 `output/week3_independent_v152/vissim_seed77/` 并改为 `randSeed=77`。
   - 调用 `detect_vissim_exe()` 与 `run_vissim_cli_independent()` 拉起 VISSIM 2026 运行（若学生版忽略 `-q` 参数，则改用前台独立进程 + 全程截图 + 监控新 `.fzp` 生成时间与字节数，绝不读旧缓存）。
   - 用既有轨迹提取逻辑计算 `seed=77` 下的全网与 F01–F05 KPI，写入 `output/week3_independent_v152/ATSV_v152_Seed77_KPI.json`。
3. **如实生成 A/B 对比记分卡**：
   - 调用 `build_ab_scorecard()` 对比 `v1.51` 基线 vs. `v1.52` 独立重跑，生成：
     - `output/week3_independent_v152/AB_Scorecard_v151_vs_v152.md`
     - `output/week3_independent_v152/AB_Scorecard_v151_vs_v152.json`
   - 重点核查：`seed=77` 下是否仍满足 **5/5 设施延误与排队全改善**（如 F04 再次倒挂或波动超 ±10%，必须如实标红报告）。
4. **单测与验收说明**：
   - 运行 `tests/test_atsv_v152_independent.py` 全部通过后，输出 `00_ATSV_v152_换路径独立重跑与AB对比_验收说明.md`（不许掩盖任何与 `v1.51` 不一致或未通过的项目）。
