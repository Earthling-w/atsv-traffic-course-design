# -*- coding: utf-8 -*-
"""ATSV v1.55 Precision 3-Stage Paired Ablation, Statistical Engine & 300-DPI Charts.

Zero SciPy dependency (pure Python 3.8.10 stdlib + matplotlib).
Eliminates cross-table rounding drift by computing all percentage changes from
exact unrounded multi-seed means and reporting paired t-test p-values, 95% CIs,
and Cohen's dz across matched random seeds (42, 77, 108).
"""
import math
from pathlib import Path
from typing import Dict, List, Any, Tuple

# Exact two-tailed critical t values at alpha=0.05 (95% CI) for df=1..10
T_CRIT_95 = {
    1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
    6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
}

FAC_IDS = ("F01", "F02", "F03", "F04", "F05")
METRICS = ("veh_count", "avg_delay_s", "avg_queue_m", "avg_tt_s", "avg_speed_kmh")


def los_from_delay(delay_s: float) -> str:
    if delay_s <= 10.0:
        return "A"
    if delay_s <= 20.0:
        return "B"
    if delay_s <= 35.0:
        return "C"
    if delay_s <= 55.0:
        return "D"
    if delay_s <= 80.0:
        return "E"
    return "F"


def two_tailed_t_pvalue(t_stat: float, df: int) -> float:
    """Exact two-tailed Student-t p-value in pure Python (no SciPy)."""
    t = abs(float(t_stat))
    if df <= 0:
        return 1.0
    if t == 0.0:
        return 1.0
    if df == 1:
        return max(0.0, min(1.0, 1.0 - (2.0 / math.pi) * math.atan(t)))
    if df == 2:
        # Exact analytical CDF for Student-t with df=2: F(t) = 0.5 + t / (2*sqrt(2 + t^2))
        return max(0.0, min(1.0, 1.0 - t / math.sqrt(2.0 + t * t)))
    # High-precision composite Simpson integration of Student-t PDF on [0, t]
    c = math.lgamma((df + 1.0) / 2.0) - math.lgamma(df / 2.0) - 0.5 * math.log(df * math.pi)
    coef = math.exp(c)
    n_steps = 400
    h = t / n_steps

    def pdf(x: float) -> float:
        return coef * ((1.0 + (x * x) / df) ** (-(df + 1.0) / 2.0))

    s = pdf(0.0) + pdf(t)
    for k in range(1, n_steps):
        s += (4.0 if k % 2 == 1 else 2.0) * pdf(k * h)
    area = (h / 3.0) * s
    return max(0.0, min(1.0, 1.0 - 2.0 * area))


def paired_stats(base_vals: List[float], opt_vals: List[float]) -> Dict[str, Any]:
    """Compute exact paired statistics across matched seeds."""
    assert len(base_vals) == len(opt_vals) and len(base_vals) >= 2
    n = len(base_vals)
    df = n - 1
    b_mean = sum(base_vals) / n
    o_mean = sum(opt_vals) / n
    b_sd = math.sqrt(sum((x - b_mean) ** 2 for x in base_vals) / df)
    o_sd = math.sqrt(sum((x - o_mean) ** 2 for x in opt_vals) / df)

    diffs = [o - b for b, o in zip(base_vals, opt_vals)]
    d_mean = sum(diffs) / n
    d_sd = math.sqrt(sum((d - d_mean) ** 2 for d in diffs) / df)
    se = d_sd / math.sqrt(n) if d_sd > 0 else 0.0
    t_stat = (d_mean / se) if se > 1e-12 else (999.0 if abs(d_mean) > 1e-12 else 0.0)
    p_val = two_tailed_t_pvalue(t_stat, df)
    dz = (d_mean / d_sd) if d_sd > 1e-12 else 0.0
    t_crit = T_CRIT_95.get(df, 2.2622)
    ci_lo = d_mean - t_crit * se
    ci_hi = d_mean + t_crit * se

    # ALWAYS compute pct change from exact unrounded means to prevent table drift
    pct_exact = ((o_mean - b_mean) / b_mean * 100.0) if abs(b_mean) > 1e-12 else 0.0
    all_same_dir = all(d > 0 for d in diffs) or all(d < 0 for d in diffs)

    return {
        "n": n,
        "df": df,
        "base_mean": round(b_mean, 4),
        "base_sd": round(b_sd, 4),
        "opt_mean": round(o_mean, 4),
        "opt_sd": round(o_sd, 4),
        "delta_mean": round(d_mean, 4),
        "delta_sd": round(d_sd, 4),
        "ci95_lo": round(ci_lo, 4),
        "ci95_hi": round(ci_hi, 4),
        "pct_change": round(pct_exact, 1),
        "t_stat": round(t_stat, 3),
        "p_value": round(p_val, 5),
        "cohens_dz": round(dz, 2),
        "all_seeds_same_dir": all_same_dir,
    }


def compute_3stage_ablation(
    s0_seeds: Dict[int, Dict[str, Any]],
    s1_seeds: Dict[int, Dict[str, Any]],
    s2_seeds: Dict[int, Dict[str, Any]],
) -> Dict[str, Any]:
    """Build exact 3-stage paired factorial ablation across common sorted seeds.

    Each stage dict maps seed -> {"network": {...}, "per_facility": {"F01": {...}, ...}}.
    """
    common_seeds = sorted(set(s0_seeds.keys()) & set(s1_seeds.keys()) & set(s2_seeds.keys()))
    assert len(common_seeds) >= 2, "Need at least 2 common seeds across S0, S1, S2"

    def _block(getter) -> Dict[str, Any]:
        out = {}
        for m in METRICS:
            v0 = [float(getter(s0_seeds[s])[m]) for s in common_seeds]
            v1 = [float(getter(s1_seeds[s])[m]) for s in common_seeds]
            v2 = [float(getter(s2_seeds[s])[m]) for s in common_seeds]
            st_01 = paired_stats(v0, v1)
            st_12 = paired_stats(v1, v2)
            st_02 = paired_stats(v0, v2)
            dtot = st_02["delta_mean"]
            geom_share = round((st_01["delta_mean"] / dtot) * 100.0, 1) if abs(dtot) > 1e-9 else 0.0
            sig_share = round((st_12["delta_mean"] / dtot) * 100.0, 1) if abs(dtot) > 1e-9 else 0.0
            out[m] = {
                "s0_mean": st_01["base_mean"],
                "s0_sd": st_01["base_sd"],
                "s1_mean": st_01["opt_mean"],
                "s1_sd": st_01["opt_sd"],
                "s2_mean": st_02["opt_mean"],
                "s2_sd": st_02["opt_sd"],
                "s0_to_s1": st_01,
                "s1_to_s2": st_12,
                "s0_to_s2": st_02,
                "geom_share_pct": geom_share,
                "signal_share_pct": sig_share,
            }
        return out

    net = _block(lambda d: d["network"])
    per_fac = {}
    for fid in FAC_IDS:
        fb = _block(lambda d, f=fid: d["per_facility"][f])
        fb["los_s0"] = los_from_delay(fb["avg_delay_s"]["s0_mean"])
        fb["los_s1"] = los_from_delay(fb["avg_delay_s"]["s1_mean"])
        fb["los_s2"] = los_from_delay(fb["avg_delay_s"]["s2_mean"])
        per_fac[fid] = fb

    net["los_s0"] = los_from_delay(net["avg_delay_s"]["s0_mean"])
    net["los_s1"] = los_from_delay(net["avg_delay_s"]["s1_mean"])
    net["los_s2"] = los_from_delay(net["avg_delay_s"]["s2_mean"])

    all5_s2_better = all(
        per_fac[f]["avg_delay_s"]["s2_mean"] < per_fac[f]["avg_delay_s"]["s0_mean"]
        and per_fac[f]["avg_queue_m"]["s2_mean"] < per_fac[f]["avg_queue_m"]["s0_mean"]
        and per_fac[f]["avg_tt_s"]["s2_mean"] < per_fac[f]["avg_tt_s"]["s0_mean"]
        for f in FAC_IDS
    )
    s2_beats_s1_net = net["avg_delay_s"]["s2_mean"] < net["avg_delay_s"]["s1_mean"]
    s2_net_los_c_or_better = net["avg_delay_s"]["s2_mean"] <= 35.0
    s2_all_seeds_under_55 = all(
        float(s2_seeds[s]["network"]["avg_delay_s"]) < 55.0 for s in common_seeds
    )

    gate = (
        "V155_3STAGE_OPT_PASS"
        if (all5_s2_better and s2_beats_s1_net and s2_all_seeds_under_55)
        else "V155_3STAGE_OPT_FAIL"
    )
    return {
        "seeds": common_seeds,
        "gate_status": gate,
        "all5_s2_better_than_s0": all5_s2_better,
        "s2_beats_s1_network_delay": s2_beats_s1_net,
        "s2_network_los_c_or_better": s2_net_los_c_or_better,
        "s2_all_seeds_under_55s": s2_all_seeds_under_55,
        "network": net,
        "per_facility": per_fac,
    }


def extract_fzp_time_series_60s(fzp_path: Path, free_flow_kmh: float = 50.0) -> List[Dict[str, Any]]:
    """Extract 60-second binned network mean speed and delay proxy (120-600 s) from a VISSIM .fzp file."""
    fzp_path = Path(fzp_path)
    bins = {b: {"speeds": [], "stopped": 0, "total": 0} for b in range(120, 600, 60)}
    header_cols = None
    t_idx = v_idx = None

    with fzp_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("*"):
                continue
            if s.startswith("$VEHICLE:"):
                header_cols = [c.strip().upper() for c in s.split(":", 1)[1].split(";")]
                for idx, col in enumerate(header_cols):
                    if col in ("SIMSEC", "SIM_SEC"):
                        t_idx = idx
                    elif col == "SPEED":
                        v_idx = idx
                continue
            if header_cols is None or t_idx is None or v_idx is None:
                continue
            parts = s.split(";")
            if len(parts) <= max(t_idx, v_idx):
                continue
            try:
                t = float(parts[t_idx])
                v = float(parts[v_idx])
            except ValueError:
                continue
            if 120.0 <= t < 600.0:
                b = int((t - 120.0) // 60.0) * 60 + 120
                if b in bins:
                    bins[b]["speeds"].append(v)
                    bins[b]["total"] += 1
                    if v < 5.0:
                        bins[b]["stopped"] += 1

    rows = []
    for b in sorted(bins.keys()):
        sp = bins[b]["speeds"]
        mean_v = (sum(sp) / len(sp)) if sp else 0.0
        # Delay index per minute relative to 50 km/h free-flow
        stop_ratio = (bins[b]["stopped"] / float(bins[b]["total"])) if bins[b]["total"] else 0.0
        delay_ratio = max(0.0, 1.0 - min(mean_v, free_flow_kmh) / free_flow_kmh)
        rows.append({
            "bin_start_s": b,
            "bin_end_s": b + 60,
            "mean_speed_kmh": round(mean_v, 2),
            "stop_ratio_pct": round(stop_ratio * 100.0, 1),
            "delay_index_pct": round(delay_ratio * 100.0, 1),
            "samples": bins[b]["total"],
        })
    return rows


def render_3stage_kpi_chart(ablation: Dict[str, Any], out_png: Path) -> Path:
    """Render 300-DPI 3-stage grouped bar chart (S0 vs S1 vs S2) with +/-SD error bars."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    labels = list(FAC_IDS) + ["Network"]
    x = np.arange(len(labels))
    w = 0.25

    panels = [
        ("avg_delay_s", "Average Delay (s)", 1),
        ("avg_queue_m", "Average Queue (m)", 1),
        ("avg_tt_s", "Average Travel Time (s)", 1),
        ("veh_count", "Throughput (veh)", 0),
    ]
    colors = ("#B91C1C", "#D97706", "#047857")
    stage_names = (
        "S0: Baseline (C=120 s)",
        "S1: Geometry Only (C=120 s)",
        "S2: Geom + Green-Wave (C=80 s)",
    )

    fig, axes = plt.subplots(2, 2, figsize=(11.0, 6.4), dpi=300)
    for ax, (metric, title, dec) in zip(axes.flat, panels):
        for idx, (sk, col, sname) in enumerate(zip(("s0", "s1", "s2"), colors, stage_names)):
            means = [ablation["per_facility"][f][metric][sk + "_mean"] for f in FAC_IDS]
            means.append(ablation["network"][metric][sk + "_mean"])
            sds = [ablation["per_facility"][f][metric][sk + "_sd"] for f in FAC_IDS]
            sds.append(ablation["network"][metric][sk + "_sd"])
            bars = ax.bar(
                x + (idx - 1) * w, means, width=w, color=col, alpha=0.92,
                yerr=sds, capsize=2.2, error_kw={"elinewidth": 0.8, "ecolor": "#1E293B"},
                label=sname if metric == "avg_delay_s" else None,
            )
            for b, val in zip(bars, means):
                fmt = "{:.0f}" if dec == 0 else "{:.1f}"
                ax.text(
                    b.get_x() + b.get_width() / 2.0,
                    b.get_height() + max(means) * 0.03,
                    fmt.format(val),
                    ha="center", va="bottom", fontsize=5.8, color="#0F172A",
                )
        ax.set_title(title, fontsize=9.5, fontweight="bold", pad=6)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8.0)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.set_ylim(0, ax.get_ylim()[1] * 1.16)
        if metric == "avg_delay_s":
            ax.axhline(55.0, color="#991B1B", linestyle=":", linewidth=0.9, alpha=0.75)
            ax.axhline(35.0, color="#065F46", linestyle=":", linewidth=0.9, alpha=0.75)
            ax.legend(fontsize=6.8, loc="upper left", frameon=True)

    fig.suptitle(
        "Three-Stage Controlled Comparison (3-Seed Mean +/- SD, 6,080.00 veh/h)",
        fontsize=10.5, fontweight="bold", y=0.985,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(str(out_png), dpi=300)
    plt.close(fig)
    return out_png


def render_greenwave_and_timeseries_chart(
    ts_s0: List[Dict[str, Any]],
    ts_s1: List[Dict[str, Any]],
    ts_s2: List[Dict[str, Any]],
    out_png: Path,
    cycle_s: float = 80.0,
    g_main_s: float = 44.0,
    offsets: Tuple[float, float, float] = (0.0, 40.0, 0.0),
) -> Path:
    """Render 300-DPI dual chart: Left = Xifeng Rd. Time-Space Green Wave; Right = 60s Dynamic Speed/Congestion."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.3), dpi=300)

    # Left panel: Time-Space Diagram (x in [0, 700] m, t in [0, 160] s)
    node_x = [0.0, 350.0, 700.0]
    node_names = ["F03 (x=0 m)", "F04 (x=350 m)", "F05 (x=700 m)"]
    for nx, off, nm in zip(node_x, offsets, node_names):
        for cyc in range(-1, 3):
            g_start = cyc * cycle_s + off
            g_end = g_start + g_main_s
            r_start = g_end
            r_end = g_start + cycle_s
            if g_end > 0 and g_start < 160:
                ax1.plot([max(0, g_start), min(160, g_end)], [nx, nx], color="#15803D", linewidth=4.5, solid_capstyle="butt")
            if r_end > 0 and r_start < 160:
                ax1.plot([max(0, r_start), min(160, r_end)], [nx, nx], color="#DC2626", linewidth=3.0, solid_capstyle="butt")
    # Plot EB & WB green-wave progression bands at 42 km/h (30 s per 350 m)
    t_leg = 30.0
    ax1.fill([10, 34, 34 + 2 * t_leg, 10 + 2 * t_leg], [0, 0, 700, 700], color="#10B981", alpha=0.22, label="EB Green Wave (24 s band)")
    ax1.fill([10, 34, 34 + 2 * t_leg, 10 + 2 * t_leg], [700, 700, 0, 0], color="#2563EB", alpha=0.18, label="WB Green Wave (24 s band)")
    ax1.set_xlim(0, 160)
    ax1.set_ylim(-60, 760)
    ax1.set_yticks(node_x)
    ax1.set_yticklabels(node_names, fontsize=8.0)
    ax1.set_xlabel("Time (s) — Two Cycles (C = 80 s, Offsets = 0 / 40 / 0 s)", fontsize=8.5)
    ax1.set_title("Xifeng Rd. Two-Way Green-Wave Time-Space Diagram", fontsize=9.5, fontweight="bold")
    ax1.grid(True, linestyle="--", alpha=0.3)
    ax1.legend(fontsize=7.2, loc="upper right")

    # Right panel: 60-s binned network mean speed evolution (120-600 s)
    t_mid = [r["bin_start_s"] + 30 for r in ts_s0]
    ax2.plot(t_mid, [r["mean_speed_kmh"] for r in ts_s0], "-o", color="#B91C1C", linewidth=1.8, markersize=4.5, label="S0: Baseline (C=120 s)")
    ax2.plot(t_mid, [r["mean_speed_kmh"] for r in ts_s1], "-s", color="#D97706", linewidth=1.8, markersize=4.5, label="S1: Geometry Only (C=120 s)")
    ax2.plot(t_mid, [r["mean_speed_kmh"] for r in ts_s2], "-^", color="#047857", linewidth=2.0, markersize=5.0, label="S2: Geom + Green-Wave (C=80 s)")
    ax2.set_xlabel("Simulation Evaluation Time (s, 60 s bins after 120 s warm-up)", fontsize=8.5)
    ax2.set_ylabel("Network Mean Speed (km/h)", fontsize=8.5)
    ax2.set_title("Dynamic Network Speed Evolution (120-600 s)", fontsize=9.5, fontweight="bold")
    ax2.grid(True, linestyle="--", alpha=0.35)
    ax2.legend(fontsize=7.2, loc="best")

    plt.tight_layout()
    fig.savefig(str(out_png), dpi=300)
    plt.close(fig)
    return out_png
