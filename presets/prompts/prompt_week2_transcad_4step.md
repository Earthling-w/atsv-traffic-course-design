# 预制提示词：Week 2 TransCAD 6.0 四阶段需求预测与交通分配任务

适用场景：执行 TransCAD 6.0 路网投影核验（B08）、OD 守恒审计、BPR UE 收敛验证及报告交付。

## 执行指令模板

1. **任务前防重犯拦截（必须先跑）**：
   - `run_atsv.cmd atsv.py recall --software TransCAD`
   - `run_atsv.cmd atsv.py guard --software transcad --target 0662-TransCAD-model --record-hits`
   - `run_atsv.cmd atsv.py check-transcad --model-dir 0662-TransCAD-model --charts-dir charts_300dpi`
2. **B08 投影与 Demo 许可边界纪律**：
   - 若命中 `GUARD-TC-001`（`tcnoproj / eqc(0,0)`），必须在 TransCAD GUI 中通过 `Map → Properties → Projection` 设为 `UTM Zone 49N (WGS84)` 后重测。
   - 本机 Demo 许可禁 TCB 批量分配时，严禁伪造 `.dvw` 文件；如走离线出口 C，须明确披露代理图与场景表口径。
3. **OD 矩阵守恒与 BPR V/C 离线审计**：
   - 运行 `run_atsv.cmd presets/python/preset_transcad_od_balance_audit.py --od-csv <od.csv> --link-vc-csv <vc.csv>`，核验 0 负值、0 NaN、P/A 守恒及 LOS A–F 分布。
4. **洁净打包红线**：
   - 剔除所有 `.lok / .lock / .tmp` 读锁文件，并通过 `preset_chd_report_preflight.py` 验证 13 张图与 DOCX 体积门禁。
