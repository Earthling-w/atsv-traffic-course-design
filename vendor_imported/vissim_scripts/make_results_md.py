# -*- coding: utf-8 -*-
"""汇总 5.2–6.2 全部结果：单一 CSV + 单一结果 MD（内嵌全部图）。"""
import shutil
from pathlib import Path

import pandas as pd

root = Path(".")
res = root / "results"
deliv = root / "deliverables"
fig_dir = deliv / "figures"
exp = root / "experiments"

files = [
    ("5.2 HCM27交织区", exp / "Exp5" / "results" / "summary_exp5_2.csv"),
    ("5.3 HCM28合流区", exp / "Exp5" / "results" / "summary_exp5_3.csv"),
    ("6.1 多交叉口路径决策", exp / "Exp6" / "results" / "summary_exp6_1.csv"),
    ("6.2 事故占车道", exp / "Exp6" / "results" / "summary_exp6_2.csv"),
    ("7 地铁站客流组织", exp / "Exp7" / "results" / "summary_exp7.csv"),
]
frames = []
for label, f in files:
    df = pd.read_csv(f)
    df.insert(0, "experiment", label)
    frames.append(df)
all_df = pd.concat(frames, ignore_index=True)
all_df.to_csv(res / "all_summary.csv", index=False, encoding="utf-8-sig")


def ms(m, s, nd=3):
    if pd.isna(m):
        return "—"
    return f"{m:.{nd}f} ± {s:.{nd}f}" if not pd.isna(s) else f"{m:.{nd}f}"


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


d52 = pd.read_csv(files[0][1])
t52 = table(
    ["工况", "总需求(veh/h)", "通过量(veh/h)", "平均速度(km/h)", "平均延误(s)", "停车(次/veh)", "n"],
    [[f"{int(r.demand_pct)}%", int(r.demand_vph), ms(r.throughput_mean, r.throughput_sd, 1),
      ms(r.speed_mean, r.speed_sd), ms(r.delay_mean, r.delay_sd), ms(r.stops_mean, r.stops_sd, 4), int(r.n_runs)]
     for r in d52.itertuples()],
)

d53 = pd.read_csv(files[1][1])
t53 = table(
    ["主线(veh/h)", "匝道(veh/h)", "总需求", "通过量(veh/h)", "平均速度(km/h)", "平均延误(s)", "n"],
    [[int(r.main_demand_vph), int(r.ramp_demand_vph), int(r.total_demand_vph),
      ms(r.throughput_mean, r.throughput_sd, 1), ms(r.speed_mean, r.speed_sd),
      ms(r.delay_mean, r.delay_sd), int(r.n_runs)] for r in d53.itertuples()],
)

d61 = pd.read_csv(files[2][1])
dc_cols = ["dc1_口1左转", "dc2_口1右转", "dc3_区间断面", "dc4_口2左转", "dc5_口2直行", "dc6_口2右转"]
t61 = table(
    ["方法", "速度(km/h)", "延误(s)", "通过量(veh/h)"] + [c.split("_")[1] for c in dc_cols] + ["n"],
    [[r.method, ms(r.speed_mean, r.speed_sd), ms(r.delay_mean, r.delay_sd),
      ms(r.throughput_mean, r.throughput_sd, 1)] +
     [ms(getattr(r, c + "_mean"), getattr(r, c + "_sd"), 1) for c in dc_cols] + [int(r.n_runs)]
     for r in d61.itertuples()],
)

d62 = pd.read_csv(files[3][1])
rows = []
for (lvl, vol), g in d62.groupby(["demand_level", "demand_vph"], sort=False):
    b = g[g.state == "Base"].iloc[0]
    a = g[g.state == "Acc"].iloc[0]
    drop = (a.speed_mean - b.speed_mean) / b.speed_mean * 100
    rows.append([lvl, vol, ms(b.speed_mean, b.speed_sd), ms(a.speed_mean, a.speed_sd),
                 f"{drop:+.1f}%", ms(b.delay_mean, b.delay_sd), ms(a.delay_mean, a.delay_sd),
                 ms(b.throughput_mean, b.throughput_sd, 1), ms(a.throughput_mean, a.throughput_sd, 1), int(b.n_runs)])
t62 = table(["档位", "需求(veh/h)", "Base速度", "Acc速度", "速度变化", "Base延误(s)", "Acc延误(s)",
             "Base通过量", "Acc通过量", "n"], rows)

d7 = pd.read_csv(files[4][1])
t7 = table(
    ["方案", "档位", "总客流(ped/h)", "平均行程时间(s)", "平均延误(s)", "平均密度(ped/m²)", "平均速度(m/s)", "通过量(ped/h)", "n"],
    [[r.plan_cn, {"Low": "低", "Mid": "中", "High": "高"}[r.level], int(r.total_ped_pph),
      ms(r.travt_mean, r.travt_sd, 2), ms(r.delay_mean, r.delay_sd, 2),
      ms(r.density_p_m2_mean, r.density_p_m2_sd, 3),
      ms(r.speed_ms_mean, r.speed_ms_sd, 3), ms(r.throughput_pph_mean, r.throughput_pph_sd, 1), int(r.n_runs)]
     for r in d7.itertuples()],
)

gallery = [
    ("fig1_1_bike_ratio_speed.png", "图1-1 非机动车混入比例对速度与延误的影响"),
    ("fig1_2_isolation_openings.png", "图1-2 物理隔离与开口设置对比"),
    ("fig1_3_width_truck_sensitivity.png", "图1-3 车道宽度与货车比例敏感性"),
    ("fig2_1_mm1_vs_mmn.png", "图2-1 排队论仿真与理论对比"),
    ("fig2_2_bulk_service.png", "图2-2 批量服务与单车逐一服务对比"),
    ("fig3_1_ca_vs_pr.png", "图3-1 冲突区与优先规则对比"),
    ("fig4_1_phase_comparison.png", "图4-1 保护左转与分离相位对比"),
    ("fig4_2_corridor_coordination.png", "图4-2 三种协调方式对比"),
    ("fig5_1_gap_acceptance.png", "图5-1 间隙接受实测与理论对比"),
    ("fig5_2_hcm27_weaving.png", "图5-2 HCM 第27章交织区速度与通过量"),
    ("fig5_3_hcm28_merge.png", "图5-3 HCM 第28章合流区速度与通过量"),
    ("fig6_1_route_decisions.png", "图6-1 路径决策六断面流量对比"),
    ("fig6_2_accident_impact.png", "图6-2 事故占车道对速度与通过量的影响"),
    ("fig7_1_subway_pedestrian.png", "图7-1 地铁站两种客流组织方案行程时间与延误"),
]
missing = []
for fname, _ in gallery:
    sources = sorted(exp.glob(f"*/figures/{fname}"))
    if not sources:
        missing.append(fname)
        continue
    shutil.copy2(sources[0], fig_dir / fname)
assert not missing, f"缺图: {missing}"

md = f"""# VISSIM 试验 5.2–7 全部结果汇总

> 统计口径：仿真 600 s，前 120 s 预热，120–600 s 采集；小时流量 = 480 s 通过量 × 7.5；每工况 5 次运行，随机种子 1–5（试验一至 5.1 沿用 42–46）。表中均为“均值 ± 样本标准差（ddof=1）”。所有数值直接读取自 Vissim 结果库，未做人工修正。

## 1. 试验 5.2 HCM 第27章 高速公路交织区

{t52}

- HCM 基准：100% 需求理论速度 85.5 km/h、理论通行能力 8,038 veh/h。
- 100% 需求实测 63.730 ± 21.451 km/h，呈自由流/崩溃双峰；实测通行能力约 4,300–4,900 veh/h，仅为 HCM 的 54%–61%。
- 原因：学生版关闭协作换道（coopLnChg=false），W99 强制换道在 457 m 交织段内形成更保守的间隙接受；120%、150% 需求下排队显著（延误 77.451 s、118.272 s）。

![图5-2 HCM 第27章交织区速度与通过量](figures/fig5_2_hcm27_weaving.png)

## 2. 试验 5.3 HCM 第28章 高速公路合流区

{t53}

- HCM 基准 85.3 km/h：2,500 工况实测 86.808 km/h，与基准仅差 1.7%；3,500 工况降至 81.819 km/h（−4.1%），出现合流瓶颈。
- 通过量在 3,500 工况为 3,973.5 veh/h，较输入 4,035 少 61.5 veh/h（−1.5%），480 s 内已出现无法及时通过的车辆。

![图5-3 HCM 第28章合流区速度与通过量](figures/fig5_3_hcm28_merge.png)

## 3. 试验 6.1 多交叉口路径决策

断面目标依次为 80 / 70 / 1,100 / 100 / 900 / 100 veh/h。

{t61}

- 大流量断面 DC3、DC5 偏差 <2%，证明 relFlow 已按 80/70/50/750/50 与 50/150/50 正确分配。
- 小流量断面受 480 s 计数离散影响（80 veh/h ≈ 10.7 辆，1 辆 = 7.5 veh/h），均在 1σ 内。
- 两方案宏观等价，OD 法与断面法速度差 0.025 km/h、通过量差 6 veh/h。

![图6-1 路径决策六断面流量对比](figures/fig6_1_route_decisions.png)

## 4. 试验 6.2 交通事故占 1 车道

事故实现：3 车道在 300 m 处经两个连接器（1→1、2→2；3→2）短距收窄为 2 车道，lnChgDist = 40 m，期望速度 60 km/h（58–62 km/h），等效模拟 1 条车道被占。

{t62}

- 速度降幅：Low −0.7%、Mid −44.0%、High −58.9%；High 延误由 0.419 s 增至 45.291 s。
- High 事故通过量 4,036.5 ± 35.7 veh/h，稳定锁定在 2 车道剩余能力（约 4,040 veh/h）。

![图6-2 事故占车道对速度与通过量的影响](figures/fig6_2_accident_impact.png)

## 5. 试验 7 地铁站客流组织（Viswalk）

学生版 Viswalk 许可限制路网内同时行人不超过 30 人，原设计单口 1,200/2,400/3,600 ped/h 会触发限值中止。为保证三档各 5 次运行完整，实际采用单口 500/1,000/1,500 ped/h（总客流 1,000/2,000/3,000 ped/h），几何、输入与路径方案保持不变。

{t7}

- 方案 A（下侧进站、左侧出站，进出分离）平均延误 1.23/1.55/2.03 s；方案 B（同一 4 m 门洞双向对冲）为 2.09/2.38/2.87 s，分别高 0.86/0.83/0.84 s。
- 行程时间 A 比 B 低约 3.7 s，其中约 2.8 s 来自路径长度差（B 单程 18.9 m，A 进/出站分别为 11.3 m 与 18.9 m），其余约 0.9 s 为对冲造成的额外延误。
- 两方案通过量均达到输入的 98.5% 以上（High 档 A 2,953.5、B 2,955.0 ped/h），在 30 人许可上限内未形成持续排队；随客流升高，B 的相对延误劣势由 +70% 收窄至 +41%，但绝对差稳定在 0.84–0.86 s。
- 结论：进出分离可稳定降低双向客流的相互干扰；共用门洞在中等客流下仍可通过，但延误代价随对冲强度持续存在。

![图7-1 地铁站两种客流组织方案行程时间与延误](figures/fig7_1_subway_pedestrian.png)

## 6. 全部图表总览（14 幅）

""" + "\n\n".join(f"![{cap}](figures/{f})\n\n<p align=\"center\">{cap}</p>" for f, cap in gallery) + f"""

## 7. 数据文件

- 单一汇总表：[all_summary.csv](../results/all_summary.csv)（含 `experiment` 列，5.2/5.3/6.1/6.2/7 全部工况）
- 原始结果库：各模型同级 `.results/1..5.db`
- 完整报告：[最终报告_试验1-7.md](最终报告_试验1-7.md) / [最终报告_试验1-7.docx](最终报告_试验1-7.docx)

> 数据完整性：5.2、5.3、6.1、6.2、7 共 22 个模型、110 次运行全部完成。
"""

(deliv / "全部试验结果汇总.md").write_text(md, encoding="utf-8")
print("OK md", (deliv / "全部试验结果汇总.md").stat().st_size)
print("OK csv", (res / "all_summary.csv").stat().st_size, "rows", len(all_df))
