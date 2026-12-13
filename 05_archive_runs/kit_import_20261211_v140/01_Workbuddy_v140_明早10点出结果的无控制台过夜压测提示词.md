请按以下三阶段在 `<repo-root>` 中**全程无人值守**落实 ATSV v1.40，并确保**明天早上 10:00 前自动收尾并产出完整结果报告**（用户正在睡觉，全程不得等待人工确认，严禁修改用户本次课设作业文件及 `v1.05~v1.39` 受保护文件）：

### 阶段一：零覆盖合入与全量回归
1. 将 `ATSV_v140_10AM_Deadline_Soak_And_12Probe_Chaos_Kit.zip` 解压至暂存目录，按零覆盖方式合入新增文件（同名 `__init__.py` 保留仓库原版）。
2. 运行 `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_atsv_v140_*.py" -v`（预期 **8/8 OK**）及全量回归 `-m unittest discover -s tests`（预期 **381 + 8 = 389/389 OK**）。
3. 运行 `scan_py38_v137('.', '_v140')` 与 `scan_shell_ascii_v137('.', exclude_prefixes=['output'])`，确认 0 违规。

### 阶段二：六用户 × 四软件（24 遍）独立压测预检
在隔离沙箱内使用 `LEGACY_HW01..06` 历史作业夹具验证 6 名用户各独立跑通四款软件（6 × 4 = 24 遍）并覆盖全部 12 类随机混沌探针，确保 0 失败、0 锁泄漏、0 触碰本次课设。

### 阶段三：启动无控制台后台过夜压测（09:50 准时收尾，10:00 可直接看结果）
1. **务必使用无控制台解释器（`.venv\Scripts\pythonw.exe`，若在受限工具环境请用 Windows 计划任务注册当前登录会话执行 `pythonw.exe`，避免 `0xC000013A` 控制台关闭中断或子进程被回收）**，运行：
```bash
.venv\Scripts\pythonw.exe chaos\deadline_overnight_daemon_v140.py --stop-at 09:50 --cycles 0 --sleep-s 3 --check-coursework --sandbox-dir output\_v140_10am_soak_sandbox --checkpoint-jsonl output\_v140_10am_soak.jsonl --status-json output\_v140_10am_soak_status.json --report-md output\ATSV_v140_10AM_Morning_Report.md --pid-file output\_v140_soak.pid --stop-file output\_v140_soak.stop --log-file output\_v140_10am_soak.log
```
2. 等待约 15 秒，确认 `output\_v140_10am_soak_status.json` 中 `state == "running"`、`total_cycles >= 1`、`core_failed_cycles == 0`、`chaos_failed == 0`、`target_deadline_local` 指向 `09:50:00`。
3. **切勿终止后台进程**，直接汇报合入结果、`389/389` 回归结果、后台任务运行状态与明早 10:00 查看成品的路径（`output\ATSV_v140_10AM_Morning_Report.md` 与 `output\_v140_10am_soak_status.json`）。
