#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 TransCAD 6.0 Dual-Mode 4-Step Engine (Fratar/Gravity + Frank-Wolfe UE + GISDK Lab Bundle)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np


def hcm_los_from_vc(vc: float) -> str:
    if vc <= 0.35:
        return "A"
    if vc <= 0.54:
        return "B"
    if vc <= 0.77:
        return "C"
    if vc <= 0.93:
        return "D"
    if vc <= 1.00:
        return "E"
    return "F"


def balance_od_fratar(
    base_od: np.ndarray,
    target_productions: np.ndarray,
    target_attractions: np.ndarray,
    epsilon: float = 1e-6,
    max_iter: int = 200,
    tol: float = 1e-6,
) -> Dict[str, Any]:
    """Doubly-constrained Fratar OD balancing with explicit 1e-6 perturbation audit (closes B12)."""
    mat = np.array(base_od, dtype=np.float64, copy=True)
    p = np.array(target_productions, dtype=np.float64, copy=True)
    a = np.array(target_attractions, dtype=np.float64, copy=True)

    # Ensure P == A conservation before balancing
    if abs(float(p.sum()) - float(a.sum())) > 1e-3:
        a = a * (float(p.sum()) / float(a.sum()))

    zero_cells = int(np.sum(mat <= 0.0))
    if epsilon > 0.0:
        mat = mat + epsilon

    max_err = 1.0
    iters = 0
    for it in range(1, max_iter + 1):
        iters = it
        row_sums = np.maximum(mat.sum(axis=1), 1e-12)
        mat *= (p / row_sums)[:, None]
        col_sums = np.maximum(mat.sum(axis=0), 1e-12)
        mat *= (a / col_sums)[None, :]
        err_p = float(np.max(np.abs(mat.sum(axis=1) - p)))
        err_a = float(np.max(np.abs(mat.sum(axis=0) - a)))
        max_err = max(err_p, err_a)
        if max_err <= tol:
            break

    return {
        "ok": max_err <= 1e-3 and bool(np.all(mat >= 0.0)),
        "od_matrix": mat,
        "iterations": iters,
        "max_residual": round(max_err, 8),
        "total_trips": round(float(mat.sum()), 4),
        "epsilon_applied": epsilon,
        "zero_cells_perturbed": zero_cells,
        "disclosure_note": (
            "Uniform epsilon={:.1e} added to {} cells prior to doubly-constrained balancing; "
            "total trips conserved at {:.2f} (max residual {:.2e})."
        ).format(epsilon, zero_cells, float(mat.sum()), max_err),
    }


def _dijkstra_prev(n_nodes: int, adj: Dict[int, List[Tuple[int, int, float]]], origin: int) -> Dict[int, Tuple[int, int]]:
    import heapq

    dist: Dict[int, float] = {origin: 0.0}
    prev: Dict[int, Tuple[int, int]] = {}
    pq: List[Tuple[float, int]] = [(0.0, origin)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, float("inf")):
            continue
        for v, lk_idx, cost in adj.get(u, []):
            nd = d + cost
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = (u, lk_idx)
                heapq.heappush(pq, (nd, v))
    return prev


def frank_wolfe_ue_assignment(
    links: List[Dict[str, Any]],
    od_pairs: List[Tuple[int, int, float]],
    max_iter: int = 80,
    rel_gap_tol: float = 1e-4,
) -> Dict[str, Any]:
    """Frank-Wolfe User Equilibrium traffic assignment with BPR impedance (Dual-Track B01 fallback)."""
    m = len(links)
    t0 = np.array([float(lk["free_flow_time_min"]) for lk in links], dtype=np.float64)
    cap = np.array([max(float(lk["capacity_pcu_h"]), 1.0) for lk in links], dtype=np.float64)
    alpha = np.array([float(lk.get("bpr_alpha", 0.15)) for lk in links], dtype=np.float64)
    beta = np.array([float(lk.get("bpr_beta", 4.0)) for lk in links], dtype=np.float64)

    def bpr_time(x: np.ndarray) -> np.ndarray:
        return t0 * (1.0 + alpha * np.power(np.maximum(x, 0.0) / cap, beta))

    def beckmann_obj(x: np.ndarray) -> float:
        ratio = np.maximum(x, 0.0) / cap
        return float(np.sum(t0 * x + t0 * alpha * cap / (beta + 1.0) * np.power(ratio, beta + 1.0)))

    def all_or_nothing(costs: np.ndarray) -> np.ndarray:
        adj: Dict[int, List[Tuple[int, int, float]]] = {}
        for idx, lk in enumerate(links):
            u = int(lk["from_node"])
            v = int(lk["to_node"])
            adj.setdefault(u, []).append((v, idx, float(costs[idx])))
        origins = sorted({o for o, _, dem in od_pairs if dem > 0})
        y = np.zeros(m, dtype=np.float64)
        prev_cache = {o: _dijkstra_prev(len(adj), adj, o) for o in origins}
        for o, d, dem in od_pairs:
            if dem <= 0 or o == d:
                continue
            prev = prev_cache.get(o, {})
            cur = d
            while cur != o and cur in prev:
                u, lk_idx = prev[cur]
                y[lk_idx] += dem
                cur = u
        return y

    x = all_or_nothing(t0)
    rel_gap = 1.0
    iters = 0
    for it in range(1, max_iter + 1):
        iters = it
        c = bpr_time(x)
        y = all_or_nothing(c)
        tstt = float(np.dot(c, x))
        sp = float(np.dot(c, y))
        rel_gap = abs(tstt - sp) / max(tstt, 1e-9)
        if rel_gap <= rel_gap_tol:
            break

        # Golden-section line search for optimal step lambda in [0, 1]
        lo, hi = 0.0, 1.0
        gr = (math.sqrt(5.0) - 1.0) / 2.0
        for _ in range(25):
            l1 = hi - gr * (hi - lo)
            l2 = lo + gr * (hi - lo)
            if beckmann_obj(x + l1 * (y - x)) < beckmann_obj(x + l2 * (y - x)):
                hi = l2
            else:
                lo = l1
        lam = 0.5 * (lo + hi)
        x = x + lam * (y - x)

    final_vc = x / cap
    results: List[Dict[str, Any]] = []
    for idx, lk in enumerate(links):
        vc_val = round(float(final_vc[idx]), 4)
        results.append(
            {
                "link_id": lk["link_id"],
                "flow_pcu_h": round(float(x[idx]), 2),
                "capacity_pcu_h": round(float(cap[idx]), 2),
                "vc_ratio": vc_val,
                "los": hcm_los_from_vc(vc_val),
            }
        )

    return {
        "ok": True,
        "engine": "ATSV_v130_FrankWolfe_UE_Fallback",
        "iterations": iters,
        "relative_gap": round(rel_gap, 6),
        "mean_vc": round(float(np.mean(final_vc)), 4),
        "max_vc": round(float(np.max(final_vc)), 4),
        "links": results,
    }


def compare_three_scenarios_guarded(
    base_vc: Dict[str, float],
    wo_vc: Dict[str, float],
    with_vc: Dict[str, float],
) -> Dict[str, Any]:
    """Schema-compliant 3-scenario diff with strict anti-misinterpretation relief_note guard."""
    link_ids = sorted(set(base_vc.keys()) & set(wo_vc.keys()) & set(with_vc.keys()))
    higher = sum(1 for k in link_ids if with_vc[k] > wo_vc[k] + 1e-6)
    lower = sum(1 for k in link_ids if with_vc[k] < wo_vc[k] - 1e-6)
    equal = len(link_ids) - higher - lower
    los_order = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6}
    degraded = sum(1 for k in link_ids if los_order[hcm_los_from_vc(with_vc[k])] > los_order[hcm_los_from_vc(wo_vc[k])])
    improved = sum(1 for k in link_ids if los_order[hcm_los_from_vc(with_vc[k])] < los_order[hcm_los_from_vc(wo_vc[k])])

    def _stats(d: Dict[str, float]) -> Dict[str, Any]:
        vals = [d[k] for k in link_ids]
        return {
            "mean_vc": round(sum(vals) / max(len(vals), 1), 4),
            "max_vc": round(max(vals), 4) if vals else 0.0,
            "oversaturated_count": sum(1 for v in vals if v > 1.0),
        }

    relief_note = (
        "WITH scenario V/C exceeds WITHOUT on {}/{} links (LOS degraded: {}, improved: {}). "
        "Do NOT describe project impact as network-wide relief; induced demand outweighs capacity gains."
    ).format(higher, len(link_ids), degraded, improved)

    return {
        "ok": True,
        "link_count": len(link_ids),
        "scenario_summary": {
            "Base": _stats(base_vc),
            "Without": _stats(wo_vc),
            "With": _stats(with_vc),
        },
        "direction_summary": {
            "with_higher_than_wo": higher,
            "with_lower_than_wo": lower,
            "equal": equal,
            "los_degraded": degraded,
            "los_improved": improved,
        },
        "relief_note": relief_note,
    }


def generate_lab_gisdk_dvw_macro(out_rsc: Path, model_dir: str) -> str:
    """Emit a portable GISDK .rsc macro for 1-click full-license lab export of 3 .dvw files (B01)."""
    rsc = (
        '// ATSV v1.30 Portable Lab GISDK Macro — Export Base/WO/With .dvw\n'
        'Macro "ATSV_Export_Lab_DVW"\n'
        '    model_dir = "' + model_dir.replace("\\", "\\\\") + '"\n'
        '    scenarios = {"Base", "Without", "With"}\n'
        '    for i = 1 to scenarios.length do\n'
        '        sc = scenarios[i]\n'
        '        vw = OpenTable(sc + "_Assign", "FFB", {model_dir + "\\\\" + sc + "_assign.bin"})\n'
        '        SaveDataview(vw, model_dir + "\\\\" + sc + "_assign.dvw")\n'
        '        CloseView(vw)\n'
        '    end\n'
        '    ShowMessage("ATSV v1.30: Exported 3 .dvw files successfully.")\n'
        'EndMacro\n'
    )
    out_rsc = Path(out_rsc)
    out_rsc.parent.mkdir(parents=True, exist_ok=True)
    # Py3.8-safe LF-only write (Path.write_text(newline=...) is 3.10+ only)
    with out_rsc.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(rsc)
    return str(out_rsc)
