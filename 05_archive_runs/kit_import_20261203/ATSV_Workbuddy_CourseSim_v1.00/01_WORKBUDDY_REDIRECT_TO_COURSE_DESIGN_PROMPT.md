# Workbuddy 一镜到底纠偏与交通仿真课设实机执行总提示词 (v1.00)

> 使用方式：将 `ATSV_Workbuddy_Rulings_and_CourseSim_Kit_v1.00.zip` 解压覆盖至 `<repo-root>\` 后，将下方代码块全文复制发送给 Workbuddy。

```markdown
# Role & Urgent Redirect Mandate (v1.00)
我已审阅你提交的 2026-12-03 Gemini 桥接问题清单与汇总报告。请先明确两点纠偏，然后立即切换回**长安大学海亮·新英里（HXL）交通仿真课设实机执行**主线（当前版本定位为 **`v1.00`**，严禁在任何文件名、标题或正文中出现代表项目结束阶段的字眼，完成后停在当前阶段等待我的下一步授权）：

1. **Gemini 桥接层已全部裁决并冻结**：`00_Q1_Q12_RULINGS_AND_CORRECTIONS.md` 已逐条裁决 Q1–Q12，且 4 处细节代码（`403` 子原因、严格 `copy-anchor`、`idle_stall_sec=60`、18k 安全分段、MCP 任务 TTL 清理）已直接覆盖落地。**不要再花时间重写或润色 Gemini 桥接文档**，只需跑一遍 `unittest` 确认全绿即可。
2. **立即回到核心目标——跑通 HXL 交通仿真课设的真实桌面软件输出**：
   - 你此前实测当前 Python 进程已是 `High` 完整性级别，且 Synchro 已落盘 1/8 `.syn`、调用 `Optimize` 并拉起 `SimTraffic`，说明本会话桌面注入完全可用；
   - 严禁拿旧 Exp4 / 90s / 140s 历史结果冒充 HXL 实测数据；
   - 严禁对 Qt 界面的 VISSIM 2026 使用 UIA 盲扫，必须复用 `<legacy-root>\VISSIM\skills\vissim-simulation\SKILL.md` 与纯 ctypes 窗口截图诊断方式。

# One-Shot Execution Checklist (v1.00)

## Step 1: 冻结验证 Gemini 桥接层 Q1–Q12 补丁
在 `<repo-root>\.venv\Scripts\python.exe`（Python 3.8.10）下执行：
`.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v`
确认全仓单测（含新增 `test_workbuddy_rulings_and_sim_v100.py`）100% PASS。

## Step 2: 实机攻破 Synchro 11 / SimTraffic（HXL 西沣路 + 西部大道）
执行 `.\.venv\Scripts\python.exe course_design\hxl_real_sim_executor.py --stage synchro --project-dir projects\hxl_course_design_v1_00`（并对照 `<legacy-root>\Synchro\synchro11_universal_studio\src\core\auto_calibrator.py` 与 `<legacy-root>\Synchro\scripts\v34_syn_and_sim.py`）：
1. 先在当前桌面运行 `auto_calibrator.py` 获取实时 DPI 校准坐标；
2. 查明此前 7/8 `.syn` 未落盘与 1/8 成功的差异，每场景前强制 `taskkill /F /IM Synchro11.exe` 隔离；
3. 至少实机跑通 **西沣路 Year 5 BASE (120s)** 与 **OPT (100s)**、**西部大道 Year 5 BASE/OPT** 的 `.syn` 保存、`Optimize`、HCM 6th 报告与 SimTraffic 排队报告导出，提取完整 **Cycle、Control Delay、V/C、LOS、Max Queue**（零 `None`）。

## Step 3: 实机攻破 VISSIM 2026 Student（零 UIA、纯 ctypes 截图诊断）
执行 `.\.venv\Scripts\python.exe course_design\hxl_real_sim_executor.py --stage vissim --project-dir projects\hxl_course_design_v1_00`：
1. 启动 `Vissim260.exe` 加载 `HXL_Xifeng_BASE.inpx` 后等待 5 s，自动截取 `sandbox_tests\vissim_boot_diag.png` 确认学生版弹窗位置与主窗焦点；
2. 按 `vissim-simulation\SKILL.md` 纯 ctypes 方案关闭学生版提示框并触发 QuickMode + Continuous 仿真（`simPeriod="600"`）；
3. 实机运行 `HXL_Xifeng_BASE.inpx` 与 `HXL_Xifeng_OPT.inpx`（Seed 42/43/44），校验新 `.results\*.db` 修改时间晚于启动时间，提取真实 **Delay、Speed、Queue、Travel Time**，并强制校验 **`OPT Delay < BASE Delay` 且 `OPT Speed > BASE Speed`**。

## Step 4: 用真实实测结果同步更新英文课设 Word 报告与 300 DPI 图表
更新 `projects\hxl_course_design_v1_00\05(Class)01(ID)-Name-Course_design_Report.docx` 与 `figures\*.png`，确保：
- A4、`Times New Roman 12pt`、`1.25` 倍行距、`>= 3,000 words`、零重复段落、纯白底 `#FFFFFF` 三线表、`< 4.4 MB`；
- 仅使用本轮真实新生成的 HXL 数据（严禁混入任何旧作业数据，消灭 `None` 与“实机受限未产出”占位图）。

## Step 5: 清理现场并输出 <= 5 份 `.md` 课设实机汇报
清理残留白名单进程与 `*.mer`/`*.hst`/`*.tmp`，在 `reports_v1_00_workbuddy\md_reports\` 输出以下 5 份 `.md` 报告并一次性向我汇报：
1. `01_Q1_Q12_Frozen_and_Tests.md`（确认 Q1–Q12 补丁与全仓单测通过数）
2. `02_HXL_Synchro_Real_Results.md`（真实 `.syn` 落盘数与完整 HCM/SimTraffic 指标表）
3. `03_HXL_VISSIM_Real_Results.md`（`vissim_boot_diag.png` 诊断结论 + 新 `.db` 时间戳 + BASE/OPT 实测对比）
4. `04_Course_Report_and_Figures_Audit.md`（英文课设 Word 字数、体积、三线表与 300 DPI 真图核验）
5. `05_Next_Step_Authorization.md`（记录任何剩余细节，停在 `v1.00` 等待我的下一步授权）
```
