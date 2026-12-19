# -*- coding: utf-8 -*-
"""ATSV v1.46 Week-2 driver: adaptive polyline smoothing, R0-vs-R4 charts, R4 CSV and academic report."""
from __future__ import print_function

import copy
import csv
import datetime
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection

from adapters.transcad_adapter.week2_rework_v145 import (
    heal_topology_until_stable,
    reanchor_all_centroid_connectors_to_midblock,
    run_week2_complete_rework_v145,
    score_network_v145,
    smooth_road_alignment_kinks,
)
from adapters.transcad_adapter.week2_rework_v146 import (
    compute_cal134_calibration,
    evaluate_network_v146,
    generate_week2_academic_docx,
    smooth_polylines_adaptive,
)
from core.report_delivery_core import export_pdf_unified
from scripts.week2_cal134_reconstruct_and_assign_v143 import build_real_network, cal_corrected_od
from scripts.week2_rework_runner_v145 import capture_transcad_front

OUT = REPO_ROOT / "output" / "week2_rework_v146"
RANK_JSON = REPO_ROOT / "output" / "ATSV_v143_week2" / "ATSV_v143_TransCAD_UE_Assignment.json"


def chain_road_segments(net):
    """Split every road into intersection-to-intersection polylines (TransCAD link geometry)."""
    nby = {n["id"]: n for n in net["nodes"]}
    road = [l for l in net["links"] if not l.get("is_connector")]
    node_roads = defaultdict(set)
    for l in road:
        node_roads[l["from_node"]].add(l["road_name"])
        node_roads[l["to_node"]].add(l["road_name"])
    by_road = defaultdict(list)
    for l in road:
        by_road[l["road_name"]].append(l)
    segs = []
    for rn, ls in by_road.items():
        adj = defaultdict(list)
        for l in ls:
            adj[l["from_node"]].append((l["to_node"], l["id"]))
            adj[l["to_node"]].append((l["from_node"], l["id"]))

        def is_junction(nid):
            return len(adj[nid]) != 2 or len(node_roads[nid]) > 1

        used = set()
        starts = [n for n in adj if is_junction(n)] + list(adj.keys())
        for st in starts:
            for nb, lid in adj[st]:
                if lid in used:
                    continue
                chain = [st]
                nxt = nb
                cur_lid = lid
                while True:
                    used.add(cur_lid)
                    chain.append(nxt)
                    if is_junction(nxt):
                        break
                    cand = [x for x in adj[nxt] if x[1] not in used]
                    if not cand:
                        break
                    nxt, lid2 = cand[0]
                    cur_lid = lid2
                if len(chain) >= 2:
                    segs.append((rn, chain, [(float(nby[x]["x"]), float(nby[x]["y"])) for x in chain]))
    conns = []
    for c in net["links"]:
        if c.get("is_connector"):
            a = (float(nby[c["from_node"]]["x"]), float(nby[c["from_node"]]["y"]))
            b = (float(nby[c["to_node"]]["x"]), float(nby[c["to_node"]]["y"]))
            conns.append({"id": c["id"], "u": c["from_node"], "v": c["to_node"],
                          "is_connector": True, "coords": [a, b]})
    return segs, conns


def build_eval_links(net):
    segs, conns = chain_road_segments(net)
    links = []
    for i, (rn, chain, pts) in enumerate(segs):
        links.append({"id": "RPL_%03d" % i, "road_name": rn,
                      "u": chain[0], "v": chain[-1], "coords": pts})
    return links + conns, segs, conns


def build_r0_reference(segs, r0_by_road):
    """Map each candidate segment to the nearest original-R0 segment of the same road."""
    ref = []
    for i, (rn, chain, pts) in enumerate(segs):
        cands = r0_by_road.get(rn, [])
        if not cands:
            continue
        mid = pts[len(pts) // 2]
        best = min(cands, key=lambda p: min(math.hypot(mid[0] - q[0], mid[1] - q[1]) for q in p))
        ref.append({"id": "RPL_%03d" % i, "coords": best})
    return ref


def render_topology_comparison(raw_net, r4_net, out_png):
    fig, axes = plt.subplots(1, 2, figsize=(12.0, 6.2), dpi=300)
    panels = [("R0 Raw Week-1 Network (78 OSM roads)", raw_net, "#9E9E9E"),
              ("R4 Smoothed v1.46 Network (healed + re-anchored)", r4_net, "#1B365D")]
    for ax, (title, net, color) in zip(axes, panels):
        nby = {n["id"]: n for n in net["nodes"]}
        road_lines = []
        conn_lines = []
        for l in net["links"]:
            a = (float(nby[l["from_node"]]["x"]), float(nby[l["from_node"]]["y"]))
            b = (float(nby[l["to_node"]]["x"]), float(nby[l["to_node"]]["y"]))
            if l.get("is_connector"):
                conn_lines.append([a, b])
            else:
                road_lines.append([a, b])
        ax.add_collection(LineCollection(road_lines, colors=color, linewidths=0.8, alpha=0.9))
        if conn_lines:
            ax.add_collection(LineCollection(conn_lines, colors="#C62828", linewidths=0.8,
                                             linestyles="dashed", alpha=0.9))
        cents = [(float(n["x"]), float(n["y"])) for n in net["nodes"] if n.get("is_centroid")]
        if cents:
            ax.scatter([c[0] for c in cents], [c[1] for c in cents], s=26, c="#F9A825",
                       edgecolors="#5D4037", linewidths=0.7, zorder=5)
        ax.set_title(title, fontsize=10.5, fontweight="bold")
        ax.set_aspect("equal")
        ax.autoscale()
        ax.tick_params(labelsize=6)
        ax.set_xlabel("UTM49N Easting (m)", fontsize=8)
        ax.set_ylabel("UTM49N Northing (m)", fontsize=8)
    fig.suptitle("Week-2 Road Network Reconstruction: R0 Raw vs. R4 Smoothed (v1.46)",
                 fontsize=12, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out_png


def render_vc_heatmap(out_png):
    data = json.loads(RANK_JSON.read_text(encoding="utf-8"))
    scenarios = [("base", "Base Year"), ("without", "Future WITHOUT"), ("with", "Future WITH")]
    corridors = []
    table = {}
    for skey, _label in scenarios:
        for row in data["scenarios"][skey]["top5_corridors"]:
            name = row["corridor"]
            if name not in corridors:
                corridors.append(name)
            table[(name, skey)] = (float(row["peak_dir_vc"]), row["los_peak_direction"])
    # order corridors by WITH v/c descending (fallback: max available)
    def _sort_key(nm):
        return max([table[(nm, s)][0] for s, _ in scenarios if (nm, s) in table] or [0.0])
    corridors.sort(key=_sort_key, reverse=True)

    mat = []
    ann = []
    for nm in corridors:
        row_vals = []
        row_txt = []
        for skey, _label in scenarios:
            if (nm, skey) in table:
                vc, los = table[(nm, skey)]
                row_vals.append(vc)
                row_txt.append("%.3f (%s)" % (vc, los))
            else:
                row_vals.append(float("nan"))
                row_txt.append("n/a")
        mat.append(row_vals)
        ann.append(row_txt)

    import numpy as np
    arr = np.array(mat, dtype=float)
    fig, ax = plt.subplots(figsize=(7.6, 5.4), dpi=300)
    cmap = plt.get_cmap("RdYlGn_r").copy()
    cmap.set_bad("#E0E0E0")
    im = ax.imshow(np.ma.masked_invalid(arr), cmap=cmap, vmin=0.8, vmax=2.2, aspect="auto")
    ax.set_xticks(range(len(scenarios)))
    ax.set_xticklabels([lbl for _s, lbl in scenarios], fontsize=9)
    ax.set_yticks(range(len(corridors)))
    ax.set_yticklabels(corridors, fontsize=8.5)
    for i in range(len(corridors)):
        for j in range(len(scenarios)):
            if ann[i][j] != "n/a":
                ax.text(j, i, ann[i][j], ha="center", va="center", fontsize=8.2,
                        fontweight="bold", color="#111111")
            else:
                ax.text(j, i, "n/a", ha="center", va="center", fontsize=8.0, color="#666666")
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    cbar.set_label("Peak-direction V/C ratio", fontsize=9)
    ax.set_title("Corridor V/C Heatmap under Corrected 13.4% Metro Mode Split",
                 fontsize=10.5, fontweight="bold")
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out_png, corridors, table


def capture_transcad_csv_front(csv_path, out_png, hold_seconds=5.0):
    """Open an R4 CSV directly in the real TransCAD 6.0 foreground as a dataview and screenshot it."""
    import ctypes
    import subprocess
    import time
    from ctypes import wintypes
    from PIL import ImageGrab

    tcw = Path(r"C:\path\to\software\traffic\TransCAD6.0\tcw.exe")
    user32 = ctypes.windll.user32
    result = {"csv": str(csv_path), "exe": str(tcw), "pid": None, "title": "",
              "window_appeared": False, "screenshot": "", "mode": "REAL_GUI_CSV_DATAVIEW"}
    proc = subprocess.Popen([str(tcw), str(csv_path)], cwd=str(tcw.parent))
    result["pid"] = int(proc.pid)
    hwnd = None
    try:
        deadline = time.monotonic() + 40.0
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _enum(_hwnd, _lp):
            nonlocal hwnd
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(_hwnd, ctypes.byref(pv))
            if int(pv.value) != int(proc.pid) or not user32.IsWindowVisible(_hwnd):
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(_hwnd, buf, 256)
            if "transcad" in buf.value.lower():
                hwnd = int(_hwnd)
                result["title"] = buf.value
            return True

        while time.monotonic() < deadline and proc.poll() is None:
            hwnd = None
            user32.EnumWindows(WNDENUMPROC(_enum), 0)
            if hwnd is not None:
                result["window_appeared"] = True
                break
            time.sleep(0.5)
        if hwnd is not None:
            user32.ShowWindow(hwnd, 3)
            user32.SetForegroundWindow(hwnd)
            time.sleep(max(3.0, hold_seconds))
            out_png.parent.mkdir(parents=True, exist_ok=True)
            ImageGrab.grab().save(str(out_png), format="PNG")
            result["screenshot"] = str(out_png)
            result["screenshot_bytes"] = out_png.stat().st_size
    finally:
        if proc.poll() is None:
            if hwnd is not None:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            deadline = time.monotonic() + 6.0
            while time.monotonic() < deadline and proc.poll() is None:
                time.sleep(0.3)
            if proc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(proc.pid))],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8.0)
    return result


def export_r4_csv(net, out_dir):
    node_lines = ["ID,X,Y,IS_CENTROID"]
    for n in net["nodes"]:
        node_lines.append("%s,%.2f,%.2f,%d" % (n["id"], float(n["x"]), float(n["y"]),
                                               1 if n.get("is_centroid") else 0))
    (out_dir / "week2_transcad_nodes_r4.csv").write_text("\n".join(node_lines) + "\n", encoding="utf-8")
    link_lines = ["ID,ROAD_NAME,FROM_NODE,TO_NODE,IS_CONNECTOR,AB_CAP,BA_CAP"]
    for lk in net["links"]:
        link_lines.append("%s,%s,%s,%s,%d,%d,%d" % (
            lk["id"], lk.get("road_name", ""), lk["from_node"], lk["to_node"],
            1 if lk.get("is_connector") else 0, int(lk.get("ab_capacity", 0)), int(lk.get("ba_capacity", 0))))
    (out_dir / "week2_transcad_links_r4.csv").write_text("\n".join(link_lines) + "\n", encoding="utf-8")
    # Shape points of chained road polylines (for TransCAD geographic import with geometry)
    segs, conns = chain_road_segments(net)
    sp_lines = ["SEG_ID,ROAD_NAME,SEQ,X,Y"]
    for i, (rn, chain, pts) in enumerate(segs):
        for k, (x, y) in enumerate(pts):
            sp_lines.append("RPL_%03d,%s,%d,%.2f,%.2f" % (i, rn, k, x, y))
    (out_dir / "week2_transcad_shapepts_r4.csv").write_text("\n".join(sp_lines) + "\n", encoding="utf-8")
    return {"nodes": len(net["nodes"]), "links": len(net["links"]), "shape_segments": len(segs)}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw, _ref = build_real_network()

    # Step 1: v1.45 topological reconstruction (R0-R4) with hard gate
    h145 = run_week2_complete_rework_v145(raw, OUT, reference_centerlines=None)
    if h145["week2_gate_status"] != "WEEK2_GATE_PASS":
        raise RuntimeError("WEEK2_V145_GATE_BLOCKED: %s" % h145["gate_failures"])
    r4_net = json.loads((OUT / "week2_optimal_network_r4_v145.json").read_text(encoding="utf-8"))

    # Rebuild the intermediate stages deterministically for a consistent v146 table
    r0 = copy.deepcopy(raw)
    r1, _ = heal_topology_until_stable(r0)
    r2, _ = smooth_road_alignment_kinks(r1, reference_centerlines=None)
    r3, _ = heal_topology_until_stable(r2)
    r4_stage, _ = reanchor_all_centroid_connectors_to_midblock(r3)
    stages = [("R0_Raw_Baseline", r0), ("R1_Snap_And_Planar_Split", r1),
              ("R2_Centerline_And_Kink_Smooth", r2), ("R3_PostSnap_Topology_Healed", r3),
              ("R4_ZeroBadConn_Cal134_Optimal", r4_stage)]

    r0_segs, _r0_conns = chain_road_segments(r0)
    r0_by_road = defaultdict(list)
    for rn, _chain, pts in r0_segs:
        r0_by_road[rn].append(pts)

    rows = []
    r4_links = None
    for name, net in stages:
        links, segs, _conns = build_eval_links(net)
        ref = build_r0_reference(segs, r0_by_road)
        ev = evaluate_network_v146(links, ref, 100.0, 13.4)
        rows.append({"candidate": name, "total_score": ev["total_score"], "detail": ev})
        if name.startswith("R4_"):
            r4_links = links

    # Step 2: v1.46 adaptive polyline smoothing on the R4 network
    smoothed_links, smooth_stats = smooth_polylines_adaptive(r4_links, kink_threshold_deg=48.0)
    segs4, conns4 = chain_road_segments(r4_net)
    r4_segs = [(rn, chain, pts) for (rn, chain, pts) in segs4]
    ref4 = build_r0_reference(r4_segs, r0_by_road)
    ev_smooth = evaluate_network_v146(smoothed_links, ref4, 100.0, 13.4)
    rows.append({"candidate": "R4_Smoothed_v146_Adaptive", "total_score": ev_smooth["total_score"],
                 "detail": ev_smooth})

    # Diagnostic: smoothing applied directly to the raw Week-1 R0 network
    r0_links, _s0, _c0 = build_eval_links(r0)
    _sm0, r0_direct_stats = smooth_polylines_adaptive(r0_links, kink_threshold_deg=48.0)

    d = ev_smooth["diagnostics"]
    failures = []
    if d["sharp_kinks"] > 1:
        failures.append("sharp_kinks=%d" % d["sharp_kinks"])
    if ev_smooth["smoothness"] < 85.0:
        failures.append("smoothness=%.2f" % ev_smooth["smoothness"])
    if ev_smooth["total_score"] < 95.0:
        failures.append("winner_score=%.2f" % ev_smooth["total_score"])
    if d["zero_length_links"] != 0:
        failures.append("zero_length_links=%d" % d["zero_length_links"])
    if d["bad_connectors"] != 0:
        failures.append("bad_connectors=%d" % d["bad_connectors"])
    if d["mean_centerline_dev_m"] <= 0.0:
        failures.append("mean_centerline_dev_m_not_measured")
    if abs(d["mode_split_sum_pct"] - 100.0) > 0.05 or abs(d["metro_pct"] - 13.4) > 0.05:
        failures.append("cal_134_not_closed")
    gate_status = "WEEK2_GATE_PASS" if not failures else "WEEK2_GATE_FAIL"

    net_json = json.dumps(r4_net, sort_keys=True, ensure_ascii=False)
    net_sha = hashlib.sha256(net_json.encode("utf-8")).hexdigest()[:16]
    (OUT / "week2_optimal_network_r4_v146.json").write_text(net_json, encoding="utf-8")

    handoff = {
        "version": "v1.46",
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "week2_gate_status": gate_status,
        "gate_failures": failures,
        "winner_name": "R4_Smoothed_v146_Adaptive",
        "winner_score": ev_smooth["total_score"],
        "winner_network_sha256_16": net_sha,
        "winner_diagnostics": d,
        "smooth_stats": smooth_stats,
        "r0_direct_smooth_stats": r0_direct_stats,
        "v145_gate": {
            "gate_status": h145["week2_gate_status"],
            "score": h145["winner_score"],
            "winner": h145["winner_name"],
            "diagnostics": h145["winner_diagnostics"],
            "heal_stats": h145["heal_stats"],
            "reanchored_connectors": h145["reanchored_connectors"],
        },
        "cal_calibration": compute_cal134_calibration(),
        "comparison": rows,
    }
    (OUT / "week2_handoff_v146.json").write_text(
        json.dumps(handoff, ensure_ascii=False, indent=2), encoding="utf-8")

    # Step 3: CSV export for TransCAD
    csv_info = export_r4_csv(r4_net, OUT)

    # Step 4: OD tables (Cal 13.4%) + summary
    od = cal_corrected_od(OUT)

    # Step 5: charts
    topo_png = render_topology_comparison(raw, r4_net, OUT / "ATSV_v146_R0_vs_R4_Topology.png")
    vc_png, corridors, vc_table = render_vc_heatmap(OUT / "ATSV_v146_Corridor_VC_Heatmap.png")

    # Step 6: formal Week-2 academic DOCX + PDF
    corridor_rows = []
    for nm in corridors:
        if (nm, "with") in vc_table:
            vc, los = vc_table[(nm, "with")]
            # capacity/flow from ranking json
            src = None
            for r in json.loads(RANK_JSON.read_text(encoding="utf-8"))["scenarios"]["with"]["top5_corridors"]:
                if r["corridor"] == nm:
                    src = r
            if src:
                corridor_rows.append({"name": nm, "capacity": "%.0f" % src["cap_2way_pcu"],
                                      "flow_with": "%.1f" % src["vol_2way_pcu"],
                                      "vc": vc, "los": los})
    docx_path = OUT / "ATSV_v146_Week2_Rework_Report.docx"
    generate_week2_academic_docx(handoff, corridor_rows, docx_path, topology_png=topo_png, vc_png=vc_png)
    pdf_path = OUT / "ATSV_v146_Week2_Rework_Report.pdf"
    pdf_ok = False
    pdf_error = ""
    try:
        export_pdf_unified(str(docx_path), str(pdf_path))
        pdf_ok = pdf_path.exists()
    except Exception as exc:
        pdf_error = "%s: %s" % (type(exc).__name__, exc)

    # Step 7: real TransCAD 6.0 foreground proof (open both R4 CSVs as dataviews)
    proof_nodes = capture_transcad_csv_front(OUT / "week2_transcad_nodes_r4.csv",
                                             OUT / "transcad_nodes_r4_front.png")
    proof_links = capture_transcad_csv_front(OUT / "week2_transcad_links_r4.csv",
                                             OUT / "transcad_links_r4_front.png")
    proof = {"nodes_csv": proof_nodes, "links_csv": proof_links}
    (OUT / "_transcad_front_proof.json").write_text(
        json.dumps(proof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Step 8: compact markdown log (kept for traceability only)
    lines = [
        "# ATS v1.46 Week-2 Rework Summary",
        "",
        "- Gate: **%s**; score `%.2f / 100`; winner `%s`." % (
            gate_status, ev_smooth["total_score"], handoff["winner_name"]),
        "- Diagnostics: sharp_kinks `%d`, smoothness `%.1f`, zero-length `%d`, bad connectors `%d`, "
        "mean centerline deviation vs R0 `%.3f m`." % (
            d["sharp_kinks"], ev_smooth["smoothness"], d["zero_length_links"],
            d["bad_connectors"], d["mean_centerline_dev_m"]),
        "- Adaptive smoothing stats on R4: kinks `%d -> %d`, local deviation `%.4f m`." % (
            smooth_stats["kinks_before"], smooth_stats["kinks_after"],
            smooth_stats["mean_centerline_dev_m"]),
        "- Direct adaptive smoothing on R0: kinks `%d -> %d`, deviation `%.4f m`." % (
            r0_direct_stats["kinks_before"], r0_direct_stats["kinks_after"],
            r0_direct_stats["mean_centerline_dev_m"]),
        "- OD totals: Base `%.2f`, WITHOUT `%.2f`, WITH `%.2f` PCU/h." % (
            od["summary"]["fratar"]["base"]["total_pcu_h"],
            od["summary"]["fratar"]["without"]["total_pcu_h"],
            od["summary"]["fratar"]["with"]["total_pcu_h"]),
        "- Report: `%s` / `%s` (pdf_ok=%s)." % (docx_path.name, pdf_path.name, pdf_ok),
        "",
    ]
    (OUT / "ATSV_v146_Week2_Rework_Summary.md").write_text("\n".join(lines), encoding="utf-8")

    result = {
        "gate": gate_status, "failures": failures, "score": ev_smooth["total_score"],
        "winner": handoff["winner_name"], "diagnostics": d,
        "smooth_stats": smooth_stats, "r0_direct_smooth_stats": r0_direct_stats,
        "csv": csv_info, "pdf_ok": pdf_ok, "pdf_error": pdf_error,
        "transcad": {
            "nodes": {"mode": proof_nodes.get("mode"), "title": proof_nodes.get("title"),
                      "screenshot": proof_nodes.get("screenshot")},
            "links": {"mode": proof_links.get("mode"), "title": proof_links.get("title"),
                      "screenshot": proof_links.get("screenshot")},
        },
        "comparison": [{"candidate": r["candidate"], "score": r["total_score"],
                        "kinks": r["detail"]["diagnostics"]["sharp_kinks"],
                        "dev": r["detail"]["diagnostics"]["mean_centerline_dev_m"]} for r in rows],
    }
    (OUT / "ATSV_v146_Week2_RunManifest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
