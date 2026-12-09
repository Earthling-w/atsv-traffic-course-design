# 预制提示词：Week 4 Synchro 11 / SimTraffic 11 干线信号配时优化任务

适用场景：执行 Synchro 11（`C:\path\to\software\Traffic\SynchroplusSimTraffic\Synchro11.exe`）无 COM 场景下的 UTDF 五表自动生成、绿波协调与 HCM LOS 对比。

## 执行指令模板

1. **任务前防重犯拦截（必须先跑）**：
   - `run_atsv.cmd atsv.py recall --software Synchro`
   - `run_atsv.cmd atsv.py preset-init --software synchro --out-dir <week4_work_dir>`
2. **真实转向流量回填与 UTDF 五表生成**：
   - 在派生出的 `synchro_utdf_corridor_spec.json` 中填入实测或验证后的转向流量与相位配时（严禁直接用冒烟占位值作为正式提交数据）。
   - 运行 `run_atsv.cmd atsv.py utdf --spec <spec.json> --out-dir <utdf_dir>`，确保 `LAYOUT / LANES / VOLUMES / TIMING / PHASING.CSV` 全部非空。
3. **HCM LOS 对比与防重犯检查**：
   - 在 Synchro 11 导入 UTDF 并导出 Baseline / Optimized 文本报告后，运行 `run_atsv.cmd presets/python/preset_synchro_los_parser.py --utdf-dir <utdf_dir> --base-report <base.txt> --opt-report <opt.txt>`。
   - 运行 `run_atsv.cmd atsv.py guard --software synchro --target <submission_dir> --record-hits`，确保 **0 个 `.hst` 文件**混入提交包。
