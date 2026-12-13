请按以下四阶段在 `<repo-root>` 中**全程无人值守**落实 ATSV v1.39（用户正在睡午觉，全程不得暂停等待人工确认，严禁修改用户本次课设作业文件及 `v1.05~v1.38` 受保护文件）：

### 阶段一：零覆盖合入与全量回归
1. 将 `ATSV_v139_ZeroDrift_Endurance_And_NapSoak_Kit.zip` 解压至暂存目录，按零覆盖方式合入新增文件（同名 `__init__.py` 保留仓库原版）。
2. 运行 `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_atsv_v139_*.py" -v`（预期 **8/8 OK**）及全量回归 `-m unittest discover -s tests`（预期 **373 + 8 = 381/381 OK**）。
3. 运行 `scan_py38_v137('.', '_v139')` 与 `scan_shell_ascii_v137('.', exclude_prefixes=['output'])`，确认 0 违规。

### 阶段二：I-02 / I-03 定点清零复验 + 六用户 × 四软件（24 遍）手工破坏性 UAT
1. 用历史作业夹具在隔离沙箱内逐条验证：
   - **I-02a**：20/100/500 层嵌套半角/全角括号 `match_corridors_v139` 全部 `ok=True`；
   - **I-02b**：4 线程 × 32 轮并发写同一 UTDF 目录 `mixed_rounds=0, error_rounds=0`；
   - **I-03**：连续写 200 个独立目录后 `gc.collect()`，`get_active_lock_count_v139() == 0`；
   - 模拟 **6 名用户各自独立操作完四款软件（6 × 4 = 24 遍）** 并尝试新一轮破坏性攻击（不碰本次课设）。

### 阶段三：启动真正 2 小时（120 分钟）无人值守后台午觉长时压测
1. 先对本次课设目录做只读基线 SHA-256 快照（存 `output\_v139_coursework_baseline.json`）。
2. 执行后台分离启动（`--cycles 0 --max-minutes 120`，只用历史作业夹具、零触碰本次课设）：
```bash
.venv\Scripts\python.exe chaos\endurance_daemon_v139.py --detach --max-minutes 120 --cycles 0 --sleep-s 3 --sandbox-dir output\_v139_nap_soak_sandbox --checkpoint-jsonl output\_v139_nap_soak.jsonl --status-json output\_v139_nap_soak_status.json --pid-file output\_v139_soak.pid --stop-file output\_v139_soak.stop --log-file output\_v139_nap_soak.log
```
3. 等待 12 秒确认 `output\_v139_nap_soak_status.json` 中 `state == "running"`、`total_cycles >= 1`、`failed_cycles == 0`、`max_active_utdf_locks == 0` 后，**切勿终止后台进程**，直接汇报起跑状态与 2 小时后运行 `python scripts\atsv_v139_soak_summary.py` 的汇总命令。
