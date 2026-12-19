请按以下三阶段在 `<repo-root>` 中落实 **ATSV v1.44（真实前台拉起四软件 + 桌面截图实证 + R2 拓扑自愈与报告细节修正）**。本轮**严禁仅用后台脚本替代或复用旧结果充数**，必须真实前台拉起软件并留存非空白桌面截图实证：

### 阶段一：零覆盖合入与 6 项单元测试
1. 归档至 `05_archive_runs/kit_import_20261217_v144/`，零覆盖合入新增文件。
2. 运行定点单测（6/6 必过）：
   `<repo-root>\.venv\Scripts\python.exe -m unittest tests.test_atsv_v144_gui_proof_and_r2_heal -v`

### 阶段二：真实前台拉起四款软件并生成桌面截图实证（硬门禁 `PROOF_PASS`）
1. 在当前交互式桌面运行真实前台实证器（每款软件在前台停留 6 秒、自动截取非空白桌面 PNG 实证图并记录 PID/HWND/窗口标题）：
   `<repo-root>\.venv\Scripts\python.exe chaos\real_gui_visual_proof_v144.py --output-dir output\v144_gui_proof --vissim-before <Before.inpx真实路径> --vissim-after <After.inpx真实路径> --hold-seconds 6`
2. 核验 `output\v144_gui_proof\ATSV_v144_RealGUI_Proof_Report.md` 必须输出 **`PROOF_PASS`**，且 `proof_01_ArcMap.png`、`proof_02_TransCAD.png`、`proof_03_VISSIM_Before.png`、`proof_04_VISSIM_After.png`、`proof_05_Synchro11.png` 全部为非空白高清截图，交付给用户目视核验。
3. 如你希望用户亲自在屏幕前看到软件逐个弹出，也请提示用户直接双击 `<repo-root>\RUN_ATSV_v144_REAL_GUI_PROOF.cmd`。

### 阶段三：修复 v1.43 验收报告中暴露的 3 项细节问题
1. **R2 路网拓扑自愈**：在 `scripts/week2_cal134_reconstruct_and_assign_v143.py` 的 R2 节点吸附后调用 `heal_post_snap_topology()`，清除 v1.43 产生的 `52` 处未打断交叉与 `15` 条近零长路段，重新输出重构对比表。
2. **第三周报告细节修正**：
   - 封面指导教师补充 **Instructor Four (指导教师丁)**；
   - 使用 `order_week3_drawings_before_then_after()` 将 10 张图纸按「先 Before、后 After」顺序排版（修正 v1.43 报告中 After 排在 Before 前面的问题）。
