请按以下四阶段在 `<repo-root>` 中落实 **ATSV v1.43（指导教师丙 13.4% 订正 + TransCAD 路网多次重构选优 + 指导教师丁第三周 10 图框 CAD/300DPI 图纸与 VISSIM 提交包）**。全程严格零覆盖 `v1.05~v1.42` 受保护文件：

### 阶段一：零覆盖合入与 8 项单元测试验收
1. 将本压缩包归档至 `05_archive_runs/kit_import_20261217_v143/`，并将新增代码零覆盖合入仓库根目录（0 同名冲突）。
2. 运行 v1.43 定点单元测试（8/8 必过）：
   `<repo-root>\.venv\Scripts\python.exe -m unittest tests.test_atsv_v143_cal_reconstruct_and_week3 -v`

### 阶段二：落实指导教师丙第二周订正（Metro = 13.4%）与 TransCAD 路网多次重构选优
1. 在仓库第二周 TransCAD 参数与 OD 预测脚本中，将未来年 Metro 出行比例由 `21.2%` 订正为 **`13.4%`**（验证全方式合计 `= 100.0%`），并重新生成未来年机动化 OD 矩阵。
2. 对第二周真实路网调用 `adapters/transcad_adapter/transcad_network_reconstructor_v143.py` 执行至少 4 轮重构（`R0`~`R3`）与六维真实度评分对比，输出 `output/ATSV_v143_TransCAD_MultiReconstruct_Comparison.md`；选用得分最高的重构路网重新在 TransCAD 6.0 中跑通分配，并导出更新后的路段 V/C 与 LoS 排序表。

### 阶段三：推进指导教师丁第三周全部交付物（严格对标 PPT 第 5 页 + 录音要点）
1. 依据阶段二更新后的 TransCAD LoS 排序，锁定 **5 处最差机动车设施**（必含 **F01 地下停车场出入口**，其余 4 处优先选 **西风路主路段 + 上下游交叉口 + 次最差交叉口**，避开慢行/公交建模陷阱）。
2. 在 VISSIM 2026 Student 中分别跑通 **改善前（Before）** 与 **改善后（After）** 至少 2 个场景（使用现状配时即可，严格遵守 600s 学生版限制与同源 SQLite 提取），调用 `package_vissim_submission_zip` 打包 `0662-DemoStudent-VISSIM.zip`（**自动拦截并排除所有 `*.mer` 文件**）。
3. 运行 `scripts/week3_cad_and_submission_v143.py` 生成 5 处设施改善前后的 **10 张带国标图框 `.dxf` CAD 原始图纸**与 **10 张 `300 DPI` 高清图片**；如本机已安装 AutoCAD，使用生成的 `batch_dxf_to_dwg.scr` 一键转为 10 张 `.dwg` 原图并按真实几何尺寸精修，打包为 `0662-DemoStudent-Drawings.zip`。
4. 更新第三周报告 `.docx`，确保完整覆盖：(a) 基于指导教师丙 13.4% 订正后 LoS 的选点依据；(b) 10 张改善前后对比图与设计阐释；(c) 改善前后延误、排队长度、行程时间、LoS 的量化对比表与图表。

### 阶段四：真实数据校验与回归护栏
1. 执行全量回归与 Py3.8 / ASCII / 用词红线校验，如实汇报每项交付物的校验结果与发现的任何流程问题。
