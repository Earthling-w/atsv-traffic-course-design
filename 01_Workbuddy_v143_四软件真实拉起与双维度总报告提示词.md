# 给 Workbuddy 的 ATSV v1.43 真实 GUI 四软件拉起修复与双维度总报告提示词

当前基线：`v1.42`（14 轮 / 336 步真实 GUI 压测完成，405 回归 / 401 通过 / 4 红，220 课设文件 `ZERO_TOUCH_VERIFIED`）。
本次任务核心：**实际在前台桌面真实拉起全部四款软件（ArcMap 10.8、TransCAD 6.0、PTV VISSIM 2026 Student、Synchro 11）验证启动与优雅关闭，严禁只跑后台离线脚本敷衍**，并在任务结束后返回一份同时覆盖 **ATSV 自动化平台** 与 **四周课设作业** 的完整整体报告 Markdown。

---

## 一、零覆盖与环境隔离硬性纪律

1. **课设保护边界**：220 个课设文件（`0662-TransCAD-model/`、`verified_data/`、`07_week1_arcmap_delivery/`、`knowledge/` 等）严禁修改、删除或覆盖；运行前后必须执行 SHA-256 零覆盖校验。
2. **禁止覆写既有核心**：`v1.05 ~ v1.42` 既有模块全部保留，本包所有文件均以 `_v143` 命名纯增量落盘。
3. **宿主隔离与解释器**：全部测试与真实 GUI 运行必须使用 `run_real_gui_v143.cmd` 或显式设置 `PYTHONPATH=` 与 `PYTHONNOUSERSITE=1`，使用 `.venv\Scripts\python.exe`（Python 3.8.10），禁止使用 `.ps1`。
4. **双扫描器与用词红线**：确保 `scan_py38_v137`（0 违规）、`scan_shell_ascii_v137`（0 违规）及 `GUARD-HYG-002` 禁词扫描全绿。

---

## 二、增量落盘清单（8 个全新实体文件）

1. `presets/real_gui_launch_matrix_v143.json`
2. `core/real_gui_lifecycle_v143.py`
3. `core/transcad_profile_seeder_v143.py`
4. `core/wer_crash_collector_v143.py`
5. `core/safe_tempdir_v143.py`
6. `chaos/real_gui_4software_live_driver_v143.py`
7. `scripts/generate_atsv_and_coursework_report_v143.py`
8. `run_real_gui_v143.cmd`
9. `tests/test_atsv_v143_real_gui_lifecycle.py`

---

## 三、修复 v1.42 遗留的 4 项回归红点（可选增量微调）

1. `test_atsv_v138_overnight_daemon::test_01_cycles_zero_respects_max_minutes_not_premature_exit`：将 3.0 s 窗口阈值放宽至 5.0 s（适应实机 3.5–4.0 s/轮的真实节奏）。
2. 3 个 tempdir detach 用例：改用 `core/safe_tempdir_v143.py` 的 `SafeDetachedTempDir` 消除 `WinError 267`。

---

## 四、本轮必须真机前台执行的实测与总报告交付

1. **新增单测与全量回归**：
   - `PYTHONPATH= PYTHONNOUSERSITE=1 .venv\Scripts\python.exe -m unittest tests.test_atsv_v143_real_gui_lifecycle -v`（预期 14/14 OK）
   - `PYTHONPATH= PYTHONNOUSERSITE=1 .venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -q`
2. **实际前台桌面拉起四款软件验证（重点）**：
   - 执行 `run_real_gui_v143.cmd --cycles 2 --max-minutes 30`（在前台桌面真实逐一拉起 `ArcMap.exe`、`tcw.exe`、`Vissim260.exe`、`Synchro11.exe`）：
     - 核验 **VISSIM 2026** 与 **Synchro 11** 在 `close_timeout_s=35.0` + Qt 模态识别 + `Alt+F4` 路径下能否实现**真实优雅关闭**（不再 100% `force_kill`）；
     - 核验 **TransCAD 6.0** 通过配置预置器或可见 COM 辅助启动是否仍触发 `0xC0000005`，若崩溃则通过 `wer_crash_collector_v143.py` 抓出具体 `faulting_module`；
     - 核验 **ArcMap 10.8** 传入只读沙箱 `.mxd` 后是否消除 `Getting Started` 弹窗；
     - 核验 4 款软件退出后 **0 残留进程** 且 220 个课设文件 `ZERO_TOUCH_VERIFIED`。
3. **生成并返回“ATSV 自动化 + 四周作业”整体报告 MD（必交）**：
   - 执行：`PYTHONPATH= PYTHONNOUSERSITE=1 .venv\Scripts\python.exe scripts/generate_atsv_and_coursework_report_v143.py --root . --status-json output/_v143_real_gui_status.json --out-md output/ATSV_v143_Automation_And_Coursework_Report.md`
   - 任务结束时请将 `output/ATSV_v143_Automation_And_Coursework_Report.md` 与本次执行摘要一并返回。
