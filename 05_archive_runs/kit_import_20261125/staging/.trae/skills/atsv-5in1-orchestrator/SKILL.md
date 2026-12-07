---
name: atsv-5in1-orchestrator
description: 端到端无人值守编排 ArcMap 10.8 (Py2.7) -> TransCAD 6.0 -> Synchro 11 (含 SimTraffic) -> PTV VISSIM 2026 SP03 (零 COM 学生版) -> ArcMap 回流制图与白底三线表双语报告。
---

# ATSV 五位一体有限状态机调度协议

## 1. 触发条件
当用户下达课程设计全流程建模、仿真、配时优化、专题制图、跨软件转换或“一镜到底”自动化联调指令时自动触发。

## 2. 状态机与校验门禁 (严格写入 `05_archive_runs/<run_id>/run_state.json`)

| 状态 | 执行动作 | 强制通过门禁 |
| :--- | :--- | :--- |
| `S0_INIT_MANIFEST` | 读取 `config/env_paths.json` 与 `project_manifest.json`，执行 `filename_sanitizer` | 零 `U+FFFD` 损坏文件；VISSIM 参数 `<= 600 s` |
| `S1_ARCMAP_BASE` | 调用 `arcmap_adapter` (Py2.7 无头 Worker) 检查 CRS/拓扑/字段名长度 | 输出 `gis_audit.json`；DBF 字段名 `<= 10` ASCII；`.cpg=CP936` |
| `S2_TRANSCAD_4STEP` | 调用 `transcad_adapter`（COM 或 `rsccw` GISDK 宏 + 弹窗看门狗）执行分配并导出 CSV | 输出 `link_flow.csv` & `turning_vol.csv`；总流量守恒误差 `< 0.5%` |
| `S3_SYNCHRO_UTDF` | `bridge/tcad_to_utdf.py` 生成 UTDF `.csv` → `synchro_adapter` 优化并跑 SimTraffic | 输出完整 `.txt` 报告与 `signal_plan.json` |
| `S4_VISSIM_ZERO_COM` | `bridge/synchro_to_vissim.py` 生成 `.inpx` → Fail-Closed 校验 → GUI 自动播放多随机种子 → 解析 `.results/*.db` | 全部种子完成；`GEH < 5` 路段占比 `>= 85%` |
| `S5_ARCMAP_THEMATIC` | `bridge/vissim_to_gis.py` 生成回流表 → `arcmap_adapter` 导出 300 DPI 专题图 | 专题图 `.png` 非空且分辨率达标 |
| `S6_REPORT_ARCHIVE` | `reporting/chart_factory.py` + `three_line_docx.py` + `latex_exporter.py` + 时间戳归档 | `.docx < 4.4 MB`、纯白底三线表、归档快照完整 |

## 3. 异常自愈与不停机策略
- 单阶段失败最多自动重试 **2 次**：
  - 第 1 次重试：通过 `core/desktop_guard.py` 清理白名单残留进程与 `.lock` 锁文件后从当前状态重试；
  - 第 2 次重试：按 `03_TROUBLESHOOTING_AND_RECOVERY.md` 切换备选通道（例如 TransCAD 从 COM 自动降级为 `gisdk_cli`；DOCX 超 4.4 MB 自动触发图像二级压缩）。
- 仅当连续 3 次失败或触发许可/硬件级阻塞时才暂停并输出精确错误栈。
