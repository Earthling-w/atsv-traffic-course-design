请按以下三阶段**全程无人值守**执行 ATSV v1.37 增量合入、Q-01–Q-04 清零复验与**基于历史作业夹具的长时间六用户 × 四软件破坏性压测**（用户正在休息，全程不得暂停等待人工确认、不得弹出交互窗口、严禁读写用户本次课设作业文件与 `v1.05~v1.36` 受保护文件）：

### 铁律（本次专项要求）
1. **严禁触碰本次作业**：所有压测、仿真、UTDF 写入与报告生成测试，**严禁**读写 `0662-DemoStudent-VISSIM-Report*`、`0662-DemoStudent-Synchro-Week4-Report*`、`verified_data/`、`05_archive_runs/`、`knowledge/` 等本次课设文件；测试数据仅允许使用用户以前的旧作业只读副本或包内 `LEGACY_HW01..03` 历史作业夹具，且全部运行在隔离沙箱 `output\_v137_overnight_soak_sandbox\` 内。
2. **全程无人值守长时运行**：零交互、零 GUI 阻塞、每轮自动将结果追加至 `output\_v137_soak_progress.jsonl` 并在每轮结束后清理临时工作目录，防止磁盘撑爆。

### 阶段一：纯增量落盘与三重门禁
1. 对 `<repo-root>` 做前置 SHA-256 快照。
2. 将 `ATSV_v137_OvernightSoak_And_ConcurrencySafe_Kit.zip` 内全部新增 `*_v137*` 文件、`presets/manifest_v137.json`、`tests/test_atsv_v137_soak_and_concurrency.py`、`init_git_v137.cmd`、`start_overnight_soak_v137.cmd` 按零覆盖方式合入（同名 `__init__.py` 保留仓库原版）。
3. 使用 `.venv\Scripts\python.exe` 运行：
   - `-m unittest discover -s tests -p "test_atsv_v137_*.py" -v`（预期 **10/10 OK**）
   - `-m unittest discover -s tests`（预期全量回归 **357 + 10 = 367/367 OK**）
   - `scan_py38_v137('.', '_v137')` 与 `scan_shell_ascii_v137('.', exclude_prefixes=['output/_v137_overnight_soak_sandbox'])`（确认 0 违规且非空扫描，并做空目录反证）。

### 阶段二：Q-01–Q-04 与当前作业隔离门禁逐条复验
编写 `scripts/atsv_q04_reverify_v137.py`（命名含 `_v137`），逐条实测验证：
- **Q-01（S1）**：向只读同名目标同步图件返回 `ATSV-ARC-TARGET-READONLY` 且 `rolled_back=True`，零裸 `PermissionError`；
- **Q-02（S2）**：`NaN`/`Inf`/`1e308` 在 TransCAD 与 VISSIM 全部返回 `ATSV-*-NONFINITE*`，MCP 输出严格合法 JSON（无 `NaN`/`Infinity` 字面量）；
- **Q-03（S2）**：4 线程 × 24 轮并发写同一 UTDF 目标目录，跨线程混写轮次必须为 **0/24**；
- **Q-04（S3）**：默认输出 `utf-8-sig`（带 BOM），返回体含 `encoding='utf-8-sig'` 与 `has_bom=True`，中文列名解码无乱码；
- **当前作业隔离门禁**：尝试将输出指向 `verified_data/` 或 `0662-DemoStudent-*` 时，ArcGIS 与 Synchro 均返回 `ATSV-*-PROTECTED-COURSEWORK-PATH` 并 0 字节写入。

### 阶段三：无人值守长时多轮六用户 × 四软件（至少 6 轮 × 24 遍 = 144 遍起）破坏性压测
1. 先运行长时无人值守压测引擎（使用历史作业夹具，在独立沙箱中运行）：
   ```bash
   .venv\Scripts\python.exe chaos\overnight_soak_6user_v137.py --cycles 12 --max-minutes 45 --sandbox-dir output\_v137_overnight_soak_sandbox --checkpoint-jsonl output\_v137_soak_progress.jsonl --summary-json output\_v137_overnight_soak_summary.json --sleep-s 1
   ```
   （确保至少完成 6 名用户各自跑通四款软件 6 遍以上，即 ≥ 144 遍完整流程，每轮自动落盘检查点并清理临时目录。）
2. 编写并运行 `scripts/atsv_six_persona_manual_uat_v137.py`：在隔离沙箱内用历史作业夹具模拟 6 名用户各独立跑通四款软件，叠加新一轮破坏性攻击（多进程同时写 UTDF 锁竞争、磁盘只读目录、极大/极小负浮点、嵌套 20 层括号、超长单段 DOCX、损坏双份清单同时存在等），如发现新边角缺陷统一编号 `R-01..` 仅记录不改套件文件。
3. 执行后置全仓 SHA-256 指纹核验（含单跑 v1.37 专项归因验证，确认用户本次作业文件 0 字节改动）。
4. 输出 `output/GEMINI反馈落实说明_v137.md`、`output/ATSV_v137_Overnight_6User_UAT_Report.md`、`output/v137_q04_reverify.json`、`output/v137_6user_manual_findings.json`、`output/_v137_overnight_soak_summary.json`、`output/_v137_soak_progress.jsonl`。
