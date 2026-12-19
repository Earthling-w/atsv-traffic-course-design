# -*- coding: utf-8 -*-
"""ATSV v1.51 Unified Pro-CAD Vector Engine (DXF + 300-DPI PNG).

Generates all 10 Week-3 facility engineering drawings (F01-F05 Before & After)
from one unified vector scene graph so the AutoCAD DXF and 300-DPI PNG match
1-to-1 in road geometry, curb return fillets, lane markings, stop lines,
zebra crosswalks, lane-use arrows, signal poles, dimensions, and title block.

Python 3.8.10 compatible.
"""
from __future__ import print_function

import json
import math
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon, Rectangle


# Standard CAD layer -> (ACI color, linetype, png_color, png_lw)
LAYER_SPEC = {
    "BORDER":       (7,  "CONTINUOUS", "#0F172A", 1.35),
    "TITLEBLOCK":   (7,  "CONTINUOUS", "#1E293B", 0.85),
    "ROAD_CURB":    (7,  "CONTINUOUS", "#1E293B", 1.45),
    "MEDIAN":       (2,  "CONTINUOUS", "#D97706", 1.30),
    "LANE_MARKING": (7,  "DASHED",     "#FFFFFF", 1.05),
    "LANE_SOLID":   (7,  "CONTINUOUS", "#FFFFFF", 1.15),
    "STOP_LINE":    (7,  "CONTINUOUS", "#FFFFFF", 2.10),
    "CROSSWALK":    (7,  "CONTINUOUS", "#F8FAFC", 0.80),
    "ARROW":        (3,  "CONTINUOUS", "#0F172A", 1.00),
    "ISLAND":       (30, "CONTINUOUS", "#B45309", 1.15),
    "PARKING":      (1,  "CONTINUOUS", "#DC2626", 0.90),
    "SIGNAL":       (1,  "CONTINUOUS", "#DC2626", 1.10),
    "DIMENSION":    (4,  "CONTINUOUS", "#334155", 0.75),
    "ANNOTATION":   (7,  "CONTINUOUS", "#0F172A", 0.85),
    "LEGEND":       (7,  "CONTINUOUS", "#334155", 0.80),
}


def _arc_pts(cx, cy, r, deg_start, deg_end, steps=12):
    # type: (float, float, float, float, float, int) -> List[Tuple[float, float]]
    pts = []
    for i in range(steps + 1):
        ang = math.radians(deg_start + (deg_end - deg_start) * (float(i) / steps))
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


class CADSheet(object):
    """Unified vector canvas in sheet coordinates (mm-like, 0..220 x 0..145)."""

    def __init__(self, fac_id, stage, title, subtitle, drawing_no):
        self.fac_id = fac_id
        self.stage = stage  # "Before" or "After"
        self.title = title
        self.subtitle = subtitle
        self.drawing_no = drawing_no
        self.lines = []      # (x1, y1, x2, y2, layer, dashed)
        self.polys = []      # (pts, fill_color, edge_color, lw, layer, alpha, hatch)
        self.circles = []    # (cx, cy, r, fill_color, edge_color, layer)
        self.texts = []      # (x, y, text, size_pt, color, ha, va, weight, layer, box_fc, box_ec)

    def add_line(self, x1, y1, x2, y2, layer="ROAD_CURB", dashed=False):
        self.lines.append((float(x1), float(y1), float(x2), float(y2), layer, bool(dashed)))

    def add_polyline(self, pts, layer="ROAD_CURB", closed=False, dashed=False):
        n = len(pts)
        for i in range(n - 1):
            self.add_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], layer=layer, dashed=dashed)
        if closed and n >= 3:
            self.add_line(pts[-1][0], pts[-1][1], pts[0][0], pts[0][1], layer=layer, dashed=dashed)

    def add_poly_fill(self, pts, fill_color, edge_color="none", lw=0.0, layer="ROAD_CURB", alpha=1.0, hatch=None, outline_to_dxf=False):
        self.polys.append((list(pts), fill_color, edge_color, float(lw), layer, float(alpha), hatch))
        if outline_to_dxf and len(pts) >= 3:
            self.add_polyline(pts, layer=layer, closed=True)

    def add_rect(self, x, y, w, h, fill_color="none", edge_color="#1E293B", lw=1.0, layer="ROAD_CURB", alpha=1.0, hatch=None, to_dxf=True):
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        if fill_color != "none":
            self.polys.append((pts, fill_color, edge_color, float(lw), layer, float(alpha), hatch))
        if to_dxf:
            self.add_polyline(pts, layer=layer, closed=True)

    def add_circle(self, cx, cy, r, fill_color="#DC2626", edge_color="#0F172A", layer="SIGNAL"):
        self.circles.append((float(cx), float(cy), float(r), fill_color, edge_color, layer))

    def add_text(self, x, y, text, size_pt=7.5, color="#0F172A", ha="center", va="center", weight="normal", layer="ANNOTATION", box_fc=None, box_ec=None):
        self.texts.append((float(x), float(y), str(text), float(size_pt), color, ha, va, weight, layer, box_fc, box_ec))

    def add_dashed_lane(self, x1, y1, x2, y2, dash_len=4.0, gap_len=3.2, layer="LANE_MARKING"):
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist < 0.5:
            return
        ux, uy = dx / dist, dy / dist
        pos = 1.0
        while pos < dist - 0.5:
            end = min(pos + dash_len, dist - 0.5)
            self.add_line(x1 + ux * pos, y1 + uy * pos, x1 + ux * end, y1 + uy * end, layer=layer, dashed=False)
            pos = end + gap_len

    def add_crosswalk(self, x, y, width, length, horizontal=True, stripes=6):
        """Draw zebra crosswalk stripes (horizontal=True means stripes run across a vertical leg)."""
        if horizontal:
            # Crosswalk spans [x, x+width], height=length
            step = width / float(stripes * 2 - 1)
            for i in range(stripes):
                sx = x + i * 2 * step
                self.add_rect(sx, y, step, length, fill_color="#FFFFFF", edge_color="#94A3B8", lw=0.45, layer="CROSSWALK", to_dxf=True)
        else:
            # Crosswalk spans [y, y+width], width=length
            step = width / float(stripes * 2 - 1)
            for i in range(stripes):
                sy = y + i * 2 * step
                self.add_rect(x, sy, length, step, fill_color="#FFFFFF", edge_color="#94A3B8", lw=0.45, layer="CROSSWALK", to_dxf=True)

    def add_lane_arrow(self, cx, cy, direction, kind="T", scale=1.0, layer="ARROW"):
        """Draw crisp vector lane-use arrow.

        direction: 'E' (right), 'W' (left), 'N' (up), 'S' (down)
        kind: 'T' (through), 'L' (left), 'R' (right), 'LT', 'TR', 'LTR'
        """
        ang_map = {"E": 0.0, "N": math.pi / 2.0, "W": math.pi, "S": -math.pi / 2.0}
        theta = ang_map[direction]
        ct, st = math.cos(theta), math.sin(theta)

        def rot(px, py):
            return (cx + (px * ct - py * st) * scale, cy + (px * st + py * ct) * scale)

        def seg(a, b):
            p1, p2 = rot(a[0], a[1]), rot(b[0], b[1])
            self.add_line(p1[0], p1[1], p2[0], p2[1], layer=layer)

        def head(tip, dx, dy, sz=1.15):
            # Tip arrow head
            n = math.hypot(dx, dy)
            ux, uy = dx / n, dy / n
            px, py = -uy, ux
            p_tip = rot(tip[0], tip[1])
            p_l = rot(tip[0] - ux * sz + px * sz * 0.55, tip[1] - uy * sz + py * sz * 0.55)
            p_r = rot(tip[0] - ux * sz - px * sz * 0.55, tip[1] - uy * sz - py * sz * 0.55)
            self.add_poly_fill([p_tip, p_l, p_r], "#0F172A", edge_color="#0F172A", lw=0.3, layer=layer, outline_to_dxf=True)

        # Main shaft
        if "T" in kind:
            seg((-2.6, 0.0), (2.4, 0.0))
            head((2.8, 0.0), 1.0, 0.0)
        else:
            seg((-2.6, 0.0), (0.6, 0.0))
        if "L" in kind:
            # Left turn in local +x heading is +y
            seg((0.2, 0.0), (0.8, 0.5))
            seg((0.8, 0.5), (0.8, 1.8))
            head((0.8, 2.2), 0.0, 1.0, sz=1.0)
        if "R" in kind:
            # Right turn in local +x heading is -y
            seg((0.2, 0.0), (0.8, -0.5))
            seg((0.8, -0.5), (0.8, -1.8))
            head((0.8, -2.2), 0.0, -1.0, sz=1.0)

    def add_signal_pole(self, x, y, arm_dx=0.0, arm_dy=0.0):
        self.add_circle(x, y, 1.15, fill_color="#DC2626", edge_color="#0F172A", layer="SIGNAL")
        if abs(arm_dx) > 0.1 or abs(arm_dy) > 0.1:
            self.add_line(x, y, x + arm_dx, y + arm_dy, layer="SIGNAL")
            self.add_circle(x + arm_dx, y + arm_dy, 0.65, fill_color="#16A34A", edge_color="#0F172A", layer="SIGNAL")

    def add_dimension(self, x1, y1, x2, y2, label, offset_x=0.0, offset_y=0.0, text_size=6.5):
        """Draw engineering dimension line with perpendicular ticks and centered label."""
        self.add_line(x1, y1, x2, y2, layer="DIMENSION")
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist > 0.1:
            px, py = -dy / dist * 1.4, dx / dist * 1.4
            self.add_line(x1 - px, y1 - py, x1 + px, y1 + py, layer="DIMENSION")
            self.add_line(x2 - px, y2 - py, x2 + px, y2 + py, layer="DIMENSION")
            # Arrow ticks
            ux, uy = dx / dist, dy / dist
            for sign, bx, by in ((1.0, x1, y1), (-1.0, x2, y2)):
                self.add_line(bx, by, bx + sign * ux * 1.6 + px * 0.45, by + sign * uy * 1.6 + py * 0.45, layer="DIMENSION")
                self.add_line(bx, by, bx + sign * ux * 1.6 - px * 0.45, by + sign * uy * 1.6 - py * 0.45, layer="DIMENSION")
        mx, my = (x1 + x2) / 2.0 + offset_x, (y1 + y2) / 2.0 + offset_y
        self.add_text(mx, my, label, size_pt=text_size, color="#0F172A", weight="bold", layer="DIMENSION", box_fc="#FFFFFF", box_ec="#CBD5E1")

    def add_frame_and_titleblock(self):
        # Outer & inner A3 border
        self.add_rect(2.0, 2.0, 216.0, 141.0, fill_color="#FFFFFF", edge_color="#0F172A", lw=1.6, layer="BORDER", to_dxf=True)
        self.add_rect(4.2, 4.2, 211.6, 136.6, fill_color="#F8FAFC", edge_color="#1E293B", lw=0.85, layer="BORDER", to_dxf=True)

        # Header banner
        is_before = self.stage.lower() == "before"
        badge_fc = "#B91C1C" if is_before else "#047857"
        badge_txt = "BEFORE (CURRENT)" if is_before else "AFTER OPTIMIZATION"
        self.add_rect(7.5, 130.0, 38.0, 8.0, fill_color=badge_fc, edge_color=badge_fc, lw=0.8, layer="TITLEBLOCK", to_dxf=True)
        self.add_text(26.5, 134.0, badge_txt, size_pt=7.5, color="#FFFFFF", weight="bold", layer="TITLEBLOCK")
        self.add_text(49.0, 135.4, self.title, size_pt=9.5, color="#0F172A", ha="left", va="center", weight="bold", layer="TITLEBLOCK")
        self.add_text(49.0, 130.8, self.subtitle, size_pt=6.8, color="#334155", ha="left", va="center", weight="normal", layer="TITLEBLOCK")

        # North arrow (top right)
        nx, ny = 207.5, 125.0
        self.add_line(nx, ny, nx, ny + 9.5, layer="TITLEBLOCK")
        self.add_poly_fill([(nx, ny + 10.2), (nx - 1.5, ny + 6.8), (nx, ny + 7.7)], "#0F172A", edge_color="#0F172A", lw=0.5, layer="TITLEBLOCK", outline_to_dxf=True)
        self.add_poly_fill([(nx, ny + 10.2), (nx + 1.5, ny + 6.8), (nx, ny + 7.7)], "#FFFFFF", edge_color="#0F172A", lw=0.5, layer="TITLEBLOCK", outline_to_dxf=True)
        self.add_text(nx, ny + 11.8, "N", size_pt=7.5, color="#0F172A", weight="bold", layer="TITLEBLOCK")

        # Graphic scale bar (bottom left)
        sx, sy = 9.0, 10.5
        self.add_rect(sx, sy, 12.0, 1.8, fill_color="#0F172A", edge_color="#0F172A", lw=0.6, layer="TITLEBLOCK", to_dxf=True)
        self.add_rect(sx + 12.0, sy, 12.0, 1.8, fill_color="#FFFFFF", edge_color="#0F172A", lw=0.6, layer="TITLEBLOCK", to_dxf=True)
        self.add_text(sx, sy - 2.3, "0", size_pt=6.0, color="#334155", layer="TITLEBLOCK")
        self.add_text(sx + 12.0, sy - 2.3, "12.5", size_pt=6.0, color="#334155", layer="TITLEBLOCK")
        self.add_text(sx + 24.0, sy - 2.3, "25 m", size_pt=6.0, color="#334155", layer="TITLEBLOCK")
        self.add_text(sx + 12.0, sy + 4.0, "Scale 1:500", size_pt=6.5, color="#0F172A", weight="bold", layer="TITLEBLOCK")

        # Compact engineering legend (bottom left-center)
        lx, ly = 44.0, 6.2
        self.add_rect(lx, ly, 86.0, 11.2, fill_color="#FFFFFF", edge_color="#94A3B8", lw=0.7, layer="LEGEND", to_dxf=True)
        self.add_text(lx + 2.5, ly + 8.8, "LEGEND:", size_pt=6.0, color="#0F172A", ha="left", weight="bold", layer="LEGEND")
        # Curb
        self.add_line(lx + 19.0, ly + 8.8, lx + 25.0, ly + 8.8, layer="ROAD_CURB")
        self.add_text(lx + 26.5, ly + 8.8, "Curb", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        # Median
        self.add_rect(lx + 38.0, ly + 7.9, 6.0, 1.8, fill_color="#D97706", edge_color="#92400E", lw=0.4, layer="LEGEND", to_dxf=True)
        self.add_text(lx + 45.5, ly + 8.8, "Median / Island", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        # Signal
        self.add_circle(lx + 71.0, ly + 8.8, 1.0, fill_color="#DC2626", edge_color="#0F172A", layer="LEGEND")
        self.add_text(lx + 73.0, ly + 8.8, "Signal", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        # Second legend row
        self.add_line(lx + 2.5, ly + 3.6, lx + 5.5, ly + 3.6, layer="DIMENSION")
        self.add_line(lx + 6.8, ly + 3.6, lx + 9.8, ly + 3.6, layer="DIMENSION")
        self.add_text(lx + 11.5, ly + 3.6, "Lane Divider", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        self.add_rect(lx + 34.0, ly + 2.5, 5.5, 2.2, fill_color="#E2E8F0", edge_color="#64748B", lw=0.4, layer="LEGEND", to_dxf=True)
        self.add_text(lx + 41.0, ly + 3.6, "Crosswalk / Stop", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        self.add_text(lx + 69.5, ly + 3.6, "RHT (China)", size_pt=5.8, color="#0F172A", ha="left", weight="bold", layer="LEGEND")

        # Engineering Title Block (bottom right)
        tx, ty, tw, th = 134.0, 5.8, 79.0, 15.6
        self.add_rect(tx, ty, tw, th, fill_color="#FFFFFF", edge_color="#0F172A", lw=0.95, layer="TITLEBLOCK", to_dxf=True)
        self.add_line(tx, ty + 10.4, tx + tw, ty + 10.4, layer="TITLEBLOCK")
        self.add_line(tx, ty + 5.2, tx + tw, ty + 5.2, layer="TITLEBLOCK")
        self.add_line(tx + 44.0, ty, tx + 44.0, ty + 10.4, layer="TITLEBLOCK")
        self.add_text(tx + tw / 2.0, ty + 13.0, "CHANG'AN UNIVERSITY - TRAFFIC ENGINEERING DESIGN", size_pt=6.3, color="#0F172A", weight="bold", layer="TITLEBLOCK")
        self.add_text(tx + 22.0, ty + 7.8, "{} | {}".format(self.fac_id, self.stage.upper()), size_pt=6.2, color=badge_fc, weight="bold", layer="TITLEBLOCK")
        self.add_text(tx + 61.5, ty + 7.8, "Dwg No: {}".format(self.drawing_no), size_pt=6.0, color="#0F172A", weight="bold", layer="TITLEBLOCK")
        self.add_text(tx + 22.0, ty + 2.6, "Student: 0662-DemoStudent", size_pt=5.9, color="#334155", layer="TITLEBLOCK")
        self.add_text(tx + 61.5, ty + 2.6, "Scale 1:500 | Unit: m", size_pt=5.9, color="#334155", layer="TITLEBLOCK")

    def export_dxf(self, path):
        # type: (Path) -> Dict[str, int]
        out = [
            "0", "SECTION", "2", "HEADER",
            "9", "$ACADVER", "1", "AC1009",
            "9", "$INSUNITS", "70", "6",
            "0", "ENDSEC",
            "0", "SECTION", "2", "TABLES",
            "0", "TABLE", "2", "LAYER", "70", str(len(LAYER_SPEC)),
        ]
        for lname, spec in LAYER_SPEC.items():
            out.extend(["0", "LAYER", "2", lname, "70", "0", "62", str(spec[0]), "6", spec[1]])
        out.extend(["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"])

        line_count = 0
        for x1, y1, x2, y2, layer, _ in self.lines:
            out.extend([
                "0", "LINE", "8", layer,
                "10", "{:.3f}".format(x1), "20", "{:.3f}".format(y1), "30", "0.0",
                "11", "{:.3f}".format(x2), "21", "{:.3f}".format(y2), "31", "0.0",
            ])
            line_count += 1

        circle_count = 0
        for cx, cy, r, _, _, layer in self.circles:
            out.extend([
                "0", "CIRCLE", "8", layer,
                "10", "{:.3f}".format(cx), "20", "{:.3f}".format(cy), "30", "0.0",
                "40", "{:.3f}".format(r),
            ])
            circle_count += 1

        text_count = 0
        for x, y, txt, sz, _, _, _, _, layer, _, _ in self.texts:
            clean = txt.replace("\n", " / ")
            out.extend([
                "0", "TEXT", "8", layer,
                "10", "{:.3f}".format(x), "20", "{:.3f}".format(y), "30", "0.0",
                "40", "{:.2f}".format(max(1.4, sz * 0.32)),
                "1", clean,
            ])
            text_count += 1

        out.extend(["0", "ENDSEC", "0", "EOF"])
        Path(path).write_text("\n".join(out) + "\n", encoding="utf-8")
        return {
            "lines": line_count,
            "circles": circle_count,
            "texts": text_count,
            "total_entities": line_count + circle_count + text_count,
        }

    def export_png(self, path, dpi=300):
        fig, ax = plt.subplots(figsize=(11.0, 7.25), dpi=dpi)
        ax.set_xlim(0.0, 220.0)
        ax.set_ylim(0.0, 145.0)
        ax.set_aspect("equal")
        ax.axis("off")

        for pts, fc, ec, lw, _, alpha, hatch in self.polys:
            p = Polygon(pts, closed=True, facecolor=fc, edgecolor=ec, linewidth=lw, alpha=alpha, hatch=hatch, zorder=2)
            ax.add_patch(p)

        for x1, y1, x2, y2, layer, dashed in self.lines:
            spec = LAYER_SPEC.get(layer, (7, "CONTINUOUS", "#0F172A", 1.0))
            ls = "--" if dashed else "-"
            z = 6 if layer in ("ROAD_CURB", "BORDER", "TITLEBLOCK", "ARROW", "STOP_LINE", "SIGNAL") else 4
            if layer in ("LANE_MARKING", "LANE_SOLID", "CROSSWALK"):
                z = 5
            ax.plot([x1, x2], [y1, y2], color=spec[2], linewidth=spec[3], linestyle=ls, solid_capstyle="round", zorder=z)

        for cx, cy, r, fc, ec, _ in self.circles:
            c = Circle((cx, cy), r, facecolor=fc, edgecolor=ec, linewidth=0.9, zorder=8)
            ax.add_patch(c)

        for x, y, txt, sz, col, ha, va, weight, _, box_fc, box_ec in self.texts:
            bbox = None
            if box_fc is not None:
                bbox = dict(boxstyle="round,pad=0.28", facecolor=box_fc, edgecolor=(box_ec or "#94A3B8"), linewidth=0.85)
            ax.text(x, y, txt, fontsize=sz, color=col, ha=ha, va=va, fontweight=weight, bbox=bbox, zorder=10)

        fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
        fig.savefig(str(path), dpi=dpi, facecolor="#FFFFFF")
        plt.close(fig)


# ---------------------------------------------------------------------------
# 5 Facility Builders (10 Sheets: Before & After)
# ---------------------------------------------------------------------------

def _draw_filleted_4leg_pavement(sheet, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax):
    """Draw ONE unified open-interior 4-leg intersection pavement with 4 circular fillets.

    NO solid curb lines cross the intersection interior!
    """
    # Asphalt fill polygon tracing clockwise around the 4 arms + 4 fillet arcs
    pts = []
    # Top-right fillet (NE corner): from (cx+vw, cy+hw+r) to (cx+vw+r, cy+hw)
    pts.append((cx + vw, ymax))
    pts.extend(_arc_pts(cx + vw + r, cy + hw + r, r, 180.0, 270.0, 10))
    pts.append((xmax, cy + hw))
    pts.append((xmax, cy - hw))
    # Bottom-right fillet (SE corner)
    pts.extend(_arc_pts(cx + vw + r, cy - hw - r, r, 90.0, 180.0, 10))
    pts.append((cx + vw, ymin))
    pts.append((cx - vw, ymin))
    # Bottom-left fillet (SW corner)
    pts.extend(_arc_pts(cx - vw - r, cy - hw - r, r, 0.0, 90.0, 10))
    pts.append((xmin, cy - hw))
    pts.append((xmin, cy + hw))
    # Top-left fillet (NW corner)
    pts.extend(_arc_pts(cx - vw - r, cy + hw + r, r, 270.0, 360.0, 10))
    pts.append((cx - vw, ymax))
    sheet.add_poly_fill(pts, "#CBD5E1", edge_color="none", lw=0.0, layer="ROAD_CURB")

    # 4 continuous outer curb chains (skipping open road ends)
    # NE curb
    ne = [(cx + vw, ymax)] + _arc_pts(cx + vw + r, cy + hw + r, r, 180.0, 270.0, 10) + [(xmax, cy + hw)]
    # SE curb
    se = [(xmax, cy - hw)] + _arc_pts(cx + vw + r, cy - hw - r, r, 90.0, 180.0, 10) + [(cx + vw, ymin)]
    # SW curb
    sw = [(cx - vw, ymin)] + _arc_pts(cx - vw - r, cy - hw - r, r, 0.0, 90.0, 10) + [(xmin, cy - hw)]
    # NW curb
    nw = [(xmin, cy + hw)] + _arc_pts(cx - vw - r, cy + hw + r, r, 270.0, 360.0, 10) + [(cx - vw, ymax)]
    for chain in (ne, se, sw, nw):
        sheet.add_polyline(chain, layer="ROAD_CURB")


def build_f01(stage, kpi_sub):
    title = "F01: Underground Parking Garage Entrance & Exit (Xifeng Rd.)"
    if stage == "Before":
        sub = "Before: Uncontrolled 7.0 m Two-Way Curb Cut | Direct Left-In/Out Conflict ({})".format(kpi_sub)
        sh = CADSheet("F01", "Before", title, sub, "TD-F01-B")
        sh.add_frame_and_titleblock()

        # Xifeng Rd: 2 lanes/dir (each lane 6.5 sheet units => 13.0 per dir, total 26.0)
        y_top, y_mid, y_bot = 98.0, 85.0, 72.0
        gx1, gx2, gy_bot = 101.0, 119.0, 32.0
        # Unified T-shape pavement (open throat at garage opening!)
        pave = [
            (18.0, y_top), (202.0, y_top), (202.0, y_bot),
            (gx2, y_bot), (gx2, gy_bot), (gx1, gy_bot), (gx1, y_bot),
            (18.0, y_bot),
        ]
        sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
        # Curbs (NO line blocking garage throat!)
        sh.add_line(18.0, y_top, 202.0, y_top, layer="ROAD_CURB")
        sh.add_polyline([(18.0, y_bot), (gx1, y_bot), (gx1, gy_bot)], layer="ROAD_CURB")
        sh.add_polyline([(gx2, gy_bot), (gx2, y_bot), (202.0, y_bot)], layer="ROAD_CURB")
        sh.add_line(gx1, gy_bot, gx2, gy_bot, layer="ROAD_CURB")

        # Double yellow centerline on Xifeng Rd
        sh.add_line(18.0, y_mid + 0.55, 202.0, y_mid + 0.55, layer="MEDIAN")
        sh.add_line(18.0, y_mid - 0.55, 202.0, y_mid - 0.55, layer="MEDIAN")
        # Dashed lane dividers (2 lanes WB top, 2 lanes EB bottom)
        sh.add_dashed_lane(18.0, 91.5, 202.0, 91.5)
        sh.add_dashed_lane(18.0, 78.5, 202.0, 78.5)
        # Garage ramp centerline (single 7.0 m uncontrolled two-way ramp)
        sh.add_dashed_lane(110.0, gy_bot + 2.0, 110.0, y_bot - 1.5, dash_len=3.0, gap_len=2.5, layer="MEDIAN")

        # Lane arrows (RHT China: top=WB, bottom=EB)
        for ax in (42.0, 174.0):
            sh.add_lane_arrow(ax, 94.7, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 88.2, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 81.8, "E", "T", 0.95)
            sh.add_lane_arrow(ax, 75.3, "E", "T", 0.95)
        # Ramp arrows (entering on right/east side, exiting on left/west side -> wait: RHT entering south = west side!)
        sh.add_lane_arrow(105.5, 52.0, "S", "T", 0.9)
        sh.add_lane_arrow(114.5, 52.0, "N", "T", 0.9)

        # Red conflict zone & crossing left-in/left-out arrows
        sh.add_rect(gx1 - 6.0, y_bot - 2.0, 30.0, 18.0, fill_color="#FEE2E2", edge_color="#DC2626", lw=1.0, layer="PARKING", alpha=0.55, to_dxf=True)
        sh.add_line(114.5, 68.0, 92.0, 88.5, layer="SIGNAL")
        sh.add_line(128.0, 88.5, 105.5, 68.0, layer="SIGNAL")

        # Dimensions & clean callouts (ZERO text overflow!)
        sh.add_dimension(gx1, 26.5, gx2, 26.5, "7.0 m Uncontrolled Opening", offset_y=-3.2)
        sh.add_dimension(14.5, y_bot, 14.5, y_top, "14.0 m (2+2 Ln)", offset_x=-1.5, offset_y=15.0)
        sh.add_text(110.0, 39.5, "GARAGE RAMP\n(1+1 Uncontrolled)", size_pt=6.2, color="#0F172A", weight="bold", box_fc="#FFFFFF", box_ec="#64748B")
        sh.add_text(163.0, 54.0, "Direct Left-In/Out Conflict\n& Spillback onto Xifeng Rd.", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        sh.add_text(110.0, 103.5, "Xifeng Rd. Mainline (2 Effective Lanes/Dir)", size_pt=7.2, color="#0F172A", weight="bold")
        return sh

    # F01 After: 3 lanes/dir Xifeng Rd + 2.0 m raised median + 45 m decel taper + 2-lane flared RIRO garage + R=12 m island
    sub = "After: RIRO Channelization + 2-Lane Flared Aux Access (45 m Taper) + Raised Island R=12 m ({})".format(kpi_sub)
    sh = CADSheet("F01", "After", title, sub, "TD-F01-A")
    sh.add_frame_and_titleblock()

    # 3 lanes/dir: lane width 4.8 units => 14.4/dir + 3.2 median => total 32.0 (y from 72 to 104)
    y_top, y_med_t, y_med_b, y_bot = 104.0, 89.6, 86.4, 72.0
    gx1, gx2, gy_bot = 96.0, 126.0, 30.0
    taper_x0 = 46.0
    taper_y = 65.0
    r_fl = 8.0

    # Unified pavement polygon including 45 m deceleration taper + flared 2-lane garage + exit fillet
    pave = [
        (18.0, y_top), (202.0, y_top), (202.0, y_bot),
        (gx2 + 12.0, y_bot),
        (gx2 + 5.0, y_bot - 4.0),
        (gx2, y_bot - 10.0),
        (gx2, gy_bot), (gx1, gy_bot),
        (gx1, taper_y),
        (taper_x0, y_bot),
        (18.0, y_bot),
    ]
    sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
    # Highlight green auxiliary deceleration taper
    sh.add_poly_fill([(taper_x0, y_bot), (gx1, y_bot), (gx1, taper_y)], "#D1FAE5", edge_color="#059669", lw=0.8, layer="ISLAND", alpha=0.65)

    # Outer curbs
    sh.add_line(18.0, y_top, 202.0, y_top, layer="ROAD_CURB")
    sh.add_polyline([(18.0, y_bot), (taper_x0, y_bot), (gx1, taper_y), (gx1, gy_bot), (gx2, gy_bot), (gx2, y_bot - 10.0), (gx2 + 5.0, y_bot - 4.0), (gx2 + 12.0, y_bot), (202.0, y_bot)], layer="ROAD_CURB")

    # Continuous 2.0 m raised central median (physically blocks left-in/left-out)
    sh.add_rect(18.0, y_med_b, 184.0, y_med_t - y_med_b, fill_color="#D97706", edge_color="#92400E", lw=0.9, layer="MEDIAN", to_dxf=True)

    # Dashed lane dividers on 3-lane WB (top) and 3-lane EB (bottom)
    for dy in (94.4, 99.2, 81.6, 76.8):
        sh.add_dashed_lane(18.0, dy, 202.0, dy)
    # Dashed separation between EB outer lane and auxiliary decel lane
    sh.add_dashed_lane(taper_x0 + 4.0, y_bot, gx1, y_bot)

    # 2-lane entry + 2-lane exit garage lanes (divided by center island + dashed lane lines)
    sh.add_line(111.0, gy_bot, 111.0, 56.0, layer="MEDIAN")
    sh.add_dashed_lane(103.5, gy_bot + 2.0, 103.5, 62.0, dash_len=2.8, gap_len=2.2)
    sh.add_dashed_lane(118.5, gy_bot + 2.0, 118.5, 62.0, dash_len=2.8, gap_len=2.2)

    # Raised RIRO triangular channelization island (R=12 m)
    isl = [(104.5, 71.2), (118.5, 71.2), (111.0, 57.0)]
    sh.add_poly_fill(isl, "#F59E0B", edge_color="#92400E", lw=1.1, layer="ISLAND", hatch="///", outline_to_dxf=True)

    # Stop line on garage exit
    sh.add_line(115.8, 63.5, gx2 - 0.8, 63.5, layer="STOP_LINE")

    # Lane arrows (3 lanes WB top, 3 lanes EB bottom)
    for ax in (36.0, 178.0):
        for wy in (92.0, 96.8, 101.6):
            sh.add_lane_arrow(ax, wy, "W", "T", 0.82)
        for ey in (84.0, 79.2, 74.4):
            sh.add_lane_arrow(ax, ey, "E", "T", 0.82)
    # Decel lane right-turn arrow & garage 2-lane entry / 2-lane exit arrows
    sh.add_lane_arrow(82.0, 69.2, "E", "R", 0.78)
    sh.add_lane_arrow(99.8, 45.0, "S", "T", 0.75)
    sh.add_lane_arrow(107.2, 45.0, "S", "T", 0.75)
    sh.add_lane_arrow(114.8, 45.0, "N", "R", 0.75)
    sh.add_lane_arrow(122.2, 45.0, "N", "R", 0.75)

    # Dimensions & callouts
    sh.add_dimension(taper_x0, 58.0, gx1, 58.0, "45 m Decel Taper + 3.5 m Aux Lane", offset_y=-3.5)
    sh.add_dimension(gx1, 25.0, gx2, 25.0, "2-Lane Entry + 2-Lane Exit Flared Ramp", offset_y=-3.0)
    sh.add_text(168.0, 48.0, "RIRO Physical Island (R=12 m)\n2-Lane Flared Aux Access", size_pt=6.8, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    sh.add_text(110.0, 109.5, "Xifeng Rd. (3 Lanes/Dir + 2.0 m Continuous Median Blocking Left Turns)", size_pt=7.0, color="#0F172A", weight="bold")
    return sh


def build_f02(stage, kpi_sub):
    title = "F02: Xifeng Rd. Main Arterial Segment (K0+200 - K0+650)"
    if stage == "Before":
        sub = "Before: 4-Lane Section (2 Effective Lanes/Dir) + 2.5 m On-Street Parking Encroaching Outer Lane ({})".format(kpi_sub)
        sh = CADSheet("F02", "Before", title, sub, "TD-F02-B")
        sh.add_frame_and_titleblock()

        x1, x2 = 20.0, 200.0
        y_top, y_pk_t, y_mid, y_pk_b, y_bot = 104.0, 96.5, 80.0, 63.5, 56.0
        sh.add_rect(x1, y_bot, x2 - x1, y_top - y_bot, fill_color="#CBD5E1", edge_color="#1E293B", lw=1.4, layer="ROAD_CURB", to_dxf=True)
        # Double yellow centerline
        sh.add_line(x1, y_mid + 0.6, x2, y_mid + 0.6, layer="MEDIAN")
        sh.add_line(x1, y_mid - 0.6, x2, y_mid - 0.6, layer="MEDIAN")
        # 2 effective lanes/dir dashed dividers
        sh.add_dashed_lane(x1, 88.25, x2, 88.25)
        sh.add_dashed_lane(x1, 71.75, x2, 71.75)
        # Parking zone boundary lines
        sh.add_line(x1, y_pk_t, x2, y_pk_t, layer="LANE_SOLID")
        sh.add_line(x1, y_pk_b, x2, y_pk_b, layer="LANE_SOLID")

        # 8 on-street parking bays on each side
        for i in range(8):
            bx = 26.0 + i * 21.5
            sh.add_rect(bx, y_pk_t + 0.6, 17.0, 6.3, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.9, layer="PARKING", hatch="///", to_dxf=True)
            sh.add_rect(bx, y_bot + 0.6, 17.0, 6.3, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.9, layer="PARKING", hatch="///", to_dxf=True)
            sh.add_text(bx + 8.5, y_pk_t + 3.7, "P", size_pt=6.2, color="#B91C1C", weight="bold", layer="PARKING")
            sh.add_text(bx + 8.5, y_bot + 3.7, "P", size_pt=6.2, color="#B91C1C", weight="bold", layer="PARKING")

        # Directional arrows on all 4 effective lanes
        for ax in (55.0, 110.0, 165.0):
            sh.add_lane_arrow(ax, 92.4, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 84.1, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 75.9, "E", "T", 0.95)
            sh.add_lane_arrow(ax, 67.6, "E", "T", 0.95)

        sh.add_dimension(x1, 47.0, x2, 47.0, "450 m Arterial Segment (K0+200 - K0+650) | 2 Effective Lanes/Dir", offset_y=-3.2)
        sh.add_dimension(14.0, y_pk_t, 14.0, y_top, "2.5 m", offset_x=-5.0)
        sh.add_text(110.0, 111.0, "On-Street Curb Parking (2.5 m) Encroaching Outer Lane - Friction & Spillback", size_pt=7.0, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    sub = "After: Curb Parking Removed -> Full 6-Lane Section (3x3.5 m/dir) + 2.0 m Median ({})".format(kpi_sub)
    sh = CADSheet("F02", "After", title, sub, "TD-F02-A")
    sh.add_frame_and_titleblock()

    x1, x2 = 20.0, 200.0
    # 3 lanes/dir (6.8 units each = 20.4) + 4.4 median => y from 57.4 to 102.6
    y_top, y_med_t, y_med_b, y_bot = 102.6, 82.2, 77.8, 57.4
    sh.add_rect(x1, y_bot, x2 - x1, y_top - y_bot, fill_color="#CBD5E1", edge_color="#1E293B", lw=1.4, layer="ROAD_CURB", to_dxf=True)
    sh.add_rect(x1, y_med_b, x2 - x1, y_med_t - y_med_b, fill_color="#D97706", edge_color="#92400E", lw=1.0, layer="MEDIAN", to_dxf=True)

    # Dashed lane dividers (2 per direction => 3 distinct lanes/dir)
    for dy in (89.0, 95.8, 71.0, 64.2):
        sh.add_dashed_lane(x1, dy, x2, dy)

    # Arrows on all 6 lanes
    for ax in (52.0, 110.0, 168.0):
        for wy in (85.6, 92.4, 99.2):
            sh.add_lane_arrow(ax, wy, "W", "T", 0.92)
        for ey in (74.4, 67.6, 60.8):
            sh.add_lane_arrow(ax, ey, "E", "T", 0.92)

    sh.add_dimension(x1, 48.0, x2, 48.0, "Full 6-Lane Section (3 x 3.5 m/Dir) + 2.0 m Median | Curb Parking Removed", offset_y=-3.2)
    sh.add_dimension(14.0, y_med_t, 14.0, y_top, "10.5 m", offset_x=-5.5)
    sh.add_dimension(14.0, y_bot, 14.0, y_med_b, "10.5 m", offset_x=-5.5)
    sh.add_text(110.0, 110.0, "Curb Parking Relocated Off-Street -> 3 Full 3.5 m Lanes/Dir + 2.0 m Raised Median", size_pt=7.0, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    return sh


def build_f03(stage, kpi_sub):
    title = "F03: Xifeng Rd. Upstream Signalized Intersection (4-Leg Arterial)"
    cx, cy = 110.0, 74.0
    xmin, xmax, ymin, ymax = 24.0, 196.0, 25.0, 123.0

    if stage == "Before":
        sub = "Before: 2-Lane Signalized Approaches with Shared L+T Spillback ({})".format(kpi_sub)
        sh = CADSheet("F03", "Before", title, sub, "TD-F03-B")
        sh.add_frame_and_titleblock()

        hw, vw, r = 11.0, 11.0, 7.5
        _draw_filleted_4leg_pavement(sh, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax)

        # Crosswalks on ALL 4 legs (outside fillet tangents)
        cw_off = vw + r + 1.5
        cw_len = 5.0
        sh.add_crosswalk(cx - cw_off - cw_len, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=5)
        sh.add_crosswalk(cx + cw_off, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=5)
        sh.add_crosswalk(cx - vw + 1.0, cy + cw_off, 2 * vw - 2.0, cw_len, horizontal=True, stripes=5)
        sh.add_crosswalk(cx - vw + 1.0, cy - cw_off - cw_len, 2 * vw - 2.0, cw_len, horizontal=True, stripes=5)

        st = cw_off + cw_len + 2.2
        # Stop lines (approaching half only in China RHT)
        sh.add_line(cx - st, cy - hw, cx - st, cy, layer="STOP_LINE")
        sh.add_line(cx + st, cy, cx + st, cy + hw, layer="STOP_LINE")
        sh.add_line(cx, cy - st, cx + vw, cy - st, layer="STOP_LINE")
        sh.add_line(cx - vw, cy + st, cx, cy + st, layer="STOP_LINE")

        # Double yellow centerlines
        for d in (-0.45, 0.45):
            sh.add_line(xmin, cy + d, cx - st, cy + d, layer="MEDIAN")
            sh.add_line(cx + st, cy + d, xmax, cy + d, layer="MEDIAN")
            sh.add_line(cx + d, ymin, cx + d, cy - st, layer="MEDIAN")
            sh.add_line(cx + d, cy + st, cx + d, ymax, layer="MEDIAN")

        # Dashed lane dividers (2 lanes/dir)
        sh.add_dashed_lane(xmin, cy + 5.5, cx - st, cy + 5.5)
        sh.add_dashed_lane(xmin, cy - 5.5, cx - st, cy - 5.5)
        sh.add_dashed_lane(cx + st, cy + 5.5, xmax, cy + 5.5)
        sh.add_dashed_lane(cx + st, cy - 5.5, xmax, cy - 5.5)
        sh.add_dashed_lane(cx - 5.5, ymin, cx - 5.5, cy - st)
        sh.add_dashed_lane(cx + 5.5, ymin, cx + 5.5, cy - st)
        sh.add_dashed_lane(cx - 5.5, cy + st, cx - 5.5, ymax)
        sh.add_dashed_lane(cx + 5.5, cy + st, cx + 5.5, ymax)

        # Shared L+T spillback highlight on West approach inner lane
        sh.add_rect(xmin + 10.0, cy - 5.2, (cx - st) - xmin - 12.0, 4.6, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.9, layer="PARKING", alpha=0.65, to_dxf=True)

        # Lane arrows (2 lanes/dir: inner LT, outer TR)
        sh.add_lane_arrow(cx - st - 12.0, cy - 2.8, "E", "LT", 0.85)
        sh.add_lane_arrow(cx - st - 12.0, cy - 8.2, "E", "TR", 0.85)
        sh.add_lane_arrow(cx + st + 12.0, cy + 2.8, "W", "LT", 0.85)
        sh.add_lane_arrow(cx + st + 12.0, cy + 8.2, "W", "TR", 0.85)
        sh.add_lane_arrow(cx + 2.8, cy - st - 10.0, "N", "LT", 0.85)
        sh.add_lane_arrow(cx + 8.2, cy - st - 10.0, "N", "TR", 0.85)
        sh.add_lane_arrow(cx - 2.8, cy + st + 10.0, "S", "LT", 0.85)
        sh.add_lane_arrow(cx - 8.2, cy + st + 10.0, "S", "TR", 0.85)

        # Signal poles at 4 corners
        sh.add_signal_pole(cx - vw - 4.0, cy - hw - 4.0, 0.0, 3.0)
        sh.add_signal_pole(cx + vw + 4.0, cy + hw + 4.0, 0.0, -3.0)
        sh.add_signal_pole(cx + vw + 4.0, cy - hw - 4.0, -3.0, 0.0)
        sh.add_signal_pole(cx - vw - 4.0, cy + hw + 4.0, 3.0, 0.0)

        sh.add_text(52.0, 52.0, "Shared L+T Spillback\n(No Dedicated Left Bay)", size_pt=6.6, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        sh.add_text(168.0, 44.0, "2-Lane Approach/Dir\nNo Dedicated Left Bay", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    # F03 After: 3-lane widened approaches/dir + 60 m left-turn bay + right slip island
    sub = "After: 3-Lane Widened Approach + 60 m Left-Turn Bay (3.25 m) + Right Slip Island ({})".format(kpi_sub)
    sh = CADSheet("F03", "After", title, sub, "TD-F03-A")
    sh.add_frame_and_titleblock()

    hw, vw, r = 15.0, 14.0, 9.0
    _draw_filleted_4leg_pavement(sh, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax)

    # Raised medians on horizontal approaches
    cw_off = vw + r + 1.5
    cw_len = 5.0
    st = cw_off + cw_len + 2.2
    sh.add_rect(xmin, cy - 1.2, (cx - st) - xmin, 2.4, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True)
    sh.add_rect(cx + st, cy - 1.2, xmax - (cx + st), 2.4, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True)
    sh.add_rect(cx - 1.1, ymin, 2.2, (cy - st) - ymin, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True)
    sh.add_rect(cx - 1.1, cy + st, 2.2, ymax - (cy + st), fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True)

    # Crosswalks on ALL 4 legs
    sh.add_crosswalk(cx - cw_off - cw_len, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx + cw_off, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx - vw + 1.0, cy + cw_off, 2 * vw - 2.0, cw_len, horizontal=True, stripes=6)
    sh.add_crosswalk(cx - vw + 1.0, cy - cw_off - cw_len, 2 * vw - 2.0, cw_len, horizontal=True, stripes=6)

    # Stop lines
    sh.add_line(cx - st, cy - hw, cx - st, cy - 1.2, layer="STOP_LINE")
    sh.add_line(cx + st, cy + 1.2, cx + st, cy + hw, layer="STOP_LINE")
    sh.add_line(cx + 1.1, cy - st, cx + vw, cy - st, layer="STOP_LINE")
    sh.add_line(cx - vw, cy + st, cx - 1.1, cy + st, layer="STOP_LINE")

    # 3 lanes/dir dashed dividers (width per lane ~4.6 on H, ~4.3 on V)
    for dy in (5.8, 10.4):
        sh.add_dashed_lane(xmin, cy + dy, cx - st, cy + dy)
        sh.add_dashed_lane(xmin, cy - dy, cx - st, cy - dy)
        sh.add_dashed_lane(cx + st, cy + dy, xmax, cy + dy)
        sh.add_dashed_lane(cx + st, cy - dy, xmax, cy - dy)
    for dx in (5.4, 9.7):
        sh.add_dashed_lane(cx - dx, ymin, cx - dx, cy - st)
        sh.add_dashed_lane(cx + dx, ymin, cx + dx, cy - st)
        sh.add_dashed_lane(cx - dx, cy + st, cx - dx, ymax)
        sh.add_dashed_lane(cx + dx, cy + st, cx + dx, ymax)

    # Highlight 60 m dedicated left-turn bay (West EB & East WB)
    sh.add_rect(cx - st - 42.0, cy - 5.6, 41.5, 4.2, fill_color="#DBEAFE", edge_color="#2563EB", lw=0.9, layer="ISLAND", alpha=0.75, to_dxf=True)
    sh.add_rect(cx + st + 0.5, cy + 1.4, 41.5, 4.2, fill_color="#DBEAFE", edge_color="#2563EB", lw=0.9, layer="ISLAND", alpha=0.75, to_dxf=True)

    # Channelized right-turn slip island at SW corner
    isl_sw = [(cx - vw - 7.0, cy - hw + 0.6), (cx - vw + 0.6, cy - hw + 0.6), (cx - vw + 0.6, cy - hw - 7.0)]
    sh.add_poly_fill(isl_sw, "#F59E0B", edge_color="#92400E", lw=1.0, layer="ISLAND", hatch="///", outline_to_dxf=True)

    # Lane arrows on ALL 12 approach lanes (1L + 1T + 1TR)
    for ay, k in ((cy - 3.5, "L"), (cy - 8.1, "T"), (cy - 12.7, "TR")):
        sh.add_lane_arrow(cx - st - 11.0, ay, "E", k, 0.72)
    for ay, k in ((cy + 3.5, "L"), (cy + 8.1, "T"), (cy + 12.7, "TR")):
        sh.add_lane_arrow(cx + st + 11.0, ay, "W", k, 0.72)
    for ax, k in ((cx + 3.2, "L"), (cx + 7.5, "T"), (cx + 11.8, "TR")):
        sh.add_lane_arrow(ax, cy - st - 9.0, "N", k, 0.72)
    for ax, k in ((cx - 3.2, "L"), (cx - 7.5, "T"), (cx - 11.8, "TR")):
        sh.add_lane_arrow(ax, cy + st + 9.0, "S", k, 0.72)

    # Signal poles
    sh.add_signal_pole(cx - vw - 12.0, cy - hw - 5.0, 0.0, 3.0)
    sh.add_signal_pole(cx + vw + 5.0, cy + hw + 5.0, 0.0, -3.0)
    sh.add_signal_pole(cx + vw + 5.0, cy - hw - 5.0, -3.0, 0.0)
    sh.add_signal_pole(cx - vw - 5.0, cy + hw + 5.0, 3.0, 0.0)

    sh.add_dimension(cx - st - 42.0, cy - hw - 14.0, cx - st, cy - hw - 14.0, "60 m Left-Turn Bay (3.25 m)", offset_y=-3.2)
    sh.add_text(170.0, 42.0, "3-Lane Widened Approach/Dir\n+ 60 m Left Bay & Right Slip", size_pt=6.8, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    return sh


def build_f04(stage, kpi_sub):
    title = "F04: Xifeng Rd. Downstream Signalized Intersection (Major T-Skew Junction)"
    cx = 112.0
    xmin, xmax, ymin = 20.0, 200.0, 28.0

    if stage == "Before":
        sub = "Before: 2-Lane Approach + 25 m Short WB Left-Turn Pocket + Spillback ({})".format(kpi_sub)
        sh = CADSheet("F04", "Before", title, sub, "TD-F04-B")
        sh.add_frame_and_titleblock()

        y_top, y_mid, y_bot = 104.0, 92.0, 80.0
        # Open-throat T-skew pavement (South leg skews slightly east as it goes south)
        s_top_l, s_top_r = cx - 10.0, cx + 12.0
        s_bot_l, s_bot_r = cx + 2.0, cx + 24.0
        pave = [
            (xmin, y_top), (xmax, y_top), (xmax, y_bot),
            (s_top_r + 7.0, y_bot), (s_top_r + 1.5, y_bot - 5.5),
            (s_bot_r, ymin), (s_bot_l, ymin),
            (s_top_l - 1.0, y_bot - 5.5), (s_top_l - 7.0, y_bot),
            (xmin, y_bot),
        ]
        sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
        # Continuous curbs (NO wall blocking T-junction throat!)
        sh.add_line(xmin, y_top, xmax, y_top, layer="ROAD_CURB")
        sh.add_polyline([(xmin, y_bot), (s_top_l - 7.0, y_bot), (s_top_l - 1.0, y_bot - 5.5), (s_bot_l, ymin)], layer="ROAD_CURB")
        sh.add_polyline([(s_bot_r, ymin), (s_top_r + 1.5, y_bot - 5.5), (s_top_r + 7.0, y_bot), (xmax, y_bot)], layer="ROAD_CURB")

        # Crosswalks on 3 legs (West, East, South)
        sh.add_crosswalk(cx - 26.0, y_bot + 1.0, 22.0, 4.5, horizontal=False, stripes=5)
        sh.add_crosswalk(cx + 23.0, y_bot + 1.0, 22.0, 4.5, horizontal=False, stripes=5)
        sh.add_crosswalk(s_top_l + 1.5, y_bot - 14.0, 20.0, 4.2, horizontal=True, stripes=5)

        # Stop lines
        sh.add_line(cx - 28.0, y_bot, cx - 28.0, y_mid, layer="STOP_LINE")
        sh.add_line(cx + 29.5, y_mid, cx + 29.5, y_top, layer="STOP_LINE")
        sh.add_line(s_top_l + 11.5, y_bot - 16.0, s_top_r + 2.5, y_bot - 16.0, layer="STOP_LINE")

        # Centerlines
        for d in (-0.45, 0.45):
            sh.add_line(xmin, y_mid + d, cx - 28.0, y_mid + d, layer="MEDIAN")
            sh.add_line(cx + 29.5, y_mid + d, xmax, y_mid + d, layer="MEDIAN")
        sh.add_line(cx + 1.0, y_bot - 16.0, cx + 13.0, ymin, layer="MEDIAN")

        # 2 lanes/dir dashed dividers
        sh.add_dashed_lane(xmin, 98.0, cx - 28.0, 98.0)
        sh.add_dashed_lane(xmin, 86.0, cx - 28.0, 86.0)
        sh.add_dashed_lane(cx + 29.5, 98.0, xmax, 98.0)
        sh.add_dashed_lane(cx + 29.5, 86.0, xmax, 86.0)

        # RIGHT-HAND TRAFFIC CORRECTNESS:
        # Westbound (top, <-) turning into South leg = LEFT TURN!
        # Short 25 m left-turn pocket on WB inner lane (red overflow zone)
        sh.add_rect(cx + 30.0, y_mid + 0.8, 26.0, 5.0, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.95, layer="PARKING", alpha=0.72, to_dxf=True)

        # Lane arrows
        sh.add_lane_arrow(cx + 42.0, 95.0, "W", "LT", 0.85)
        sh.add_lane_arrow(cx + 42.0, 101.0, "W", "T", 0.85)
        sh.add_lane_arrow(cx - 42.0, 89.0, "E", "T", 0.85)
        sh.add_lane_arrow(cx - 42.0, 83.0, "E", "TR", 0.85)
        sh.add_lane_arrow(cx + 12.0, 48.0, "N", "L", 0.82)
        sh.add_lane_arrow(cx + 18.0, 48.0, "N", "R", 0.82)

        # Signal poles
        sh.add_signal_pole(cx - 21.0, y_bot - 4.0, 0.0, 3.0)
        sh.add_signal_pole(cx + 22.0, y_top + 4.0, 0.0, -3.0)
        sh.add_signal_pole(cx + 24.0, y_bot - 6.0, -3.0, 0.0)

        sh.add_dimension(cx + 30.0, y_top + 6.5, cx + 56.0, y_top + 6.5, "25 m Short WB Left Pocket", offset_y=3.2)
        sh.add_text(58.0, 56.0, "2-Lane Approach + 25 m Pocket\nEvening WB Left-Turn Overflow", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    # F04 After: 4-Lane Widened Approach (3 Through + 65 m WB Left Bay + EB Right Decel Lane) + Refuge Island
    sub = "After: 4-Lane Widened Approach (3 Through + 65 m Left Bay & Right Decel Lane) + Refuge Island ({})".format(kpi_sub)
    sh = CADSheet("F04", "After", title, sub, "TD-F04-A")
    sh.add_frame_and_titleblock()

    # 4 lanes/dir: lane width 4.0 => 16.0/dir + 2.8 median => y from 74.6 to 109.4
    y_top, y_med_t, y_med_b, y_bot = 109.4, 93.4, 90.6, 74.6
    s_top_l, s_top_r = cx - 12.0, cx + 14.0
    s_bot_l, s_bot_r = cx + 0.0, cx + 26.0
    pave = [
        (xmin, y_top), (xmax, y_top), (xmax, y_bot),
        (s_top_r + 9.0, y_bot), (s_top_r + 2.0, y_bot - 7.0),
        (s_bot_r, ymin), (s_bot_l, ymin),
        (s_top_l - 2.0, y_bot - 7.0), (s_top_l - 12.0, y_bot),
        (xmin, y_bot),
    ]
    sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
    sh.add_line(xmin, y_top, xmax, y_top, layer="ROAD_CURB")
    sh.add_polyline([(xmin, y_bot), (s_top_l - 12.0, y_bot), (s_top_l - 2.0, y_bot - 7.0), (s_bot_l, ymin)], layer="ROAD_CURB")
    sh.add_polyline([(s_bot_r, ymin), (s_top_r + 2.0, y_bot - 7.0), (s_top_r + 9.0, y_bot), (xmax, y_bot)], layer="ROAD_CURB")

    # Crosswalks
    sh.add_crosswalk(cx - 30.0, y_bot + 1.0, 32.8, 4.5, horizontal=False, stripes=7)
    sh.add_crosswalk(cx + 26.0, y_bot + 1.0, 32.8, 4.5, horizontal=False, stripes=7)
    sh.add_crosswalk(s_top_l + 1.0, y_bot - 14.5, 24.0, 4.2, horizontal=True, stripes=6)

    # Stop lines
    sh.add_line(cx - 32.0, y_bot, cx - 32.0, y_med_b, layer="STOP_LINE")
    sh.add_line(cx + 32.5, y_med_t, cx + 32.5, y_top, layer="STOP_LINE")
    sh.add_line(s_top_l + 13.0, y_bot - 16.5, s_top_r + 4.0, y_bot - 16.5, layer="STOP_LINE")

    # Raised medians
    sh.add_rect(xmin, y_med_b, (cx - 32.0) - xmin, 2.8, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True)
    sh.add_rect(cx + 32.5, y_med_b, xmax - (cx + 32.5), 2.8, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True)
    sh.add_line(cx + 1.0, y_bot - 16.5, cx + 13.0, ymin, layer="MEDIAN")

    # 4 lanes/dir dashed dividers (3 lines per direction!)
    for i in (1, 2, 3):
        sh.add_dashed_lane(xmin, y_med_t + i * 4.0, cx - 32.0, y_med_t + i * 4.0)
        sh.add_dashed_lane(xmin, y_med_b - i * 4.0, cx - 32.0, y_med_b - i * 4.0)
        sh.add_dashed_lane(cx + 32.5, y_med_t + i * 4.0, xmax, y_med_t + i * 4.0)
        sh.add_dashed_lane(cx + 32.5, y_med_b - i * 4.0, xmax, y_med_b - i * 4.0)

    # Highlight 65 m WB Left-Turn Storage Bay (top inner lane) & EB Right Decel Lane (bottom outer lane)
    sh.add_rect(cx + 33.0, y_med_t + 0.3, 52.0, 3.5, fill_color="#DBEAFE", edge_color="#2563EB", lw=0.9, layer="ISLAND", alpha=0.8, to_dxf=True)
    sh.add_rect(cx - 76.0, y_bot + 0.3, 43.5, 3.5, fill_color="#D1FAE5", edge_color="#059669", lw=0.9, layer="ISLAND", alpha=0.8, to_dxf=True)

    # Triangular refuge/channelization island at SW corner
    isl = [(s_top_l - 6.0, y_bot + 0.5), (s_top_l + 1.5, y_bot + 0.5), (s_top_l + 0.5, y_bot - 7.2)]
    sh.add_poly_fill(isl, "#F59E0B", edge_color="#92400E", lw=1.0, layer="ISLAND", hatch="///", outline_to_dxf=True)

    # Arrows on ALL 4 WB lanes (1L + 3T) and ALL 4 EB lanes (3T + 1R)
    for ay, k in ((y_med_t + 2.0, "L"), (y_med_t + 6.0, "T"), (y_med_t + 10.0, "T"), (y_med_t + 14.0, "T")):
        sh.add_lane_arrow(cx + 52.0, ay, "W", k, 0.65)
    for ay, k in ((y_med_b - 2.0, "T"), (y_med_b - 6.0, "T"), (y_med_b - 10.0, "T"), (y_med_b - 14.0, "R")):
        sh.add_lane_arrow(cx - 52.0, ay, "E", k, 0.65)
    sh.add_lane_arrow(cx + 12.0, 45.0, "N", "L", 0.72)
    sh.add_lane_arrow(cx + 19.5, 45.0, "N", "R", 0.72)

    # Signal poles
    sh.add_signal_pole(cx - 26.0, y_bot - 5.0, 0.0, 3.0)
    sh.add_signal_pole(cx + 26.0, y_top + 4.0, 0.0, -3.0)
    sh.add_signal_pole(cx + 28.0, y_bot - 6.0, -3.0, 0.0)

    sh.add_dimension(cx + 33.0, y_top + 5.5, cx + 85.0, y_top + 5.5, "65 m WB Left-Turn Storage Bay", offset_y=3.0)
    sh.add_text(55.0, 50.0, "4-Lane Widened Approach/Dir\n65 m Left Bay + Right Decel Lane", size_pt=6.8, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    return sh


def build_f05(stage, kpi_sub):
    title = "F05: Yinghua Er Rd. / Wenyuan Bei Secondary Intersection"
    cx, cy = 110.0, 74.0
    xmin, xmax, ymin, ymax = 24.0, 196.0, 25.0, 123.0

    if stage == "Before":
        sub = "Before: 1-Lane Undivided Approach/Dir (7.0 m Total) Mixed L/T/R Bottleneck ({})".format(kpi_sub)
        sh = CADSheet("F05", "Before", title, sub, "TD-F05-B")
        sh.add_frame_and_titleblock()

        hw, vw, r = 6.5, 6.5, 6.0
        _draw_filleted_4leg_pavement(sh, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax)

        cw_off = vw + r + 1.5
        cw_len = 4.5
        st = cw_off + cw_len + 2.0
        sh.add_crosswalk(cx - cw_off - cw_len, cy - hw + 0.8, 2 * hw - 1.6, cw_len, horizontal=False, stripes=4)
        sh.add_crosswalk(cx + cw_off, cy - hw + 0.8, 2 * hw - 1.6, cw_len, horizontal=False, stripes=4)
        sh.add_crosswalk(cx - vw + 0.8, cy + cw_off, 2 * vw - 1.6, cw_len, horizontal=True, stripes=4)
        sh.add_crosswalk(cx - vw + 0.8, cy - cw_off - cw_len, 2 * vw - 1.6, cw_len, horizontal=True, stripes=4)

        sh.add_line(cx - st, cy - hw, cx - st, cy, layer="STOP_LINE")
        sh.add_line(cx + st, cy, cx + st, cy + hw, layer="STOP_LINE")
        sh.add_line(cx, cy - st, cx + vw, cy - st, layer="STOP_LINE")
        sh.add_line(cx - vw, cy + st, cx, cy + st, layer="STOP_LINE")

        # Dashed yellow centerlines (1 lane undivided/dir)
        sh.add_dashed_lane(xmin, cy, cx - st, cy, layer="MEDIAN")
        sh.add_dashed_lane(cx + st, cy, xmax, cy, layer="MEDIAN")
        sh.add_dashed_lane(cx, ymin, cx, cy - st, layer="MEDIAN")
        sh.add_dashed_lane(cx, cy + st, cx, ymax, layer="MEDIAN")

        # Mixed LTR arrows on each 1-lane approach
        sh.add_lane_arrow(cx - st - 14.0, cy - 3.25, "E", "LTR", 0.85)
        sh.add_lane_arrow(cx + st + 14.0, cy + 3.25, "W", "LTR", 0.85)
        sh.add_lane_arrow(cx + 3.25, cy - st - 11.0, "N", "LTR", 0.85)
        sh.add_lane_arrow(cx - 3.25, cy + st + 11.0, "S", "LTR", 0.85)

        # Signal poles
        sh.add_signal_pole(cx - vw - 4.0, cy - hw - 4.0, 0.0, 2.5)
        sh.add_signal_pole(cx + vw + 4.0, cy + hw + 4.0, 0.0, -2.5)
        sh.add_signal_pole(cx + vw + 4.0, cy - hw - 4.0, -2.5, 0.0)
        sh.add_signal_pole(cx - vw - 4.0, cy + hw + 4.0, 2.5, 0.0)

        sh.add_dimension(48.0, cy - hw, 48.0, cy + hw, "7.0 m Width (1 Lane/Dir)", offset_x=-18.0)
        sh.add_text(165.0, 44.0, "1-Lane Undivided/Dir (7.0 m)\nMixed L/T/R Bottleneck", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    # F05 After: Symmetric 3-Lane Channelized Approaches/Dir (1L + 1T + 1TR, 45 m Flare)
    sub = "After: Symmetric 3-Lane Channelized Approaches/Dir (1L+1T+1TR, 45 m Taper) + Crosswalks ({})".format(kpi_sub)
    sh = CADSheet("F05", "After", title, sub, "TD-F05-A")
    sh.add_frame_and_titleblock()

    # 3 lanes/dir at intersection flare (hw = vw = 13.5), tapering back to 8.0 outside 45 m
    hw, vw, r = 13.5, 13.5, 8.0
    _draw_filleted_4leg_pavement(sh, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax)

    cw_off = vw + r + 1.5
    cw_len = 4.8
    st = cw_off + cw_len + 2.0
    sh.add_crosswalk(cx - cw_off - cw_len, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx + cw_off, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx - vw + 1.0, cy + cw_off, 2 * vw - 2.0, cw_len, horizontal=True, stripes=6)
    sh.add_crosswalk(cx - vw + 1.0, cy - cw_off - cw_len, 2 * vw - 2.0, cw_len, horizontal=True, stripes=6)

    # Stop lines
    sh.add_line(cx - st, cy - hw, cx - st, cy - 0.6, layer="STOP_LINE")
    sh.add_line(cx + st, cy + 0.6, cx + st, cy + hw, layer="STOP_LINE")
    sh.add_line(cx + 0.6, cy - st, cx + vw, cy - st, layer="STOP_LINE")
    sh.add_line(cx - vw, cy + st, cx - 0.6, cy + st, layer="STOP_LINE")

    # Double yellow centerlines
    for d in (-0.5, 0.5):
        sh.add_line(xmin, cy + d, cx - st, cy + d, layer="MEDIAN")
        sh.add_line(cx + st, cy + d, xmax, cy + d, layer="MEDIAN")
        sh.add_line(cx + d, ymin, cx + d, cy - st, layer="MEDIAN")
        sh.add_line(cx + d, cy + st, cx + d, ymax, layer="MEDIAN")

    # 3 lanes/dir dashed dividers on ALL 4 legs (lane width = 4.3 units)
    for d in (4.8, 9.1):
        sh.add_dashed_lane(xmin, cy + d, cx - st, cy + d)
        sh.add_dashed_lane(xmin, cy - d, cx - st, cy - d)
        sh.add_dashed_lane(cx + st, cy + d, xmax, cy + d)
        sh.add_dashed_lane(cx + st, cy - d, xmax, cy - d)
        sh.add_dashed_lane(cx - d, ymin, cx - d, cy - st)
        sh.add_dashed_lane(cx + d, ymin, cx + d, cy - st)
        sh.add_dashed_lane(cx - d, cy + st, cx - d, ymax)
        sh.add_dashed_lane(cx + d, cy + st, cx + d, ymax)

    # Arrows on ALL 12 approach lanes (1L + 1T + 1TR)
    for ay, k in ((cy - 2.6, "L"), (cy - 7.0, "T"), (cy - 11.3, "TR")):
        sh.add_lane_arrow(cx - st - 12.0, ay, "E", k, 0.70)
    for ay, k in ((cy + 2.6, "L"), (cy + 7.0, "T"), (cy + 11.3, "TR")):
        sh.add_lane_arrow(cx + st + 12.0, ay, "W", k, 0.70)
    for ax, k in ((cx + 2.6, "L"), (cx + 7.0, "T"), (cx + 11.3, "TR")):
        sh.add_lane_arrow(ax, cy - st - 9.5, "N", k, 0.70)
    for ax, k in ((cx - 2.6, "L"), (cx - 7.0, "T"), (cx - 11.3, "TR")):
        sh.add_lane_arrow(ax, cy + st + 9.5, "S", k, 0.70)

    # Signal poles
    sh.add_signal_pole(cx - vw - 4.5, cy - hw - 4.5, 0.0, 2.8)
    sh.add_signal_pole(cx + vw + 4.5, cy + hw + 4.5, 0.0, -2.8)
    sh.add_signal_pole(cx + vw + 4.5, cy - hw - 4.5, -2.8, 0.0)
    sh.add_signal_pole(cx - vw - 4.5, cy + hw + 4.5, 2.8, 0.0)

    sh.add_dimension(cx - st - 38.0, cy - hw - 12.0, cx - st, cy - hw - 12.0, "45 m Symmetric Flare", offset_y=-3.2)
    sh.add_text(168.0, 44.0, "Symmetric 3-Lane Approaches/Dir\n(1L + 1T + 1TR, 45 m Flare)", size_pt=6.8, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    return sh


BUILDERS = {
    "F01": build_f01,
    "F02": build_f02,
    "F03": build_f03,
    "F04": build_f04,
    "F05": build_f05,
}


def generate_all_10_procad_drawings(out_dir, kpi_json_path, student_prefix="0662-DemoStudent"):
    # type: (Path, Path, str) -> Dict[str, object]
    out_dir = Path(out_dir)
    dxf_dir = out_dir / "01_CAD_DXF"
    png_dir = out_dir / "02_Images_300DPI"
    dxf_dir.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)

    kpi = json.loads(Path(kpi_json_path).read_text(encoding="utf-8"))
    per_fac = kpi["per_facility"]

    stats = []
    for fid in ("F01", "F02", "F03", "F04", "F05"):
        for stage in ("Before", "After"):
            row = per_fac[stage][fid]
            kpi_sub = "Delay {:.1f} s, LoS {}".format(float(row["avg_delay_s"]), row["los"])
            sheet = BUILDERS[fid](stage, kpi_sub)
            dxf_path = dxf_dir / "{}-{}-{}.dxf".format(student_prefix, fid, stage)
            png_path = png_dir / "{}-{}-{}.png".format(student_prefix, fid, stage)
            dxf_meta = sheet.export_dxf(dxf_path)
            sheet.export_png(png_path, dpi=300)
            stats.append({
                "facility": fid,
                "stage": stage,
                "dxf": str(dxf_path),
                "png": str(png_path),
                "dxf_bytes": dxf_path.stat().st_size,
                "png_bytes": png_path.stat().st_size,
                "entities": dxf_meta["total_entities"],
                "subtitle": sheet.subtitle,
            })

    # Write AutoCAD batch conversion script (pure ASCII)
    scr_lines = []
    for item in stats:
        dxf_name = Path(item["dxf"]).name
        dwg_name = dxf_name.replace(".dxf", ".dwg")
        scr_lines.append('_.OPEN "{}"'.format(dxf_name))
        scr_lines.append('_.SAVEAS 2018 "{}"'.format(dwg_name))
        scr_lines.append("_.CLOSE _N")
    (dxf_dir / "batch_dxf_to_dwg.scr").write_text("\n".join(scr_lines) + "\n", encoding="ascii")

    readme = (
        "0662-DemoStudent Week 3 Traffic Engineering CAD Drawings (ATSV v1.51 Pro-CAD)\n"
        "10 AutoCAD DXF files + 10 matching 300-DPI PNG images (F01-F05 Before & After).\n"
        "Unified vector geometry: rounded curb fillets, dashed lane markings, stop lines,\n"
        "zebra crosswalks, China RHT lane-use arrows, signal poles, dimensions, and A3 title block.\n"
    )
    (out_dir / "00_README.txt").write_text(readme, encoding="utf-8")

    # Quality gate check
    failures = []
    for item in stats:
        if item["entities"] < 80:
            failures.append("{}-{}: entities={} < 80".format(item["facility"], item["stage"], item["entities"]))
        if item["dxf_bytes"] < 6000:
            failures.append("{}-{}: dxf_bytes={} < 6000".format(item["facility"], item["stage"], item["dxf_bytes"]))
        if item["png_bytes"] < 80000:
            failures.append("{}-{}: png_bytes={} < 80000".format(item["facility"], item["stage"], item["png_bytes"]))

    return {
        "gate_status": "PROCAD_10_DRAWINGS_PASS" if not failures else "PROCAD_QUALITY_FAIL",
        "drawing_count": len(stats),
        "failures": failures,
        "items": stats,
    }


def repack_drawings_zip(drawings_root, out_zip):
    # type: (Path, Path) -> int
    drawings_root = Path(drawings_root)
    out_zip = Path(out_zip)
    count = 0
    with zipfile.ZipFile(str(out_zip), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(drawings_root.rglob("*")):
            if p.is_file():
                rel = "0662-DemoStudent-Drawings/" + p.relative_to(drawings_root).as_posix()
                zf.write(str(p), arcname=rel)
                count += 1
    return count
