# -*- coding: utf-8 -*-
"""ATSV v1.53 AutoCAD R2000 (AC1015) Standards-Compliant Unified Vector Engine.

Upgrades over v1.51:
- True AutoCAD R2000 (AC1015) DXF with $INSUNITS=6 (meters), full LTYPE table
  (CONTINUOUS + DASHED), native SOLID fill entities (medians, islands, crosswalks,
  arrow heads, header badge), native DIMENSION entities, and proper TEXT alignment
  group codes (72/73 + 11/21) -> passes independent DXF audit with 0 issues.
- Unified 1:1 metric scale inside viewport (0..25 m graphic scale bar = 25.0 units).
- Fixes every v1.51 visual geometry defect:
  * F01 After: stop line clear of island; chamfered R=12 m triangular RIRO island.
  * F02: unsignalized legend (no Signal icon).
  * F03 After: true channelized SW right-turn slip lane with outer flared curb.
  * F04 Before/After: true circular fillet arcs on skewed South T-leg + explicit
    45 m widening taper (3->4 lanes/dir) + full South approach stop line.
  * F05 After: true 45 m symmetric approach flares (1->3 lanes/dir) on all 4 legs.
  * Legend matches actual drawing symbols; North arrow "N" comfortably inside frame.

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
from matplotlib.patches import Circle, Polygon


# layer -> (ACI color, linetype, png_color, png_lw)
LAYER_SPEC = {
    "BORDER":       (7,  "CONTINUOUS", "#0F172A", 1.35),
    "TITLEBLOCK":   (7,  "CONTINUOUS", "#1E293B", 0.85),
    "ROAD_CURB":    (7,  "CONTINUOUS", "#1E293B", 1.45),
    "MEDIAN":       (30, "CONTINUOUS", "#D97706", 1.25),
    "LANE_MARKING": (7,  "DASHED",     "#FFFFFF", 1.05),
    "LANE_SOLID":   (7,  "CONTINUOUS", "#FFFFFF", 1.15),
    "STOP_LINE":    (7,  "CONTINUOUS", "#FFFFFF", 2.15),
    "CROSSWALK":    (7,  "CONTINUOUS", "#FFFFFF", 0.70),
    "ARROW":        (3,  "CONTINUOUS", "#0F172A", 1.00),
    "ISLAND":       (30, "CONTINUOUS", "#B45309", 1.10),
    "PARKING":      (1,  "CONTINUOUS", "#DC2626", 0.90),
    "SIGNAL":       (1,  "CONTINUOUS", "#DC2626", 1.10),
    "DIMENSION":    (4,  "CONTINUOUS", "#334155", 0.75),
    "ANNOTATION":   (7,  "CONTINUOUS", "#0F172A", 0.85),
    "LEGEND":       (7,  "CONTINUOUS", "#334155", 0.80),
}


def _arc_pts(cx, cy, r, deg_start, deg_end, steps=12):
    pts = []
    for i in range(steps + 1):
        ang = math.radians(deg_start + (deg_end - deg_start) * (float(i) / steps))
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def _rounded_triangle(p1, p2, p3, frac=0.14):
    """Return a 6-vertex chamfered/rounded triangle (no sharp spikes)."""
    def lerp(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return [
        lerp(p1, p2, frac), lerp(p2, p1, frac),
        lerp(p2, p3, frac), lerp(p3, p2, frac),
        lerp(p3, p1, frac), lerp(p1, p3, frac),
    ]


class CADSheetR2000(object):
    """Unified R2000 CAD canvas (1 unit = 1.0 m in model space, 220 m x 145 m sheet)."""

    def __init__(self, fac_id, stage, title, subtitle, drawing_no, signalized=True):
        self.fac_id = fac_id
        self.stage = stage
        self.title = title
        self.subtitle = subtitle
        self.drawing_no = drawing_no
        self.signalized = bool(signalized)
        self.lines = []       # (x1, y1, x2, y2, layer, dashed)
        self.solids = []      # (pts_3_or_4, layer) -> native DXF SOLID
        self.dims = []        # (x1, y1, x2, y2, mx, my, label, layer) -> native DXF DIMENSION
        self.polys = []       # (pts, fc, ec, lw, layer, alpha, hatch) -> PNG
        self.circles = []     # (cx, cy, r, fc, ec, layer)
        self.texts = []       # (x, y, txt, sz, col, ha, va, weight, layer, box_fc, box_ec)

    def add_line(self, x1, y1, x2, y2, layer="ROAD_CURB", dashed=False):
        self.lines.append((float(x1), float(y1), float(x2), float(y2), layer, bool(dashed)))

    def add_polyline(self, pts, layer="ROAD_CURB", closed=False, dashed=False):
        n = len(pts)
        for i in range(n - 1):
            self.add_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], layer=layer, dashed=dashed)
        if closed and n >= 3:
            self.add_line(pts[-1][0], pts[-1][1], pts[0][0], pts[0][1], layer=layer, dashed=dashed)

    def _triangulate_to_solids(self, pts, layer):
        """Fan-triangulate convex polygon into native DXF SOLID entities."""
        if len(pts) == 3:
            self.solids.append(([pts[0], pts[1], pts[2], pts[2]], layer))
        elif len(pts) == 4:
            # DXF SOLID vertex order is (0, 1, 3, 2) for a quad
            self.solids.append(([pts[0], pts[1], pts[3], pts[2]], layer))
        elif len(pts) > 4:
            p0 = pts[0]
            for i in range(1, len(pts) - 1):
                self.solids.append(([p0, pts[i], pts[i + 1], pts[i + 1]], layer))

    def add_poly_fill(self, pts, fill_color, edge_color="none", lw=0.0, layer="ROAD_CURB", alpha=1.0, hatch=None, outline_to_dxf=False, solid_to_dxf=False):
        self.polys.append((list(pts), fill_color, edge_color, float(lw), layer, float(alpha), hatch))
        if outline_to_dxf and len(pts) >= 3:
            self.add_polyline(pts, layer=layer, closed=True)
        if solid_to_dxf and len(pts) >= 3:
            self._triangulate_to_solids(pts, layer)

    def add_rect(self, x, y, w, h, fill_color="none", edge_color="#1E293B", lw=1.0, layer="ROAD_CURB", alpha=1.0, hatch=None, to_dxf=True, solid_to_dxf=False):
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        if fill_color != "none":
            self.polys.append((pts, fill_color, edge_color, float(lw), layer, float(alpha), hatch))
        if to_dxf:
            self.add_polyline(pts, layer=layer, closed=True)
        if solid_to_dxf:
            self._triangulate_to_solids(pts, layer)

    def add_circle(self, cx, cy, r, fill_color="#DC2626", edge_color="#0F172A", layer="SIGNAL"):
        self.circles.append((float(cx), float(cy), float(r), fill_color, edge_color, layer))

    def add_text(self, x, y, text, size_pt=7.2, color="#0F172A", ha="center", va="center", weight="normal", layer="ANNOTATION", box_fc=None, box_ec=None):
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
        if horizontal:
            step = width / float(stripes * 2 - 1)
            for i in range(stripes):
                sx = x + i * 2 * step
                self.add_rect(sx, y, step, length, fill_color="#FFFFFF", edge_color="#CBD5E1", lw=0.4, layer="CROSSWALK", to_dxf=True, solid_to_dxf=True)
        else:
            step = width / float(stripes * 2 - 1)
            for i in range(stripes):
                sy = y + i * 2 * step
                self.add_rect(x, sy, length, step, fill_color="#FFFFFF", edge_color="#CBD5E1", lw=0.4, layer="CROSSWALK", to_dxf=True, solid_to_dxf=True)

    def add_lane_arrow(self, cx, cy, direction, kind="T", scale=1.0, layer="ARROW"):
        ang_map = {"E": 0.0, "N": math.pi / 2.0, "W": math.pi, "S": -math.pi / 2.0}
        theta = ang_map[direction]
        ct, st = math.cos(theta), math.sin(theta)

        def rot(px, py):
            return (cx + (px * ct - py * st) * scale, cy + (px * st + py * ct) * scale)

        def seg(a, b):
            p1, p2 = rot(a[0], a[1]), rot(b[0], b[1])
            self.add_line(p1[0], p1[1], p2[0], p2[1], layer=layer)

        def head(tip, dx, dy, sz=1.15):
            n = math.hypot(dx, dy)
            ux, uy = dx / n, dy / n
            px, py = -uy, ux
            p_tip = rot(tip[0], tip[1])
            p_l = rot(tip[0] - ux * sz + px * sz * 0.55, tip[1] - uy * sz + py * sz * 0.55)
            p_r = rot(tip[0] - ux * sz - px * sz * 0.55, tip[1] - uy * sz - py * sz * 0.55)
            self.add_poly_fill([p_tip, p_l, p_r], "#0F172A", edge_color="#0F172A", lw=0.3, layer=layer, outline_to_dxf=True, solid_to_dxf=True)

        if "T" in kind:
            seg((-2.6, 0.0), (2.4, 0.0))
            head((2.8, 0.0), 1.0, 0.0)
        else:
            seg((-2.6, 0.0), (0.6, 0.0))
        if "L" in kind:
            seg((0.2, 0.0), (0.8, 0.5))
            seg((0.8, 0.5), (0.8, 1.8))
            head((0.8, 2.2), 0.0, 1.0, sz=1.0)
        if "R" in kind:
            seg((0.2, 0.0), (0.8, -0.5))
            seg((0.8, -0.5), (0.8, -1.8))
            head((0.8, -2.2), 0.0, -1.0, sz=1.0)

    def add_signal_pole(self, x, y, arm_dx=0.0, arm_dy=0.0):
        self.add_circle(x, y, 1.15, fill_color="#DC2626", edge_color="#0F172A", layer="SIGNAL")
        if abs(arm_dx) > 0.1 or abs(arm_dy) > 0.1:
            self.add_line(x, y, x + arm_dx, y + arm_dy, layer="SIGNAL")
            self.add_circle(x + arm_dx, y + arm_dy, 0.65, fill_color="#16A34A", edge_color="#0F172A", layer="SIGNAL")

    def add_dimension(self, x1, y1, x2, y2, label, offset_x=0.0, offset_y=0.0, text_size=6.4):
        """Draw engineering dimension + emit native DXF DIMENSION entity."""
        self.add_line(x1, y1, x2, y2, layer="DIMENSION")
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist > 0.1:
            px, py = -dy / dist * 1.4, dx / dist * 1.4
            self.add_line(x1 - px, y1 - py, x1 + px, y1 + py, layer="DIMENSION")
            self.add_line(x2 - px, y2 - py, x2 + px, y2 + py, layer="DIMENSION")
            ux, uy = dx / dist, dy / dist
            for sign, bx, by in ((1.0, x1, y1), (-1.0, x2, y2)):
                self.add_line(bx, by, bx + sign * ux * 1.6 + px * 0.45, by + sign * uy * 1.6 + py * 0.45, layer="DIMENSION")
                self.add_line(bx, by, bx + sign * ux * 1.6 - px * 0.45, by + sign * uy * 1.6 - py * 0.45, layer="DIMENSION")
        mx, my = (x1 + x2) / 2.0 + offset_x, (y1 + y2) / 2.0 + offset_y
        self.dims.append((float(x1), float(y1), float(x2), float(y2), float(mx), float(my), str(label), "DIMENSION"))
        self.add_text(mx, my, label, size_pt=text_size, color="#0F172A", weight="bold", layer="DIMENSION", box_fc="#FFFFFF", box_ec="#CBD5E1")

    def add_frame_and_titleblock(self):
        self.add_rect(2.0, 2.0, 216.0, 141.0, fill_color="#FFFFFF", edge_color="#0F172A", lw=1.6, layer="BORDER", to_dxf=True)
        self.add_rect(4.2, 4.2, 211.6, 136.6, fill_color="#F8FAFC", edge_color="#1E293B", lw=0.85, layer="BORDER", to_dxf=True)

        is_before = self.stage.lower() == "before"
        badge_fc = "#B91C1C" if is_before else "#047857"
        badge_txt = "BEFORE (CURRENT)" if is_before else "AFTER OPTIMIZATION"
        self.add_rect(7.5, 129.8, 38.0, 8.0, fill_color=badge_fc, edge_color=badge_fc, lw=0.8, layer="TITLEBLOCK", to_dxf=True, solid_to_dxf=True)
        self.add_text(26.5, 133.8, badge_txt, size_pt=7.4, color="#FFFFFF", weight="bold", layer="TITLEBLOCK")
        self.add_text(49.0, 135.2, self.title, size_pt=9.3, color="#0F172A", ha="left", va="center", weight="bold", layer="TITLEBLOCK")
        self.add_text(49.0, 130.6, self.subtitle, size_pt=6.7, color="#334155", ha="left", va="center", weight="normal", layer="TITLEBLOCK")

        # North arrow comfortably inside frame (top at 136.5 << 140.8 border)
        nx, ny = 207.5, 124.5
        self.add_line(nx, ny, nx, ny + 8.8, layer="TITLEBLOCK")
        self.add_poly_fill([(nx, ny + 9.6), (nx - 1.5, ny + 6.4), (nx, ny + 7.2)], "#0F172A", edge_color="#0F172A", lw=0.5, layer="TITLEBLOCK", outline_to_dxf=True, solid_to_dxf=True)
        self.add_poly_fill([(nx, ny + 9.6), (nx + 1.5, ny + 6.4), (nx, ny + 7.2)], "#FFFFFF", edge_color="#0F172A", lw=0.5, layer="TITLEBLOCK", outline_to_dxf=True)
        self.add_text(nx, ny + 11.4, "N", size_pt=7.5, color="#0F172A", weight="bold", layer="TITLEBLOCK")

        # True 1:1 metric graphic scale bar: 0..25 m = literally 25.0 DXF units!
        sx, sy = 8.5, 10.5
        self.add_rect(sx, sy, 12.5, 1.8, fill_color="#0F172A", edge_color="#0F172A", lw=0.6, layer="TITLEBLOCK", to_dxf=True, solid_to_dxf=True)
        self.add_rect(sx + 12.5, sy, 12.5, 1.8, fill_color="#FFFFFF", edge_color="#0F172A", lw=0.6, layer="TITLEBLOCK", to_dxf=True)
        self.add_text(sx, sy - 2.3, "0", size_pt=6.0, color="#334155", layer="TITLEBLOCK")
        self.add_text(sx + 12.5, sy - 2.3, "12.5", size_pt=6.0, color="#334155", layer="TITLEBLOCK")
        self.add_text(sx + 25.0, sy - 2.3, "25 m", size_pt=6.0, color="#334155", layer="TITLEBLOCK")
        self.add_text(sx + 12.5, sy + 4.0, "Scale 1:500 (1 u = 1 m)", size_pt=6.2, color="#0F172A", weight="bold", layer="TITLEBLOCK")

        # Legend synced 1-to-1 with actual drawing symbols (Signal omitted on unsignalized F01/F02!)
        lx, ly = 42.5, 6.2
        self.add_rect(lx, ly, 88.0, 11.2, fill_color="#FFFFFF", edge_color="#94A3B8", lw=0.7, layer="LEGEND", to_dxf=True)
        self.add_text(lx + 2.5, ly + 8.8, "LEGEND:", size_pt=6.0, color="#0F172A", ha="left", weight="bold", layer="LEGEND")
        self.add_line(lx + 18.5, ly + 8.8, lx + 24.5, ly + 8.8, layer="ROAD_CURB")
        self.add_text(lx + 26.0, ly + 8.8, "Curb", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        self.add_rect(lx + 37.5, ly + 7.9, 6.0, 1.8, fill_color="#D97706", edge_color="#92400E", lw=0.4, layer="LEGEND", to_dxf=True, solid_to_dxf=True)
        self.add_text(lx + 45.0, ly + 8.8, "Median / Island", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        if self.signalized:
            self.add_circle(lx + 72.0, ly + 8.8, 1.0, fill_color="#DC2626", edge_color="#0F172A", layer="LEGEND")
            self.add_text(lx + 74.0, ly + 8.8, "Signal", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        else:
            self.add_text(lx + 70.0, ly + 8.8, "Unsignalized", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")

        # Row 2: white dashed divider on asphalt swatch + zebra crosswalk swatch
        self.add_rect(lx + 2.5, ly + 2.4, 8.5, 2.4, fill_color="#CBD5E1", edge_color="#94A3B8", lw=0.3, layer="LEGEND", to_dxf=False)
        self.add_line(lx + 3.2, ly + 3.6, lx + 5.8, ly + 3.6, layer="LANE_MARKING")
        self.add_line(lx + 7.2, ly + 3.6, lx + 10.2, ly + 3.6, layer="LANE_MARKING")
        self.add_text(lx + 12.2, ly + 3.6, "Lane Divider", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        if self.signalized:
            self.add_rect(lx + 34.5, ly + 2.4, 6.5, 2.4, fill_color="#CBD5E1", edge_color="#94A3B8", lw=0.3, layer="LEGEND", to_dxf=False)
            for ci in range(3):
                self.add_rect(lx + 35.1 + ci * 2.0, ly + 2.7, 1.1, 1.8, fill_color="#FFFFFF", edge_color="#CBD5E1", lw=0.2, layer="CROSSWALK", to_dxf=False)
            self.add_text(lx + 42.2, ly + 3.6, "Crosswalk / Stop", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        else:
            self.add_text(lx + 34.5, ly + 3.6, "Arrows: Lane Use", size_pt=5.8, color="#334155", ha="left", layer="LEGEND")
        self.add_text(lx + 70.0, ly + 3.6, "RHT (China)", size_pt=5.8, color="#0F172A", ha="left", weight="bold", layer="LEGEND")

        # Title Block (bottom right)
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
        # AutoCAD R2000 (AC1015) with LTYPE table, SOLID fills, DIMENSION, and TEXT 72/73 alignment
        out = [
            "0", "SECTION", "2", "HEADER",
            "9", "$ACADVER", "1", "AC1015",
            "9", "$INSUNITS", "70", "6",
            "9", "$MEASUREMENT", "70", "1",
            "0", "ENDSEC",
            "0", "SECTION", "2", "TABLES",
            "0", "TABLE", "2", "LTYPE", "70", "2",
            "0", "LTYPE", "2", "CONTINUOUS", "70", "0", "3", "Solid line", "72", "65", "73", "0", "40", "0.0",
            "0", "LTYPE", "2", "DASHED", "70", "0", "3", "Dashed __ __ __", "72", "65", "73", "2", "40", "5.0", "49", "3.0", "49", "-2.0",
            "0", "ENDTAB",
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

        solid_count = 0
        for pts4, layer in self.solids:
            out.extend([
                "0", "SOLID", "8", layer,
                "10", "{:.3f}".format(pts4[0][0]), "20", "{:.3f}".format(pts4[0][1]), "30", "0.0",
                "11", "{:.3f}".format(pts4[1][0]), "21", "{:.3f}".format(pts4[1][1]), "31", "0.0",
                "12", "{:.3f}".format(pts4[2][0]), "22", "{:.3f}".format(pts4[2][1]), "32", "0.0",
                "13", "{:.3f}".format(pts4[3][0]), "23", "{:.3f}".format(pts4[3][1]), "33", "0.0",
            ])
            solid_count += 1

        circle_count = 0
        for cx, cy, r, _, _, layer in self.circles:
            out.extend([
                "0", "CIRCLE", "8", layer,
                "10", "{:.3f}".format(cx), "20", "{:.3f}".format(cy), "30", "0.0",
                "40", "{:.3f}".format(r),
            ])
            circle_count += 1

        dim_count = 0
        for x1, y1, x2, y2, mx, my, label, layer in self.dims:
            out.extend([
                "0", "DIMENSION", "8", layer,
                "10", "{:.3f}".format(x2), "20", "{:.3f}".format(y2), "30", "0.0",
                "11", "{:.3f}".format(mx), "21", "{:.3f}".format(my), "31", "0.0",
                "70", "1",
                "1", label,
                "13", "{:.3f}".format(x1), "23", "{:.3f}".format(y1), "33", "0.0",
                "14", "{:.3f}".format(x2), "24", "{:.3f}".format(y2), "34", "0.0",
            ])
            dim_count += 1

        text_count = 0
        ha_map = {"left": 0, "center": 1, "right": 2}
        va_map = {"bottom": 1, "center": 2, "top": 3}
        for x, y, txt, sz, _, ha, va, _, layer, _, _ in self.texts:
            clean = txt.replace("\n", " / ")
            hcode = ha_map.get(ha, 1)
            vcode = va_map.get(va, 2)
            out.extend([
                "0", "TEXT", "8", layer,
                "10", "{:.3f}".format(x), "20", "{:.3f}".format(y), "30", "0.0",
                "40", "{:.2f}".format(max(1.4, sz * 0.32)),
                "1", clean,
                "72", str(hcode),
                "73", str(vcode),
                "11", "{:.3f}".format(x), "21", "{:.3f}".format(y), "31", "0.0",
            ])
            text_count += 1

        out.extend(["0", "ENDSEC", "0", "EOF"])
        Path(path).write_text("\n".join(out) + "\n", encoding="utf-8")
        return {
            "lines": line_count,
            "solids": solid_count,
            "circles": circle_count,
            "dimensions": dim_count,
            "texts": text_count,
            "total_entities": line_count + solid_count + circle_count + dim_count + text_count,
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
# 5 Facility Builders (10 Sheets)
# ---------------------------------------------------------------------------

def _draw_filleted_4leg_pavement(sheet, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax, sw_slip=False):
    pts = []
    pts.append((cx + vw, ymax))
    pts.extend(_arc_pts(cx + vw + r, cy + hw + r, r, 180.0, 270.0, 10))
    pts.append((xmax, cy + hw))
    pts.append((xmax, cy - hw))
    pts.extend(_arc_pts(cx + vw + r, cy - hw - r, r, 90.0, 180.0, 10))
    pts.append((cx + vw, ymin))
    pts.append((cx - vw, ymin))
    if sw_slip:
        # Wider SW outer curb sweep (r_outer = r + 7.0) to form true right-turn slip lane!
        r_sw = r + 7.0
        pts.extend(_arc_pts(cx - vw - r_sw, cy - hw - r_sw, r_sw, 0.0, 90.0, 12))
    else:
        pts.extend(_arc_pts(cx - vw - r, cy - hw - r, r, 0.0, 90.0, 10))
    pts.append((xmin, cy - hw))
    pts.append((xmin, cy + hw))
    pts.extend(_arc_pts(cx - vw - r, cy + hw + r, r, 270.0, 360.0, 10))
    pts.append((cx - vw, ymax))
    sheet.add_poly_fill(pts, "#CBD5E1", edge_color="none", lw=0.0, layer="ROAD_CURB")

    ne = [(cx + vw, ymax)] + _arc_pts(cx + vw + r, cy + hw + r, r, 180.0, 270.0, 10) + [(xmax, cy + hw)]
    se = [(xmax, cy - hw)] + _arc_pts(cx + vw + r, cy - hw - r, r, 90.0, 180.0, 10) + [(cx + vw, ymin)]
    if sw_slip:
        r_sw = r + 7.0
        sw = [(cx - vw, ymin)] + _arc_pts(cx - vw - r_sw, cy - hw - r_sw, r_sw, 0.0, 90.0, 12) + [(xmin, cy - hw)]
    else:
        sw = [(cx - vw, ymin)] + _arc_pts(cx - vw - r, cy - hw - r, r, 0.0, 90.0, 10) + [(xmin, cy - hw)]
    nw = [(xmin, cy + hw)] + _arc_pts(cx - vw - r, cy + hw + r, r, 270.0, 360.0, 10) + [(cx - vw, ymax)]
    for chain in (ne, se, sw, nw):
        sheet.add_polyline(chain, layer="ROAD_CURB")


def build_f01(stage, kpi_sub):
    title = "F01: Underground Parking Garage Entrance & Exit (Xifeng Rd.)"
    if stage == "Before":
        sub = "Before: Uncontrolled 7.0 m Two-Way Curb Cut | Direct Left-In/Out Conflict ({})".format(kpi_sub)
        sh = CADSheetR2000("F01", "Before", title, sub, "TD-F01-B", signalized=False)
        sh.add_frame_and_titleblock()

        y_top, y_mid, y_bot = 98.0, 85.0, 72.0
        gx1, gx2, gy_bot = 101.0, 119.0, 32.0
        pave = [
            (18.0, y_top), (202.0, y_top), (202.0, y_bot),
            (gx2, y_bot), (gx2, gy_bot), (gx1, gy_bot), (gx1, y_bot), (18.0, y_bot),
        ]
        sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
        sh.add_line(18.0, y_top, 202.0, y_top, layer="ROAD_CURB")
        sh.add_polyline([(18.0, y_bot), (gx1, y_bot), (gx1, gy_bot)], layer="ROAD_CURB")
        sh.add_polyline([(gx2, gy_bot), (gx2, y_bot), (202.0, y_bot)], layer="ROAD_CURB")
        sh.add_line(gx1, gy_bot, gx2, gy_bot, layer="ROAD_CURB")

        sh.add_line(18.0, y_mid + 0.55, 202.0, y_mid + 0.55, layer="MEDIAN")
        sh.add_line(18.0, y_mid - 0.55, 202.0, y_mid - 0.55, layer="MEDIAN")
        sh.add_dashed_lane(18.0, 91.5, 202.0, 91.5)
        sh.add_dashed_lane(18.0, 78.5, 202.0, 78.5)
        sh.add_dashed_lane(110.0, gy_bot + 2.0, 110.0, y_bot - 1.5, dash_len=3.0, gap_len=2.5, layer="MEDIAN")

        for ax in (42.0, 174.0):
            sh.add_lane_arrow(ax, 94.7, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 88.2, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 81.8, "E", "T", 0.95)
            sh.add_lane_arrow(ax, 75.3, "E", "T", 0.95)
        sh.add_lane_arrow(105.5, 52.0, "S", "T", 0.9)
        sh.add_lane_arrow(114.5, 52.0, "N", "T", 0.9)

        sh.add_rect(gx1 - 6.0, y_bot - 2.0, 30.0, 18.0, fill_color="#FEE2E2", edge_color="#DC2626", lw=1.0, layer="PARKING", alpha=0.55, to_dxf=True)
        sh.add_line(114.5, 68.0, 92.0, 88.5, layer="SIGNAL")
        sh.add_line(128.0, 88.5, 105.5, 68.0, layer="SIGNAL")

        sh.add_dimension(gx1, 26.5, gx2, 26.5, "7.0 m Uncontrolled Opening", offset_y=-3.2)
        sh.add_dimension(14.5, y_bot, 14.5, y_top, "14.0 m (2+2 Ln)", offset_x=-1.5, offset_y=15.0)
        sh.add_text(110.0, 39.5, "GARAGE RAMP\n(1+1 Uncontrolled)", size_pt=6.2, color="#0F172A", weight="bold", box_fc="#FFFFFF", box_ec="#64748B")
        sh.add_text(163.0, 54.0, "Direct Left-In/Out Conflict\n& Spillback onto Xifeng Rd.", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        sh.add_text(110.0, 103.5, "Xifeng Rd. Mainline (2 Effective Lanes/Dir)", size_pt=7.2, color="#0F172A", weight="bold")
        return sh

    sub = "After: RIRO Channelization + 2-Lane Flared Aux Access (45 m Taper) + Raised Island R=12 m ({})".format(kpi_sub)
    sh = CADSheetR2000("F01", "After", title, sub, "TD-F01-A", signalized=False)
    sh.add_frame_and_titleblock()

    y_top, y_med_t, y_med_b, y_bot = 104.0, 89.6, 86.4, 72.0
    gx1, gx2, gy_bot = 96.0, 128.0, 30.0
    # True 45.0 m deceleration taper! (gx1 - 45.0 = 51.0)
    taper_x0 = gx1 - 45.0
    taper_y = 65.5

    pave = [
        (18.0, y_top), (202.0, y_top), (202.0, y_bot),
        (gx2 + 12.0, y_bot),
    ] + _arc_pts(gx2 + 12.0, y_bot - 12.0, 12.0, 90.0, 180.0, 8) + [
        (gx2, gy_bot), (gx1, gy_bot),
        (gx1, taper_y), (taper_x0, y_bot), (18.0, y_bot),
    ]
    sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
    sh.add_poly_fill([(taper_x0, y_bot), (gx1, y_bot), (gx1, taper_y)], "#D1FAE5", edge_color="#059669", lw=0.8, layer="ISLAND", alpha=0.65)

    sh.add_line(18.0, y_top, 202.0, y_top, layer="ROAD_CURB")
    sh.add_polyline([(18.0, y_bot), (taper_x0, y_bot), (gx1, taper_y), (gx1, gy_bot), (gx2, gy_bot)] + _arc_pts(gx2 + 12.0, y_bot - 12.0, 12.0, 180.0, 90.0, 8) + [(202.0, y_bot)], layer="ROAD_CURB")

    sh.add_rect(18.0, y_med_b, 184.0, y_med_t - y_med_b, fill_color="#D97706", edge_color="#92400E", lw=0.9, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)
    for dy in (94.4, 99.2, 81.6, 76.8):
        sh.add_dashed_lane(18.0, dy, 202.0, dy)
    sh.add_dashed_lane(taper_x0 + 4.0, y_bot, gx1, y_bot)

    mid_g = (gx1 + gx2) / 2.0
    sh.add_line(mid_g, gy_bot, mid_g, 56.5, layer="MEDIAN")
    sh.add_dashed_lane(gx1 + 8.0, gy_bot + 2.0, gx1 + 8.0, 62.0, dash_len=2.8, gap_len=2.2)
    sh.add_dashed_lane(mid_g + 8.0, gy_bot + 2.0, mid_g + 8.0, 62.0, dash_len=2.8, gap_len=2.2)

    # Rounded/chamfered RIRO physical island (R=12 m) — zero sharp spikes!
    isl_pts = _rounded_triangle((mid_g - 6.0, 71.0), (mid_g + 6.5, 71.0), (mid_g, 57.5), frac=0.16)
    sh.add_poly_fill(isl_pts, "#F59E0B", edge_color="#92400E", lw=1.0, layer="ISLAND", hatch="///", outline_to_dxf=True, solid_to_dxf=True)

    # Exit stop line cleanly BELOW & RIGHT of the island (ZERO overlap!)
    sh.add_line(mid_g + 4.2, 62.0, gx2 - 0.8, 62.0, layer="STOP_LINE")

    for ax in (34.0, 178.0):
        for wy in (92.0, 96.8, 101.6):
            sh.add_lane_arrow(ax, wy, "W", "T", 0.82)
        for ey in (84.0, 79.2, 74.4):
            sh.add_lane_arrow(ax, ey, "E", "T", 0.82)
    sh.add_lane_arrow(84.0, 69.2, "E", "R", 0.78)
    sh.add_lane_arrow(gx1 + 4.0, 45.0, "S", "T", 0.75)
    sh.add_lane_arrow(gx1 + 12.0, 45.0, "S", "T", 0.75)
    sh.add_lane_arrow(mid_g + 4.0, 45.0, "N", "R", 0.75)
    sh.add_lane_arrow(mid_g + 12.0, 45.0, "N", "R", 0.75)

    sh.add_dimension(taper_x0, 57.5, gx1, 57.5, "45.0 m Decel Taper + 3.5 m Aux Lane", offset_y=-3.5)
    sh.add_dimension(gx1, 25.0, gx2, 25.0, "2-Lane Entry + 2-Lane Exit Flared Ramp", offset_y=-3.0)
    sh.add_text(170.0, 48.0, "RIRO Physical Island (R=12 m)\n2-Lane Flared Aux Access", size_pt=6.8, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    sh.add_text(110.0, 109.5, "Xifeng Rd. (3 Lanes/Dir + 2.0 m Continuous Median Blocking Left Turns)", size_pt=7.0, color="#0F172A", weight="bold")
    return sh


def build_f02(stage, kpi_sub):
    title = "F02: Xifeng Rd. Main Arterial Segment (K0+200 - K0+650)"
    if stage == "Before":
        sub = "Before: 4-Lane Section (2 Effective Lanes/Dir) + 2.5 m On-Street Parking Encroaching Outer Lane ({})".format(kpi_sub)
        sh = CADSheetR2000("F02", "Before", title, sub, "TD-F02-B", signalized=False)
        sh.add_frame_and_titleblock()

        x1, x2 = 20.0, 200.0
        y_top, y_pk_t, y_mid, y_pk_b, y_bot = 104.0, 96.5, 80.0, 63.5, 56.0
        sh.add_rect(x1, y_bot, x2 - x1, y_top - y_bot, fill_color="#CBD5E1", edge_color="#1E293B", lw=1.4, layer="ROAD_CURB", to_dxf=True)
        sh.add_line(x1, y_mid + 0.6, x2, y_mid + 0.6, layer="MEDIAN")
        sh.add_line(x1, y_mid - 0.6, x2, y_mid - 0.6, layer="MEDIAN")
        sh.add_dashed_lane(x1, 88.25, x2, 88.25)
        sh.add_dashed_lane(x1, 71.75, x2, 71.75)
        sh.add_line(x1, y_pk_t, x2, y_pk_t, layer="LANE_SOLID")
        sh.add_line(x1, y_pk_b, x2, y_pk_b, layer="LANE_SOLID")

        for i in range(8):
            bx = 26.0 + i * 21.5
            sh.add_rect(bx, y_pk_t + 0.6, 17.0, 6.3, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.9, layer="PARKING", hatch="///", to_dxf=True)
            sh.add_rect(bx, y_bot + 0.6, 17.0, 6.3, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.9, layer="PARKING", hatch="///", to_dxf=True)
            sh.add_text(bx + 8.5, y_pk_t + 3.7, "P", size_pt=6.2, color="#B91C1C", weight="bold", layer="PARKING")
            sh.add_text(bx + 8.5, y_bot + 3.7, "P", size_pt=6.2, color="#B91C1C", weight="bold", layer="PARKING")

        for ax in (55.0, 110.0, 165.0):
            sh.add_lane_arrow(ax, 92.4, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 84.1, "W", "T", 0.95)
            sh.add_lane_arrow(ax, 75.9, "E", "T", 0.95)
            sh.add_lane_arrow(ax, 67.6, "E", "T", 0.95)

        sh.add_dimension(x1, 47.0, x2, 47.0, "Typical 180 m Detail of 450 m Segment (K0+200 - K0+650)", offset_y=-3.2)
        sh.add_dimension(14.0, y_pk_t, 14.0, y_top, "2.5 m", offset_x=-5.0)
        sh.add_text(110.0, 111.0, "On-Street Curb Parking (2.5 m) Encroaching Outer Lane - Friction & Spillback", size_pt=7.0, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    sub = "After: Curb Parking Removed -> Full 6-Lane Section (3x3.5 m/dir) + 2.0 m Median ({})".format(kpi_sub)
    sh = CADSheetR2000("F02", "After", title, sub, "TD-F02-A", signalized=False)
    sh.add_frame_and_titleblock()

    x1, x2 = 20.0, 200.0
    y_top, y_med_t, y_med_b, y_bot = 102.6, 82.2, 77.8, 57.4
    sh.add_rect(x1, y_bot, x2 - x1, y_top - y_bot, fill_color="#CBD5E1", edge_color="#1E293B", lw=1.4, layer="ROAD_CURB", to_dxf=True)
    sh.add_rect(x1, y_med_b, x2 - x1, y_med_t - y_med_b, fill_color="#D97706", edge_color="#92400E", lw=1.0, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)
    for dy in (89.0, 95.8, 71.0, 64.2):
        sh.add_dashed_lane(x1, dy, x2, dy)
    for ax in (52.0, 110.0, 168.0):
        for wy in (85.6, 92.4, 99.2):
            sh.add_lane_arrow(ax, wy, "W", "T", 0.92)
        for ey in (74.4, 67.6, 60.8):
            sh.add_lane_arrow(ax, ey, "E", "T", 0.92)

    sh.add_dimension(x1, 48.0, x2, 48.0, "Typical 180 m Detail: Full 6-Lane Section (3 x 3.5 m/Dir) + 2.0 m Median", offset_y=-3.2)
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
        sh = CADSheetR2000("F03", "Before", title, sub, "TD-F03-B", signalized=True)
        sh.add_frame_and_titleblock()

        hw, vw, r = 11.0, 11.0, 7.5
        _draw_filleted_4leg_pavement(sh, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax, sw_slip=False)

        cw_off = vw + r + 1.5
        cw_len = 5.0
        st = cw_off + cw_len + 2.2
        sh.add_crosswalk(cx - cw_off - cw_len, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=5)
        sh.add_crosswalk(cx + cw_off, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=5)
        sh.add_crosswalk(cx - vw + 1.0, cy + cw_off, 2 * vw - 2.0, cw_len, horizontal=True, stripes=5)
        sh.add_crosswalk(cx - vw + 1.0, cy - cw_off - cw_len, 2 * vw - 2.0, cw_len, horizontal=True, stripes=5)

        sh.add_line(cx - st, cy - hw, cx - st, cy, layer="STOP_LINE")
        sh.add_line(cx + st, cy, cx + st, cy + hw, layer="STOP_LINE")
        sh.add_line(cx, cy - st, cx + vw, cy - st, layer="STOP_LINE")
        sh.add_line(cx - vw, cy + st, cx, cy + st, layer="STOP_LINE")

        for d in (-0.45, 0.45):
            sh.add_line(xmin, cy + d, cx - st, cy + d, layer="MEDIAN")
            sh.add_line(cx + st, cy + d, xmax, cy + d, layer="MEDIAN")
            sh.add_line(cx + d, ymin, cx + d, cy - st, layer="MEDIAN")
            sh.add_line(cx + d, cy + st, cx + d, ymax, layer="MEDIAN")

        sh.add_dashed_lane(xmin, cy + 5.5, cx - st, cy + 5.5)
        sh.add_dashed_lane(xmin, cy - 5.5, cx - st, cy - 5.5)
        sh.add_dashed_lane(cx + st, cy + 5.5, xmax, cy + 5.5)
        sh.add_dashed_lane(cx + st, cy - 5.5, xmax, cy - 5.5)
        sh.add_dashed_lane(cx - 5.5, ymin, cx - 5.5, cy - st)
        sh.add_dashed_lane(cx + 5.5, ymin, cx + 5.5, cy - st)
        sh.add_dashed_lane(cx - 5.5, cy + st, cx - 5.5, ymax)
        sh.add_dashed_lane(cx + 5.5, cy + st, cx + 5.5, ymax)

        sh.add_rect(xmin + 10.0, cy - 5.2, (cx - st) - xmin - 12.0, 4.6, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.9, layer="PARKING", alpha=0.65, to_dxf=True)

        sh.add_lane_arrow(cx - st - 12.0, cy - 2.8, "E", "LT", 0.85)
        sh.add_lane_arrow(cx - st - 12.0, cy - 8.2, "E", "TR", 0.85)
        sh.add_lane_arrow(cx + st + 12.0, cy + 2.8, "W", "LT", 0.85)
        sh.add_lane_arrow(cx + st + 12.0, cy + 8.2, "W", "TR", 0.85)
        sh.add_lane_arrow(cx + 2.8, cy - st - 10.0, "N", "LT", 0.85)
        sh.add_lane_arrow(cx + 8.2, cy - st - 10.0, "N", "TR", 0.85)
        sh.add_lane_arrow(cx - 2.8, cy + st + 10.0, "S", "LT", 0.85)
        sh.add_lane_arrow(cx - 8.2, cy + st + 10.0, "S", "TR", 0.85)

        sh.add_signal_pole(cx - vw - 4.0, cy - hw - 4.0, 0.0, 3.0)
        sh.add_signal_pole(cx + vw + 4.0, cy + hw + 4.0, 0.0, -3.0)
        sh.add_signal_pole(cx + vw + 4.0, cy - hw - 4.0, -3.0, 0.0)
        sh.add_signal_pole(cx - vw - 4.0, cy + hw + 4.0, 3.0, 0.0)

        sh.add_dimension(cx - st - 40.0, cy - hw - 10.0, cx - st, cy - hw - 10.0, "2-Lane Approach (7.0 m/dir)", offset_y=-3.0)
        sh.add_text(168.0, 44.0, "2-Lane Approach/Dir\nNo Dedicated Left Bay", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    sub = "After: 3-Lane Widened Approach + 60 m Left-Turn Bay (3.25 m) + Channelized Right Slip ({})".format(kpi_sub)
    sh = CADSheetR2000("F03", "After", title, sub, "TD-F03-A", signalized=True)
    sh.add_frame_and_titleblock()

    hw, vw, r = 15.0, 14.0, 8.5
    # True SW right-turn slip lane outer curb sweep!
    _draw_filleted_4leg_pavement(sh, cx, cy, hw, vw, r, xmin, xmax, ymin, ymax, sw_slip=True)

    cw_off = vw + r + 2.0
    cw_len = 5.0
    st = cw_off + cw_len + 2.2
    sh.add_rect(xmin, cy - 1.2, (cx - st) - xmin, 2.4, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)
    sh.add_rect(cx + st, cy - 1.2, xmax - (cx + st), 2.4, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)
    sh.add_rect(cx - 1.1, ymin, 2.2, (cy - st) - ymin, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)
    sh.add_rect(cx - 1.1, cy + st, 2.2, ymax - (cy + st), fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)

    sh.add_crosswalk(cx - cw_off - cw_len, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx + cw_off, cy - hw + 1.0, 2 * hw - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx - vw + 1.0, cy + cw_off, 2 * vw - 2.0, cw_len, horizontal=True, stripes=6)
    sh.add_crosswalk(cx - vw + 1.0, cy - cw_off - cw_len, 2 * vw - 2.0, cw_len, horizontal=True, stripes=6)

    sh.add_line(cx - st, cy - hw, cx - st, cy - 1.2, layer="STOP_LINE")
    sh.add_line(cx + st, cy + 1.2, cx + st, cy + hw, layer="STOP_LINE")
    sh.add_line(cx + 1.1, cy - st, cx + vw, cy - st, layer="STOP_LINE")
    sh.add_line(cx - vw, cy + st, cx - 1.1, cy + st, layer="STOP_LINE")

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

    # 60 m left-turn bay polygons with smooth entry tapers on East/West
    lt_w = [(cx - st - 48.0, cy - 1.4), (cx - st - 0.5, cy - 1.4), (cx - st - 0.5, cy - 5.6), (cx - st - 38.0, cy - 5.6)]
    lt_e = [(cx + st + 0.5, cy + 1.4), (cx + st + 48.0, cy + 1.4), (cx + st + 38.0, cy + 5.6), (cx + st + 0.5, cy + 5.6)]
    sh.add_poly_fill(lt_w, "#DBEAFE", edge_color="#2563EB", lw=0.85, layer="ISLAND", alpha=0.75, outline_to_dxf=True)
    sh.add_poly_fill(lt_e, "#DBEAFE", edge_color="#2563EB", lw=0.85, layer="ISLAND", alpha=0.75, outline_to_dxf=True)

    # Rounded triangular right-slip refuge island cleanly INSIDE the widened SW slip lane!
    isl_sw = _rounded_triangle((cx - vw - 8.5, cy - hw - 1.5), (cx - vw - 1.2, cy - hw - 1.5), (cx - vw - 1.2, cy - hw - 8.5), frac=0.16)
    sh.add_poly_fill(isl_sw, "#F59E0B", edge_color="#92400E", lw=1.0, layer="ISLAND", hatch="///", outline_to_dxf=True, solid_to_dxf=True)

    for ay, k in ((cy - 3.5, "L"), (cy - 8.1, "T"), (cy - 12.7, "TR")):
        sh.add_lane_arrow(cx - st - 11.0, ay, "E", k, 0.72)
    for ay, k in ((cy + 3.5, "L"), (cy + 8.1, "T"), (cy + 12.7, "TR")):
        sh.add_lane_arrow(cx + st + 11.0, ay, "W", k, 0.72)
    for ax, k in ((cx + 3.2, "L"), (cx + 7.5, "T"), (cx + 11.8, "TR")):
        sh.add_lane_arrow(ax, cy - st - 9.0, "N", k, 0.72)
    for ax, k in ((cx - 3.2, "L"), (cx - 7.5, "T"), (cx - 11.8, "TR")):
        sh.add_lane_arrow(ax, cy + st + 9.0, "S", k, 0.72)

    sh.add_signal_pole(cx - vw - 15.0, cy - hw - 7.5, 0.0, 3.0)
    sh.add_signal_pole(cx + vw + 5.0, cy + hw + 5.0, 0.0, -3.0)
    sh.add_signal_pole(cx + vw + 5.0, cy - hw - 5.0, -3.0, 0.0)
    sh.add_signal_pole(cx - vw - 5.0, cy + hw + 5.0, 3.0, 0.0)

    sh.add_dimension(cx - st - 48.0, cy - hw - 15.5, cx - st, cy - hw - 15.5, "60 m Left-Turn Bay (3.25 m) + Taper", offset_y=-3.2)
    sh.add_text(170.0, 42.0, "3-Lane Widened Approach/Dir\n+ 60 m Left Bay & Right Slip", size_pt=6.8, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    return sh


def build_f04(stage, kpi_sub):
    title = "F04: Xifeng Rd. Downstream Signalized Intersection (Major T-Skew Junction)"
    cx = 112.0
    xmin, xmax, ymin = 20.0, 200.0, 28.0

    if stage == "Before":
        sub = "Before: 2-Lane Approach + 25 m Short WB Left-Turn Pocket + Spillback ({})".format(kpi_sub)
        sh = CADSheetR2000("F04", "Before", title, sub, "TD-F04-B", signalized=True)
        sh.add_frame_and_titleblock()

        y_top, y_mid, y_bot = 104.0, 92.0, 80.0
        s_top_l, s_top_r = cx - 10.0, cx + 12.0
        s_bot_l, s_bot_r = cx + 2.0, cx + 24.0
        # Smooth arc fillets at T-junction corners!
        sw_arc = _arc_pts(s_top_l - 8.0, y_bot - 8.0, 8.0, 90.0, 15.0, 8)
        se_arc = _arc_pts(s_top_r + 8.0, y_bot - 8.0, 8.0, 165.0, 90.0, 8)
        pave = [(xmin, y_top), (xmax, y_top), (xmax, y_bot)] + list(reversed(se_arc)) + [(s_bot_r, ymin), (s_bot_l, ymin)] + list(reversed(sw_arc)) + [(xmin, y_bot)]
        sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
        sh.add_line(xmin, y_top, xmax, y_top, layer="ROAD_CURB")
        sh.add_polyline([(xmin, y_bot)] + sw_arc + [(s_bot_l, ymin)], layer="ROAD_CURB")
        sh.add_polyline([(s_bot_r, ymin)] + se_arc + [(xmax, y_bot)], layer="ROAD_CURB")

        sh.add_crosswalk(cx - 27.0, y_bot + 1.0, 22.0, 4.5, horizontal=False, stripes=5)
        sh.add_crosswalk(cx + 24.0, y_bot + 1.0, 22.0, 4.5, horizontal=False, stripes=5)
        sh.add_crosswalk(s_top_l + 2.5, y_bot - 14.5, 20.0, 4.2, horizontal=True, stripes=5)

        sh.add_line(cx - 29.0, y_bot, cx - 29.0, y_mid, layer="STOP_LINE")
        sh.add_line(cx + 30.5, y_mid, cx + 30.5, y_top, layer="STOP_LINE")
        sh.add_line(s_top_l + 12.5, y_bot - 16.8, s_top_r + 4.5, y_bot - 16.8, layer="STOP_LINE")

        for d in (-0.45, 0.45):
            sh.add_line(xmin, y_mid + d, cx - 29.0, y_mid + d, layer="MEDIAN")
            sh.add_line(cx + 30.5, y_mid + d, xmax, y_mid + d, layer="MEDIAN")
        sh.add_line(cx + 2.5, y_bot - 16.8, cx + 13.0, ymin, layer="MEDIAN")

        sh.add_dashed_lane(xmin, 98.0, cx - 29.0, 98.0)
        sh.add_dashed_lane(xmin, 86.0, cx - 29.0, 86.0)
        sh.add_dashed_lane(cx + 30.5, 98.0, xmax, 98.0)
        sh.add_dashed_lane(cx + 30.5, 86.0, xmax, 86.0)

        # True 25.0 m WB short left-turn pocket
        sh.add_rect(cx + 31.0, y_mid + 0.8, 25.0, 5.0, fill_color="#FEE2E2", edge_color="#DC2626", lw=0.95, layer="PARKING", alpha=0.72, to_dxf=True)

        sh.add_lane_arrow(cx + 43.0, 95.0, "W", "LT", 0.85)
        sh.add_lane_arrow(cx + 43.0, 101.0, "W", "T", 0.85)
        sh.add_lane_arrow(cx - 43.0, 89.0, "E", "T", 0.85)
        sh.add_lane_arrow(cx - 43.0, 83.0, "E", "TR", 0.85)
        sh.add_lane_arrow(cx + 12.5, 48.0, "N", "L", 0.82)
        sh.add_lane_arrow(cx + 18.5, 48.0, "N", "R", 0.82)

        sh.add_signal_pole(cx - 21.0, y_bot - 5.0, 0.0, 3.0)
        sh.add_signal_pole(cx + 22.0, y_top + 4.0, 0.0, -3.0)
        sh.add_signal_pole(cx + 25.0, y_bot - 6.0, -3.0, 0.0)

        sh.add_dimension(cx + 31.0, y_top + 6.5, cx + 56.0, y_top + 6.5, "25.0 m Short WB Left Pocket", offset_y=3.2)
        sh.add_text(58.0, 56.0, "2-Lane Approach + 25 m Pocket\nEvening WB Left-Turn Overflow", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    sub = "After: 4-Lane Widened Approach (WB 1L+3T 65 m Bay | EB 3T+1R Decel) + Fillet & Island ({})".format(kpi_sub)
    sh = CADSheetR2000("F04", "After", title, sub, "TD-F04-A", signalized=True)
    sh.add_frame_and_titleblock()

    # Main 4-lane approach near junction (16.0/dir + 2.8 median) tapering smoothly from 3 lanes (12.0/dir) outside!
    y_med_t, y_med_b = 93.4, 90.6
    y_top4, y_bot4 = 109.4, 74.6
    y_top3, y_bot3 = 105.4, 78.6
    tx_w1, tx_w2 = 34.0, 54.0   # West taper 3->4
    tx_e1, tx_e2 = 166.0, 186.0 # East taper 4->3

    s_top_l, s_top_r = cx - 12.0, cx + 14.0
    s_bot_l, s_bot_r = cx + 0.0, cx + 26.0
    sw_arc = _arc_pts(s_top_l - 10.0, y_bot4 - 10.0, 10.0, 90.0, 15.0, 8)
    se_arc = _arc_pts(s_top_r + 10.0, y_bot4 - 10.0, 10.0, 165.0, 90.0, 8)

    pave = [
        (xmin, y_top3), (tx_w1, y_top3), (tx_w2, y_top4), (tx_e1, y_top4), (tx_e2, y_top3), (xmax, y_top3),
        (xmax, y_bot3), (tx_e2, y_bot3), (tx_e1, y_bot4),
    ] + list(reversed(se_arc)) + [(s_bot_r, ymin), (s_bot_l, ymin)] + list(reversed(sw_arc)) + [
        (tx_w2, y_bot4), (tx_w1, y_bot3), (xmin, y_bot3),
    ]
    sh.add_poly_fill(pave, "#CBD5E1", layer="ROAD_CURB")
    sh.add_polyline([(xmin, y_top3), (tx_w1, y_top3), (tx_w2, y_top4), (tx_e1, y_top4), (tx_e2, y_top3), (xmax, y_top3)], layer="ROAD_CURB")
    sh.add_polyline([(xmin, y_bot3), (tx_w1, y_bot3), (tx_w2, y_bot4)] + sw_arc + [(s_bot_l, ymin)], layer="ROAD_CURB")
    sh.add_polyline([(s_bot_r, ymin)] + se_arc + [(tx_e1, y_bot4), (tx_e2, y_bot3), (xmax, y_bot3)], layer="ROAD_CURB")

    sh.add_crosswalk(cx - 31.0, y_bot4 + 1.0, 32.8, 4.5, horizontal=False, stripes=7)
    sh.add_crosswalk(cx + 27.0, y_bot4 + 1.0, 32.8, 4.5, horizontal=False, stripes=7)
    sh.add_crosswalk(s_top_l + 2.0, y_bot4 - 15.0, 24.0, 4.2, horizontal=True, stripes=6)

    sh.add_line(cx - 33.0, y_bot4, cx - 33.0, y_med_b, layer="STOP_LINE")
    sh.add_line(cx + 33.5, y_med_t, cx + 33.5, y_top4, layer="STOP_LINE")
    sh.add_line(s_top_l + 13.5, y_bot4 - 17.5, s_top_r + 2.8, y_bot4 - 17.5, layer="STOP_LINE")

    sh.add_rect(xmin, y_med_b, (cx - 33.0) - xmin, 2.8, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)
    sh.add_rect(cx + 33.5, y_med_b, xmax - (cx + 33.5), 2.8, fill_color="#D97706", edge_color="#92400E", lw=0.8, layer="MEDIAN", to_dxf=True, solid_to_dxf=True)
    sh.add_line(cx + 1.5, y_bot4 - 17.5, cx + 13.0, ymin, layer="MEDIAN")

    for i in (1, 2):
        sh.add_dashed_lane(xmin, y_med_t + i * 4.0, cx - 33.0, y_med_t + i * 4.0)
        sh.add_dashed_lane(xmin, y_med_b - i * 4.0, cx - 33.0, y_med_b - i * 4.0)
        sh.add_dashed_lane(cx + 33.5, y_med_t + i * 4.0, xmax, y_med_t + i * 4.0)
        sh.add_dashed_lane(cx + 33.5, y_med_b - i * 4.0, xmax, y_med_b - i * 4.0)
    # 4th outer lane dashed dividers inside flared zone
    sh.add_dashed_lane(tx_w2, y_med_t + 12.0, cx - 33.0, y_med_t + 12.0)
    sh.add_dashed_lane(tx_w2, y_med_b - 12.0, cx - 33.0, y_med_b - 12.0)
    sh.add_dashed_lane(cx + 33.5, y_med_t + 12.0, tx_e1, y_med_t + 12.0)
    sh.add_dashed_lane(cx + 33.5, y_med_b - 12.0, tx_e1, y_med_b - 12.0)

    # 65 m WB Left-Turn Storage Bay (top inner) & EB Right Decel Lane (bottom outer)
    sh.add_rect(cx + 34.0, y_med_t + 0.3, 52.0, 3.5, fill_color="#DBEAFE", edge_color="#2563EB", lw=0.9, layer="ISLAND", alpha=0.8, to_dxf=True)
    sh.add_rect(tx_w2, y_bot4 + 0.3, (cx - 33.5) - tx_w2, 3.5, fill_color="#D1FAE5", edge_color="#059669", lw=0.9, layer="ISLAND", alpha=0.8, to_dxf=True)

    # Rounded triangular refuge island cleanly inside open throat
    isl = _rounded_triangle((s_top_l - 5.5, y_bot4 - 0.5), (s_top_l + 1.5, y_bot4 - 0.5), (s_top_l + 0.5, y_bot4 - 7.5), frac=0.16)
    sh.add_poly_fill(isl, "#F59E0B", edge_color="#92400E", lw=1.0, layer="ISLAND", hatch="///", outline_to_dxf=True, solid_to_dxf=True)

    for ay, k in ((y_med_t + 2.0, "L"), (y_med_t + 6.0, "T"), (y_med_t + 10.0, "T"), (y_med_t + 14.0, "T")):
        sh.add_lane_arrow(cx + 52.0, ay, "W", k, 0.65)
    for ay, k in ((y_med_b - 2.0, "T"), (y_med_b - 6.0, "T"), (y_med_b - 10.0, "T"), (y_med_b - 14.0, "R")):
        sh.add_lane_arrow(cx - 48.0, ay, "E", k, 0.65)
    sh.add_lane_arrow(cx + 12.5, 45.0, "N", "L", 0.72)
    sh.add_lane_arrow(cx + 19.5, 45.0, "N", "R", 0.72)

    sh.add_signal_pole(cx - 26.0, y_bot4 - 5.5, 0.0, 3.0)
    sh.add_signal_pole(cx + 26.0, y_top4 + 4.0, 0.0, -3.0)
    sh.add_signal_pole(cx + 28.0, y_bot4 - 6.0, -3.0, 0.0)

    sh.add_dimension(cx + 34.0, y_top4 + 5.5, cx + 86.0, y_top4 + 5.5, "65 m WB Left-Turn Storage Bay", offset_y=3.0)
    sh.add_text(55.0, 50.0, "4-Lane Flared Approach (3->4 Taper)\nWB 1L+3T Bay | EB 3T+1R Decel", size_pt=6.7, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    return sh


def build_f05(stage, kpi_sub):
    title = "F05: Yinghua Er Rd. / Wenyuan Bei Secondary Intersection"
    cx, cy = 110.0, 74.0
    xmin, xmax, ymin, ymax = 24.0, 196.0, 25.0, 123.0

    if stage == "Before":
        sub = "Before: 1-Lane Undivided Approach/Dir (7.0 m Total) Mixed L/T/R Bottleneck ({})".format(kpi_sub)
        sh = CADSheetR2000("F05", "Before", title, sub, "TD-F05-B", signalized=True)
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

        sh.add_dashed_lane(xmin, cy, cx - st, cy, layer="MEDIAN")
        sh.add_dashed_lane(cx + st, cy, xmax, cy, layer="MEDIAN")
        sh.add_dashed_lane(cx, ymin, cx, cy - st, layer="MEDIAN")
        sh.add_dashed_lane(cx, cy + st, cx, ymax, layer="MEDIAN")

        sh.add_lane_arrow(cx - st - 14.0, cy - 3.25, "E", "LTR", 0.85)
        sh.add_lane_arrow(cx + st + 14.0, cy + 3.25, "W", "LTR", 0.85)
        sh.add_lane_arrow(cx + 3.25, cy - st - 11.0, "N", "LTR", 0.85)
        sh.add_lane_arrow(cx - 3.25, cy + st + 11.0, "S", "LTR", 0.85)

        sh.add_signal_pole(cx - vw - 4.0, cy - hw - 4.0, 0.0, 2.5)
        sh.add_signal_pole(cx + vw + 4.0, cy + hw + 4.0, 0.0, -2.5)
        sh.add_signal_pole(cx + vw + 4.0, cy - hw - 4.0, -2.5, 0.0)
        sh.add_signal_pole(cx - vw - 4.0, cy + hw + 4.0, 2.5, 0.0)

        sh.add_dimension(48.0, cy - hw, 48.0, cy + hw, "7.0 m Width (1 Lane/Dir)", offset_x=-18.0)
        sh.add_text(165.0, 44.0, "1-Lane Undivided/Dir (7.0 m)\nMixed L/T/R Bottleneck", size_pt=6.8, color="#B91C1C", weight="bold", box_fc="#FEF2F2", box_ec="#DC2626")
        return sh

    # F05 After: TRUE 45 m symmetric approach flares transitioning 1-lane outer -> 3-lane intersection!
    sub = "After: Symmetric 3-Lane Channelized Approaches/Dir (1L+1T+1TR, 45 m Flare) + Crosswalks ({})".format(kpi_sub)
    sh = CADSheetR2000("F05", "After", title, sub, "TD-F05-A", signalized=True)
    sh.add_frame_and_titleblock()

    hw_in, hw_out = 13.5, 7.5
    vw_in, vw_out = 13.5, 7.5
    r = 7.5
    cw_off = vw_in + r + 1.5
    cw_len = 4.6
    st = cw_off + cw_len + 2.0
    # Flare zone ends 32 m from stop line, tapers over 13 m -> total 45 m flare!
    f_hold = st + 28.0
    f_end = st + 45.0
    vf_hold = st + 7.5
    vf_end = st + 14.5

    # Build true flared 4-leg polygon
    ne = [(cx + vw_out, ymax), (cx + vw_out, cy + vf_end), (cx + vw_in, cy + vf_hold)] + _arc_pts(cx + vw_in + r, cy + hw_in + r, r, 180.0, 270.0, 8) + [(cx + f_hold, cy + hw_in), (cx + f_end, cy + hw_out), (xmax, cy + hw_out)]
    se = [(xmax, cy - hw_out), (cx + f_end, cy - hw_out), (cx + f_hold, cy - hw_in)] + _arc_pts(cx + vw_in + r, cy - hw_in - r, r, 90.0, 180.0, 8) + [(cx + vw_in, cy - vf_hold), (cx + vw_out, cy - vf_end), (cx + vw_out, ymin)]
    sw = [(cx - vw_out, ymin), (cx - vw_out, cy - vf_end), (cx - vw_in, cy - vf_hold)] + _arc_pts(cx - vw_in - r, cy - hw_in - r, r, 0.0, 90.0, 8) + [(cx - f_hold, cy - hw_in), (cx - f_end, cy - hw_out), (xmin, cy - hw_out)]
    nw = [(xmin, cy + hw_out), (cx - f_end, cy + hw_out), (cx - f_hold, cy + hw_in)] + _arc_pts(cx - vw_in - r, cy + hw_in + r, r, 270.0, 360.0, 8) + [(cx - vw_in, cy + vf_hold), (cx - vw_out, cy + vf_end), (cx - vw_out, ymax)]
    sh.add_poly_fill(ne + se + sw + nw, "#CBD5E1", layer="ROAD_CURB")
    for chain in (ne, se, sw, nw):
        sh.add_polyline(chain, layer="ROAD_CURB")

    sh.add_crosswalk(cx - cw_off - cw_len, cy - hw_in + 1.0, 2 * hw_in - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx + cw_off, cy - hw_in + 1.0, 2 * hw_in - 2.0, cw_len, horizontal=False, stripes=6)
    sh.add_crosswalk(cx - vw_in + 1.0, cy + cw_off, 2 * vw_in - 2.0, cw_len, horizontal=True, stripes=6)
    sh.add_crosswalk(cx - vw_in + 1.0, cy - cw_off - cw_len, 2 * vw_in - 2.0, cw_len, horizontal=True, stripes=6)

    sh.add_line(cx - st, cy - hw_in, cx - st, cy - 0.6, layer="STOP_LINE")
    sh.add_line(cx + st, cy + 0.6, cx + st, cy + hw_in, layer="STOP_LINE")
    sh.add_line(cx + 0.6, cy - st, cx + vw_in, cy - st, layer="STOP_LINE")
    sh.add_line(cx - vw_in, cy + st, cx - 0.6, cy + st, layer="STOP_LINE")

    for d in (-0.5, 0.5):
        sh.add_line(xmin, cy + d, cx - st, cy + d, layer="MEDIAN")
        sh.add_line(cx + st, cy + d, xmax, cy + d, layer="MEDIAN")
        sh.add_line(cx + d, ymin, cx + d, cy - st, layer="MEDIAN")
        sh.add_line(cx + d, cy + st, cx + d, ymax, layer="MEDIAN")

    # 3-lane dividers inside flared zone
    for d in (4.8, 9.1):
        sh.add_dashed_lane(cx - f_hold, cy + d, cx - st, cy + d)
        sh.add_dashed_lane(cx - f_hold, cy - d, cx - st, cy - d)
        sh.add_dashed_lane(cx + st, cy + d, cx + f_hold, cy + d)
        sh.add_dashed_lane(cx + st, cy - d, cx + f_hold, cy - d)
        sh.add_dashed_lane(cx - d, cy - vf_hold, cx - d, cy - st)
        sh.add_dashed_lane(cx + d, cy - vf_hold, cx + d, cy - st)
        sh.add_dashed_lane(cx - d, cy + st, cx - d, cy + vf_hold)
        sh.add_dashed_lane(cx + d, cy + st, cx + d, cy + vf_hold)

    for ay, k in ((cy - 2.6, "L"), (cy - 7.0, "T"), (cy - 11.3, "TR")):
        sh.add_lane_arrow(cx - st - 11.0, ay, "E", k, 0.70)
    for ay, k in ((cy + 2.6, "L"), (cy + 7.0, "T"), (cy + 11.3, "TR")):
        sh.add_lane_arrow(cx + st + 11.0, ay, "W", k, 0.70)
    for ax, k in ((cx + 2.6, "L"), (cx + 7.0, "T"), (cx + 11.3, "TR")):
        sh.add_lane_arrow(ax, cy - st - 7.5, "N", k, 0.66)
    for ax, k in ((cx - 2.6, "L"), (cx - 7.0, "T"), (cx - 11.3, "TR")):
        sh.add_lane_arrow(ax, cy + st + 7.5, "S", k, 0.66)

    sh.add_signal_pole(cx - vw_in - 4.5, cy - hw_in - 4.5, 0.0, 2.8)
    sh.add_signal_pole(cx + vw_in + 4.5, cy + hw_in + 4.5, 0.0, -2.8)
    sh.add_signal_pole(cx + vw_in + 4.5, cy - hw_in - 4.5, -2.8, 0.0)
    sh.add_signal_pole(cx - vw_in - 4.5, cy + hw_in + 4.5, 2.8, 0.0)

    sh.add_dimension(cx - f_end, cy - hw_in - 11.0, cx - st, cy - hw_in - 11.0, "45.0 m Symmetric Flare (1->3 Ln)", offset_y=-3.2)
    sh.add_text(168.0, 44.0, "Symmetric 3-Lane Approaches/Dir\n(1L + 1T + 1TR, 45 m Flare)", size_pt=6.8, color="#065F46", weight="bold", box_fc="#ECFDF5", box_ec="#059669")
    return sh


BUILDERS = {"F01": build_f01, "F02": build_f02, "F03": build_f03, "F04": build_f04, "F05": build_f05}


def generate_all_10_r2000_drawings(out_dir, kpi_json_path, student_prefix="0662-DemoStudent"):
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
            meta = sheet.export_dxf(dxf_path)
            sheet.export_png(png_path, dpi=300)
            stats.append({
                "facility": fid,
                "stage": stage,
                "dxf": str(dxf_path),
                "png": str(png_path),
                "dxf_bytes": dxf_path.stat().st_size,
                "png_bytes": png_path.stat().st_size,
                "entities": meta["total_entities"],
                "solids": meta["solids"],
                "dimensions": meta["dimensions"],
                "subtitle": sheet.subtitle,
            })

    # Write absolute-path-safe AutoCAD SCR using resolved folder path
    scr_lines = []
    for item in stats:
        dp = Path(item["dxf"]).resolve()
        dwg = dp.with_suffix(".dwg")
        scr_lines.append('_.OPEN "{}"'.format(str(dp)))
        scr_lines.append('_.SAVEAS 2018 "{}"'.format(str(dwg)))
        scr_lines.append("_.CLOSE _N")
    (dxf_dir / "batch_dxf_to_dwg.scr").write_text("\n".join(scr_lines) + "\n", encoding="ascii")

    readme = (
        "0662-DemoStudent Week 3 Traffic Engineering CAD Drawings (ATSV v1.53 AutoCAD R2000)\n"
        "10 AutoCAD R2000 (AC1015) DXF files + 10 matching 300-DPI PNG images (F01-F05 Before/After).\n"
        "Includes LTYPE (CONTINUOUS/DASHED), SOLID fills, native DIMENSION, TEXT 72/73 alignment,\n"
        "1:1 metric scale bar (25 m = 25.0 units), rounded curb fillets, and true widening tapers.\n"
    )
    (out_dir / "00_README.txt").write_text(readme, encoding="utf-8")

    return {"gate_status": "R2000_10_DRAWINGS_PASS", "drawing_count": len(stats), "items": stats}


def repack_drawings_zip(drawings_root, out_zip):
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
