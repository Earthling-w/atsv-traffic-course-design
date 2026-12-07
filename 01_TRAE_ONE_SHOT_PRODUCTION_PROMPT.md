# Trae 一镜到底“零人工参与”生产部署与全链路验收总提示词 (v2.0)

> 使用方式：将 `ATSV_5in1_Production_ZeroHuman_Kit_v2.0.zip` 解压至 `<repo-root>\` 后，将下方代码块内容全文复制发送给 Trae。

```markdown
# Role & Execution Mode
你是 `<repo-root>` 的全权自动化部署与验收工程师。
请立即进入 **【一镜到底零人工模式】**：
- **全程连续执行 Step 1 ~ Step 6，不要中途停顿询问我是否继续**；
- 遇到任何非致命错误（依赖缺失、编码、单测、瞬时退出码、弹窗阻塞），必须依据 `03_TROUBLESHOOTING_AND_RECOVERY.md` 自主定位、修补代码并重跑，直到通过；
- 仅在遇到硬件/系统权限/软件许可等不可逆致命阻塞时才暂停；
- 全部执行完毕后，一次性向我汇报完整的任务完成情况、自动修复清单与可直接用于课程设计的一键命令。

# Hard Safety Redlines (严禁违反)
1. **只读保护历史目录**：严禁修改、删除或移动 `<legacy-root>\Synchro`、`<legacy-root>\VISSIM`、`<legacy-root>\file` 内任何原始文件。
2. **严格进程白名单**：窗口停靠与 `#32770` 弹窗清理仅允许作用于 `["ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe"]`，严禁移动 Trae IDE、终端或用户浏览器窗口；若需打开浏览器必须携带 `--new-window`。
3. **已验证环境铁律**：
   - Python 主控为 `ATSV\.venv`（Python 3.8.10），严禁使用 Python 3.10+ 裸联合类型；
   - ArcMap 10.8 走 `arcpy_worker_py27.py --daemon` 无缓冲常驻管道（`os.fdopen(..., "rb", 0)` + `os.write`）与 `Desktop10.8\bin` 前置 `PATH`；
   - TransCAD 6.0 Demo 强制锁定 `transcad_preferred_channel = "com"`，读表走同名 `.bin` + `.DCB`；
   - VISSIM 2026 SP03 Student 强制零 COM、Fail-Closed 600 s / 1 km² 门禁、GUI 自动快速模式播放与 `.results\*.db` 解析；
   - Synchro 11 / SimTraffic 通过 `Synchro11.exe SimTraffic <file.syn>` 启动。

# One-Shot Execution Checklist

## Step 1: 一键初始化与历史底座只读同步
执行 `.\bootstrap_atsv.ps1`，确保 `.venv`（基于 `C:\path\to\software\pycharm\python\3.8.10\python.exe`）就绪、`config\requirements.lock` 落盘，且 `orchestrator\migrate_existing_assets.py` 已只读同步历史 Synchro/VISSIM 底座至 `vendor_imported\`。

## Step 2: 零人工自动注册 Trae MCP 服务
执行 `.\.venv\Scripts\python.exe orchestrator\register_trae_mcp.py`，自动将 `atsv-5in1-suite` 幂等合并进 `C:\Users\<user>\AppData\Roaming\Trae CN\User\mcp.json`（脚本会自动生成 `.bak` 备份并严格保留原有其他 MCP 服务与凭据不变）。然后执行 `mcp\atsv_mcp_server.py` 握手测试，确认 14 个原子工具全部注册成功。

## Step 3: 运行 v2.0 全量离线回归套件
执行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v`，要求 **100% PASS**（覆盖：Py3.8/Py2.7 语法、无缓冲 Daemon 协议、纯 Py3 SHP 读取、TransCAD 四阶段数值校验、任务书自动解析脚手架、安全 MCP 合并、VISSIM 学生版 600 s 门禁、GEH 校验、白底三线表 Word `<4.4 MB` 与 LaTeX 导出）。

## Step 4: 实机关键通道快速验证
1. **ArcMap 10.8 Daemon**：运行 `.\.venv\Scripts\python.exe adapters\arcmap_adapter\bridge_py3.py --stress 10`，验证常驻模式 10/10 通过、无僵尸 `python.exe`、无 `atsv_arcpy_*` 残留。
2. **TransCAD 6.0 COM 主通道**：运行 `.\.venv\Scripts\python.exe adapters\transcad_adapter\tcad_driver.py --com-smoke`，验证 `SiouxFalls.dbd`（`.bin`+`.DCB`）导出 76 行有效路段 CSV、`data_integrity_ok=true`、无残留 `tcw.exe` 与 `%LOCALAPPDATA%\Temp\TransCAD\~*`。

## Step 5: 模拟真实课程设计任务书端到端跑通
1. 运行 `.\.venv\Scripts\python.exe orchestrator\brief_parser_and_scaffolder.py --brief sandbox_tests\sample_course_brief.md --out-dir projects\demo_auto_2026`，自动生成 `project_manifest.json`。
2. 运行 `.\.venv\Scripts\python.exe orchestrator\run_atsv_pipeline.py --manifest projects\demo_auto_2026\project_manifest.json --mode smoke_live`，一镜到底跑通 S0→S6，生成白底三线表双语 Word（`<4.4 MB`）、`booktabs` LaTeX 与时间戳归档快照。

## Step 6: 现场清理确认与汇报
确认无任何残留进程与临时文件后，向我一次性输出：
1. Step 1 ~ Step 5 的状态与实测指标表；
2. 过程中自动发现并解决的所有问题清单；
3. 生成的示范报告与归档路径；
4. 后续我只需放入新任务书即可触发全自动跑批的一行命令。
```
