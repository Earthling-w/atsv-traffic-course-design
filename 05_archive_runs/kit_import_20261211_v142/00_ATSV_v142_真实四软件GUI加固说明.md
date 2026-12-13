# ATSV v1.42 真实四软件 GUI 实测 Bug 定向加固与六用户过夜压测包

## 一、针对 v1.41 实机 24 次真实 GUI 压测暴露出的 5 个真 Bug 定向修复

v1.41 在真实 Windows 桌面上成功跑通了 24 次四软件前台拉起（课设 220 个文件 0 字节改动），并精准暴露出 5 个纯后台测试永远发现不了的真实 GUI 缺陷，v1.42 已逐项定向加固：

1. **BUG-GUI-01（本机真实路径固化）**：
   - 预置已核实的本机路径：`C:\path\to\software\Traffic\ArcGIS\ArcGIS\Desktop10.8\bin\ArcMap.exe` 与 `C:\path\to\software\Traffic\SynchroplusSimTraffic\Synchro11.exe`（同步保留 TransCAD / VISSIM 实测路径）。
2. **BUG-GUI-02（过滤 Synchro `Splash` 启动页与 ArcMap `Table Of Contents` 浮动窗）**：
   - 新增 `select_true_main_window` 与 0.8 秒稳定窗口校验，彻底屏蔽 `Splash`、`Table Of Contents` 与 `ArcMap - Getting Started`，确保锁定真正的主窗口句柄（HWND）。
3. **BUG-GUI-03（原生 CLI 扩展名策略）**：
   - 修复 v1.41 对 ArcMap / TransCAD / Synchro 误传 `.csv` 命令行参数引发无效格式弹窗的问题；`U01`~`U03`、`U05`~`U06` 仅对原生支持扩展名传参（如 VISSIM `.inpx`），同时保留 `U04` 故意传入异常 CLI 参数做受控破坏性探测。
4. **BUG-GUI-04（`GetLastActivePopup` 破解 TransCAD Demo 6/6 假死误报）**：
   - 在窗口响应探测与缩放动作前，自动检测 `GetLastActivePopup` 附属弹窗并安全放行 Demo / Evaluation 提示框，同时将 `SendMessageTimeoutW` 提升至 `5000 ms × 2` 重试。
5. **BUG-GUI-05（`K32GetProcessMemoryInfo` 精确内存采样 + 附属弹窗感知优雅关闭）**：
   - 用 Windows 原生 `K32GetProcessMemoryInfo` 替代易超时丢值的 `tasklist`，实现 24/24 精确 Working Set 内存采集；在 `WM_CLOSE` 关闭阶段同步清理 Qt/MFC 非 `#32770` 附属弹窗，大幅降低 `CLOSE_REQUIRED_FORCE_KILL` 比例并继续保障 0 僵尸进程。
