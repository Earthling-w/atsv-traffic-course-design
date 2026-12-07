# ATSV 工作区全局硬规则 (.trae/rules/project_rules.md)

1. **只读保护原始历史目录**：严禁修改、删除或移动 `<legacy-root>\Synchro`、`<legacy-root>\VISSIM`、`<legacy-root>\file` 中的任何文件。所有开发、测试与产物仅限 `<repo-root>\` 内部。
2. **桌面窗口安全红线**：
   - 仅允许对进程白名单 `["ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe"]` 执行左侧停靠、焦点切换与 `#32770` 弹窗清理；
   - 严禁按窗口标题模糊匹配窗口；严禁移动或缩放 Trae IDE、终端、资源管理器或用户浏览器；
   - 如需打开浏览器，必须使用 `--new-window` / `-new-window` 独立新窗口。
3. **Python 3.8.10 严格兼容**：
   - 所有主控 Python 3 代码必须兼容 Python 3.8.10（文件头加 `from __future__ import annotations`，使用 `typing.Optional/List/Dict/Tuple`），禁止出现 Python 3.10+ 裸 `X | Y` 运行时注解。
   - `adapters/arcmap_adapter/arcpy_worker_py27.py` 必须严格保持 **Python 2.7 语法**（禁止 f-string、类型注解、`pathlib`）。
4. **软件版本硬约束**：
   - **VISSIM 2026 SP03 Student**：零 COM！仅允许 XML 生成/校验 + GUI 自动运行 + `.results\*.db` 解析，且必须前置校验 `simPeriod <= 600 s` 与 `area <= 1.0 km²`。
   - **Synchro 11 / SimTraffic**：无独立 `SimTraffic11.exe`，必须通过 `Synchro11.exe SimTraffic <file.syn>` 启动；严禁使用 `pyautogui` 或 `Ctrl+A`。
   - **TransCAD 6.0 Demo**：显式锁定 `C:\path\to\software\traffic\TransCAD6.0\tcw.exe`，严禁误触 `TransCAD4.5\tcw.exe`。
5. **损坏资产拦截**：严禁引用含 `U+FFFD`（替换字符）的文件名；所有外部底图入库前必须经过 `core/filename_sanitizer.py` 预检。
6. **学术交付硬规范**：所有 Word 报告核心表格必须为**纯白底色 (`#FFFFFF`) 三线表**（顶线 `1.5pt`、栏目线 `0.75pt`、底线 `1.5pt`、无竖线），最终 `.docx` 体积严格 `< 4.4 MB`。
7. **一镜到底执行约定**：收到端到端任务时自动连续执行全部阶段与自愈重试，除非遇到不可恢复的许可/硬件致命错误，不得中途停顿等待人工确认。
