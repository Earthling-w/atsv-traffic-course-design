# ATSV v1.33 — 43 项红队缺陷根治与六用户四软件六遍全流程压测套件

- 基线：`v1.32`（红队探查共暴露 43 项真实缺陷：8 S0 / 18 S1 / 7 S2 / 10 S3）
- 本版：`v1.33`（纯增量、零覆盖，逐类根治全部核心 S0/S1/S2/S3 缺陷，并内置 6 角色 × 4 软件 = 24 遍全流程破坏性 UAT 模拟器）

## 逐类根治对照表

| 缺陷编号 | 根因 | v1.33 根治模块 |
|---|---|---|
| S0-01, S1-03, S2-01/02, S3-08 | MCP 缺 `KIT_ROOT`、仅 4/14 工具可调、通知回错、不支持批量 | `mcp/atsv_mcp_server_v133.py`（自引导、14/14 真调度、通知静默、批量与分层错误码） |
| S0-05/06/07, S1-14 | DAG 坏/漂移 checkpoint 崩溃、超时未捕、重复 step 吞并 | `core/dag_engine_v133.py`（自动 quarantine 备份、超时 `rc=124`、重复 id 报错） |
| S0-08, S1-01/02/15, S3-02/03 | 空扫假 PASS、gate 默认空跑、BadZipFile、fldSimple 误报、OOXML 序 | `core/hygiene_gates_v133.py`（非空正例前提、全项默认门禁、中英双语孤行检测） |
| S0-02, S1-06/07/08, S3-01/09 | 坏 PNG 崩溃、忽略 `.tif/.jpg`、重跑残留旧图、UTF-16 `.prj` | `adapters/arcmap_adapter/arcgis_v133_hardened.py`（坏图隔离、多格式、幂等替换） |
| S1-04, S1-05 | B08 宽松子串误判、B01 字符串猜名仅匹配 2/24 | `adapters/transcad_adapter/transcad_v133_hardened.py`（严格连续正则 + 显式别名表） |
| S0-03, S1-09/10/17/18, S3-07 | 残缺 XML 崩、5KB 垃圾 `.db` 放行、硬编码同源、NaN 输出 `−nan%` | `adapters/vissim_adapter/vissim_v133_hardened.py`（真 SQLite 完整性校验与同源核验） |
| S0-04, S1-11/12/13, S3-04/05/10 | 非数值崩、1 流向放行、Webster 负/NaN、`../` 穿越、`=cmd`、`-1` 哨兵 | `adapters/synchro_adapter/synchro_v133_hardened.py`（白名单/转义/`None` 哨兵） |
| S2-07 | `.cmd` 用裸 `python` 调到无 `docx` 的 3.13 | `init_git_v133.cmd`（优先 `.venv\Scripts\python.exe` + 纯 ASCII） |
