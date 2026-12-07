#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VISSIM 试验 5.2 / 5.3 / 6.1 / 6.2 / 7 统一自动后处理与出图脚本
特性：
1. 自动扫描各模型对应的 .results/*.db，统计 5 次运行均值 ± 样本标准差 (ddof=1)
2. 严格遵守 120–600 s 评价窗、小时流量 = 480 s 通过量 × 7.5
3. 未跑完的模型自动跳过并给出明确提示，绝不编造任何数值
4. 自动输出 summary CSV 与出版级中文字体图表：
   - results/summary_exp5_2.csv & figures/fig5_2_hcm27_weaving.png
   - results/summary_exp5_3.csv & figures/fig5_3_hcm28_merge.png
   - results/summary_exp6_1.csv & figures/fig6_1_route_decisions.png
   - results/summary_exp6_2.csv & figures/fig6_2_accident_impact.png
   - results/summary_exp7.csv   & figures/fig7_1_subway_pedestrian.png

用法：
    python scripts/analyze_all_exp5_6_7.py --root . --only all
    python scripts/analyze_all_exp5_6_7.py --root . --only 5_2
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from common_vissim_utils import (
    PED_DESIRED_SPEED_MS,
    find_result_dbs,
    mean_sd,
    read_data_collection,
    read_ped_net_perf,
    read_ped_travel_times,
    read_veh_net_perf,
    setup_chinese_matplotlib,
)

# 试验 7 行人检测器对应的自由流步行距离（m），由面域中心坐标计算
PED_PATH_LENGTHS = {
    "PlanA": {1: math.hypot(17.0 - 8.0, 5.0 - (-1.9)), 2: math.hypot(17.0 - (-1.9), 5.0 - 5.0)},
    "PlanB": {1: math.hypot(21.9 - 3.0, 5.0 - 5.0), 2: math.hypot(3.0 - 21.9, 5.0 - 5.0)},
}


def _exp_dir(root: Path, name: str) -> Path:
    """定位实验目录，兼容 experiments/ExpX 与旧版根目录 ExpX 两种布局。"""
    cand = root / "experiments" / name
    return cand if cand.is_dir() else root / name


def _exp_models(root: Path, name: str) -> Path:
    """实验模型目录。"""
    return _exp_dir(root, name) / "models"


def _exp_output_dirs(root: Path, name: str) -> Tuple[Path, Path]:
    """实验专属 results/figures 目录，保持“每个试验自包含”的目录规范。"""
    base = _exp_dir(root, name)
    res_dir = base / "results"
    fig_dir = base / "figures"
    res_dir.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)
    return res_dir, fig_dir


def _summarize_veh_model(model_path: Path) -> Dict[str, object]:
    dbs = find_result_dbs(model_path)
    if not dbs:
        return {"scenario": model_path.stem, "status": "未运行", "n_runs": 0}
    speeds, delays, stops, arrived, throughputs = [], [], [], [], []
    for db in dbs:
        m = read_veh_net_perf(db)
        if "speed_kmh" in m:
            speeds.append(m["speed_kmh"])
        if "delay_s" in m:
            delays.append(m["delay_s"])
        if "stops" in m:
            stops.append(m["stops"])
        if "arrived_veh" in m:
            arrived.append(m["arrived_veh"])
        if "throughput_vph" in m:
            throughputs.append(m["throughput_vph"])

    sp_m, sp_s = mean_sd(speeds)
    dl_m, dl_s = mean_sd(delays)
    st_m, st_s = mean_sd(stops)
    ar_m, ar_s = mean_sd(arrived)
    th_m, th_s = mean_sd(throughputs)
    return {
        "scenario": model_path.stem,
        "status": "有效" if len(dbs) >= 5 else f"仅{len(dbs)}次",
        "n_runs": len(dbs),
        "speed_mean": round(sp_m, 3) if not np.isnan(sp_m) else np.nan,
        "speed_sd": round(sp_s, 3) if not np.isnan(sp_s) else np.nan,
        "delay_mean": round(dl_m, 3) if not np.isnan(dl_m) else np.nan,
        "delay_sd": round(dl_s, 3) if not np.isnan(dl_s) else np.nan,
        "stops_mean": round(st_m, 4) if not np.isnan(st_m) else np.nan,
        "stops_sd": round(st_s, 4) if not np.isnan(st_s) else np.nan,
        "arrived_mean": round(ar_m, 2) if not np.isnan(ar_m) else np.nan,
        "arrived_sd": round(ar_s, 2) if not np.isnan(ar_s) else np.nan,
        "throughput_mean": round(th_m, 1) if not np.isnan(th_m) else np.nan,
        "throughput_sd": round(th_s, 1) if not np.isnan(th_s) else np.nan,
    }


def _export_raw_runs(model_path: Path, res_dir: Path) -> None:
    """D-06：在 summary_*.csv 之外同步导出逐次原始运行记录 raw_runs_<stem>.csv。

    解析统一委托 scripts/vissim_sqlite_verifier.py（严格数值区间 + 逐次记录）。
    """
    dbs = find_result_dbs(model_path)
    if not dbs:
        return
    try:
        from vissim_sqlite_verifier import aggregate_runset_dbs
    except ImportError:
        return
    out_csv = res_dir / "raw_runs_{}.csv".format(model_path.stem)
    res = aggregate_runset_dbs(dbs, eval_from=120.0, eval_to=600.0, raw_csv_out=out_csv)
    if res.get("ok"):
        print("[raw_runs] 已写出 {}".format(out_csv))
    else:
        print("[raw_runs 跳过] {}: {}".format(model_path.stem, res.get("error")))


def analyze_exp5_2(root: Path, res_dir: Path, fig_dir: Path) -> None:
    specs = [
        ("Exp5_WV_080", 80, 4256),
        ("Exp5_WV_100", 100, 5320),
        ("Exp5_WV_120", 120, 6384),
        ("Exp5_WV_150", 150, 7980),
    ]
    rows = []
    for stem, pct, demand in specs:
        model = _exp_models(root, "Exp5") / f"{stem}.inpx"
        rec = _summarize_veh_model(model)
        _export_raw_runs(model, res_dir)
        rec["demand_pct"] = pct
        rec["demand_vph"] = demand
        rows.append(rec)

    df = pd.DataFrame(rows)
    valid = df[df["n_runs"] > 0]
    if valid.empty:
        print("[5.2 跳过] 尚未检测到 Exp5_WV_*.results/*.db，跳过出表与出图。")
        return

    out_csv = res_dir / "summary_exp5_2.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"[5.2 完成] 已写出 {out_csv}（有效工况 {len(valid)}/4）")

    plt = setup_chinese_matplotlib()
    fig, ax1 = plt.subplots(figsize=(7.6, 4.6))
    ax2 = ax1.twinx()

    ax1.errorbar(
        valid["demand_vph"], valid["speed_mean"], yerr=valid["speed_sd"],
        fmt="-o", color="#1f77b4", capsize=4, lw=2, label="实测平均速度 (km/h)"
    )
    ax1.scatter([5320], [85.5], color="#d62728", s=90, zorder=5, marker="*", label="HCM 27 基准速度 (85.5 km/h)")
    ax2.errorbar(
        valid["demand_vph"], valid["throughput_mean"], yerr=valid["throughput_sd"],
        fmt="--s", color="#2ca02c", capsize=4, lw=2, label="实测小时通过量 (veh/h)"
    )
    ax2.axhline(8038, color="#ff7f0e", ls=":", lw=1.6, label="HCM 理论容量 (8,038 veh/h)")

    ax1.set_xlabel("总需求流量 (veh/h)")
    ax1.set_ylabel("交织区平均速度 (km/h)", color="#1f77b4")
    ax2.set_ylabel("实测小时通过量 (veh/h)", color="#2ca02c")
    ax1.set_title("试验 5.2：HCM 第 27 章高速公路交织区仿真验证（均值 ± SD）")
    ax1.grid(True, alpha=0.3)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="best", fontsize=8.5)
    fig.tight_layout()
    out_png = fig_dir / "fig5_2_hcm27_weaving.png"
    fig.savefig(out_png, dpi=200)
    plt.close(fig)
    print(f"[5.2 出图] {out_png}")


def analyze_exp5_3(root: Path, res_dir: Path, fig_dir: Path) -> None:
    specs = [(f"Exp5_MG_{q}", q, 535, q + 535) for q in (2000, 2500, 3000, 3500)]
    rows = []
    for stem, q_main, q_ramp, q_tot in specs:
        model = _exp_models(root, "Exp5") / f"{stem}.inpx"
        rec = _summarize_veh_model(model)
        _export_raw_runs(model, res_dir)
        rec["main_demand_vph"] = q_main
        rec["ramp_demand_vph"] = q_ramp
        rec["total_demand_vph"] = q_tot
        rows.append(rec)

    df = pd.DataFrame(rows)
    valid = df[df["n_runs"] > 0]
    if valid.empty:
        print("[5.3 跳过] 尚未检测到 Exp5_MG_*.results/*.db，跳过出表与出图。")
        return

    out_csv = res_dir / "summary_exp5_3.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"[5.3 完成] 已写出 {out_csv}（有效工况 {len(valid)}/4）")

    plt = setup_chinese_matplotlib()
    fig, ax1 = plt.subplots(figsize=(7.6, 4.6))
    ax2 = ax1.twinx()

    ax1.errorbar(
        valid["main_demand_vph"], valid["speed_mean"], yerr=valid["speed_sd"],
        fmt="-o", color="#1f77b4", capsize=4, lw=2, label="实测平均速度 (km/h)"
    )
    ax1.scatter([2500], [85.3], color="#d62728", s=95, zorder=5, marker="*", label="HCM 28 Ex.1 基准速度 (85.3 km/h)")
    ax2.errorbar(
        valid["main_demand_vph"], valid["throughput_mean"], yerr=valid["throughput_sd"],
        fmt="--s", color="#2ca02c", capsize=4, lw=2, label="下游实测通过量 (veh/h)"
    )
    ax1.set_xlabel("上游主线需求 (veh/h，匝道固定 535 veh/h)")
    ax1.set_ylabel("平均速度 (km/h)", color="#1f77b4")
    ax2.set_ylabel("实测小时通过量 (veh/h)", color="#2ca02c")
    ax1.set_title("试验 5.3：HCM 第 28 章高速公路合流区仿真验证（均值 ± SD）")
    ax1.grid(True, alpha=0.3)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="best", fontsize=8.5)
    fig.tight_layout()
    out_png = fig_dir / "fig5_3_hcm28_merge.png"
    fig.savefig(out_png, dpi=200)
    plt.close(fig)
    print(f"[5.3 出图] {out_png}")


def analyze_exp6_1(root: Path, res_dir: Path, fig_dir: Path) -> None:
    dc_labels = {
        1: ("口1左转", 80),
        2: ("口1右转", 70),
        3: ("区间断面", 1100),
        4: ("口2左转", 100),
        5: ("口2直行", 900),
        6: ("口2右转", 100),
    }
    rows = []
    for stem, label in [("Exp6_1_OD", "全线OD路径法"), ("Exp6_1_Section", "分口断面观测法")]:
        mpath = _exp_models(root, "Exp6") / f"{stem}.inpx"
        rec = _summarize_veh_model(mpath)
        rec["method"] = label
        dbs = find_result_dbs(mpath)
        dc_bucket: Dict[int, List[float]] = {k: [] for k in dc_labels}
        for db in dbs:
            dc_data = read_data_collection(db)
            for k in dc_labels:
                if k in dc_data and "flow_vph" in dc_data[k]:
                    dc_bucket[k].append(dc_data[k]["flow_vph"])
        for k, (cname, target) in dc_labels.items():
            m, s = mean_sd(dc_bucket[k])
            rec[f"dc{k}_{cname}_mean"] = round(m, 1) if not np.isnan(m) else np.nan
            rec[f"dc{k}_{cname}_sd"] = round(s, 1) if not np.isnan(s) else np.nan
            rec[f"dc{k}_target"] = target
        rows.append(rec)

    df = pd.DataFrame(rows)
    valid = df[df["n_runs"] > 0]
    if valid.empty:
        print("[6.1 跳过] 尚未检测到 Exp6_1_*.results/*.db，跳过出表与出图。")
        return

    out_csv = res_dir / "summary_exp6_1.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"[6.1 完成] 已写出 {out_csv}（有效方案 {len(valid)}/2）")

    plt = setup_chinese_matplotlib()
    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    x = np.arange(len(dc_labels))
    w = 0.26
    targets = [v[1] for v in dc_labels.values()]
    names = [v[0] for v in dc_labels.values()]

    ax.bar(x - w, targets, width=w, color="#7f7f7f", alpha=0.75, label="课件理论值 (veh/h)")
    colors = ["#1f77b4", "#ff7f0e"]
    for idx, (_, row) in enumerate(valid.iterrows()):
        vals = [row.get(f"dc{k}_{dc_labels[k][0]}_mean", np.nan) for k in dc_labels]
        errs = [row.get(f"dc{k}_{dc_labels[k][0]}_sd", 0.0) for k in dc_labels]
        ax.bar(
            x + idx * w, vals, yerr=errs, width=w, capsize=3,
            color=colors[idx % 2], label=f"{row['method']} (实测)"
        )
    ax.set_xticks(x)
    ax.set_xticklabels(names)
    ax.set_ylabel("断面小时流量 (veh/h)")
    ax.set_title("试验 6.1：多交叉口路径决策（全线 OD 法 vs 分口断面法）流量对比")
    ax.grid(True, axis="y", alpha=0.3)
    ax.legend(fontsize=8.5)
    fig.tight_layout()
    out_png = fig_dir / "fig6_1_route_decisions.png"
    fig.savefig(out_png, dpi=200)
    plt.close(fig)
    print(f"[6.1 出图] {out_png}")


def analyze_exp6_2(root: Path, res_dir: Path, fig_dir: Path) -> None:
    levels = [("Low", 2000), ("Mid", 4000), ("High", 6000)]
    rows = []
    for label, vol in levels:
        for state, state_cn in [("Base", "无事故基准"), ("Acc", "事故占1车道")]:
            stem = f"Exp6_2_{label}_{state}"
            rec = _summarize_veh_model(_exp_models(root, "Exp6") / f"{stem}.inpx")
            rec["demand_level"] = label
            rec["demand_vph"] = vol
            rec["state"] = state
            rec["state_cn"] = state_cn
            rows.append(rec)

    df = pd.DataFrame(rows)
    valid = df[df["n_runs"] > 0]
    if valid.empty:
        print("[6.2 跳过] 尚未检测到 Exp6_2_*.results/*.db，跳过出表与出图。")
        return

    out_csv = res_dir / "summary_exp6_2.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"[6.2 完成] 已写出 {out_csv}（有效工况 {len(valid)}/6）")

    plt = setup_chinese_matplotlib()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 4.4))
    for state, st_cn, col, mk in [("Base", "无事故基准", "#1f77b4", "o"), ("Acc", "事故占 1 车道", "#d62728", "s")]:
        sub = valid[valid["state"] == state].sort_values("demand_vph")
        if sub.empty:
            continue
        ax1.errorbar(sub["demand_vph"], sub["speed_mean"], yerr=sub["speed_sd"], fmt=f"-{mk}", color=col, capsize=4, lw=2, label=st_cn)
        ax2.errorbar(sub["demand_vph"], sub["delay_mean"], yerr=sub["delay_sd"], fmt=f"-{mk}", color=col, capsize=4, lw=2, label=st_cn)

    ax1.set_xlabel("输入交通量 (veh/h)")
    ax1.set_ylabel("平均速度 (km/h)")
    ax1.set_title("事故占道对平均速度的影响")
    ax1.grid(True, alpha=0.3)
    ax1.legend()

    ax2.set_xlabel("输入交通量 (veh/h)")
    ax2.set_ylabel("平均延误 (s)")
    ax2.set_title("事故占道对平均延误的影响")
    ax2.grid(True, alpha=0.3)
    ax2.legend()

    fig.suptitle("试验 6.2：3 车道道路事故占 1 车道运行效率对比（均值 ± SD）", fontsize=11)
    fig.tight_layout()
    out_png = fig_dir / "fig6_2_accident_impact.png"
    fig.savefig(out_png, dpi=200)
    plt.close(fig)
    print(f"[6.2 出图] {out_png}")


def _ped_delay(db: Path, plan: str) -> float | None:
    """按分方向行程时间扣除自由流步行时间，返回人数加权的平均延误（s）。"""
    tts = read_ped_travel_times(db)
    if not tts:
        return None
    num = den = 0.0
    for no, (tt, n) in tts.items():
        dist = PED_PATH_LENGTHS.get(plan, {}).get(no)
        if dist is None or n <= 0:
            continue
        num += max(tt - dist / PED_DESIRED_SPEED_MS, 0.0) * n
        den += n
    return num / den if den > 0 else None


def analyze_exp7(root: Path, res_dir: Path, fig_dir: Path) -> None:
    levels = [("Low", 1000), ("Mid", 2000), ("High", 3000)]
    rows = []
    for plan, plan_cn in [("PlanA", "方案A：单向分流"), ("PlanB", "方案B：同口双向对冲")]:
        for label, tot_ped in levels:
            mpath = _exp_models(root, "Exp7") / f"Exp7_{plan}_{label}.inpx"
            dbs = find_result_dbs(mpath)
            if not dbs:
                rows.append({"scenario": mpath.stem, "plan": plan, "plan_cn": plan_cn, "level": label, "total_ped_pph": tot_ped, "status": "未运行", "n_runs": 0})
                continue
            tts, dls, spds, ths, dens = [], [], [], [], []
            for db in dbs:
                m = read_ped_net_perf(db)
                if "travt_s" in m:
                    tts.append(m["travt_s"])
                # 行人网络绩效表不含延误列：用分方向行程时间扣除自由流时间后按人数加权
                dly = _ped_delay(db, plan)
                if dly is not None:
                    dls.append(dly)
                elif "delay_s" in m:
                    dls.append(m["delay_s"])
                if "speed_ms" in m:
                    spds.append(m["speed_ms"])
                if "throughput_pph" in m:
                    ths.append(m["throughput_pph"])
                if "density_p_m2" in m:
                    dens.append(m["density_p_m2"])
            tt_m, tt_s = mean_sd(tts)
            dl_m, dl_s = mean_sd(dls)
            sp_m, sp_s = mean_sd(spds)
            th_m, th_s = mean_sd(ths)
            de_m, de_s = mean_sd(dens)
            rows.append({
                "scenario": mpath.stem,
                "plan": plan,
                "plan_cn": plan_cn,
                "level": label,
                "total_ped_pph": tot_ped,
                "status": "有效" if len(dbs) >= 5 else f"仅{len(dbs)}次",
                "n_runs": len(dbs),
                "travt_mean": round(tt_m, 2) if not np.isnan(tt_m) else np.nan,
                "travt_sd": round(tt_s, 2) if not np.isnan(tt_s) else np.nan,
                "delay_mean": round(dl_m, 2) if not np.isnan(dl_m) else np.nan,
                "delay_sd": round(dl_s, 2) if not np.isnan(dl_s) else np.nan,
                "speed_ms_mean": round(sp_m, 3) if not np.isnan(sp_m) else np.nan,
                "speed_ms_sd": round(sp_s, 3) if not np.isnan(sp_s) else np.nan,
                "throughput_pph_mean": round(th_m, 1) if not np.isnan(th_m) else np.nan,
                "throughput_pph_sd": round(th_s, 1) if not np.isnan(th_s) else np.nan,
                "density_p_m2_mean": round(de_m, 3) if not np.isnan(de_m) else np.nan,
                "density_p_m2_sd": round(de_s, 3) if not np.isnan(de_s) else np.nan,
            })

    df = pd.DataFrame(rows)
    valid = df[df["n_runs"] > 0]
    if valid.empty:
        print("[7 跳过] 尚未检测到 Exp7_*.results/*.db，跳过出表与出图。")
        return

    out_csv = res_dir / "summary_exp7.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"[7 完成] 已写出 {out_csv}（有效工况 {len(valid)}/6）")

    plt = setup_chinese_matplotlib()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 4.4))
    for plan, p_cn, col, mk in [("PlanA", "方案A：单向分流", "#2ca02c", "o"), ("PlanB", "方案B：同口双向对冲", "#d62728", "s")]:
        sub = valid[valid["plan"] == plan].sort_values("total_ped_pph")
        if sub.empty:
            continue
        ax1.errorbar(sub["total_ped_pph"], sub["travt_mean"], yerr=sub["travt_sd"], fmt=f"-{mk}", color=col, capsize=4, lw=2, label=p_cn)
        ax2.errorbar(sub["total_ped_pph"], sub["delay_mean"], yerr=sub["delay_sd"], fmt=f"-{mk}", color=col, capsize=4, lw=2, label=p_cn)

    ax1.set_xlabel("进+出总客流 (ped/h)")
    ax1.set_ylabel("行人平均行程时间 (s)")
    ax1.set_title("两种客流组织方案行程时间对比")
    ax1.grid(True, alpha=0.3)
    ax1.legend()

    ax2.set_xlabel("进+出总客流 (ped/h)")
    ax2.set_ylabel("行人平均延误 (s)")
    ax2.set_title("两种客流组织方案平均延误对比")
    ax2.grid(True, alpha=0.3)
    ax2.legend()

    fig.suptitle("试验 7：地铁站客流组织方案效率评价（均值 ± SD）", fontsize=11)
    fig.tight_layout()
    out_png = fig_dir / "fig7_1_subway_pedestrian.png"
    fig.savefig(out_png, dpi=200)
    plt.close(fig)
    print(f"[7 出图] {out_png}")


def main() -> None:
    parser = argparse.ArgumentParser(description="试验 5.2 / 5.3 / 6.1 / 6.2 / 7 统一自动后处理与出图")
    parser.add_argument("--root", type=Path, default=Path("."), help="工程根目录（含 Exp5 / Exp6 / Exp7）")
    parser.add_argument(
        "--only",
        choices=["all", "5_2", "5_3", "6_1", "6_2", "7"],
        default="all",
        help="只运行指定试验的后处理（默认 all）",
    )
    args = parser.parse_args()

    dispatch = {
        "5_2": ("Exp5", analyze_exp5_2),
        "5_3": ("Exp5", analyze_exp5_3),
        "6_1": ("Exp6", analyze_exp6_1),
        "6_2": ("Exp6", analyze_exp6_2),
        "7": ("Exp7", analyze_exp7),
    }
    targets = list(dispatch.keys()) if args.only == "all" else [args.only]
    for key in targets:
        exp_name, analyzer = dispatch[key]
        res_dir, fig_dir = _exp_output_dirs(args.root, exp_name)
        analyzer(args.root, res_dir, fig_dir)


if __name__ == "__main__":
    main()
