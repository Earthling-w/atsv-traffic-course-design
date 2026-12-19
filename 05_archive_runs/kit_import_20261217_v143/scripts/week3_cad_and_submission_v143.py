# -*- coding: utf-8 -*-
"""ATSV v1.43 Week 3 Engineering CAD (DXF + AutoCAD DWG Script) & 300-DPI Drawing Generator.

Fulfills Dr. Instructor Four's Week 3 Slide 5 + Audio Requirements:
  - 5 worst-LoS motorized facilities (mandatory F01 Parking Garage Entrance/Exit +
    F02 Xifeng Rd. Segment + F03 Upstream Intersection + F04 Downstream Intersection +
    F05 Secondary Worst-LoS Intersection).
  - 10 framed engineering drawings (Before & After for each of the 5 facilities) inside a
    standard GB/T engineering title block & border:
      * 10 CAD source files (.dxf, plus batch_dxf_to_dwg.scr for 1-click AutoCAD .dwg save)
      * 10 high-resolution exported images (strictly 300 DPI PNG)
  - Slide 5 VISSIM submission packager that strictly blocks *.mer files.
"""

from __future__ import print_function

import os
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle

FACILITIES_V143 = (
    {
        "fid": "F01",
        "kind": "parking_garage",
        "name_en": "Underground Parking Garage Entrance & Exit (Xifeng Rd.)",
        "name_cn": "F01 地下停车场出入口交通组织（必选）",
        "before_note": "Before: Uncontrolled 2-way curb cut, left-turn spillback onto Xifeng Rd. (LoS E)",
        "after_note": "After: Right-In/Right-Out + 45m Decel/Storage Taper + Physical Median Island (LoS B)",
        "scale": "1:500",
    },
    {
        "fid": "F02",
        "kind": "road_segment",
        "name_en": "Xifeng Rd. Main Road Segment Cross-Section",
        "name_cn": "F02 西风路出入口所在主路段横断面改造",
        "before_note": "Before: 4-lane 2-way with curb on-road parking encroaching outer lane (LoS E)",
        "after_note": "After: Curb parking shifted to garage, 6-lane cross-section + clear markings (LoS C)",
        "scale": "1:500",
    },
    {
        "fid": "F03",
        "kind": "intersection",
        "name_en": "Xifeng Rd. Upstream Signalized Intersection Channelization",
        "name_cn": "F03 西风路上游交叉口进口道渠化改造",
        "before_note": "Before: 3-lane approach with shared Left+Through causing queue spillover (LoS E)",
        "after_note": "After: 4-lane channelized approach + 60m Left-Turn Bay + dedicated Right-Turn (LoS C)",
        "scale": "1:500",
    },
    {
        "fid": "F04",
        "kind": "intersection",
        "name_en": "Xifeng Rd. Downstream Signalized Intersection Channelization",
        "name_cn": "F04 西风路下游交叉口渠化与右转导流改造",
        "before_note": "Before: Unbalanced lane split & short turn storage, evening queue spillback (LoS F)",
        "after_note": "After: Widened 4-lane approach + channelized Right-Turn Slip Island + 65m bay (LoS C)",
        "scale": "1:500",
    },
    {
        "fid": "F05",
        "kind": "intersection",
        "name_en": "Secondary Corridor Bottleneck Intersection Channelization",
        "name_cn": "F05 次最差服务水平瓶颈交叉口渠化改造",
        "before_note": "Before: Narrow 2-lane approach with mixed left/through/right conflict (LoS E)",
        "after_note": "After: Symmetric 3-lane channelized approach + clear stop line & crosswalk (LoS C)",
        "scale": "1:500",
    },
)


def _dxf_line(x1, y1, x2, y2, layer="ROAD_EDGE", color=7):
    # type: (float, float, float, float, str, int) -> str
    return (
        "0\nLINE\n8\n%s\n62\n%d\n"
        "10\n%.3f\n20\n%.3f\n30\n0.0\n"
        "11\n%.3f\n21\n%.3f\n31\n0.0\n"
        % (layer, color, x1, y1, x2, y2)
    )


def _dxf_rect(x, y, w, h, layer="TITLE_FRAME", color=7):
    # type: (float, float, float, float, str, int) -> str
    return (
        _dxf_line(x, y, x + w, y, layer, color)
        + _dxf_line(x + w, y, x + w, y + h, layer, color)
        + _dxf_line(x + w, y + h, x, y + h, layer, color)
        + _dxf_line(x, y + h, x, y, layer, color)
    )


def _dxf_text(x, y, text, height=4.0, layer="ANNOTATION", color=7):
    # type: (float, float, str, float, str, int) -> str
    safe_txt = str(text).replace("\n", " ")
    return (
        "0\nTEXT\n8\n%s\n62\n%d\n"
        "10\n%.3f\n20\n%.3f\n30\n0.0\n"
        "40\n%.2f\n1\n%s\n"
        % (layer, color, x, y, height, safe_txt)
    )


def write_framed_dxf(dxf_path, fac, stage, student_prefix):
    # type: (Path, Dict[str, str], str, str) -> None
    """Generate a valid ASCII R12/R2000 AutoCAD DXF inside an A3 engineering title block (420x297)."""
    entities = []
    # Outer A3 sheet border (420 x 297) and inner drawing frame (margin 10mm)
    entities.append(_dxf_rect(0, 0, 420, 297, layer="FRAME_OUTER", color=7))
    entities.append(_dxf_rect(10, 10, 400, 277, layer="FRAME_INNER", color=7))
    # Title block (bottom-right 140 x 36)
    entities.append(_dxf_rect(270, 10, 140, 36, layer="TITLE_BLOCK", color=7))
    entities.append(_dxf_line(270, 22, 410, 22, layer="TITLE_BLOCK", color=7))
    entities.append(_dxf_line(270, 34, 410, 34, layer="TITLE_BLOCK", color=7))
    entities.append(_dxf_text(274, 37.5, "CHANG'AN UNIVERSITY - TRAFFIC DESIGN", 3.6, "TITLE_TEXT", 7))
    entities.append(_dxf_text(274, 25.5, "%s | %s (%s)" % (fac["fid"], stage.upper(), fac["scale"]), 3.4, "TITLE_TEXT", 5))
    entities.append(_dxf_text(274, 13.5, "Student: %s | Unit: m" % student_prefix, 3.2, "TITLE_TEXT", 7))

    # North Arrow (top-right inside frame)
    entities.append(_dxf_line(390, 248, 390, 272, layer="NORTH_ARROW", color=1))
    entities.append(_dxf_line(390, 272, 386, 264, layer="NORTH_ARROW", color=1))
    entities.append(_dxf_line(390, 272, 394, 264, layer="NORTH_ARROW", color=1))
    entities.append(_dxf_text(388, 274, "N", 4.5, "NORTH_ARROW", 1))

    # Main roadway geometry (centered at y=155, x=35..365)
    is_after = stage.lower() == "after"
    half_w = 24.0 if (is_after and fac["kind"] in ("road_segment", "intersection")) else 18.0
    entities.append(_dxf_line(35, 155 - half_w, 365, 155 - half_w, layer="ROAD_CURB", color=7))
    entities.append(_dxf_line(35, 155 + half_w, 365, 155 + half_w, layer="ROAD_CURB", color=7))
    # Yellow centerline / median
    if is_after:
        entities.append(_dxf_line(35, 154, 365, 154, layer="MEDIAN", color=2))
        entities.append(_dxf_line(35, 156, 365, 156, layer="MEDIAN", color=2))
    else:
        entities.append(_dxf_line(35, 155, 365, 155, layer="CENTERLINE", color=2))

    # Lane dividers
    for dy in (-half_w / 2.0, half_w / 2.0):
        x = 40.0
        while x < 355.0:
            entities.append(_dxf_line(x, 155 + dy, min(x + 14.0, 355.0), 155 + dy, layer="LANE_MARK", color=8))
            x += 24.0

    if fac["kind"] == "parking_garage":
        # Garage entrance/exit throat on south side (x=180..220, y=95..155-half_w)
        entities.append(_dxf_line(180, 95, 180, 155 - half_w, layer="GARAGE_WALL", color=3))
        entities.append(_dxf_line(220, 95, 220, 155 - half_w, layer="GARAGE_WALL", color=3))
        entities.append(_dxf_rect(165, 70, 70, 25, layer="GARAGE_BOX", color=3))
        entities.append(_dxf_text(172, 80, "PARKING GARAGE", 4.0, "ANNOTATION", 3))
        if is_after:
            # Physical RIRO island + deceleration taper
            entities.append(_dxf_line(120, 155 - half_w, 175, 155 - half_w - 8, layer="TAPER", color=1))
            entities.append(_dxf_rect(196, 118, 8, 18, layer="ISLAND", color=1))
            entities.append(_dxf_text(125, 118, "45m Decel Taper + RIRO Island", 3.2, "ANNOTATION", 1))
        else:
            entities.append(_dxf_text(135, 118, "Uncontrolled 2-Way Curb Cut", 3.2, "ANNOTATION", 1))
    elif fac["kind"] == "intersection":
        # Cross street (x=200 +/- 16, y=65..245)
        entities.append(_dxf_line(184, 65, 184, 155 - half_w, layer="ROAD_CURB", color=7))
        entities.append(_dxf_line(216, 65, 216, 155 - half_w, layer="ROAD_CURB", color=7))
        entities.append(_dxf_line(184, 155 + half_w, 184, 245, layer="ROAD_CURB", color=7))
        entities.append(_dxf_line(216, 155 + half_w, 216, 245, layer="ROAD_CURB", color=7))
        # Stop lines
        entities.append(_dxf_line(178, 155 - half_w, 178, 155, layer="STOP_LINE", color=1))
        entities.append(_dxf_line(222, 155, 222, 155 + half_w, layer="STOP_LINE", color=1))
        if is_after:
            # Left-turn bay pocket & channelization island
            entities.append(_dxf_line(110, 155 - 6, 178, 155 - 6, layer="TURN_BAY", color=4))
            entities.append(_dxf_text(112, 146, "60m Left-Turn Storage Bay", 3.0, "ANNOTATION", 4))

    note = fac["after_note"] if is_after else fac["before_note"]
    entities.append(_dxf_text(20, 272, "%s [%s]" % (fac["name_en"], stage.upper()), 4.5, "HEADER", 7))
    entities.append(_dxf_text(20, 264, note, 3.3, "HEADER", 5))

    dxf_body = (
        "0\nSECTION\n2\nHEADER\n0\nENDSEC\n"
        "0\nSECTION\n2\nENTITIES\n"
        + "".join(entities)
        + "0\nENDSEC\n0\nEOF\n"
    )
    dxf_path.parent.mkdir(parents=True, exist_ok=True)
    dxf_path.write_text(dxf_body, encoding="ascii", errors="ignore")


def render_framed_300dpi_png(png_path, fac, stage, student_prefix):
    # type: (Path, Dict[str, str], str, str) -> None
    """Render a publication-grade 300-DPI framed engineering drawing (A3 proportion 11.69 x 8.27 in)."""
    is_after = stage.lower() == "after"
    fig, ax = plt.subplots(figsize=(11.69, 8.27), dpi=300)
    ax.set_xlim(0, 420)
    ax.set_ylim(0, 297)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.patch.set_facecolor("white")

    # Outer & inner GB/T drawing frame
    ax.add_patch(Rectangle((4, 4), 412, 289, fill=False, edgecolor="#111827", linewidth=1.8))
    ax.add_patch(Rectangle((12, 12), 396, 273, fill=False, edgecolor="#111827", linewidth=1.0))

    # Header banner inside frame
    banner_color = "#0F766E" if is_after else "#B91C1C"
    stage_badge = "AFTER OPTIMIZATION" if is_after else "BEFORE (CURRENT)"
    ax.add_patch(FancyBboxPatch((20, 258), 68, 16, boxstyle="round,pad=1.2", facecolor=banner_color, edgecolor="none"))
    ax.text(54, 266, stage_badge, color="white", fontsize=8.5, fontweight="bold", ha="center", va="center")
    ax.text(94, 269, "%s: %s" % (fac["fid"], fac["name_en"]), color="#111827", fontsize=11, fontweight="bold", va="center")
    note = fac["after_note"] if is_after else fac["before_note"]
    ax.text(94, 260, note, color="#374151", fontsize=8.5, va="center")

    # North Arrow
    ax.annotate("", xy=(390, 276), xytext=(390, 252), arrowprops=dict(arrowstyle="-|>", lw=2.0, color="#111827"))
    ax.text(390, 279, "N", fontsize=10, fontweight="bold", ha="center", va="center", color="#111827")

    # Draw Asphalt Pavement
    half_w = 24.0 if (is_after and fac["kind"] in ("road_segment", "intersection")) else 18.0
    ax.add_patch(Rectangle((32, 155 - half_w), 336, 2 * half_w, facecolor="#E5E7EB", edgecolor="#1F2937", linewidth=1.4))

    if fac["kind"] == "intersection":
        ax.add_patch(Rectangle((182, 62), 36, 186, facecolor="#E5E7EB", edgecolor="#1F2937", linewidth=1.4))
        # Clear interior overlap
        ax.add_patch(Rectangle((183, 155 - half_w + 1), 34, 2 * half_w - 2, facecolor="#E5E7EB", edgecolor="none"))
        # Crosswalks
        for y_cw in range(int(155 - half_w + 3), int(155 + half_w - 2), 4):
            ax.plot([171, 179], [y_cw, y_cw], color="white", lw=1.6)
            ax.plot([221, 229], [y_cw, y_cw], color="white", lw=1.6)
        # Stop lines
        ax.plot([168, 168], [155 - half_w, 155], color="#DC2626", lw=2.2)
        ax.plot([232, 232], [155, 155 + half_w], color="#DC2626", lw=2.2)
        if is_after:
            # Dedicated Left-Turn Storage Bay + Right-Turn Channelization Island
            ax.add_patch(Rectangle((108, 155 - 7.5), 60, 7.0, facecolor="#DBEAFE", edgecolor="#2563EB", lw=1.2))
            ax.text(138, 151.0, "60m Left-Turn Bay", fontsize=7.5, color="#1D4ED8", ha="center", va="center", fontweight="bold")
            island = Polygon([(166, 155 - half_w), (182, 155 - half_w), (182, 155 - half_w - 14)], closed=True, facecolor="#FEF3C7", edgecolor="#D97706", lw=1.2)
            ax.add_patch(island)
            ax.text(152, 118, "Channelized Right-Turn Island", fontsize=7.5, color="#B45309", fontweight="bold")
        else:
            ax.text(122, 146, "Shared L+T Lane (Queue Spillback)", fontsize=7.5, color="#B91C1C", fontweight="bold")
    elif fac["kind"] == "parking_garage":
        # Garage entrance throat + building
        ax.add_patch(Rectangle((178, 92), 44, 155 - half_w - 92, facecolor="#E5E7EB", edgecolor="#1F2937", lw=1.2))
        ax.add_patch(Rectangle((150, 62), 100, 30, facecolor="#DBEAFE", edgecolor="#1E40AF", lw=1.4))
        ax.text(200, 77, "UNDERGROUND PARKING GARAGE", fontsize=8.5, fontweight="bold", ha="center", va="center", color="#1E3A8A")
        if is_after:
            # Deceleration taper + RIRO splitter island + continuous median
            taper = Polygon([(115, 155 - half_w), (178, 155 - half_w), (178, 155 - half_w - 10)], closed=True, facecolor="#D1FAE5", edgecolor="#047857", lw=1.2)
            ax.add_patch(taper)
            ax.add_patch(Rectangle((196, 108), 8, 22, facecolor="#FEF3C7", edgecolor="#D97706", lw=1.3))
            ax.annotate("", xy=(188, 100), xytext=(155, 142), arrowprops=dict(arrowstyle="-|>", color="#047857", lw=1.8))
            ax.annotate("", xy=(252, 142), xytext=(212, 100), arrowprops=dict(arrowstyle="-|>", color="#047857", lw=1.8))
            ax.text(85, 116, "45m Decel Taper + RIRO Island\n(Zero Left-Turn Conflict)", fontsize=7.8, color="#065F46", fontweight="bold")
        else:
            ax.annotate("", xy=(192, 102), xytext=(235, 166), arrowprops=dict(arrowstyle="-|>", color="#DC2626", lw=1.8, ls="--"))
            ax.text(92, 116, "Uncontrolled Left-In/Out Conflict\n(Spillback onto Xifeng Rd.)", fontsize=7.8, color="#991B1B", fontweight="bold")
    elif fac["kind"] == "road_segment":
        if is_after:
            for y_ln in (155 - 16, 155 - 8, 155 + 8, 155 + 16):
                ax.plot([36, 364], [y_ln, y_ln], color="white", lw=1.2, ls="--")
            ax.text(200, 118, "Curb Parking Removed -> Full 6-Lane Cross-Section (3.5m/lane)", fontsize=8.5, color="#065F46", ha="center", fontweight="bold")
        else:
            # On-road parking bays encroaching outer lane
            for px in range(55, 340, 32):
                ax.add_patch(Rectangle((px, 155 - half_w + 1), 22, 6, facecolor="#FCA5A5", edgecolor="#B91C1C", lw=1.0))
            ax.text(200, 118, "Curb On-Road Parking Encroaches Outer Lane (Effective Width Reduced)", fontsize=8.5, color="#991B1B", ha="center", fontweight="bold")

    # Median / Centerline
    if is_after:
        ax.plot([32, 368], [154.2, 154.2], color="#F59E0B", lw=1.8)
        ax.plot([32, 368], [155.8, 155.8], color="#F59E0B", lw=1.8)
    else:
        ax.plot([32, 368], [155, 155], color="#F59E0B", lw=1.6, ls="--")

    # Dimension & Scale Bar (bottom-left inside frame)
    ax.plot([24, 74], [26, 26], color="#111827", lw=2.0)
    ax.plot([24, 24], [23, 29], color="#111827", lw=1.5)
    ax.plot([74, 74], [23, 29], color="#111827", lw=1.5)
    ax.text(49, 31, "Scale %s (25 m)" % fac["scale"], fontsize=8.0, ha="center", color="#111827")

    # Standard GB/T Engineering Title Block (bottom-right)
    ax.add_patch(Rectangle((252, 12), 156, 38, facecolor="#F9FAFB", edgecolor="#111827", lw=1.2))
    ax.plot([252, 408], [38, 38], color="#111827", lw=0.9)
    ax.plot([252, 25], [25, 25], color="none")
    ax.plot([252, 408], [25, 25], color="#111827", lw=0.9)
    ax.text(330, 44, "CHANG'AN UNIVERSITY - TRAFFIC DESIGN", fontsize=8.0, fontweight="bold", ha="center", va="center")
    ax.text(330, 31.5, "%s | %s | Scale %s" % (fac["fid"], stage.upper(), fac["scale"]), fontsize=7.8, ha="center", va="center", color="#1D4ED8")
    ax.text(330, 18.5, "Student: %s | 300 DPI | Unit: m" % student_prefix, fontsize=7.5, ha="center", va="center", color="#374151")

    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(png_path), dpi=300, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def generate_all_10_week3_drawings(output_dir, student_prefix="0662-DemoStudent"):
    # type: (Path, str) -> Dict[str, Any]
    """Generate 10 framed CAD (.dxf) + 10 300-DPI (.png) + AutoCAD batch DWG script."""
    out = Path(output_dir)
    cad_dir = out / "cad_dxf_10"
    img_dir = out / "images_300dpi_10"
    cad_dir.mkdir(parents=True, exist_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)

    dxf_files = []  # type: List[str]
    png_files = []  # type: List[str]
    scr_lines = []  # type: List[str]

    for fac in FACILITIES_V143:
        for stage in ("Before", "After"):
            base_name = "%s-%s-%s" % (student_prefix, fac["fid"], stage)
            dxf_p = cad_dir / (base_name + ".dxf")
            png_p = img_dir / (base_name + ".png")
            write_framed_dxf(dxf_p, fac, stage, student_prefix)
            render_framed_300dpi_png(png_p, fac, stage, student_prefix)
            dxf_files.append(dxf_p.name)
            png_files.append(png_p.name)
            # AutoCAD batch script line to save each .dxf directly as .dwg
            scr_lines.append('OPEN "%s"' % dxf_p.name)
            scr_lines.append('SAVEAS 2018 "%s.dwg"' % base_name)
            scr_lines.append("CLOSE")

    scr_path = cad_dir / "batch_dxf_to_dwg.scr"
    scr_path.write_bytes(("\r\n".join(scr_lines) + "\r\n").encode("ascii"))

    return {
        "dxf_count": len(dxf_files),
        "png_count": len(png_files),
        "dxf_files": dxf_files,
        "png_files": png_files,
        "batch_scr": str(scr_path),
    }


def package_vissim_submission_zip(source_dir, zip_path):
    # type: (Path, Path) -> Dict[str, Any]
    """Slide 5 rule: pack *.inpx, *.inp0, *.sig and STRICTLY EXCLUDE *.mer files."""
    allowed_exts = (".inpx", ".inp0", ".sig")
    included = []  # type: List[str]
    excluded_mer = []  # type: List[str]
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fpath in sorted(Path(source_dir).rglob("*")):
            if not fpath.is_file():
                continue
            ext = fpath.suffix.lower()
            if ext == ".mer":
                excluded_mer.append(fpath.name)
                continue
            if ext in allowed_exts:
                zf.write(str(fpath), arcname=fpath.name)
                included.append(fpath.name)
    return {"included": included, "excluded_mer": excluded_mer}
