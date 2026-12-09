# 预制提示词：Week 3 PTV VISSIM 2026 Student 微观仿真与方案对比任务

适用场景：执行 VISSIM 2026 学生版（`C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe`）基准（BASE）与优化（OPT）情景构建、等需求红线校验与多种子 KPI 对比。

## 执行指令模板

1. **任务前防重犯拦截（必须先跑）**：
   - `run_atsv.cmd atsv.py recall --software VISSIM`
   - `run_atsv.cmd atsv.py guard --software vissim --base <BASE.inpx> --opt <OPT.inpx> --record-hits`
2. **学生版硬红线（零容忍）**：
   - `simPeriod <= 600 s`、路网范围 `<= 1.0 km²`、至少 3 组随机种子（`numRuns >= 3`）。
   - **等需求红线**：BASE 与 OPT 总输入交通量必须严格相等（如 `3,600.0 = 3,600.0 veh/h`），严禁通过偷减需求制造“延误降低假象”。
3. **指标提取与改善率对比**：
   - 运行 `run_atsv.cmd presets/python/preset_vissim_kpi_comparator.py --base <BASE.inpx> --opt <OPT.inpx> --base-kpi <base.csv> --opt-kpi <opt.csv>`，生成延误、排队、车速、停车次数改善率 JSON。
4. **洁净提交门禁**：
   - 严禁将 `.mer` 原始过程文件打进提交包，交付前执行 `atsv.py check-vissim --submission <dir_or_zip>` 与 `preset_chd_report_preflight.py`。
