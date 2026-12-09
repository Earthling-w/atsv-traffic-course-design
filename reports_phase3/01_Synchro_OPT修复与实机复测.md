# Synchro 11 OPT 物理倒挂修复与实机复测（v1.00）

## 一、问题与裁决
上轮 4 组 OPT 将过饱和交叉口周期由 120s 缩至 104s，导致延误反升 7.7–25.6s、v/c 反升 0.05–0.08。本轮按过饱和渠化扩容 + 130–150s 周期 + 关键流量比绿信比重分配重新生成 4 份 OPT UTDF，重跑 Synchro 11 原生 HCM 6th 导出。

## 二、门禁对比（本轮实机）

| 走廊 | 年份 | BASE 延误(s) | OPT 延误(s) | 变化 | BASE v/c | OPT v/c | 判定 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Xibu Dadao | Current | 110.0 | 34.9 | -68.3% | 1.25 | 1.06 | PASS |
| Xibu Dadao | Year_5 | 168.1 | 30.9 | -81.6% | 1.47 | 0.82 | PASS |
| Xifeng Rd | Current | 221.9 | 34.1 | -84.6% | 1.66 | 1.08 | PASS |
| Xifeng Rd | Year_5 | 316.4 | 40.3 | -87.3% | 1.95 | 1.22 | PASS |

## 三、结论
物理门禁 通过：4 组全部满足 OPT.delay < BASE.delay 且 OPT.vc < BASE.vc。所有数值来自本轮直接以 UTDF 启动 Synchro11.exe 导出的原生报告，未使用历史数据。
