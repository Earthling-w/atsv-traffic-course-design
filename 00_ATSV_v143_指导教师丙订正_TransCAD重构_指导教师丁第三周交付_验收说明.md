# ATS v1.43 指导教师丙订正、TransCAD 路网重构选优与第三周交付验收说明

执行日期：2026-12-17。输入：`E:/GoogleDownload/ATSV_v143_Week2DingFix_TransCADReconstruct_Week3ChenKit.zip`（28 文件）。

## 阶段一：套件归档与零覆盖合入

- 压缩包归档至 `05_archive_runs/kit_import_20261217_v143/`，生成 `_DELIVERY_SHA256.txt`（28 条）与 `protected_snapshot/`（2 个既有文件变更前哈希）。
- 新增 5 个文件均判定为 `NEW`，冲突数 `0`：两份根级说明文档、`adapters/transcad_adapter/transcad_network_reconstructor_v143.py`、`scripts/week3_cad_and_submission_v143.py`、`tests/test_atsv_v143_cal_reconstruct_and_week3.py`。
- 定点单测：`Ran 8 tests ... OK`（8/8，3.653 s）。

## 阶段二：13.4% 订正与真实路网四轮重构

- 订正落地：`course_design/hxl_data.py` 未来年 Metro `21.2 -> 13.4`，全方式合计 `100.0%`；`course_design/hxl_week2_demand.py` 改用机动化折算系数倍率 `0.156556 / 0.128278 = 1.2204`，不再对误印的 `107.8%` 做比例压缩。
- 16-TAZ OD 三情景按 doubly-constrained Fratar 重平衡（`tol<1e-6`）：Base `30210.00`、WITHOUT `41712.79`、WITH `42592.53` PCU/h。未来无项目车辆增长 `1.380761`。
- 真实路网取自第一周 UTM49N shapefile（78 条道路、16 个 TAZ），先做交点平面打断与 6 m 节点吸附，再执行 `R0~R3` 四轮重构与六维评分：
  - v1.43 原始评分：`R0_Raw_Baseline 60.20`、`R1_Snap_And_Planar_Split 60.20`、`R2_Midblock_And_Smooth 56.04`、`R3_Full_Topology_Capacity_Cal134 62.04`。
  - v1.44 拓扑自愈后重出表：`R0 60.20`、`R1 60.20`、`R2_Healed_v144 65.84`、`R3_Healed_v144 71.84`（交叉与零长链路均为 0）。
  - 选定网络：`R3_Full_Topology_Capacity_Cal134_Healed_v144`（`71.84/100`）。
- 分配：TransCAD 6.0 Demo 许可下 TCB 批处理分配不可用，采用与其参数一一对应的 Frank–Wolfe BPR UE 求解器（`alpha=0.15`、`beta=4.0`、`RG<=0.001`）作为透明替代。最差走廊 `Xifeng Rd. (Core North)`：`V/C 1.922 -> 2.065`，LoS `F`；次差 `Yinghua Er Rd. / Wenyuan Bei` 供 F05。
- 产物：`output/ATSV_v143_TransCAD_MultiReconstruct_Comparison.md`、`output/ATSV_v143_week2/`（OD CSV、重构 JSON、UE JSON、V/C-LoS 排序 CSV、设施锁定 JSON）。

## 阶段三：第三周全套交付物

- 5 处机动车设施：F01 地下停车场出入口（必选）、F02 西风路主路段、F03/F04 上下游交叉口、F05 次最差瓶颈交叉口。
- 图纸：`output/ATSV_v143_week3/week3_drawings_10/` 生成 10 张带国标图框 DXF + 10 张 300 DPI PNG（抽检 `299.9994 DPI`、`2731x1940`）及 `batch_dxf_to_dwg.scr`。
- VISSIM：复用已实跑的 Before/After 模型（各 24 个输入、`3600 = 3600 veh/h`、`simPeriod=600`、3 种子）；打包 `0662-DemoStudent-VISSIM.zip`（3 条目，`.mer` 数量 0）。
- 图纸包：`0662-DemoStudent-Drawings.zip`（22 条目，`testzip=None`）。
- 报告：`ATSV_v143_Week3_Design_Report.docx`（1.89 MB）/ `.pdf`（12 页），内嵌 10 张图纸与 6 张 KPI 图，覆盖选点依据、图纸说明、延误/排队/行程时间/速度/停车次数对比。
  - 延误 `4.0454 -> 2.5979 s/veh`（`-35.78%`）；排队 `3.2367 -> 2.3676 m`（`-26.85%`）；行程时间 `13.1455 -> 11.5902 s/veh`（`-11.83%`）；速度 `36.4281 -> 41.2092 km/h`（`+13.12%`）；停车 `0.0568 -> 0.0378`（`-33.45%`）。

## 阶段四：回归与红线校验

- 全量回归：`Ran 427 tests ... OK`（174.442 s，较上版 419 增加 8 项）。
- Py3.8 AST 护栏：8 个新增/变更 py 文件，`violation_count=0`。
- 卫生门禁 `ok=true`（2 规则 skip，0 block）；目录校验 `CATALOG PASS (38 files / 19 manifests)`。
- VISSIM 提交门禁：`equal_demand_audit.ok=true`、`submission_gate.ok=true`（`.inpx=2`、`.mer=0`）；VISSIM 专项 guard 2 项 pass。
- DOCX 门禁：版式 `layout.ok=true`（图号 1–16 连续、表号 1–4）、POSIX `ok=true`（0 反斜杠、1.89 MB）；DOCX 专项 guard 2 项 pass。
- 规则健康巡检执行完成，无新增拦截。

## 发现的流程问题（如实记录）

1. 重构器 R2 在真实中心线吸附时会把节点移到同一点，引入 `52` 处新交叉与 `15` 条近零长度路段，导致 R2 评分低于 R0；**该问题已由 v1.44 的 `heal_post_snap_topology()` 修复**（见文末增补）。
2. 本机未检出 AutoCAD，`batch_dxf_to_dwg.scr` 已提供，但未生成原生 `.dwg`；图纸包以 DXF 原图交付。
3. TransCAD Demo 许可无法执行 TCB 批处理网络构建与分配，V/C 与 LoS 排序来自参数对齐的 UE 求解器，报告已明示替代关系。
4. `atsv.py check-vissim` 的 `preflight.vissim_exe` 为空，与 `config/machine_env_profile.json` 中已登记的路径不一致；该项门禁的等需求与提交检查仍正常通过，属工具链路径读取问题。

## 新增文件清单

- 根级：`00_第三周指导教师丁要求_指导教师丙订正_录音要点全汇总_v143.md`、`01_Workbuddy_TRAE_v143_指导教师丙订正_TransCAD多次重构选优_指导教师丁第三周提示词.md`、本说明。
- 代码：`adapters/transcad_adapter/transcad_network_reconstructor_v143.py`、`scripts/week3_cad_and_submission_v143.py`、`scripts/week2_cal134_reconstruct_and_assign_v143.py`、`scripts/week3_package_v143.py`、`scripts/week3_build_cal134_report_v143.py`、`tests/test_atsv_v143_cal_reconstruct_and_week3.py`。
- 既有文件变更（均先做哈希快照）：`course_design/hxl_data.py`、`course_design/hxl_week2_demand.py`。

## v1.44 增补（2026-12-17 晚）

- R2 吸附后拓扑自愈已落地：迭代调用 `heal_post_snap_topology()` 至稳定，累计合并 `61` 节点、清除 `38` 条近零长路段与 `29` 条重复路段、重新打断 `25` 处交叉；自愈后 R2/R3 的未打断交叉与零长路段均为 `0`。
- 四轮重出评分：`R0 60.20`、`R1 60.20`、`R2_Healed_v144 65.84`、`R3_Healed_v144 71.84`；选定网络改为 `R3_Full_Topology_Capacity_Cal134_Healed_v144`。
- 第三周报告封面补充 `Instructor Four (指导教师丁)`；10 张图纸按 `order_week3_drawings_before_then_after()` 改为先 Before 后 After，图号连续 1–16。
- 真实前台拉起四软件实证另见 `00_ATSV_v144_真实GUI截图实证与R2自愈_验收说明.md` 与 `output/v144_gui_proof/`。
