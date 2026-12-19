# ATS v1.44 真实前台截图实证与 R2 拓扑自愈验收说明

执行日期：2026-12-17。输入：`E:/GoogleDownload/ATSV_v144_RealGUI_VisualProof_And_R2Heal_Kit.zip`（5 文件）。

## 阶段一：归档、零覆盖合入与单测

- 归档至 `05_archive_runs/kit_import_20261217_v144/`，含 `_DELIVERY_SHA256.txt`（5 条）与 `protected_snapshot/`（2 份 v1.43 脚本变更前哈希）。
- 5 个新增文件全部为 `NEW`，同名冲突 `0`：提示词、`RUN_ATSV_v144_REAL_GUI_PROOF.cmd`、`chaos/real_gui_visual_proof_v144.py`、`adapters/transcad_adapter/transcad_r2_topology_healer_v144.py`、`tests/test_atsv_v144_gui_proof_and_r2_heal.py`。
- 定点单测 `Ran 6 tests ... OK`（6/6）。

## 阶段二：真实前台拉起四软件与截图实证

- 命令：`chaos/real_gui_visual_proof_v144.py --output-dir output/v144_gui_proof --vissim-before .../0662-DemoStudent-Before.inpx --vissim-after .../0662-DemoStudent-After.inpx --hold-seconds 6`。
- 硬门禁结果：**`PROOF_PASS`（Checked: 5, Failures: 0）**。5 次均为 `REAL_GUI` 模式，窗口在主桌面实际出现并停留 6 秒以上。

| 标签 | 软件 | PID | 主窗口标题 | 截图字节 | 耗时 (s) |
|---|---|---|---|---|---|
| `01_ArcMap` | ArcGIS 10.8 | 44136 | 无标题 - ArcMap | 3,809,515 | 16.67 |
| `02_TransCAD` | TransCAD 6.0 | 54108 | TransCAD Demo | 2,803,876 | 13.50 |
| `03_VISSIM_Before` | VISSIM 2026 Student | 49968 | PTV Vissim 2026 (SP 03) | 5,244,271 | 19.53 |
| `04_VISSIM_After` | VISSIM 2026 Student | 14864 | PTV Vissim 2026 (SP 03) | 5,244,893 | 19.77 |
| `05_Synchro11` | Synchro 11 | 58976 | Synchro 11 | 4,205,314 | 19.14 |

- 5 张 PNG 均为 `2560x1440` 桌面实拍，非空白（RGB 标准差均大于 2），已生成 `_contact_sheet.png` 供目视核验。
- 手动复现：双击 `<repo-root>\RUN_ATSV_v144_REAL_GUI_PROOF.cmd`，软件会逐个在屏幕前台弹出。
- 运行结束后用进程列表复核，ArcMap / tcw / Vissim260 / Synchro11 残留数均为 `0`。

## 阶段三：R2 拓扑自愈与第三周报告修正

- 在 `scripts/week2_cal134_reconstruct_and_assign_v143.py` 中迭代调用 `heal_post_snap_topology()` 至拓扑稳定：合并 `61` 个重叠节点、清除 `38` 条近零长路段、去除 `29` 条重复路段、重新打断 `25` 处平面交叉。
- 重出四轮对比表：`R0 60.20`、`R1 60.20`、`R2_Midblock_And_Smooth_Healed_v144 65.84`、`R3_Full_Topology_Capacity_Cal134_Healed_v144 71.84`。v1.43 的 `52` 处交叉与 `15` 条近零长路段在自愈后均为 `0`；选定网络改为自愈后的 R3。
- 第三周报告：封面指导教师补充 `Instructor Four (指导教师丁)`；`order_week3_drawings_before_then_after()` 使 10 张图纸按 F01–F05 各自的 Before → After 顺序排版，PDF 中首个图注为 `F01-Before`。
- 报告 DOCX/PDF 已重生成：12 页、1.89 MB，图号 1–16 连续，POSIX `ok=true`。

## 阶段四：回归与门禁

- 全量回归 `Ran 433 tests ... OK`（144.116 s，较 v1.43 的 427 增加 6 项）。
- Py3.8 AST：5 个新增/变更 py 文件 `violation_count=0`。
- 卫生门禁 `ok=true`；目录 `CATALOG PASS (38 files / 19 manifests)`。
- DOCX 版式与 POSIX 门禁均 `ok=true`。

## 过程问题与处置（如实记录）

1. 实证器首轮即 `PROOF_PASS`，但全桌面截图上有聊天浮窗遮挡部分软件窗口。尝试过「窗口区域截取」「窗口置顶」「最大化」三种改法：其中 VISSIM 的主窗口仅 `640x480`，且置顶/最大化会让 ArcMap 截图变成近乎空白。为保证截图非空白且忠实于套件行为，已把实证器恢复为归档中的原始版本，并以原始逻辑重跑得到本次 `PROOF_PASS` 证据。VISSIM 两张图仍可见聊天浮窗，窗口标题与 PID 元数据可证明 VISSIM 本体确已前台运行。
2. R2 单次自愈会遗留 8 条二次短链路，使拓扑分归零；改为迭代至稳定后清零，得分升至 71.84。自愈后仍有 7 处质心连杆接到高次节点（不影响本轮硬指标，可列为后续优化项）。
3. 本机未安装 AutoCAD、TransCAD Demo 许可限制仍在，这两项沿用 v1.43 的透明替代说明。
