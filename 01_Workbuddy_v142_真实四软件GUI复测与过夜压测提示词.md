请按以下三阶段在 `<repo-root>` 中落实 **ATSV v1.42（修复 v1.41 实机暴露的 5 个真实 GUI Bug）**。全程严禁修改用户本次课设文件（`0662-*`、`verified_data/`、`knowledge/`）及 `v1.05~v1.41` 受保护文件：

### 阶段一：零覆盖合入与规范验收
1. 将本压缩包原始副本归档到 `05_archive_runs/kit_import_20261211_v142/`。
2. 将包内全部新增文件零覆盖合入仓库根目录（0 同名冲突，校验既有文件 0 改动、0 删除）。
3. 单独运行 v1.42 新增测试（8/8 必过）：
   `<repo-root>\.venv\Scripts\python.exe -m unittest tests.test_atsv_v142_real_gui_hardened -v`
4. 执行 Py3.8 / ASCII / 用词红线自检。

### 阶段二：真实拉起四款软件前台 GUI 复测（6 用户 × 4 软件 = 24 次真实前台拉起）
1. 直接以 **真实前台 GUI 模式（`--gui-driver real`）** 跑完 1 轮完整 6 用户 × 4 软件破坏性流程：
   `<repo-root>\.venv\Scripts\python.exe chaos\real_gui_6user_4software_runner_v142.py --repo-root . --output-dir output --gui-driver real --cycles 1 --check-coursework`
2. 对比 `output/ATSV_v142_RealGUI_Live_Report.md` 与 v1.41 的实测基线（16/24 PASS、8 FAIL、14 Force Kills、16 项缺失 RAM），重点核验：
   - Synchro 主窗口标题不再是 `Splash`，ArcMap 主窗口标题不再是 `Table Of Contents`；
   - TransCAD Demo 的 6/6 `WINDOW_HUNG` 是否消除；
   - 24/24 步骤的 `RAM (MB)` 是否全部采集成功；
   - `Force Kills` 次数是否显著下降且 0 僵尸进程；
   - `coursework_zero_touch_status` 保持 0 字节变动。

### 阶段三：过夜无人值守真实 GUI 长跑
1. 尝试调用 `powershell -ExecutionPolicy Bypass -File start_real_gui_breakaway_v142.ps1 -Cycles 0 -MaxMinutes 480` 走 WMI 脱离会话启动；
2. 若沙箱策略拦截 WMI 脱离，请如实说明并提示用户在资源管理器直接双击 `<repo-root>\START_ATSV_v142_REAL_GUI_SOAK.cmd` 开跑过夜压测（每步实时刷新 `output\ATSV_v142_RealGUI_Live_Report.md`）。
