请严格按 **「先彻底返工第二周 → 硬门禁通过 → 再真实重跑第三周」** 的顺序，在 `<repo-root>` 中一次性落实 **ATSV v1.45**。严禁跳过第二周直接套旧数据写第三周，严禁只弹窗 6 秒截图就关掉软件：

### 阶段一：零覆盖合入与 8 项单元测试
1. 归档本压缩包至 `05_archive_runs/kit_import_20261217_v145/`，零覆盖合入新增文件（`v1.05~v1.44` 零改动）。
2. 运行定点单测（8/8 必过）：
   `<repo-root>\.venv\Scripts\python.exe -m unittest tests.test_atsv_v145_week2_rework_and_week3_e2e -v`

### 阶段二：第二周彻底返工（必须拿到 `WEEK2_GATE_PASS` 才允许进入第三周）
1. 调用 `adapters/transcad_adapter/week2_rework_v145.py` 对第一周 78 条真实 UTM49N 路网执行 **R0~R4 五阶段重构**：
   - R3 迭代自愈拓扑至稳定（0 未打断交叉、0 零长路段）；
   - R4 调用 `smooth_road_alignment_kinks()` 修复线形平顺（告别 `0.0` 分）并调用 `reanchor_all_centroid_connectors_to_midblock()` 清除 v1.44 残留的 **全部 7 处质心连杆违规**（`bad_connectors == 0`）；
   - 固化指导教师丙 Table 1 订正（`Metro = 13.4%`，总比例精确 `100.0%`，机动化折算 `0.156556 PCU/人次`，相对旧 `107.8%` 归一化净增 `1.078x`）。
2. 核验 `output/week2_rework_v145/week2_handoff_v145.json` 必须返回 **`WEEK2_GATE_PASS`**（综合得分 `>= 90/100`、`bad_connectors = 0`、`unsplit_crossings = 0`）。
3. 导出 `week2_transcad_nodes_r4.csv`、`week2_transcad_links_r4.csv` 与订正后的第二周三情景 OD 表及第二周更新报告（并拉起 TransCAD 6.0 前台打开核验，截图留存）。

### 阶段三：第三周真实耦合新流量 + 前台真跑 VISSIM 仿真（禁止复用旧 3600 结果）
1. 调用 `load_and_verify_week2_handoff()` 校验第二周交接令牌，再用 `couple_week2_demand_into_inpx()` 将指导教师丙 `13.4%` 订正后的 **`1.078x` 需求倍率**等比例同步写入 `Before.inpx` 与 `After.inpx`（如 `3600 -> 3880.8 veh/h`，保持等需求审计通过且 `simPeriod=600`）。
2. 调用 `launch_real_vissim_and_trigger_f5()` 真实前台最大化拉起 `Vissim260.exe`，分别加载新耦合的 `Before.inpx` 与 `After.inpx`，**实际发送 `F5` 启动仿真**（不是弹窗 6 秒就关！），等待 3 种子新鲜 `.sqlite` 结果落盘，并截取无浮窗遮挡的实跑截图。
3. 调用 `verify_fresh_vissim_sqlite()` 强制校验 **`FRESH_SIM_VERIFIED`**（所有 SQLite 文件的修改时间必须晚于本次拉起时间，且总需求不再是旧的 `3600 veh/h`）。

### 阶段四：重出无矛盾的第三周报告与提交压缩包
1. 基于 `build_ordered_drawing_plan_v145()` 确认 5 处设施（F01~F05）各自拥有独立差异化标注（修正 F03/F04/F05 共用同一段文字的问题），并严格按 **Before → After** 顺序嵌入报告。
2. 重出 `ATSV_v145_Week3_Design_Report.docx/.pdf`：
   - 封面教师包含 **Instructor Four (指导教师丁)**、**Instructor Three (指导教师丙)**、**Instructor One (指导教师甲)**；
   - 第 2 页与第 12 页全部从 `week2_handoff_v145.json` 动态读取（彻底消除前后矛盾）；
   - 第 8 页 KPI 表与图表全部绑定阶段三新跑出的 SQLite 数据。
3. 重新打包 `0662-DemoStudent-VISSIM.zip`（严禁含 `*.mer`）与 `0662-DemoStudent-Drawings.zip`（10 DXF + 10 张 300 DPI PNG + `batch_dxf_to_dwg.scr`）。
