# -*- coding: utf-8 -*-
"""独立复核 Frank-Wolfe 求解器：不采信它自报的 RG，在收敛点上重新算一遍。"""
import sys, json, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
sys.path.insert(0, ".")
import numpy as np
import importlib.util

spec = importlib.util.spec_from_file_location("fw", "02_frank_wolfe_bpr_ue_solver.py")
fw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fw)

def rg_at(x, od):
    """在给定流量向量上重算相对间隙：(TSTT - SPTT)/TSTT。"""
    links, adj = fw.build_directed_graph()
    t = np.array([fw.bpr_time(lk["t0"], x[i], lk["cap"]) for i, lk in enumerate(links)])
    y = fw.all_or_nothing(links, adj, t, od)
    tstt = float(np.dot(x, t)); sptt = float(np.dot(y, t))
    return (tstt - sptt) / tstt if tstt > 0 else 0.0, tstt, sptt

print("== 复核 1：收敛点流量向量上的真实 RG ==")
for key, f in [("base_year","OD_Base_Year_PCU.csv"),("target_without_hxl","OD_Target_WITHOUT_PCU.csv"),("target_with_hxl","OD_Target_WITH_PCU.csv")]:
    od = fw.load_od_csv(os.path.join("verified_data", f))
    # 复刻求解主循环，但保存收敛后的 x
    links, adj = fw.build_directed_graph()
    t0v = np.array([lk["t0"] for lk in links]); capv = np.array([lk["cap"] for lk in links])
    x = fw.all_or_nothing(links, adj, t0v, od)
    it_done = 0
    for it in range(1, fw.MAX_ITER + 1):
        t = np.array([fw.bpr_time(t0v[i], x[i], capv[i]) for i in range(len(links))])
        y = fw.all_or_nothing(links, adj, t, od)
        g = (float(np.dot(x,t)) - float(np.dot(y,t))) / float(np.dot(x,t))
        it_done = it
        if g <= fw.CONVERGENCE_RG:
            break
        lam = fw.golden_section_line_search(links, x, y)
        x = x + lam * (y - x)
    rg_final, tstt, sptt = rg_at(x, od)
    print("  %-20s iters=%3d  报告RG=%.6f  收敛点上的RG=%.6f  TSTT=%.2f SPTT=%.2f  demand=%.2f"
          % (key, it_done, g, rg_final, tstt, sptt, od.sum()))

print("\n== 复核 2：需求守恒（AON 是否把全部 OD 都装上网络）==")
for key, f in [("base_year","OD_Base_Year_PCU.csv"),("target_with_hxl","OD_Target_WITH_PCU.csv")]:
    od = fw.load_od_csv(os.path.join("verified_data", f))
    links, adj = fw.build_directed_graph()
    t0v = np.array([lk["t0"] for lk in links])
    y = fw.all_or_nothing(links, adj, t0v, od)
    # 每个起点的最短路径树是否连通全 16 节点
    disconnected = []
    for orig in range(1, 17):
        import heapq
        dist={n: float("inf") for n in range(1,17)}; dist[orig]=0.0; pq=[(0.0,orig)]
        while pq:
            d,u=heapq.heappop(pq)
            if d>dist[u]: continue
            for v,e in adj[u]:
                nd=d+t0v[e]
                if nd<dist[v]: dist[v]=nd; heapq.heappush(pq,(nd,v))
        unreachable=[n for n in range(1,17) if dist[n]==float("inf")]
        if unreachable: disconnected.append((orig,unreachable))
    print("  %-20s demand=%.2f  AON装载=%.2f  不连通起点=%s"
          % (key, od.sum(), y.sum(), disconnected or "无"))

print("\n== 复核 3：FW 求解器自己报的走廊量 vs 项目 CSV ==")
audit = json.load(open("output/week2_fw_bpr_ue_audit.json", encoding="utf-8"))
for s in ("base_year","target_with_hxl"):
    print("  [%s] FW top1: %s = %.1f pcu (peak V/C %.3f)"
          % (s, audit["scenarios"][s]["top5_corridors"][0]["corridor"],
             audit["scenarios"][s]["top5_corridors"][0]["vol_2way_pcu"],
             audit["scenarios"][s]["top5_corridors"][0]["peak_dir_vc"]))
print("  项目 CSV 中 Xifeng Rd.: Base 3914.0 / WITH 5633.6 pcu (V/C 0.815 / 1.174)")
