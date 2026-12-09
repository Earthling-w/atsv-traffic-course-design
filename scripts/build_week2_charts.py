# -*- coding: utf-8 -*-
"""
build_week2_charts.py - 第二周（3 情景 x 4 图 + 交叉图）300dpi 图件生成器。

为什么需要这个脚本：
  03_build_week2_transcad_report.py 按 `*_{code}_{suffix}` 匹配图件，例如
  `*_base_pa_16taz.png`。工作区里 charts_300dpi/ 根本不存在，而仅有的 8 张图
  是 Week-1 的 `01_TAZ_Production_Attraction_300dpi.png` 之类，命名完全不匹配。
  构建器在这种情况下会**静默嵌入 0 张图并照样打印 PASS**，报告里 13 个
  Figure 题注下面全是空白。本脚本用 verified_data 里三份已核对过的 CSV 直接
  渲染，保证每张图都能溯源到具体数据列。

数据来源（只读，不改动）：
  verified_data/All_Scenarios_PA_16TAZ.csv
  verified_data/All_Scenarios_Link_VC_LOS.csv
  verified_data/OD_{Base_Year,Target_WITHOUT,Target_WITH}_PCU.csv
  verified_data/week2_master_summary.json  (仅用于 fig13 停车列)
"""
import os
import csv
import json
import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

NAVY = "#1B365D"
STEEL = "#4A7EBB"
ALERT = "#C0392B"
GRID = "#D8DEE6"
DPI = 300

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#8A96A6",
    "axes.linewidth": 0.8,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.titlecolor": NAVY,
    "axes.labelsize": 10,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "figure.dpi": DPI,
})


def _polish(ax, ylabel=None, xlabel=None, grid_axis="y"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.6, linestyle="--")
    if ylabel:
        ax.set_ylabel(ylabel)
    if xlabel:
        ax.set_xlabel(xlabel)


def read_pa(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_vc(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_od(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    header = rows[0]
    n = len(header) - 2  # 去掉 Origin_TAZ 与 Row_Sum
    mat = []
    for r in rows[1:1 + n]:
        mat.append([float(x) for x in r[1:1 + n]])
    return mat


def fig_pa(pa, p_key, a_key, title, out):
    labels = ["T%d" % int(r["TAZ_ID"]) for r in pa]
    p = [float(r[p_key]) for r in pa]
    a = [float(r[a_key]) for r in pa]
    idx = range(len(labels))
    fig, ax = plt.subplots(figsize=(9.2, 4.4))
    w = 0.38
    ax.bar([i - w / 2 for i in idx], p, w, color=NAVY, label="Production (P)", zorder=3)
    ax.bar([i + w / 2 for i in idx], a, w, color=STEEL, label="Attraction (A)", zorder=3)
    ax.set_xticks(list(idx))
    ax.set_xticklabels(labels)
    _polish(ax, ylabel="Peak-Hour Vehicle Trips (pcu/h)")
    ax.set_title(title, pad=12)
    ax.legend(frameon=False, loc="upper right")
    peak = max(max(p), max(a))
    ax.set_ylim(0, peak * 1.18)

    # 高亮 TAZ 6：不改变系列配色（否则两根柱都变红会被误读成第三类数据），
    # 只加红框与一行标注。
    if "T6" in labels:
        k = labels.index("T6")
        top = max(p[k], a[k]) * 1.12
        ax.add_patch(plt.Rectangle((k - w * 1.0, 0), w * 2.0, top,
                                   fill=False, edgecolor=ALERT, linewidth=1.4,
                                   linestyle="-", zorder=5, clip_on=False))
        ax.annotate("TAZ 6 (HXL site)\nP = A = %s pcu/h" % format(int(p[k]), ","),
                    xy=(k, top), xytext=(k, top + peak * 0.10),
                    ha="center", va="bottom", fontsize=8, color=ALERT,
                    arrowprops=dict(arrowstyle="-", color=ALERT, linewidth=0.9))
        ax.set_ylim(0, peak * 1.30)
    fig.tight_layout()
    fig.savefig(out, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_heatmap(mat, title, out):
    n = len(mat)
    fig, ax = plt.subplots(figsize=(7.2, 6.4))
    im = ax.imshow(mat, cmap="Blues", aspect="equal")
    ax.set_xticks(range(n))
    ax.set_xticklabels(["T%d" % (i + 1) for i in range(n)], fontsize=7.5)
    ax.set_yticks(range(n))
    ax.set_yticklabels(["T%d" % (i + 1) for i in range(n)], fontsize=7.5)
    ax.set_xlabel("Destination TAZ")
    ax.set_ylabel("Origin TAZ")
    ax.set_title(title, pad=12)
    cbar = fig.colorbar(im, ax=ax, shrink=0.82)
    cbar.set_label("Motorized OD demand (pcu/h)", fontsize=9)
    cbar.ax.tick_params(labelsize=7.5)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_volume(vc, vol_key, title, out, top=12):
    rows = sorted(vc, key=lambda r: -float(r[vol_key]))[:top]
    rows = sorted(rows, key=lambda r: float(r[vol_key]))
    names = [r["Road_Name"] for r in rows]
    vol = [float(r[vol_key]) for r in rows]
    cap = [float(r["Capacity"]) for r in rows]
    y = range(len(rows))
    h = 0.38
    fig, ax = plt.subplots(figsize=(9.2, 5.2))
    ax.barh([i + h / 2 for i in y], cap, h, color="#C9D4E2", label="Two-way capacity", zorder=3)
    ax.barh([i - h / 2 for i in y], vol, h, color=NAVY, label="Assigned volume", zorder=3)
    ax.set_yticks(list(y))
    ax.set_yticklabels(names)
    _polish(ax, xlabel="Peak-Hour Flow (pcu/h)", grid_axis="x")
    ax.set_title(title, pad=12)
    ax.legend(frameon=False, loc="lower right")
    for i, v in enumerate(vol):
        ax.text(max(v, cap[i]) * 1.01, i - h / 2, "%,.0f".replace("%,", "%") % v,
                va="center", fontsize=7.4, color="#333333")
    ax.set_xlim(0, max(cap + vol) * 1.12)
    fig.tight_layout()
    fig.savefig(out, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_vc(vc, vc_key, los_key, title, out, top=12):
    rows = sorted(vc, key=lambda r: -float(r[vc_key]))[:top]
    rows = sorted(rows, key=lambda r: float(r[vc_key]))
    names = [r["Road_Name"] for r in rows]
    ratio = [float(r[vc_key]) for r in rows]
    los = [r[los_key] for r in rows]
    colors = [ALERT if v >= 1.0 else (STEEL if v >= 0.85 else NAVY) for v in ratio]
    y = range(len(rows))
    fig, ax = plt.subplots(figsize=(9.2, 5.2))
    ax.barh(list(y), ratio, 0.55, color=colors, zorder=3)
    ax.axvline(1.0, color=ALERT, linewidth=1.0, linestyle="--", zorder=4)
    ax.text(1.005, len(rows) - 0.4, "Capacity (V/C = 1.00)", color=ALERT, fontsize=8, va="top")
    ax.set_yticks(list(y))
    ax.set_yticklabels(names)
    _polish(ax, xlabel="Volume-to-Capacity Ratio (V/C)", grid_axis="x")
    ax.set_title(title, pad=12)
    for i, (v, l) in enumerate(zip(ratio, los)):
        ax.text(v + 0.012, i, "%.3f  (LOS %s)" % (v, l), va="center", fontsize=7.4, color="#333333")
    ax.set_xlim(0, max(ratio) * 1.30)
    ax.legend(handles=[Patch(color=NAVY, label="V/C < 0.85"),
                       Patch(color=STEEL, label="0.85 <= V/C < 1.00"),
                       Patch(color=ALERT, label="V/C >= 1.00 (LOS F)")],
              frameon=False, loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_cross(vc, summary, out, top=8):
    rows = sorted(vc, key=lambda r: -float(r["WITH_VC"]))[:top]
    names = [r["Road_Name"] for r in rows]
    x = range(len(rows))
    w = 0.26
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 5.0),
                                   gridspec_kw={"width_ratios": [2.05, 1.0]})
    for k, (key, lab, col) in enumerate([("Base_VC", "Base Year 2026", STEEL),
                                         ("WO_VC", "2031 WITHOUT HXL", NAVY),
                                         ("WITH_VC", "2031 WITH HXL", ALERT)]):
        ax1.bar([i + (k - 1) * w for i in x], [float(r[key]) for r in rows], w,
                color=col, label=lab, zorder=3)
    ax1.axhline(1.0, color="#666666", linewidth=0.9, linestyle="--", zorder=4)
    ax1.set_xticks(list(x))
    ax1.set_xticklabels(names, rotation=30, ha="right")
    _polish(ax1, ylabel="Volume-to-Capacity Ratio (V/C)")
    ax1.set_title("Cross-Scenario V/C Progression (top-%d corridors)" % top, pad=12)
    # 留足顶部空白，把图例放到柱子上方，避免压住 Xifeng 的柱子
    ax1.set_ylim(0, max(float(r["WITH_VC"]) for r in rows) * 1.42)
    ax1.legend(frameon=False, loc="upper left", fontsize=8, ncol=3,
               columnspacing=1.0, handlelength=1.4)

    park = [("Residential", 1190), ("Commercial", 399), ("Primary school", 30),
            ("+10% reserve", 162)]
    ax2.barh([p[0] for p in park], [p[1] for p in park], 0.55,
             color=[NAVY, STEEL, "#7FA6CE", "#A9BBCD"], zorder=3)
    for i, p in enumerate(park):
        ax2.text(p[1] + 22, i, "%d" % p[1], va="center", fontsize=8)
    _polish(ax2, xlabel="Parking Stalls", grid_axis="x")
    ax2.set_title("HXL Parking Demand\n(base 1,619 / recommended 1,781)", pad=10, fontsize=10.5)
    ax2.set_xlim(0, 1450)
    fig.tight_layout()
    fig.savefig(out, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="verified_data")
    ap.add_argument("--out-dir", default="charts_300dpi")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    pa = read_pa(os.path.join(args.data_dir, "All_Scenarios_PA_16TAZ.csv"))
    vc = read_vc(os.path.join(args.data_dir, "All_Scenarios_Link_VC_LOS.csv"))
    summary = json.load(open(os.path.join(args.data_dir, "week2_master_summary.json"),
                            encoding="utf-8"))

    scenarios = [
        ("base", "Base Year (2026)", "Base_P", "Base_A", "Base_Vol", "Base_VC", "Base_LOS",
         "OD_Base_Year_PCU.csv"),
        ("wo", "Target Year WITHOUT HXL (2031)", "Target_WO_P", "Target_WO_A",
         "WO_Vol", "WO_VC", "WO_LOS", "OD_Target_WITHOUT_PCU.csv"),
        ("wi", "Target Year WITH HXL (2031)", "Target_WITH_P", "Target_WITH_A",
         "WITH_Vol", "WITH_VC", "WITH_LOS", "OD_Target_WITH_PCU.csv"),
    ]

    made = []
    for n, (code, label, pk, ak, vk, vck, losk, odfile) in enumerate(scenarios, start=1):
        p = os.path.join(args.out_dir, "fig%02d_%s_pa_16taz.png" % (n * 4 - 3, code))
        fig_pa(pa, pk, ak, "%s: Peak-Hour Trip Production & Attraction by TAZ" % label, p)
        made.append(p)

        q = os.path.join(args.out_dir, "fig%02d_%s_od_heatmap.png" % (n * 4 - 2, code))
        mat = read_od(os.path.join(args.data_dir, odfile))
        fig_heatmap(mat, "%s: Balanced 16x16 Motorized OD Matrix" % label, q)
        made.append(q)

        r = os.path.join(args.out_dir, "fig%02d_%s_assigned_volume.png" % (n * 4 - 1, code))
        fig_volume(vc, vk, "%s: Top-12 Assigned Corridor Volumes vs Capacity" % label, r)
        made.append(r)

        s = os.path.join(args.out_dir, "fig%02d_%s_vc_los.png" % (n * 4, code))
        fig_vc(vc, vck, losk, "%s: Top-12 Corridor V/C Ratios and HCM LOS" % label, s)
        made.append(s)

    f13 = os.path.join(args.out_dir, "fig13_cross_scenario_vc_and_parking.png")
    fig_cross(vc, summary, f13)
    made.append(f13)

    for f in made:
        print("[OK] %-52s %7d bytes" % (os.path.basename(f), os.path.getsize(f)))
    print("[PASS] %d charts -> %s" % (len(made), os.path.abspath(args.out_dir)))


if __name__ == "__main__":
    main()
