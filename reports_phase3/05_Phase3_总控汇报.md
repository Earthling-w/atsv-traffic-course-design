# Phase 3 总控汇报（v1.00 / 海亮新英里）

## 交付概览
| 阶段 | 目标 | 结果 | 证据 |
| --- | --- | --- | --- |
| A | 修复 4 组 OPT>BASE 倒挂 | 达成 | stage_a_gate.json（4/4 PASS） |
| B | SimTraffic 排队数据恢复 | 部分达成 | stage_b_audit.json（.hst 与勾选已修复，IntSel=0 遗留） |
| C | VISSIM 纯 ctypes 启动与 .db | 部分达成 | stage_c_result.json（1km 排查/加载成功，.db 未产出） |
| D | 300DPI 图表与英文报告 | 见 04 | stage_d_result.json |

## 硬约束核对
- 版本锁定 v1.00；Python 3.8.10（`ATSV\.venv`）。
- VISSIM 全程纯 ctypes，零 UIA、零 COM。
- 所有入表数据来自本轮实机原生输出；空报告与无 .db 均已如实标注。
- 只读历史目录未被写入；临时 `*.mer`/`*.hst` 已按白名单清理。

## 后续建议
1. SimTraffic：在 TfrmSimReportSetup 中将统计区间 IntSel 设为有效区间后重导 Queuing 报告。
2. VISSIM：在许可正常的会话中处理 Alt+S 后的消息弹窗并确认评估写库开关生效。
