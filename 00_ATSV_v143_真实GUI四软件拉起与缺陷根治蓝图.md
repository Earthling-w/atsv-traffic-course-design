# ATSV v1.43 真实 GUI 四软件拉起与缺陷根治蓝图

- 基线依据：`ATSV_v142_RealGUI_Soak_Acceptance_Report.md`（14 轮 / 336 步 / 175.5 分钟真实 GUI 压测，405 回归 / 401 通过 / 4 红，220 课设文件零覆盖 `ZERO_TOUCH_VERIFIED`）
- 本轮定位：直击 `v1.42` 真机 GUI 暴露的 5 个核心缺陷，确保 **ArcMap 10.8、TransCAD 6.0、PTV VISSIM 2026 Student、Synchro 11** 全部以**前台真实 GUI 窗口**方式拉起、核验、优雅关闭并输出双维度总报告。

---

## 一、v1.42 实测暴露的 5 项核心缺陷与根因拆解

| 缺陷编号 | 涉及模块 | v1.42 实测现象 | 根本原因 | v1.43 根治方案 |
|---|---|---|---|---|
| **G01（P0）** | **VISSIM & Synchro 关闭契约** | `CLOSE_REQUIRED_FORCE_KILL` 169/169（VISSIM 0/111 优雅关闭、Synchro 0/111 优雅关闭），VISSIM 退出期 `modals_detected = 0` | ① `close_timeout_s=12.0s` 远小于实测关闭耗时的 21–27 s；② `is_modal_dialog` 只认 Win32 `#32770`，看不见 VISSIM 2026 的 Qt 自绘退出确认框 | `core/real_gui_lifecycle_v143.py`：`close_timeout_s` 上调至 **35.0 s**；新增 Qt 窗口类（`Qt5QWindowIcon`/`Qt6QWindowIcon`/`QWidget`）与退出文本识别；实现 `WM_CLOSE → 模态关闭（绝不点 Save）→ Alt+F4 兜底 → taskkill` 分级关闭并记录 `close_mode` |
| **G02（P0）** | **TransCAD 6.0 首次配置崩溃** | 80/84 步报 `0xC0000005`（`3221225477`），全程卡在 `Configuring for first use` | Demo 版首次配置向导直接拉起 `tcw.exe` 触发访问违例 | `core/transcad_profile_seeder_v143.py`：提供 `%APPDATA%` 预置配置种子注入 + **可见 COM 辅助启动（`TransCAD.AutomationServer`）** 备选通道；若两种真实拉起均崩溃，则采集 WER 崩溃模块并诚实标记 `ENV_DEFECT` |
| **G03（P1）** | **Synchro 退出期偶发崩溃** | 8/158（5.1%）退出期弹出 `ACCESS_VIOLATION` 崩溃框 | 缺少 Windows Application Event Log（Event ID 1000/1001）模块采集，无法定位具体崩溃 DLL | `core/wer_crash_collector_v143.py`：崩溃发生后通过纯 ASCII `wevtutil` 抓取最新 `Application Error / Windows Error Reporting` 事件，落盘 `faulting_module` 与 `exception_code` |
| **G04（P1）** | **ArcMap 启动弹窗噪声** | 161/161 全通，但每轮必弹 `Getting Started` 模态框（84 次噪声） | 空参数拉起 `ArcMap.exe` 触发欢迎向导 | `presets/real_gui_launch_matrix_v143.json` 支持传入沙箱只读 `.mxd` 路径参数，消除启动弹窗噪声 |
| **G05（P2）** | **全量回归 4 红** | 1 项 v138 时序断言（3.0 s 窗口过紧）+ 3 项 tempdir detach `WinError 267` 竞态 | 沙箱清理临时目录时分离进程尚未完全释放句柄 | `core/safe_tempdir_v143.py`：基于 `mkdtemp` + 重试清理的 `SafeDetachedTempDir`，彻底消除 `WinError 267` |

---

## 二、v1.43 增量资产清单（纯增量，零覆盖 v1.05~v1.42 既有核心）

1. `presets/real_gui_launch_matrix_v143.json`：四软件真实 GUI 路径、35 s 优雅关闭超时、Qt/Win32 模态特征、ArcMap `.mxd` 参数模板与保护边界。
2. `core/real_gui_lifecycle_v143.py`：四软件前台真实拉起、Win32 + Qt 模态识别与非破坏性关闭、分级优雅关闭状态机（`graceful_wm_close / graceful_modal_dismiss / graceful_alt_f4 / force_kill`）。
3. `core/transcad_profile_seeder_v143.py`：TransCAD 6.0 配置目录预置器与可见 COM 辅助拉起探针（零注册表破坏）。
4. `core/wer_crash_collector_v143.py`：基于 `wevtutil` 的崩溃模块（Event ID 1000/1001）自动提取器。
5. `core/safe_tempdir_v143.py`：防 `WinError 267` 的安全临时目录管理器。
6. `chaos/real_gui_4software_live_driver_v143.py`：真实前台 GUI 四软件驱动器（支持 `--cycles` / `--max-minutes` / `--dry-run-plan`、220 文件 SHA-256 零覆盖守护、实时 JSONL 落盘）。
7. `scripts/generate_atsv_and_coursework_report_v143.py`：自动汇总 **ATSV 自动化真实 GUI 表现** 与 **四周课设作业进度** 的双维度 Markdown 报告生成器。
8. `run_real_gui_v143.cmd`：纯 ASCII 启动批处理（自动注入 `PYTHONPATH=` 与 `PYTHONNOUSERSITE=1` 隔离宿主 `sitecustomize.py`）。
9. `tests/test_atsv_v143_real_gui_lifecycle.py`：14 项端到端单测（全量 Py3.8 AST 0 违规、纯 ASCII `.cmd` 0 违规）。
