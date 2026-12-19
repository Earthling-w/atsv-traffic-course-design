# -*- coding: utf-8 -*-
"""
ATSV v1.49 Week-2 Visual & Pagination Fixes:
  1. Western Residential Grid proof plot with strict equal-aspect tight bounding box
     (x in [302750, 303250], y in [3783680, 3784680]) — eliminates the 4,000 m horizontal blank squash.
  2. Helper keep_figure_with_caption() setting keep_with_next=True on every Word picture paragraph
     so Figure 1 is never split from its caption across pages.
"""

from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


WEST_XMIN, WEST_XMAX = 302750.0, 303250.0
WEST_YMIN, WEST_YMAX = 3783680.0, 3784680.0


def render_west_grid_tight_bbox(
    r0_segments: List[List[Tuple[float, float]]],
    r4_segments: List[List[Tuple[float, float]]],
    locked_pts: List[Tuple[float, float]],
    out_png: Path,
) -> Dict[str, Any]:
    """Render side-by-side Western Residential Grid proof with tight UTM49N bounds (zero blank squash)."""
    fig, axes = plt.subplots(1, 2, figsize=(10.2, 6.2), dpi=300)
    titles = [
        "R0 Raw Western Grid (UTM49N Tight View)",
        "R4 Junction-Locked Western Grid (Drift <= 2.0 m)",
    ]
    colors = ["#64748B", "#1E3A5F"]
    for ax, segs, title, col in zip(axes, (r0_segments, r4_segments), titles, colors):
        for seg in segs:
            if len(seg) >= 2:
                xs = [p[0] for p in seg]
                ys = [p[1] for p in seg]
                ax.plot(xs, ys, color=col, lw=0.95)
        if locked_pts:
            lx = [p[0] for p in locked_pts if WEST_XMIN <= p[0] <= WEST_XMAX and WEST_YMIN <= p[1] <= WEST_YMAX]
            ly = [p[1] for p in locked_pts if WEST_XMIN <= p[0] <= WEST_XMAX and WEST_YMIN <= p[1] <= WEST_YMAX]
            ax.scatter(lx, ly, s=12, c="#F59E0B", edgecolors="#78350F", linewidths=0.4, zorder=4)
        ax.set_xlim(WEST_XMIN, WEST_XMAX)
        ax.set_ylim(WEST_YMIN, WEST_YMAX)
        ax.set_aspect("equal", adjustable="box")
        ax.set_title(title, fontsize=9.5, fontweight="bold")
        ax.set_xlabel("UTM49N Easting (m)", fontsize=8.5)
        ax.set_ylabel("UTM49N Northing (m)", fontsize=8.5)
        ax.tick_params(labelsize=7.5)
        ax.grid(alpha=0.25)

    fig.suptitle("Western Residential Grid Integrity Proof (Locked Junctions in Amber)", fontsize=11.0, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=300, bbox_inches="tight")
    plt.close(fig)
    return {
        "out_png": str(out_png),
        "xlim": [WEST_XMIN, WEST_XMAX],
        "ylim": [WEST_YMIN, WEST_YMAX],
        "x_span_m": WEST_XMAX - WEST_XMIN,
    }


def add_figure_kept_with_caption(doc: Any, img_path: Path, caption_text: str, width_in: float = 6.0) -> None:
    """Insert a picture + centered caption into a python-docx Document with keep_with_next=True."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches

    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(img_path), width=Inches(width_in))

    p_cap = doc.add_paragraph(caption_text)
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.keep_together = True
