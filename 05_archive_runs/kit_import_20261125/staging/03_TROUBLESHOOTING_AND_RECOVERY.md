# ATSV 常见故障与自动自愈手册 (Troubleshooting & Recovery)

本手册既供人工排查，也供 Trae 在一镜到底执行模式下按错误特征自动定位与自愈。

| 错误特征 / 症状 | 根因分析 | 自动自愈 / 修复策略 |
| :--- | :--- | :--- |
| `ImportError: DLL load failed` 或 `arcpy` 启动直接崩溃 | Python 3.8 的 `PYTHONPATH` / `PYTHONHOME` / `VIRTUAL_ENV` 污染了 ArcGIS Py2.7 子进程 | 确认 `adapters/arcmap_adapter/bridge_py3.py` 已剥离全部 Py3 环境变量，并仅传递 `PYTHONIOENCODING=utf-8` |
| `arcpy` 报 `ERROR 000732` 或 `UnicodeEncodeError` | 路径含中文或 `U+FFFD` 损坏字符，或 Py2.7 传入了 `str` 而非 `unicode` | 运行 `core/filename_sanitizer.py` 预检；所有传给 `arcpy` 的路径必须保持 `unicode`，损坏文件禁止入库 |
| `TransCAD.AutomationServer` 返回 `REGDB_E_CLASSNOTREG` 或 `(-2147221164)` | 64 位 Python 3.8.10 无法直接激活 32 位 COM 或注册表权限受限 | 自动将 `config/env_paths.json` 的 `transcad_preferred_channel` 改为 `"gisdk_cli"`，改用 `rsccw.exe` 编译宏 + `tcw.exe -q -a <ui_db> -ai <macro>` 执行 |
| TransCAD 6.0 弹出 Demo 提示框或 `Overwrite existing file?` 卡住 | 老版本 GUI 模态窗口阻塞自动化流程 | 确保 `ModalDialogWatchdog` 已随 `tcad_driver.py` 启动，并在启动前清理输出目录残留 `.dbd/.mtx` 锁文件 |
| Synchro 11 找不到 `SimTraffic11.exe` | 本机无独立 SimTraffic exe | 必须使用 `["C:\path\to\software\\traffic\\SynchroplusSimTraffic\\Synchro11.exe", "SimTraffic", "<file.syn>"]` 启动 |
| VISSIM 2026 调用 COM 报许可错误 / 接口拒绝 | 本机安装为 **Student Edition**，仅注册了 COM 表项但禁用接口 | 严禁调用 `win32com.client.Dispatch("VISSIM.Vissim.2026")`；强制使用 `vissim_zero_com_wrapper.py`（XML + GUI 自动播放 + SQLite 解析） |
| VISSIM 仿真提前中止或无 `.results\*.db` | 超出学生版 `600 s` 时长或 `1 km²` 路网限制，或未开启 SQLite 评估 | 检查 `vissim_zero_com_wrapper.py` 的 Fail-Closed 门禁日志，确认 `.inpx` 中 `simPeriod <= 600` 且已启用 Node/Queue/TravelTime 评估 |
| Python 3.8 报 `TypeError: unsupported operand type(s) for \|: 'type' and 'NoneType'` | 代码误用了 Python 3.10+ 裸联合类型注解 | 在文件首行添加 `from __future__ import annotations` 并改用 `typing.Optional` / `typing.Union` |
| 生成的 Word 报告体积超过 `4.4 MB` | 300 DPI PNG 图表过多未压缩 | `reporting/three_line_docx.py` 会自动触发二级有损/降采样压缩（`max_width_px=1800` → `1400` JPEG 90%），保证最终 `.docx < 4.4 MB` |
| 某阶段中途崩溃导致产物残留 | 进程僵死或文件锁未释放 | `core/state_machine.py` 自动从 `05_archive_runs/<run_id>/run_state.json` 读取上一成功节点，清理白名单残留进程后断点续跑 |
