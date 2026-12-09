# SimTraffic 11 排队数据核验（v1.00）

## 一、完成的修复
1. 新鲜 `.hst` 校验：Record Now 后确认 `mtime >= launch_ts` 且体积 > 10KB 的历史文件（实测 4 份，80MB 级）。
2. `TfrmSelectRuns` 列表勾选：识别到控件真实类型为 `TCheckListBox`，改用 `LB_SETCHECKSTATE` 逐项勾选（实测 3/3 项成功），补 `LB_SETSEL` 兼容标准 ListBox。
3. 严格解析：`parse_simtraffic_queue_report_strict()` 拒绝跨行误读 `95th Queue` 标签，空页记为 null 而非伪造数值。

## 二、实测核验

| 场景 | 报告字节 | Page 0 | 排队数据 | max_queue(m) |
| --- | ---: | --- | --- | ---: |
| Xifeng_Rd__Year_5_with_HXL__BASE | 1273 | True | False | None |

## 三、遗留项
导出报告仍为 `Page 0`（表头无数据行）。诊断发现 `.sim` 配置文件中 `IntSel=0`，即 SimTraffic 统计区间未被选中；`.hst` 轨迹已产出，说明仿真已运行，缺失的是 Queuing 报告的统计区间选择。本轮如实记录为空，未使用任何推算排队值填充。
