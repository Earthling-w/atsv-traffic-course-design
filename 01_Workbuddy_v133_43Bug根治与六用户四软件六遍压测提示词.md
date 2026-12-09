# Workbuddy / TRAE — ATSV v1.33 根治部署与六用户 × 四软件六遍破坏性实战提示词

请按**纯增量、零覆盖 `v1.05~v1.32` 受保护文件**的原则执行以下三阶段任务，**必须完成全部 6 个模拟用户各自独立走完 ArcGIS 10.8 / TransCAD 6.0 / VISSIM 2026 / Synchro 11 四个软件（共 6 遍 × 4 软件 = 24 遍全流程）后方可结束**：

## 阶段一：v1.33 纯增量落盘与门禁验证
1. 合入全部 `*_v133*.py`、`presets/manifest_v133.json`、`tests/test_atsv_v133_43bug_fixes_and_6user_uat.py` 与 `init_git_v133.cmd`。
2. 直接运行 `cmd /c init_git_v133.cmd`（验证已自动命中 `.venv\Scripts\python.exe`，解决 S2-07）以及 `.venv\Scripts\python.exe -m unittest discover -s tests`，确认全量回归绿灯。
3. 运行 `scan_py38_non_vacuous_v133(Path('.'), suffix_filter='_v133')` 与 `scan_cmd_ascii_non_vacuous_v133(Path('.'))`，确认 **0 违规且非空扫描**。

## 阶段二：对 v1.32 查出的 43 项 Bug 做逐项复验消杀
- 将 `v132_redteam_probes.py` 中的全部 S0/S1/S2 探针对照 `v1.33` 新模块逐条复测，记录每一条是从 `BUG_CONFIRMED` 变为 `FIXED`，还是仍有残留边界。

## 阶段三：模拟 6 个独立用户各自跑通四软件全流程（6 遍 × 4 软件 = 24 遍）
1. 在运行前使用 `snapshot_directory_hashes(Path('.'))` 对真实仓库打前置指纹（严禁任何测试污染真实仓库与 `knowledge/pending_lessons.json`）。
2. 先运行自动六角色模拟器：`.venv\Scripts\python.exe chaos\six_persona_uat_v133.py`，并将结果渲染至 `output/ATSV_v133_6User_4Software_UAT_Report.md`。
3. 再以**真实用户视角**补充自由破坏探索，分别扮演 6 个不同习惯的用户（① 规范学生、② 粗心新手、③ 跨目录中断恢复者、④ 恶意输入攻击者、⑤ 反复重跑覆盖者、⑥ 四软件闭环高阶用户），每人完整走通一遍 **ArcGIS → TransCAD → VISSIM → Synchro → DOCX 交付 + MCP**，把新试出的任何真 Bug、卡点或静默错误全部按 S0~S3 写入 `output/GEMINI反馈落实说明_v133.md`。
4. 跑完后打后置 SHA-256 指纹，确认真实仓库 0 字节污染。
