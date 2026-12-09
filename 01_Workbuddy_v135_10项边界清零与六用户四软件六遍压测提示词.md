# Workbuddy / TRAE — ATSV v1.35 10 项边界清零与六用户 × 四软件六遍验收提示词

请按**纯增量、零覆盖 `v1.05~v1.34` 受保护文件**的原则执行以下三阶段，**必须完成全部 6 个模拟用户各自独立走完 ArcGIS 10.8 / TransCAD 6.0 / VISSIM 2026 / Synchro 11 四个软件（共 6 遍 × 4 软件 = 24 遍全流程）后方可结束**：

1. **阶段一：纯增量落盘与三重门禁**：
   - 合入全部 `*_v135*.py`、`presets/manifest_v135.json`、`tests/test_atsv_v135_precision_and_6user.py` 与 `init_git_v135.cmd`。
   - 运行 `.venv\Scripts\python.exe -m unittest discover -s tests` 确认全量单测全绿（预期 339 + 8 = **347/347**），确认 `scan_py38_v135` 与 `scan_shell_ascii_v135` 0 违规且非空扫描。
2. **阶段二：10 项 v1.34 缺陷（N-01~N-11）+ 7 项 PARTIAL 逐条消杀复验**：
   - 重点复验 **N-03**（`NUMPAGES`+字面 `PAGE` 必须被拦）、**N-02/N-08**（`pub/` 内 `week3_report.docx` 与 `handnote.txt` 在重跑后必须完好保留且陈旧黑帧被清）、**N-05**（4 例错类型参数均回 `-32602` 零裸异常）、**N-01/04/06/07/11** 与 **S1-20/S1-21/S3-12**。
3. **阶段三：六用户 × 四软件（24 遍）自动 + 手工自由破坏性压测**：
   - 先打前置全仓 SHA-256 指纹；
   - 运行 `.venv\Scripts\python.exe chaos\six_persona_uat_v135.py` 确认 6/6 用户、24/24 软件流程 PASS；
   - 再以 6 个不同用户角色手工走满 24 遍四软件全链路并继续探查是否存在新的边角缺陷，将结果汇总至 `output/GEMINI反馈落实说明_v135.md` 与 `output/ATSV_v135_6User_4Software_UAT_Report.md`，附后置指纹核验。
