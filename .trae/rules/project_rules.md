# ATSV v2.0 工作区全局硬规则 (.trae/rules/project_rules.md)

1. **只读保护历史目录**：严禁修改、删除或移动 `<legacy-root>\Synchro`、`<legacy-root>\VISSIM`、`<legacy-root>\file` 中的任何文件。
2. **严格进程白名单**：窗口停靠与 `#32770` 弹窗清理仅允许作用于 `["ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe"]`；严禁移动 Trae IDE、终端或用户浏览器；若需打开浏览器必须携带 `--new-window`。
3. **Python 3.8.10 + Py2.7 语法红线**：主控脚本兼容 Python 3.8.10（无 Py3.10+ 裸联合类型）；`arcpy_worker_py27.py` 严格保持 Py2.7 语法且常驻管道必须使用 `os.fdopen(fileno, "rb", 0)` + `os.write`。
4. **已验证通道锁定**：
   - TransCAD 6.0 Demo 强制走 COM 主通道（`transcad_preferred_channel="com"`），属性表走同名 `.bin` + `.DCB`；
   - ArcMap 10.8 优先纯 Py3 只读快检，空间处理走 Py2.7 `--daemon` 常驻模式且 `PATH` 前置 `Desktop10.8\bin`；
   - VISSIM 2026 SP03 Student 强制零 COM + 600 s / 1 km² Fail-Closed 校验 + GUI 自动快速模式；
   - Synchro 11 / SimTraffic 通过 `Synchro11.exe SimTraffic <file.syn>` 启动。
5. **零人工一镜到底原则**：所有配置文件、MCP 注册、项目脚手架、故障自愈与清理均由脚本自动执行，遇非致命错误自动修复并重跑，除非致命阻塞否则不停顿等待人工确认。
6. **学术交付硬规范**：Word 核心表格强制纯白底（`#FFFFFF`）三线表（`1.5pt / 0.75pt / 1.5pt`、无竖线），成稿 `.docx < 4.4 MB`。
