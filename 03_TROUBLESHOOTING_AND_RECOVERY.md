# ATSV v2.0 实测故障自愈手册 (已纳入 2026-11-25 压测经验)

| 故障现象 | 实测根因 | v2.0 已内置自动自愈机制 |
| :--- | :--- | :--- |
| Py2.7 `--daemon` 管道 60 s 超时 | Py2.7 `codecs.getreader` 在管道上预读阻塞且与 `PYTHONIOENCODING` 叠加 | 已改为 `os.fdopen(sys.stdin.fileno(), "rb", 0)` 逐行读 + `os.write(sys.stdout.fileno(), ...)` 直接写 |
| ArcPy 32 位在 Win11 Build 26200 报 `rc=3221226505` / `3221225477` | Native DLL 初始化偶发 fail-fast，无 Python 堆栈 | `_build_clean_env()` 前置 `Desktop10.8\bin` 至 `PATH`；`TRANSIENT_RC` 捕获瞬时退出码自动重建 daemon；只读检查改走纯 Py3 |
| TransCAD 6.0 Demo CLI `-ai`/`-m` 永久挂起 | 该 Demo 构建未实现 CLI 启动宏开关 | 永久锁定 `transcad_preferred_channel = "com"`；CLI 保留 10 s 快速失败并自动回落 COM |
| TransCAD 直接打开 `.dbd` 导出 `3.1e31` 垃圾值 | `.dbd` 几何容器直接作为 `FFB` 表打开产生字段错位 | 统一改用同名 `.bin` + `.DCB` 打开标准路段属性表，并内置数值合理性校验（`data_integrity_ok`） |
| TransCAD Demo 路网超规模限制或弹窗阻塞 | Demo 许可节点数受限或覆盖提示弹窗 | `ModalDialogWatchdog` 自动点击 `#32770`；若 COM 分配报许可超限，自动回退内置纯 Python BPR 用户均衡（Frank-Wolfe UE）求解器保证流程不断 |
| VISSIM 2026 Student 调 COM 失败或超时 | 学生版禁 COM 且限 `600 s` / `1 km²` / `45 min` | 强制零 COM；启动前 Fail-Closed 校验 `.inpx`；全自动 `Ctrl+Q` + `F5` 播放与 `.results/*.db` 稳定检测 |
| 历史目录 `MZONE` / `Shanghai bus lines` 报路径错误 | 文件名已损坏为 18×`U+FFFD` | `filename_sanitizer.py` 前置拦截，禁止损坏文件进入管线 |
| Word 报告超 `4.4 MB` | 高分辨率图未压缩 | `three_line_docx.py` 自动三级图像压缩（1800px → 1400px → 1100px JPEG）直至 `< 4.4 MB` |
