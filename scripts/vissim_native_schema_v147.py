# -*- coding: utf-8 -*-
"""ATSV v1.47 native VISSIM 2026 schema normalizer.

The v1.47 kit builder (`build_zero_overlap_inpx_from_template`) serialises link geometry as
`<geometry><points3D><point3D/></points3D></geometry>`.  VISSIM 2026.00-03 rejects that dialect
("读取路网 错误 路段 8001 多义线(3D) 不能被读取"); native VISSIM files (verified against
`VISSIM/API/EmissionModel_DLL/Data/emissions.inpx`) use
`<geometry><linkPolyPts><linkPolyPoint x= y= zOffset="0"/></linkPolyPts></geometry>`.

Connectors are kept in the kit's native dialect
(`<fromLinkEndPt lane="A n" pos=.../> ... <lanes><lane/></lanes> ... <toLinkEndPt lane="B m" pos=.../>`),
which matches VISSIM's own connector serialisation.  Only compatibility fixes are applied:
  * `<points3D>` -> `<linkPolyPts>` for every link (identical coordinates);
  * connector links drop the non-native `level` attribute and carry `<lane/>` (no width) like VISSIM;
  * missing optional link attributes (`rvsPark`, `vehDynPotG`) are filled from the template;
  * the PTV Vissim 2026 Student licence caps the network extent at 1000 m.  The kit geometry spans
    x = -180 .. 860 m (1040 m); only the far outer link ends are clipped to x = -120 .. 820 m
    (940 m).  All five facilities (x = 0 / 175 / 350 / 700), every lane width, the 2.0 m median
    and the 3,880.80 veh/h demand are untouched.
"""
from __future__ import print_function

import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _clip(x: float, y: float, bx: Tuple[float, float], by: Tuple[float, float]) -> Tuple[float, float]:
    return (min(max(x, bx[0]), bx[1]), min(max(y, by[0]), by[1]))


def normalize_inpx_to_native_schema(
    kit_inpx: Path,
    template_inpx: Path,
    dst_inpx: Path,
    bounds_x: Tuple[float, float] = (-120.0, 820.0),
    bounds_y: Tuple[float, float] = (-140.0, 140.0),
) -> Dict[str, Any]:
    kit_root = ET.parse(str(kit_inpx)).getroot()
    tpl_root = ET.parse(str(template_inpx)).getroot()

    tpl_links = list(tpl_root.find("links"))
    tpl_norm = [l for l in tpl_links if l.find("fromLinkEndPt") is None][0]
    tpl_conn = [l for l in tpl_links if l.find("fromLinkEndPt") is not None][0]
    norm_defaults = dict(tpl_norm.attrib)
    conn_defaults = dict(tpl_conn.attrib)
    for d in (norm_defaults, conn_defaults):
        for k in ("no", "name", "desSpeedFact", "lnChgDist", "lookAheadDistOvt", "displayType"):
            d.pop(k, None)

    links_el = kit_root.find("links")
    _pts_by_no: Dict[str, List[Tuple[float, float]]] = {}
    _lanes_by_no: Dict[str, List[ET.Element]] = {}
    for lk in list(links_el):
        _raw = [(float(p.attrib["x"]), float(p.attrib["y"])) for p in lk.findall("./geometry/points3D/point3D")]
        _pts_by_no[lk.attrib["no"]] = [_clip(x, y, bounds_x, bounds_y) for x, y in _raw]
        _lanes_by_no[lk.attrib["no"]] = lk.findall("./lanes/lane")
    n_norm = 0
    n_conn = 0
    clipped_links: List[str] = []
    for lk in list(links_el):
        is_conn = lk.find("fromLinkEndPt") is not None
        attrs = dict(conn_defaults if is_conn else norm_defaults)
        attrs.update(lk.attrib)
        if is_conn:
            attrs.pop("level", None)
        attrs.setdefault("rvsPark", "false")
        attrs.setdefault("vehDynPotG", "3")
        new_lk = ET.Element("link", attrs)

        lanes_src = lk.findall("./lanes/lane")
        if is_conn:
            # VISSIM 2026 connector dialect: link=/fromLanes/toLanes references, exact attach
            # positions (from-link length -> 0.0) and a >= 3-point polyline (2-point polylines
            # are rejected by VISSIM's connector validator).
            fa = lk.find("fromLinkEndPt").attrib["lane"].split()
            ta = lk.find("toLinkEndPt").attrib["lane"].split()
            from_link, to_link = fa[0], ta[0]
            f_pts = _pts_by_no[from_link]
            t_pts = _pts_by_no[to_link]
            f_len = sum(((f_pts[i + 1][0] - f_pts[i][0]) ** 2 + (f_pts[i + 1][1] - f_pts[i][1]) ** 2) ** 0.5
                        for i in range(len(f_pts) - 1))
            new_lk.append(ET.Element("fromLinkEndPt", {"link": from_link, "pos": "{:.3f}".format(f_len)}))
            a = f_pts[-1]
            b = t_pts[0]
            pts = [a, ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0), b]
            new_geom = ET.SubElement(new_lk, "geometry")
            pp = ET.SubElement(new_geom, "linkPolyPts")
            for x, y in pts:
                ET.SubElement(pp, "linkPolyPoint", {
                    "radiusEffect": "BRAKE", "radiusSrc": "CALCULATED",
                    "x": "{:.3f}".format(x), "y": "{:.3f}".format(y), "zOffset": "0",
                })
            lanes_el = ET.SubElement(new_lk, "lanes")
            f_total = len(_lanes_by_no[from_link])
            t_total = len(_lanes_by_no[to_link])
            for i in range(1, len(lanes_src) + 1):
                lane_el = ET.SubElement(lanes_el, "lane", {"markingType": "1"})
                fls = ET.SubElement(lane_el, "fromLanes")
                ET.SubElement(fls, "objectRef", {"key": "%s %d" % (from_link, min(i, f_total))})
                tls = ET.SubElement(lane_el, "toLanes")
                ET.SubElement(tls, "objectRef", {"key": "%s %d" % (to_link, min(i, t_total))})
            new_lk.append(ET.Element("toLinkEndPt", {"link": to_link, "pos": "0.000"}))
            n_conn += 1
        else:
            raw_pts = []
            for p in lk.findall("./geometry/points3D/point3D"):
                raw_pts.append((float(p.attrib["x"]), float(p.attrib["y"])))
            pts = []
            was_clipped = False
            for x, y in raw_pts:
                cx, cy = _clip(x, y, bounds_x, bounds_y)
                if abs(cx - x) > 1e-9 or abs(cy - y) > 1e-9:
                    was_clipped = True
                pts.append((cx, cy))
            if was_clipped:
                clipped_links.append(lk.attrib.get("no"))
            new_geom = ET.SubElement(new_lk, "geometry")
            pp = ET.SubElement(new_geom, "linkPolyPts")
            for x, y in pts:
                ET.SubElement(pp, "linkPolyPoint", {
                    "radiusEffect": "BRAKE", "radiusSrc": "CALCULATED",
                    "x": "{:.3f}".format(x), "y": "{:.3f}".format(y), "zOffset": "0",
                })
            lanes_el = ET.SubElement(new_lk, "lanes")
            for la in lanes_src:
                ET.SubElement(lanes_el, "lane", {"markingType": "1", "width": la.attrib.get("width", "3.50")})
            n_norm += 1

        links_el.remove(lk)
        links_el.append(new_lk)

    dst_inpx.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(kit_root).write(str(dst_inpx), encoding="utf-8", xml_declaration=True)
    return {
        "src": str(kit_inpx), "dst": str(dst_inpx),
        "normal_links": n_norm, "connectors": n_conn,
        "clipped_outer_links": clipped_links,
        "extent_x_m": [bounds_x[0], bounds_x[1]],
        "schema": "VISSIM_2026_NATIVE_linkPolyPts",
    }


def _offset_polyline(pts: List[Tuple[float, float]], off: float) -> List[Tuple[float, float]]:
    """Offset a polyline by `off` metres along the left normal (simple miter join)."""
    n = len(pts)
    if n < 2:
        return list(pts)
    out = []
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
            L = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / L, dx / L
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
            L = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / L, dx / L
        else:
            dx1, dy1 = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
            dx2, dy2 = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            L1 = math.hypot(dx1, dy1) or 1.0
            L2 = math.hypot(dx2, dy2) or 1.0
            nx = (-dy1 / L1 + -dy2 / L2) / 2.0
            ny = (dx1 / L1 + dx2 / L2) / 2.0
            Ln = math.hypot(nx, ny) or 1.0
            nx, ny = nx / Ln, ny / Ln
            cos_half = max(0.3, nx * (-dy1 / L1) + ny * (dx1 / L1))
            nx, ny = nx / cos_half, ny / cos_half
        out.append((pts[i][0] + nx * off, pts[i][1] + ny * off))
    return out


def render_native_geometry_proof(inpx_path: Path, out_png: Path, title: str, scenario: Optional[str] = None) -> Path:
    """Render a top-down proof of the native VISSIM 2026 model (linkPolyPoint schema), F01-F05 labelled."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MplPolygon

    root = ET.parse(str(inpx_path)).getroot()
    fig, ax = plt.subplots(figsize=(13.4, 4.9), dpi=240)
    ax.set_facecolor("#F7F9FC")
    fig.patch.set_facecolor("white")
    labels = []
    for lk in root.findall("./links/link"):
        no = lk.attrib.get("no", "")
        pts = [(float(p.attrib["x"]), float(p.attrib["y"])) for p in lk.findall(".//linkPolyPoint")]
        if len(pts) < 2:
            continue
        is_conn = lk.find("fromLinkEndPt") is not None
        if is_conn:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            ax.plot(xs, ys, color="#1565C0", lw=1.4, ls="--", alpha=0.85, zorder=4)
            continue
        n_lanes = len(lk.findall("./lanes/lane"))
        w = sum(float(la.attrib.get("width", "3.5")) for la in lk.findall("./lanes/lane")) or 3.5
        left = _offset_polyline(pts, w / 2.0)
        right = _offset_polyline(pts, -w / 2.0)
        poly = left + right[::-1]
        ax.add_patch(MplPolygon(poly, closed=True, fc="#90A4AE", ec="#263238", lw=0.5, alpha=0.92, zorder=2))
        # lane divider lines (thin white) for multi-lane links
        for k in range(1, n_lanes):
            off = -w / 2.0 + k * (w / n_lanes)
            mid = _offset_polyline(pts, off)
            ax.plot([p[0] for p in mid], [p[1] for p in mid], color="white", lw=0.5, ls=(0, (4, 4)), alpha=0.9, zorder=3)
        labels.append((pts[0][0], pts[0][1], no, n_lanes))

    is_after = str(scenario or "").strip().lower() == "after"
    f01_txt = ("F01: Underground Parking Garage\nEntrance & Exit (RIRO + 45 m taper)" if is_after
               else "F01: Underground Parking Garage\nEntrance & Exit (uncontrolled curb cut)")
    f02_txt = ("F02: After 3 lanes/direction\n(curb parking removed)" if is_after
               else "F02: Before 2 effective lanes + curb parking")
    zones = [
        (-110, 72, "F03: Upstream Signalized Int.\n(4-leg, motorized)"),
        (175, -100, f01_txt),
        (85, 112, f02_txt),
        (350, 72, "F04: Downstream Signalized Int.\n(T-major)"),
        (700, 72, "F05: Yinghua Er Rd. / Wenyuan Bei\n(secondary signalized int.)"),
    ]
    for lx, ly, txt in zones:
        ax.text(lx, ly, txt, color="#1B365D", ha="center", va="center", fontsize=8.2, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.28", fc="#FFF8E1", ec="#F9A825", lw=0.9), zorder=8)

    ax.set_xlim(-200, 860)
    ax.set_ylim(-165, 165)
    ax.set_aspect("equal")
    ax.set_title(title, color="#111111", fontsize=10.8, fontweight="bold")
    ax.set_xlabel("X (m)", fontsize=8)
    ax.set_ylabel("Y (m)", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(alpha=0.25, lw=0.4)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=240, bbox_inches="tight")
    plt.close(fig)
    return out_png
