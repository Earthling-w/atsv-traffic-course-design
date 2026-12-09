# Workbuddy / TRAE — ATSV v1.34 零删源加固与六用户 × 四软件六遍破坏性验收提示词

请按**纯增量、零覆盖 `v1.05~v1.33` 受保护文件**的原则执行以下三阶段，**必须完成全部 6 个模拟用户各自独立走完 ArcGIS 10.8 / TransCAD 6.0 / VISSIM 2026 / Synchro 11 四个软件（共 6 遍 × 4 软件 = 24 遍全流程）后方可结束**：

1. **阶段一：纯增量落盘与三重门禁**：
   - 合入全部 `*_v134*.py`、`presets/manifest_v134.json`、`tests/test_atsv_v134_zero_dataloss_and_6user.py` 与 `init_git_v134.cmd`。
   - 运行 `.venv\Scripts\python.exe -m unittest discover -s tests` 确认全量单测全绿（预期 331 + 8 = **339/339**），并确认 `scan_py38_v134` 与 `scan_shell_ascii_v134` **0 违规且非空扫描**。
2. **阶段二：14 项 v1.33 新 Bug + S3-02/03 逐条消杀复验**：
   - 重点复测 **S0-09**（`pub_dir=工程根` 与 `pub_dir=src_dir` 均被拦截且源目录与 README 完好无损）、**S1-19/20/21**、**S2-08/09/10/11**、**S3-02/03/11~16**，记录每条真机消杀证据。
3. **阶段三：六用户 × 四软件（24 遍）自动 + 手工自由破坏性压测**：
   - 先打前置全仓 SHA-256 指纹；
   - 运行 `.venv\Scripts\python.exe chaos\six_persona_uat_v134.py` 确认 6/6 用户、24/24 软件全流程 PASS；
   - 再以 6 个不同角色手工探索新边界，每人完整走通一遍四软件 + DOCX + MCP，汇总所有新发现缺陷（或确认本层 0 新 S0/S1）写入 `output/GEMINI反馈落实说明_v134.md`，并附后置指纹核验。
