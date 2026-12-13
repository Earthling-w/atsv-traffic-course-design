请按以下三阶段在 `<repo-root>` 中落实 **ATSV v1.41（真实拉起四款软件前台 GUI 的六用户破坏性压测包）**。全程严禁修改用户本次课设文件（`0662-*`、`verified_data/`、`knowledge/`）及 `v1.05~v1.40` 受保护文件：

### 阶段一：零覆盖合入与规范验收
1. 将本压缩包原始副本归档到 `05_archive_runs/kit_import_20261211_v141/`（该目录同时通过 `GUARD-HYG-002` 与既有巡检白名单）。
2. 将包内全部新增文件零覆盖合入仓库根目录（本包无同名冲突文件，合入前后校验既有文件 0 改动、0 删除）。
3. 先单独运行 v1.41 新增测试（8/8 必过）：
   `<repo-root>\.venv\Scripts\python.exe -m unittest tests.test_atsv_v141_real_gui_soak -v`
4. 再执行全量回归与 Py3.8 / ASCII 门禁，如实记录通过数与宿主抖动项。

### 阶段二：真实拉起四款软件 GUI 的 1 轮完整六用户冒烟（24 次真实前台拉起）
1. 先核对 `presets/real_gui_paths_v141.json` 中的四款软件可执行文件路径（`ArcMap.exe`、`tcw.exe`、`Vissim260.exe`、`Synchro11.exe`），如本机安装目录有差异，仅更新 `presets/real_gui_paths_v141.json`。
2. 以 **真实前台 GUI 模式（`--gui-driver real`，禁止改用 `dryrun` 冒充）** 在当前交互式桌面完整跑通 **1 轮（6 个模拟用户 × 4 款真实软件 = 24 次真实窗口拉起、弹窗探测、窗口缩放/最小化响应测试与关闭回收）**：
   `<repo-root>\.venv\Scripts\python.exe chaos\real_gui_6user_4software_runner_v141.py --repo-root . --output-dir output --gui-driver real --cycles 1 --check-coursework`
3. 跑完后核验 `output/ATSV_v141_RealGUI_Live_Report.md` 与 `output/_v141_real_gui_status.json`：
   - 确认 `driver_mode == "REAL_GUI"`；
   - 逐一列出四款软件的真实窗口标题、拉起耗时（ms）、弹窗文本、假死/强杀记录与发现的真实自动化 Bug；
   - 确认 `coursework_zero_touch_status` 显示本次课设 0 字节变动。

### 阶段三：过夜长跑启动说明（防父进程树被回收）
1. 尝试通过 `powershell -ExecutionPolicy Bypass -File start_real_gui_breakaway_v141.ps1 -Cycles 0 -MaxMinutes 480` 走 WMI `Win32_Process Create` 脱离当前会话启动过夜压测；等待 20 秒检查 `output/_v141_real_gui_status.json` 是否持续推进。
2. **诚实汇报原则**：如果沙箱策略仍拦截 WMI 脱离导致无法跨会话存活，请直接如实告知用户，并引导用户在 Windows 资源管理器中双击 `<repo-root>\START_ATSV_v141_REAL_GUI_SOAK.cmd` 一键开跑（每步都会实时刷新 `output\ATSV_v141_RealGUI_Live_Report.md`，绝不丢失结果）。
