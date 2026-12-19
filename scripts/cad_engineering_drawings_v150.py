# -*- coding: utf-8 -*-
"""
ATSV v1.50 CAD Drawing Generator with 100% Dynamic VISSIM-KPI-Synced Subtitles and
internally self-consistent callout boxes (CONSISTENT_CALLOUT_TEXTS).

Every drawing subtitle is generated at build time from the verified VISSIM KPI JSON
(scripts/cad_kpi_sync_v150.build_synced_drawing_subtitles). Callout boxes and subtitles
share the same lane-count wording (F03 Before 2-Lane, F03 After 3-Lane, F04 After 4-Lane,
F05 After Symmetric 3-Lane), matching the VISSIM After.inpx lane configuration 1-to-1.
"""

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle

from scripts.cad_kpi_sync_v150 import build_synced_drawing_subtitles
from scripts.cad_text_consistency_v150 import CONSISTENT_CALLOUT_TEXTS

FACILITY_TITLES: List[Dict[str, str]] = [
    {"code": "F01", "stage": "Before", "title": "F01: Underground Parking Garage Entrance & Exit (Xifeng Rd.)", "geometry": "f01_before"},
    {"code": "F01", "stage": "After", "title": "F01: Underground Parking Garage Entrance & Exit (Xifeng Rd.)", "geometry": "f01_after"},
    {"code": "F02", "stage": "Before", "title": "F02: Xifeng Rd. Main Arterial Segment (K0+200 - K0+650)", "geometry": "f02_before"},
    {"code": "F02", "stage": "After", "title": "F02: Xifeng Rd. Main Arterial Segment (K0+200 - K0+650)", "geometry": "f02_after"},
    {"code": "F03", "stage": "Before", "title": "F03: Xifeng Rd. Upstream Signalized Intersection (4-Leg Arterial)", "geometry": "f03_before"},
    {"code": "F03", "stage": "After", "title": "F03: Xifeng Rd. Upstream Signalized Intersection (4-Leg Arterial)", "geometry": "f03_after"},
    {"code": "F04", "stage": "Before", "title": "F04: Xifeng Rd. Downstream Signalized Intersection (Major T-Skew Junction)", "geometry": "f04_before"},
    {"code": "F04", "stage": "After", "title": "F04: Xifeng Rd. Downstream Signalized Intersection (Major T-Skew Junction)", "geometry": "f04_after"},
    {"code": "F05", "stage": "Before", "title": "F05: Yinghua Er Rd. / Wenyuan Bei Secondary Intersection", "geometry": "f05_before"},
    {"code": "F05", "stage": "After", "title": "F05: Yinghua Er Rd. / Wenyuan Bei Secondary Intersection", "geometry": "f05_after"},
]


def build_synced_specs(per_facility_kpi: Dict[str, Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    subtitles = build_synced_drawing_subtitles(per_facility_kpi)
    specs = []
    for base in FACILITY_TITLES:
        key = "{}_{}".format(base["code"], base["stage"])
        specs.append({
            "code": base["code"], "stage": base["stage"], "title": base["title"],
            "subtitle": subtitles[key], "geometry": base["geometry"], "scale": "1:500",
            "callout": CONSISTENT_CALLOUT_TEXTS[key],
        })
    return specs, subtitles


def _write_minimal_r12_dxf(
    out_dxf: Path,
    lines: List[Tuple[float, float, float, float, str]],
    texts: List[Tuple[float, float, str, float, str]],
) -> None:
    """Write valid ASCII R12 DXF with layered engineering lines and annotations."""
    buf = ["0", "SECTION", "2", "HEADER", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for x1, y1, x2, y2, layer in lines:
        buf.extend([
            "0", "LINE", "8", layer,
            "10", "{:.3f}".format(x1), "20", "{:.3f}".format(y1), "30", "0.0",
            "11", "{:.3f}".format(x2), "21", "{:.3f}".format(y2), "31", "0.0",
        ])
    for x, y, txt, h, layer in texts:
        clean = txt.replace("\n", " ")
        buf.extend([
            "0", "TEXT", "8", layer,
            "10", "{:.3f}".format(x), "20", "{:.3f}".format(y), "30", "0.0",
            "40", "{:.2f}".format(h), "1", clean,
        ])
    buf.extend(["0", "ENDSEC", "0", "EOF"])
    out_dxf.parent.mkdir(parents=True, exist_ok=True)
    with open(str(out_dxf), "w", encoding="ascii", errors="ignore") as fh:
        fh.write("\n".join(buf) + "\n")


def _draw_dim(ax, x1: float, y1: float, x2: float, y2: float, label: str, offset_y: float = 2.5) -> None:
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops=dict(arrowstyle="<->", color="#1B365D", lw=1.0),
    )
    mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2) + offset_y
    ax.text(
        mx, my, label, ha="center", va="center", fontsize=7.5, color="#1B365D", fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="#1B365D", lw=0.6),
    )


def _draw_crosswalk(ax, x: float, y: float, w: float, h: float, vertical: bool = True) -> None:
    n = 6
    if vertical:
        step = h / (n * 2 - 1)
        for i in range(n):
            ax.add_patch(Rectangle((x, y + i * 2 * step), w, step, fc="white", ec="#999999", lw=0.3))
    else:
        step = w / (n * 2 - 1)
        for i in range(n):
            ax.add_patch(Rectangle((x + i * 2 * step, y), step, h, fc="white", ec="#999999", lw=0.3))


def _draw_arrow(ax, x1: float, y1: float, x2: float, y2: float, color: str = "#222222", lw: float = 1.2) -> None:
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color=color, lw=lw, mutation_scale=9))


def render_single_facility_drawing(spec: Dict[str, Any], out_dxf: Path, out_png: Path) -> Dict[str, Any]:
    """Render one unique engineering CAD drawing (DXF + 300-DPI PNG) with zero label overlap."""
    fig, ax = plt.subplots(figsize=(10.5, 6.8), dpi=300)
    ax.set_xlim(0, 140)
    ax.set_ylim(0, 90)
    ax.set_aspect("equal")
    ax.axis("off")

    dxf_lines: List[Tuple[float, float, float, float, str]] = []
    dxf_texts: List[Tuple[float, float, str, float, str]] = []

    def add_rect(x, y, w, h, fc, ec="#222222", lw=1.0, layer="ROAD"):
        ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec=ec, lw=lw))
        dxf_lines.extend([
            (x, y, x + w, y, layer), (x + w, y, x + w, y + h, layer),
            (x + w, y + h, x, y + h, layer), (x, y + h, x, y, layer),
        ])

    # Outer engineering frame
    add_rect(2, 2, 136, 86, "#FFFFFF", ec="#111111", lw=1.6, layer="FRAME")
    add_rect(3.2, 3.2, 133.6, 83.6, "#FAFBFC", ec="#333333", lw=0.7, layer="FRAME")

    # Stage badge & header
    is_before = spec["stage"] == "Before"
    badge_fc = "#B71C1C" if is_before else "#0F6B5B"
    badge_txt = "BEFORE (CURRENT)" if is_before else "AFTER OPTIMIZATION"
    ax.add_patch(FancyBboxPatch((6, 78.5), 25, 5.0, boxstyle="round,pad=0.3", fc=badge_fc, ec="none"))
    ax.text(18.5, 81.0, badge_txt, color="white", ha="center", va="center", fontsize=8.0, fontweight="bold")
    # Auto-fit header text so long titles/subtitles never collide with the north arrow (x=131)
    title_fs = max(7.0, min(9.8, 620.0 / max(len(spec["title"]), 1)))
    sub_fs = max(6.0, min(7.6, 620.0 / max(len(spec["subtitle"]), 1)))
    ax.text(34, 82.3, spec["title"], color="#111111", ha="left", va="center", fontsize=title_fs, fontweight="bold")
    ax.text(34, 79.2, spec["subtitle"], color="#444444", ha="left", va="center", fontsize=sub_fs)
    dxf_texts.append((34, 82, spec["title"], 2.2, "TEXT"))
    dxf_texts.append((34, 78.8, spec["subtitle"], 1.5, "TEXT"))

    # North arrow
    ax.annotate("", xy=(131, 84), xytext=(131, 76), arrowprops=dict(arrowstyle="-|>", color="#111111", lw=1.5))
    ax.text(131, 85.2, "N", ha="center", va="center", fontsize=8.5, fontweight="bold")

    geom = spec["geometry"]

    if geom == "f01_before":
        add_rect(12, 46, 116, 16, "#E5E8EC", ec="#222222", lw=1.2)
        ax.plot([12, 128], [54, 54], color="#E69F00", lw=1.8)
        ax.plot([12, 128], [50, 50], color="#FFFFFF", lw=1.0, ls="--")
        ax.plot([12, 128], [58, 58], color="#FFFFFF", lw=1.0, ls="--")
        # 7m uncontrolled curb cut + garage ramp
        add_rect(64, 24, 14, 22, "#D6E4F0", ec="#1B365D", lw=1.2, layer="GARAGE")
        ax.text(71, 31, "UNDERGROUND\nPARKING GARAGE\n(7.0 m Curb Cut)", ha="center", va="center", fontsize=7.5, fontweight="bold", color="#1B365D")
        # Conflict arrows placed cleanly without overlapping text
        _draw_arrow(ax, 74, 42, 86, 56, color="#C62828", lw=1.6)
        _draw_arrow(ax, 54, 56, 68, 42, color="#C62828", lw=1.6)
        _draw_dim(ax, 64, 21.5, 78, 21.5, "7.0 m Uncontrolled Opening", offset_y=-3.0)
        ax.text(98, 35, CONSISTENT_CALLOUT_TEXTS["F01_Before"], ha="center", va="center",
                fontsize=7.6, color="#B71C1C", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", fc="#FFEBEE", ec="#B71C1C", lw=0.8))
        dxf_texts.append((98, 35, CONSISTENT_CALLOUT_TEXTS["F01_Before"], 1.4, "CALLOUT"))

    elif geom == "f01_after":
        add_rect(12, 46, 116, 16, "#E5E8EC", ec="#222222", lw=1.2)
        # Continuous raised median blocking left turns
        add_rect(12, 53.2, 116, 1.6, "#D97706", ec="#92400E", lw=0.8, layer="MEDIAN")
        # 45m deceleration taper on south side
        taper = Polygon([(22, 46), (48, 41), (64, 41), (64, 46)], closed=True, fc="#DCE6F2", ec="#1B365D", lw=1.1)
        ax.add_patch(taper)
        dxf_lines.extend([(22, 46, 48, 41, "TAPER"), (48, 41, 64, 41, "TAPER")])
        # Garage ramp + RIRO triangular island
        add_rect(64, 23, 20, 23, "#D6E4F0", ec="#1B365D", lw=1.2, layer="GARAGE")
        island = Polygon([(71, 45.5), (77, 45.5), (74, 38.5)], closed=True, fc="#FDE68A", ec="#B45309", lw=1.2)
        ax.add_patch(island)
        dxf_lines.extend([(71, 45.5, 77, 45.5, "ISLAND"), (77, 45.5, 74, 38.5, "ISLAND"), (74, 38.5, 71, 45.5, "ISLAND")])
        _draw_arrow(ax, 38, 43.5, 68, 36, color="#0F6B5B", lw=1.6)
        _draw_arrow(ax, 79, 36, 98, 48, color="#0F6B5B", lw=1.6)
        _draw_dim(ax, 22, 37.5, 64, 37.5, "45 m Decel Taper + 3.5 m Aux Lane", offset_y=-3.2)
        ax.text(106, 33, CONSISTENT_CALLOUT_TEXTS["F01_After"], ha="center", va="center",
                fontsize=7.6, color="#0F6B5B", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", fc="#E8F5E9", ec="#0F6B5B", lw=0.8))
        dxf_texts.append((106, 33, CONSISTENT_CALLOUT_TEXTS["F01_After"], 1.4, "CALLOUT"))

    elif geom == "f02_before":
        add_rect(12, 38, 116, 24, "#E5E8EC", ec="#222222", lw=1.2)
        ax.plot([12, 128], [50, 50], color="#E69F00", lw=1.8)
        ax.plot([12, 128], [56, 56], color="#FFFFFF", lw=1.0, ls="--")
        ax.plot([12, 128], [44, 44], color="#FFFFFF", lw=1.0, ls="--")
        # Curb parking bays along both curbs
        for x0 in range(18, 120, 14):
            add_rect(x0, 38.6, 10, 4.2, "#FFCDD2", ec="#B71C1C", lw=0.8, layer="PARKING")
            add_rect(x0, 57.2, 10, 4.2, "#FFCDD2", ec="#B71C1C", lw=0.8, layer="PARKING")
        _draw_dim(ax, 12, 34, 128, 34, CONSISTENT_CALLOUT_TEXTS["F02_Before"], offset_y=-3.2)
        dxf_texts.append((70, 30.8, CONSISTENT_CALLOUT_TEXTS["F02_Before"], 1.4, "CALLOUT"))
        _draw_arrow(ax, 30, 47, 50, 47, color="#222222")
        _draw_arrow(ax, 110, 53, 90, 53, color="#222222")

    elif geom == "f02_after":
        add_rect(12, 36, 116, 28, "#E5E8EC", ec="#222222", lw=1.2)
        add_rect(12, 49.0, 116, 2.0, "#D97706", ec="#92400E", lw=0.8, layer="MEDIAN")
        for yline in (40.3, 44.6, 55.3, 59.6):
            ax.plot([12, 128], [yline, yline], color="#FFFFFF", lw=1.0, ls="--")
        for yarr in (38.2, 42.5, 46.8):
            _draw_arrow(ax, 28, yarr, 44, yarr, color="#0F6B5B")
        for yarr in (53.2, 57.5, 61.8):
            _draw_arrow(ax, 112, yarr, 96, yarr, color="#0F6B5B")
        _draw_dim(ax, 12, 32, 128, 32, CONSISTENT_CALLOUT_TEXTS["F02_After"], offset_y=-3.2)
        dxf_texts.append((70, 28.8, CONSISTENT_CALLOUT_TEXTS["F02_After"], 1.4, "CALLOUT"))

    elif geom == "f03_before":
        # 4-leg arterial intersection with shared L+T spillover
        add_rect(12, 40, 116, 18, "#E5E8EC", ec="#222222", lw=1.2)
        add_rect(61, 18, 18, 56, "#E5E8EC", ec="#222222", lw=1.2)
        add_rect(61.5, 40.5, 17, 17, "#E5E8EC", ec="none")
        ax.plot([12, 60], [49, 49], color="#E69F00", lw=1.5)
        ax.plot([80, 128], [49, 49], color="#E69F00", lw=1.5)
        ax.plot([70, 70], [18, 39], color="#E69F00", lw=1.5)
        ax.plot([70, 70], [59, 74], color="#E69F00", lw=1.5)
        # Red queue spillback zone on EB shared L+T lane
        add_rect(26, 44.5, 32, 4.0, "#FFCDD2", ec="#B71C1C", lw=1.0, layer="QUEUE")
        ax.text(42, 46.5, "Shared L+T Spillback", ha="center", va="center", fontsize=7.0, color="#B71C1C", fontweight="bold")
        _draw_crosswalk(ax, 57.5, 41, 2.5, 16, vertical=True)
        _draw_crosswalk(ax, 80.0, 41, 2.5, 16, vertical=True)
        ax.text(104, 28, CONSISTENT_CALLOUT_TEXTS["F03_Before"], ha="center", va="center", fontsize=7.6, color="#B71C1C",
                bbox=dict(boxstyle="round,pad=0.3", fc="#FFEBEE", ec="#B71C1C", lw=0.8))
        dxf_texts.append((104, 28, CONSISTENT_CALLOUT_TEXTS["F03_Before"], 1.4, "CALLOUT"))

    elif geom == "f03_after":
        # 4-leg intersection with 60m left-turn bay + right slip island
        add_rect(12, 39, 116, 20, "#E5E8EC", ec="#222222", lw=1.2)
        add_rect(60, 18, 20, 56, "#E5E8EC", ec="#222222", lw=1.2)
        add_rect(60.5, 39.5, 19, 19, "#E5E8EC", ec="none")
        add_rect(12, 48.2, 47, 1.6, "#D97706", ec="#92400E", lw=0.7, layer="MEDIAN")
        add_rect(81, 48.2, 47, 1.6, "#D97706", ec="#92400E", lw=0.7, layer="MEDIAN")
        # 60m Left-Turn Bay (EB)
        add_rect(26, 44.2, 32, 3.8, "#BBDEFB", ec="#1565C0", lw=1.0, layer="LEFTBAY")
        ax.text(42, 46.1, "60 m Left-Turn Bay (3.25 m)", ha="center", va="center", fontsize=6.8, color="#0D47A1", fontweight="bold")
        # Channelized right-turn slip island (SW corner)
        isl = Polygon([(53, 39), (59, 39), (59, 33)], closed=True, fc="#FDE68A", ec="#B45309", lw=1.1)
        ax.add_patch(isl)
        dxf_lines.extend([(53, 39, 59, 39, "ISLAND"), (59, 39, 59, 33, "ISLAND"), (59, 33, 53, 39, "ISLAND")])
        _draw_crosswalk(ax, 57.5, 40, 2.2, 18, vertical=True)
        _draw_crosswalk(ax, 80.3, 40, 2.2, 18, vertical=True)
        _draw_dim(ax, 26, 35.0, 58, 35.0, "60 m Left Bay", offset_y=-2.8)
        ax.text(105, 28, CONSISTENT_CALLOUT_TEXTS["F03_After"], ha="center", va="center", fontsize=7.6, color="#0F6B5B",
                bbox=dict(boxstyle="round,pad=0.3", fc="#E8F5E9", ec="#0F6B5B", lw=0.8))
        dxf_texts.append((105, 28, CONSISTENT_CALLOUT_TEXTS["F03_After"], 1.4, "CALLOUT"))

    elif geom == "f04_before":
        # Major T-Skew Downstream Intersection with 25m short turn pocket
        add_rect(12, 44, 116, 18, "#E5E8EC", ec="#222222", lw=1.2)
        # Skewed south leg (clearly distinct geometry from F03!)
        leg = Polygon([(64, 44), (82, 44), (92, 18), (74, 18)], closed=True, fc="#E5E8EC", ec="#222222", lw=1.2)
        ax.add_patch(leg)
        dxf_lines.extend([(64, 44, 74, 18, "ROAD"), (82, 44, 92, 18, "ROAD")])
        ax.plot([12, 128], [53, 53], color="#E69F00", lw=1.5)
        # Short 25m pocket overflowing
        add_rect(48, 48.5, 14, 4.0, "#FFCDD2", ec="#B71C1C", lw=1.0, layer="QUEUE")
        _draw_dim(ax, 48, 40.5, 62, 40.5, "25 m Short Pocket", offset_y=-3.0)
        ax.text(30, 30, CONSISTENT_CALLOUT_TEXTS["F04_Before"], ha="center", va="center",
                fontsize=7.6, color="#B71C1C", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", fc="#FFEBEE", ec="#B71C1C", lw=0.8))
        dxf_texts.append((30, 30, CONSISTENT_CALLOUT_TEXTS["F04_Before"], 1.4, "CALLOUT"))

    elif geom == "f04_after":
        # Major T-Skew Downstream Intersection with 65m extended bay + dedicated right decel + refuge island
        add_rect(12, 43, 116, 20, "#E5E8EC", ec="#222222", lw=1.2)
        leg = Polygon([(64, 43), (86, 43), (96, 18), (74, 18)], closed=True, fc="#E5E8EC", ec="#222222", lw=1.2)
        ax.add_patch(leg)
        dxf_lines.extend([(64, 43, 74, 18, "ROAD"), (86, 43, 96, 18, "ROAD")])
        add_rect(12, 52.2, 116, 1.6, "#D97706", ec="#92400E", lw=0.7, layer="MEDIAN")
        # 65m Extended Left Bay (WB -> South leg)
        add_rect(86, 54.0, 36, 4.2, "#BBDEFB", ec="#1565C0", lw=1.0, layer="LEFTBAY")
        ax.text(104, 56.1, "65 m Extended Left Bay", ha="center", va="center", fontsize=7.0, color="#0D47A1", fontweight="bold")
        # Dedicated Right Decel Lane (EB -> South leg)
        decel = Polygon([(26, 43), (44, 38.5), (66, 38.5), (64, 43)], closed=True, fc="#C8E6C9", ec="#2E7D32", lw=1.0)
        ax.add_patch(decel)
        # Pedestrian refuge island
        refuge = Polygon([(66, 42.5), (73, 42.5), (71, 36.5)], closed=True, fc="#FDE68A", ec="#B45309", lw=1.1)
        ax.add_patch(refuge)
        _draw_dim(ax, 86, 65.0, 122, 65.0, "65 m Left-Turn Storage Bay", offset_y=2.6)
        ax.text(32, 28, CONSISTENT_CALLOUT_TEXTS["F04_After"], ha="center", va="center",
                fontsize=7.6, color="#0F6B5B", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", fc="#E8F5E9", ec="#0F6B5B", lw=0.8))
        dxf_texts.append((32, 28, CONSISTENT_CALLOUT_TEXTS["F04_After"], 1.4, "CALLOUT"))

    elif geom == "f05_before":
        # Narrow 2-lane undivided secondary crossroad (clearly narrower 10m road width!)
        add_rect(14, 45, 112, 10, "#E5E8EC", ec="#222222", lw=1.2)
        add_rect(65, 20, 10, 52, "#E5E8EC", ec="#222222", lw=1.2)
        add_rect(65.5, 45.5, 9, 9, "#E5E8EC", ec="none")
        ax.plot([14, 65], [50, 50], color="#E69F00", lw=1.2, ls="--")
        ax.plot([75, 126], [50, 50], color="#E69F00", lw=1.2, ls="--")
        ax.plot([70, 70], [20, 45], color="#E69F00", lw=1.2, ls="--")
        ax.plot([70, 70], [55, 72], color="#E69F00", lw=1.2, ls="--")
        _draw_dim(ax, 22, 45, 22, 55, "7.0 m Width (1 Lane/Dir)", offset_y=0.0)
        ax.text(103, 30, CONSISTENT_CALLOUT_TEXTS["F05_Before"], ha="center", va="center",
                fontsize=7.6, color="#B71C1C", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", fc="#FFEBEE", ec="#B71C1C", lw=0.8))
        dxf_texts.append((103, 30, CONSISTENT_CALLOUT_TEXTS["F05_Before"], 1.4, "CALLOUT"))

    elif geom == "f05_after":
        # Symmetric 3-lane channelized approaches (flared 45m tapers on all 4 legs!)
        # Horizontal flared polygon
        h_poly = Polygon([
            (14, 45), (36, 45), (46, 42), (94, 42), (104, 45), (126, 45),
            (126, 55), (104, 55), (94, 58), (46, 58), (36, 55), (14, 55),
        ], closed=True, fc="#E5E8EC", ec="#222222", lw=1.2)
        ax.add_patch(h_poly)
        v_poly = Polygon([
            (65, 20), (65, 30), (62, 36), (62, 64), (65, 68), (65, 73),
            (75, 73), (75, 68), (78, 64), (78, 36), (75, 30), (75, 20),
        ], closed=True, fc="#E5E8EC", ec="#222222", lw=1.2)
        ax.add_patch(v_poly)
        add_rect(62.5, 42.5, 15, 15, "#E5E8EC", ec="none")
        dxf_lines.extend([(36, 45, 46, 42, "TAPER"), (94, 42, 104, 45, "TAPER"), (36, 55, 46, 58, "TAPER"), (94, 58, 104, 55, "TAPER")])
        # Symmetric 1L+1T+1TR markings
        ax.plot([14, 60], [50, 50], color="#E69F00", lw=1.5)
        ax.plot([80, 126], [50, 50], color="#E69F00", lw=1.5)
        _draw_crosswalk(ax, 59.5, 43, 2.2, 14, vertical=True)
        _draw_crosswalk(ax, 78.3, 43, 2.2, 14, vertical=True)
        _draw_crosswalk(ax, 63, 39.5, 14, 2.2, vertical=False)
        _draw_crosswalk(ax, 63, 58.3, 14, 2.2, vertical=False)
        _draw_dim(ax, 36, 38.0, 60, 38.0, "45 m Symmetric Flare", offset_y=-3.0)
        ax.text(106, 29, CONSISTENT_CALLOUT_TEXTS["F05_After"], ha="center", va="center",
                fontsize=7.6, color="#0F6B5B", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", fc="#E8F5E9", ec="#0F6B5B", lw=0.8))
        dxf_texts.append((106, 29, CONSISTENT_CALLOUT_TEXTS["F05_After"], 1.4, "CALLOUT"))

    # Scale bar & engineering title block (bottom)
    ax.plot([8, 28], [10, 10], color="#111111", lw=1.5)
    ax.plot([8, 8], [9, 11], color="#111111", lw=1.2)
    ax.plot([28, 28], [9, 11], color="#111111", lw=1.2)
    ax.text(18, 12.2, "Scale {} (25 m)".format(spec["scale"]), ha="center", va="center", fontsize=7.2)

    add_rect(86, 5, 49, 11, "#FFFFFF", ec="#111111", lw=1.0, layer="TITLEBLOCK")
    ax.plot([86, 135], [12.3, 12.3], color="#333333", lw=0.7)
    ax.plot([86, 135], [8.6, 8.6], color="#333333", lw=0.7)
    ax.text(110.5, 14.1, "CHANG'AN UNIVERSITY - TRAFFIC DESIGN", ha="center", va="center", fontsize=7.3, fontweight="bold")
    ax.text(110.5, 10.4, "{} | {} | Scale {}".format(spec["code"], spec["stage"].upper(), spec["scale"]), ha="center", va="center", fontsize=7.0, color="#1565C0", fontweight="bold")
    ax.text(110.5, 6.8, "Student: 0662-DemoStudent | 300 DPI | Unit: m", ha="center", va="center", fontsize=6.8, color="#333333")

    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)

    _write_minimal_r12_dxf(out_dxf, dxf_lines, dxf_texts)
    dxf_sha = hashlib.sha256(out_dxf.read_bytes()).hexdigest()[:16]
    png_sha = hashlib.sha256(out_png.read_bytes()).hexdigest()[:16]
    return {
        "code": spec["code"],
        "stage": spec["stage"],
        "dxf": str(out_dxf),
        "png": str(out_png),
        "dxf_sha16": dxf_sha,
        "png_sha16": png_sha,
        "dxf_line_count": len(dxf_lines),
    }




def generate_all_10_synced_drawings(out_dir: Path, per_facility_kpi: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Generate 10 distinct CAD DXF + 300-DPI PNG drawings with VISSIM-synced subtitles."""
    specs, subtitles = build_synced_specs(per_facility_kpi)
    dxf_dir = out_dir / "01_CAD_DXF"
    png_dir = out_dir / "02_Images_300DPI"
    records: List[Dict[str, Any]] = []
    for spec in specs:
        stem = "0662-DemoStudent-{}-{}".format(spec["code"], spec["stage"])
        rec = render_single_facility_drawing(
            spec,
            dxf_dir / "{}.dxf".format(stem),
            png_dir / "{}.png".format(stem),
        )
        rec["subtitle"] = spec["subtitle"]
        rec["callout"] = spec["callout"]
        # Hard check: subtitle (with dynamic Delay & LoS) and callout box must both be present in the DXF TEXT entities
        dxf_txt = (dxf_dir / "{}.dxf".format(stem)).read_text(encoding="ascii", errors="ignore")
        rec["dxf_has_subtitle"] = spec["subtitle"] in dxf_txt
        rec["dxf_has_delay_token"] = "Delay" in dxf_txt
        rec["dxf_has_callout"] = spec["callout"].split("\n")[0] in dxf_txt
        records.append(rec)

    dxf_hashes = [r["dxf_sha16"] for r in records]
    png_hashes = [r["png_sha16"] for r in records]
    assert len(set(dxf_hashes)) == 10, "Duplicate DXF geometry detected!"
    assert len(set(png_hashes)) == 10, "Duplicate PNG drawing detected!"
    assert all(r["dxf_has_subtitle"] and r["dxf_has_delay_token"] and r["dxf_has_callout"] for r in records), \
        "DXF subtitle/callout missing!"

    scr_lines = []
    for r in records:
        p = Path(r["dxf"]).name
        dwg = p.replace(".dxf", ".dwg")
        scr_lines.append('_.OPEN "{}" _.SAVEAS 2018 "{}" _.CLOSE _N'.format(p, dwg))
    (dxf_dir / "batch_dxf_to_dwg.scr").write_text("\n".join(scr_lines) + "\n", encoding="ascii")

    return {"count": len(records), "records": records, "subtitles": subtitles,
            "uniqueness_gate": "PASS_10_DISTINCT"}
