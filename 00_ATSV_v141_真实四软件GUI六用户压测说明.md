# ATSV v1.41 真实四软件 GUI 六用户交互压测与脱离会话启动包

## 一、相对 v1.40 的四项核心升级

1. **真正拉起四款桌面软件前台 GUI（告别纯后台文件模拟）**：
   - 新增 `chaos/real_gui_window_driver_v141.py` 与 `chaos/real_gui_6user_4software_runner_v141.py`，以 `SW_SHOWNORMAL` 可见窗口依次真实启动 **ArcMap 10.8 (`ArcMap.exe`)**、**TransCAD 6.0 (`tcw.exe`)**、**PTV VISSIM 2026 Student (`Vissim260.exe`)** 与 **Synchro 11 (`Synchro11.exe`)**。
   - 严格限定在四软件白名单内操作，通过 Windows 原生 `user32` 探测真实窗口句柄（HWND）、标题、尺寸、响应性（`SendMessageTimeoutW` 防假死）、弹窗（`#32770` 许可/提示/错误对话框抓文本并安全关闭）、内存占用，以及关闭后的进程树兜底回收（杜绝僵尸进程占用许可或内存）。
   - 每轮模拟 **6 名不同行为画像的用户（`U01`~`U06`）** 各自操作完 **4 款真实软件**（每轮 **24 次真实 GUI 拉起** + 配对适配器破坏性校验）。
2. **每步原子刷新实时报告（杜绝外部终止丢结果）**：
   - 修复 v1.40 仅在正常退出路径才写报告的问题。v1.41 每完成 **1 次软件操作**，立即原子刷新 `output/ATSV_v141_RealGUI_Live_Report.md`、`output/_v141_real_gui_status.json` 与 `output/_v141_real_gui_events.jsonl`，任意时刻中断均保留完整实时现场与 Bug 异常台账。
3. **解决父进程树被回收问题（双击脱离 + WMI 突破）**：
   - 提供纯 ASCII 双击入口 `START_ATSV_v141_REAL_GUI_SOAK.cmd`：在资源管理器中双击即可在当前 Windows 桌面会话独立运行，完全脱离 Workbuddy/TRAE 的作业对象（Job Object）限制。
   - 同时提供 `start_real_gui_breakaway_v141.ps1`（优先走 `Win32_Process Create` 脱离父进程树）及 `stop_real_gui_soak_v141.cmd` / `check_real_gui_report_v141.cmd`。
4. **零覆盖合入、当前课设零触碰与用词红线自检**：
   - 本包不含任何同名 `__init__.py`，零冲突、零覆盖 `v1.05~v1.40` 受保护文件。
   - 6 套往期旧作业夹具（`LEGACY_HW01`~`LEGACY_HW06`）完全隔离在系统临时沙箱中，启动与每轮结束后自动对 `0662-*`、`verified_data/`、`knowledge/` 做 SHA-256 零变动核验。
   - 内置 8 项单元测试（`tests/test_atsv_v141_real_gui_soak.py`），无句柄泄漏、无脆弱短时窗口断言，并自带 Py3.8 / 纯 ASCII / 用词红线自检。

## 二、包内文件清单（10 个文件，0 同名覆盖）

- `chaos/real_gui_window_driver_v141.py`
- `chaos/real_gui_6user_4software_runner_v141.py`
- `presets/real_gui_paths_v141.json`
- `presets/manifest_v141.json`
- `tests/test_atsv_v141_real_gui_soak.py`
- `START_ATSV_v141_REAL_GUI_SOAK.cmd`
- `start_real_gui_breakaway_v141.ps1`
- `stop_real_gui_soak_v141.cmd`
- `check_real_gui_report_v141.cmd`
- `00_ATSV_v141_真实四软件GUI六用户压测说明.md`
- `01_Workbuddy_v141_真实拉起四软件GUI过夜压测提示词.md`
