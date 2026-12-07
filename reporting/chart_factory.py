# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def _configure_academic_style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.edgecolor": "#222222",
        "axes.linewidth": 0.9,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "grid.linestyle": "--",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })


def plot_scenario_kpi_comparison(
    intersections: List[str],
    base_delays: List[float],
    opt_delays: List[float],
    out_png: Path,
    dpi: int = 300,
) -> Path:
    """Generate publication-grade grouped bar chart comparing Baseline vs Optimized delay."""
    _configure_academic_style()
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    x = np.arange(len(intersections))
    w = 0.34
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    b1 = ax.bar(x - w / 2, base_delays, width=w, label="Baseline (BASE)", color="#4A6FA5", edgecolor="#222222", linewidth=0.7)
    b2 = ax.bar(x + w / 2, opt_delays, width=w, label="Optimized (OPT)", color="#2E8B57", edgecolor="#222222", linewidth=0.7)

    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(
                "%.1f" % h,
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8.5,
            )

    ax.set_ylabel("Average Control Delay (s/veh)", fontsize=10)
    ax.set_title("Intersection Control Delay Comparison: Baseline vs. Optimized", fontsize=11, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(intersections, fontsize=9.5)
    ax.set_ylim(0, max(max(base_delays or [10]), max(opt_delays or [10])) * 1.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=False, loc="upper right", fontsize=9)
    fig.tight_layout()
    fig.savefig(str(out_png), dpi=dpi, facecolor="white")
    plt.close(fig)
    return out_png


def plot_geh_validation_chart(geh_details: List[Dict[str, object]], out_png: Path, dpi: int = 300) -> Path:
    """Generate GEH calibration diagnostic bar chart with threshold line at GEH = 5.0."""
    _configure_academic_style()
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    labels = [str(d["link_id"]) for d in geh_details]
    vals = [float(d["geh"]) for d in geh_details]
    colors = ["#2E8B57" if v < 5.0 else "#C0392B" for v in vals]

    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    ax.bar(labels, vals, color=colors, edgecolor="#222222", linewidth=0.7)
    ax.axhline(5.0, color="#C0392B", linestyle="--", linewidth=1.2, label="GEH = 5.0 Threshold")
    ax.set_ylabel("GEH Statistic", fontsize=10)
    ax.set_title("TransCAD vs. VISSIM Link Volume Calibration (GEH)", fontsize=11, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(str(out_png), dpi=dpi, facecolor="white")
    plt.close(fig)
    return out_png
