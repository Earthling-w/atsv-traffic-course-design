# -*- coding: utf-8 -*-
"""
chart_factory.py — Compact, Publication-Grade Matplotlib Chart Factory for Course Designs.

Produces crisp 150-DPI PNGs that keep final Word reports comfortably under 4.5 MB.
"""
import os
from typing import Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def _configure_style() -> None:
    plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.alpha"] = 0.25


def plot_sensitivity_curve(
    x_vals: List[float],
    series_dict: Dict[str, List[float]],
    title: str,
    xlabel: str,
    ylabel: str,
    out_path: str,
    dpi: int = 150,
) -> str:
    """Generate a multi-series line chart for parameter sweeps (sat flow, cycle, bay length, split)."""
    _configure_style()
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=dpi)
    markers = ["o", "s", "^", "D", "v", "P"]
    for idx, (label, y_vals) in enumerate(series_dict.items()):
        ax.plot(x_vals, y_vals, marker=markers[idx % len(markers)], linewidth=2.0, markersize=5.5, label=label)
    ax.set_title(title, fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel(xlabel, fontsize=10)
    ax.set_ylabel(ylabel, fontsize=10)
    ax.legend(frameon=True, fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    return out_path


def plot_grouped_bars(
    categories: List[str],
    series_dict: Dict[str, List[float]],
    title: str,
    ylabel: str,
    out_path: str,
    dpi: int = 150,
) -> str:
    """Generate a grouped bar chart for multi-scenario comparison (Before vs. After, Control Modes, Partitioning)."""
    _configure_style()
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    n_cat = len(categories)
    n_ser = max(1, len(series_dict))
    width = 0.78 / float(n_ser)
    fig, ax = plt.subplots(figsize=(7.6, 4.3), dpi=dpi)
    for idx, (label, vals) in enumerate(series_dict.items()):
        xs = [i + (idx - (n_ser - 1) / 2.0) * width for i in range(n_cat)]
        bars = ax.bar(xs, vals, width=width, label=label)
        for b in bars:
            h = b.get_height()
            ax.annotate(
                "{:.1f}".format(h),
                xy=(b.get_x() + b.get_width() / 2.0, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=7.5,
            )
    ax.set_xticks(list(range(n_cat)))
    ax.set_xticklabels(categories, rotation=15 if n_cat > 5 else 0, fontsize=9)
    ax.set_title(title, fontsize=12, fontweight="bold", pad=10)
    ax.set_ylabel(ylabel, fontsize=10)
    ax.legend(frameon=True, fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    return out_path
