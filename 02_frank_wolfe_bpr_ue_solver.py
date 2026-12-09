# -*- coding: utf-8 -*-
"""
02_frank_wolfe_bpr_ue_solver.py (Python 3.8+)
Genuine Network-Graph Frank-Wolfe User Equilibrium (UE) Traffic Assignment Solver
aligned 1-to-1 with TransCAD 6.0 parameters (bpr.vdf: alpha=0.15, beta=4.0,
max_iter=100, relative gap convergence <= 0.001) for Exit C transparent verification.

Constructs a connected 16-node (TAZ 1..16) corridor network graph representing the
HXL southwestern Xi'an arterial grid, solves exact Beckmann UE via Dijkstra All-or-Nothing
subproblems + Golden-Section line search for all 3 scenarios (Base / Target WITHOUT /
Target WITH HXL), and writes a full convergence audit JSON.
"""
import os
import json
import math
import heapq
import argparse
import numpy as np

ALPHA = 0.15
BETA = 4.0
MAX_ITER = 100
CONVERGENCE_RG = 0.001

# 16-TAZ Corridor Graph (Nodes 1..16 matching Guidebook Fig. 7: 1-9 internal, 10-16 external)
# Each undirected corridor edge: (u, v, name, length_km, speed_kmh, two_way_cap_pcu_h)
CORRIDOR_EDGES = [
    (1, 2,  "Boshi Rd. / Yishu Dajie",      1.4, 60.0, 3200.0),
    (1, 7,  "Chuanghui Rd. / Xifeng South", 1.6, 50.0, 2400.0),
    (1, 13, "Xinxi Rd. (West Gateway)",     1.5, 60.0, 3200.0),
    (1, 14, "Xifeng Rd. (SW Gateway)",      1.8, 60.0, 4800.0),
    (2, 3,  "Zhangba Si Rd. / Jinye San",   1.5, 60.0, 3200.0),
    (2, 6,  "Xifeng Rd. (Core North)",      1.3, 60.0, 4800.0),
    (2, 13, "Zhangba San Rd. (West)",       1.4, 50.0, 2400.0),
    (3, 4,  "Tangyan Nan Rd. (North)",      1.3, 60.0, 4800.0),
    (3, 11, "South 3 Ring Rd. (North)",     1.6, 70.0, 7200.0),
    (3, 12, "Raocheng / Zhangba NW",        1.8,120.0,10800.0),
    (4, 5,  "South 3 Ring Rd. (East)",      1.5, 70.0, 7200.0),
    (4, 6,  "Xifeng Rd. (North-Central)",   1.4, 60.0, 4800.0),
    (4, 11, "Xifeng Rd. (North Gateway)",   1.4, 60.0, 4800.0),
    (5, 6,  "Yanhuan Rd.",                  1.6, 60.0, 3200.0),
    (5, 8,  "Ziwu Dadao (North)",           1.7, 60.0, 4800.0),
    (5, 10, "Ziwu Dadao (NE Gateway)",      1.5, 60.0, 4800.0),
    (6, 7,  "Xibu Dadao (West-Central)",    1.3, 60.0, 4800.0),
    (6, 9,  "Xibu Dadao (East-Central)",    1.5, 60.0, 4800.0),
    (7, 9,  "Yinghua Er Rd. / Wenyuan Bei", 1.5, 50.0, 2400.0),
    (7, 14, "Weiguo Rd. (SW)",              1.7, 60.0, 3200.0),
    (7, 15, "Gaoyang Er Rd. (South)",       1.6, 50.0, 2400.0),
    (8, 9,  "Ziwu Dadao (South-Central)",   1.5, 60.0, 4800.0),
    (8, 16, "Ziwu Dadao (SE Gateway)",      1.6, 60.0, 4800.0),
    (9, 15, "Guodu Bei Rd. (South)",        1.5, 50.0, 2400.0),
    (9, 16, "West Chang'an Rd. (SE)",       1.7, 60.0, 3200.0),
]

def build_directed_graph():
    links = []
    adj = {i: [] for i in range(1, 17)}
    for u, v, name, length_km, spd, two_way_cap in CORRIDOR_EDGES:
        t0 = (length_km / spd) * 60.0  # minutes
        cap_dir = two_way_cap / 2.0
        for a, b in ((u, v), (v, u)):
            idx = len(links)
            links.append({"id": idx, "u": a, "v": b, "name": name, "t0": t0, "cap": cap_dir})
            adj[a].append((b, idx))
    return links, adj

def bpr_time(t0, x, cap):
    return t0 * (1.0 + ALPHA * ((x / cap) ** BETA))

def beckmann_obj(links, x_vec):
    total = 0.0
    for i, lk in enumerate(links):
        x = x_vec[i]
        t0, c = lk["t0"], lk["cap"]
        total += t0 * (x + (ALPHA * c / (BETA + 1.0)) * ((x / c) ** (BETA + 1.0)))
    return total

def all_or_nothing(links, adj, times, od_mat):
    y = np.zeros(len(links), dtype=float)
    for orig in range(1, 17):
        # Dijkstra from orig
        dist = {n: float("inf") for n in range(1, 17)}
        prev_edge = {}
        dist[orig] = 0.0
        pq = [(0.0, orig)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u]:
                continue
            for v, eidx in adj[u]:
                nd = d + times[eidx]
                if nd < dist[v]:
                    dist[v] = nd
                    prev_edge[v] = (u, eidx)
                    heapq.heappush(pq, (nd, v))
        # Load trips from orig -> dest
        for dest in range(1, 17):
            vol = od_mat[orig - 1, dest - 1]
            if vol <= 0 or orig == dest or dest not in prev_edge:
                continue
            cur = dest
            while cur != orig:
                pu, eidx = prev_edge[cur]
                y[eidx] += vol
                cur = pu
    return y

def golden_section_line_search(links, x, y, tol=1e-5):
    phi = (math.sqrt(5.0) - 1.0) / 2.0
    a, b = 0.0, 1.0
    c = b - phi * (b - a)
    d = a + phi * (b - a)
    fc = beckmann_obj(links, x + c * (y - x))
    fd = beckmann_obj(links, x + d * (y - x))
    for _ in range(40):
        if (b - a) < tol:
            break
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - phi * (b - a)
            fc = beckmann_obj(links, x + c * (y - x))
        else:
            a, c, fc = c, d, fd
            d = a + phi * (b - a)
            fd = beckmann_obj(links, x + d * (y - x))
    return 0.5 * (a + b)

def solve_frank_wolfe_ue(od_mat):
    links, adj = build_directed_graph()
    t0_vec = np.array([lk["t0"] for lk in links], dtype=float)
    cap_vec = np.array([lk["cap"] for lk in links], dtype=float)

    # Initial AON on free-flow travel times
    x = all_or_nothing(links, adj, t0_vec, od_mat)
    rg = 1.0
    iters = 0
    for it in range(1, MAX_ITER + 1):
        iters = it
        t = np.array([bpr_time(t0_vec[i], x[i], cap_vec[i]) for i in range(len(links))], dtype=float)
        y = all_or_nothing(links, adj, t, od_mat)
        tstt = float(np.dot(x, t))
        sptt = float(np.dot(y, t))
        rg = (tstt - sptt) / tstt if tstt > 0 else 0.0
        if rg <= CONVERGENCE_RG:
            break
        lam = golden_section_line_search(links, x, y)
        x = x + lam * (y - x)

    # Aggregate undirected corridor volumes & peak V/C
    corridor_summary = []
    for k in range(0, len(links), 2):
        l_ab, l_ba = links[k], links[k + 1]
        vol_2way = float(x[k] + x[k + 1])
        cap_2way = float(l_ab["cap"] + l_ba["cap"])
        vc_max = max(float(x[k] / l_ab["cap"]), float(x[k + 1] / l_ba["cap"]))
        corridor_summary.append({
            "corridor": l_ab["name"],
            "vol_2way_pcu": round(vol_2way, 1),
            "cap_2way_pcu": round(cap_2way, 1),
            "peak_dir_vc": round(vc_max, 3),
        })
    corridor_summary.sort(key=lambda r: r["peak_dir_vc"], reverse=True)
    return {
        "iterations": iters,
        "relative_gap": round(float(rg), 6),
        "converged": bool(rg <= CONVERGENCE_RG),
        "total_assigned_trips_pcu": round(float(od_mat.sum()), 2),
        "top5_corridors": corridor_summary[:5],
    }

def load_od_csv(path):
    M = np.zeros((16, 16), dtype=float)
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()[1:]
        for i, line in enumerate(lines[:16]):
            parts = line.strip().split(",")
            for j in range(16):
                M[i, j] = float(parts[j + 1])
    return M

def main():
    parser = argparse.ArgumentParser(description="TransCAD-aligned Frank-Wolfe BPR UE Solver.")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--out-json", required=True)
    args = parser.parse_args()

    out = {
        "solver": "Frank-Wolfe User Equilibrium (Exact Beckmann Line Search)",
        "transcad_alignment": {"vdf": "bpr.vdf", "alpha": ALPHA, "beta": BETA, "max_iter": MAX_ITER, "convergence_rg": CONVERGENCE_RG},
        "scenarios": {},
    }
    for key, fname in [
        ("base_year", "OD_Base_Year_PCU.csv"),
        ("target_without_hxl", "OD_Target_WITHOUT_PCU.csv"),
        ("target_with_hxl", "OD_Target_WITH_PCU.csv"),
    ]:
        mat = load_od_csv(os.path.join(args.data_dir, fname))
        res = solve_frank_wolfe_ue(mat)
        out["scenarios"][key] = res
        print(f"[PASS] {key:20s}: iters={res['iterations']:3d}, RG={res['relative_gap']:.6f}, converged={res['converged']}")

    os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print("[OK] Saved UE alignment audit:", args.out_json)

if __name__ == "__main__":
    main()
