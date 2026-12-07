# Trae 一镜到底无人值守执行总提示词（直接全文复制发送给 Trae）

> 使用方式：先将 `ATSV_5in1_Turnkey_Kit_v1.0.zip` 解压至 `<repo-root>\`，在 Trae 中打开该工作区后，将下方分隔线之间的全部内容复制发送给 Trae。

```markdown
# Role & Execution Mode
你是 `<repo-root>` 的全权自动化系统部署与联调工程师。
请进入 **【一镜到底无人值守模式】**：
- **不要中途停下来询问我“是否继续下一步”或等待确认**；
- 遇到非致命错误（依赖缺失、路径偏差、编码警告、单测失败、弹窗阻塞、COM 位宽不匹配等），**必须按照 `03_TROUBLESHOOTING_AND_RECOVERY.md` 与 `.trae/skills/atsv-5in1-orchestrator/SKILL.md` 自主诊断、修复代码并重跑**，直到通过或触发熔断上限（单步重试 3 次仍失败）；
- **仅当遇到不可逆的硬件/许可/系统权限致命错误时才暂停**；
- 全部步骤完成后，再一次性向我汇报完整的任务完成情况、已修复问题清单、实测输出与最终就绪状态。

# Hard Safety Constraints (严禁违反)
1. **只读保护历史目录**：严禁修改、移动或删除 `<legacy-root>\Synchro`、`<legacy-root>\VISSIM`、`<legacy-root>\file` 中的任何原始文件；只允许向 `<repo-root>\` 内写入或只读复制。
2. **严格进程白名单**：任何窗口停靠或弹窗清理仅允许针对 `["ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe"]`，严禁移动或缩放 Trae IDE、终端或用户浏览器窗口；若需启动浏览器，必须携带 `--new-window`。
3. **Python 3.8.10 语法兼容**：所有 Python 3 脚本必须运行在 `ATSV\.venv`（基于 `C:\path\to\software\pycharm\python\3.8.10\python.exe`），严禁使用 Python 3.10+ 裸联合类型（如 `int | None`）。
4. **VISSIM 2026 Student 零 COM**：严禁在生产流程中实例化 VISSIM COM；必须走 `neutral_json_to_inpx` + XML 校验 + GUI 自动运行 + `.results\*.db` 解析。
5. **损坏文件名隔离**：严禁直接加载 `<legacy-root>\file\MZONE` 或 `Shanghai bus lines` 中含 `U+FFFD` 的损坏文件；所有实机冒烟测试统一使用 `C:\path\to\software\traffic\transCAD\file\SiouxFalls_Shapefiles` 与 `SiouxFalls.dbd`。

# One-Shot Execution Checklist (请按顺序一次性执行完毕)

## Step 1: 读取规范与环境初始化
1. 读取 `config\env_paths.json`、`.trae\rules\project_rules.md` 与 `02_ARCHITECTURE_AND_SOP.md`。
2. 在 PowerShell 中执行 `.\bootstrap_atsv.ps1`，完成：
   - 基于 `C:\path\to\software\pycharm\python\3.8.10\python.exe` 创建 `<repo-root>\.venv`；
   - 复用或安装 `requirements.txt` 中的核心库（`pywin32`, `pandas`, `matplotlib`, `python-docx`, `Pillow`, `opencv-python`, `numpy`, `uiautomation`, `pytesseract`, `openpyxl`, `comtypes`）并导出 `config\requirements.lock`；
   - 执行 `orchestrator\migrate_existing_assets.py`，将 `<legacy-root>\Synchro\synchro11_universal_studio` 与 `<legacy-root>\VISSIM\skills\universal-desktop-automation`、`VISSIM\scripts` 中的成熟底座以只读方式同步到 `ATSV\vendor_imported\` 并验证导入正常。

## Step 2: 运行全量离线自检套件
1. 使用 `ATSV\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v` 运行 `tests\test_atsv_offline_suite.py`。
2. 若有任何用例失败，自动定位原因、修复代码并重跑，直到 **100% PASS**。
3. 验证 `orchestrator\run_atsv_pipeline.py --mode smoke_offline` 能完整跑通 S0→S6 状态机，生成：
   - 符合白底三线表规范且 `< 4.4 MB` 的冒烟测试 `.docx` 报告；
   - 对应的 `booktabs` `.tex` 源码；
   - 时间戳归档目录 `05_archive_runs\<run_id>\run_state.json`。

## Step 3: ArcMap 10.8 (Py2.7) 跨环境实机冒烟测试
1. 调用 `adapters\arcmap_adapter\bridge_py3.py` 对 `C:\path\to\software\traffic\transCAD\file\SiouxFalls_Shapefiles` 执行只读 `inspect_workspace` 作业。
2. 校验返回 JSON 包含：所有 `.shp` 的坐标系（CRS）、要素数量、字段名长度（`<= 10` 字符合规性）以及 `U+FFFD` 文件名扫描结果。
3. 若出现编码、环境变量污染（`PYTHONPATH`/`PYTHONHOME`）或路径问题，立即修补 `bridge_py3.py` / `arcpy_worker_py27.py` 并重测至通过。

## Step 4: TransCAD 6.0 双通道（COM + GISDK）实机探测
1. 运行 `adapters\transcad_adapter\tcad_driver.py --probe`，只读检测：
   - `C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe` 能否成功编译 `adapters\transcad_adapter\macros\atsv_four_step.rsc`；
   - 64 位 Python 3.8.10 调用 `TransCAD.AutomationServer` (LocalServer32) 的实际连通性（注意：若触发弹窗，由 `core\desktop_guard.py` 后台看门狗自动记录并安全退出 `tcw.exe`；若 64 位 COM 返回 `REGDB_E_CLASSNOTREG` 或位宽错误，自动将 `config\env_paths.json` 中 `transcad_preferred_channel` 切换为 `"gisdk_cli"` 并验证 CLI 通道可用）。

## Step 5: MCP 服务握手验证与配置就绪检查
1. 启动 `mcp\atsv_mcp_server.py` 执行标准 JSON-RPC 2.0 `initialize` + `tools/list` 冒烟测试，确认 12 个原子工具全部正常注册。
2. 检查 `mcp\trae_mcp_snippet.json` 中的路径与 `ATSV\.venv\Scripts\python.exe` 完全一致（不要擅自覆盖我全局 `mcp.json` 中的其他凭据，只输出合并说明即可）。

## Step 6: 输出最终一镜到底验收报告
全部完成后，向我输出一份结构化验收报告，包含：
1. **分步完成状态表**（Step 1 ~ Step 5 的状态、耗时、关键输出路径）；
2. **自动发现并解决的问题清单**（如修复了哪些导入、编码或 TransCAD 通道回退）；
3. **ArcMap 10.8 (SiouxFalls) 与 TransCAD 6.0 实测 JSON 摘要**；
4. **当前已就绪的课程设计一键运行命令**（如 `run_atsv_pipeline.py --manifest projects\<name>\project_manifest.json --mode full`）。
```
