# -*- coding: utf-8 -*-
"""
ATSV v1.38 8-hour overnight soak post-run summarizer.

Reads output/_v138_overnight_8h.jsonl (per-cycle records) and
output/_v138_overnight_8h_status.json, then writes:
  output/_v138_8h_result_summary.md   human readable summary + issue list
  output/_v138_8h_result_summary.json machine readable rollup

Safe to run while the daemon is still alive (it will report state=running and
mark the run as partial). Python 3.8.10 compatible, read-only on inputs.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
JSONL = REPO / "output" / "_v138_overnight_8h.jsonl"
STATUS = REPO / "output" / "_v138_overnight_8h_status.json"

TARGET_MIN = 480.0


def _load_jsonl(path):
    recs = []
    if not path.exists():
        return recs
    with open(str(path), "r", encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln:
                continue
            try:
                recs.append(json.loads(ln))
            except ValueError:
                # Torn tail line while daemon is actively appending: skip.
                continue
    return recs


def _fmt(v, nd=2):
    if v is None:
        return "n/a"
    try:
        return ("%." + str(nd) + "f") % float(v)
    except (TypeError, ValueError):
        return str(v)


def build():
    recs = _load_jsonl(JSONL)
    status = {}
    if STATUS.exists():
        try:
            status = json.loads(STATUS.read_text(encoding="utf-8"))
        except ValueError:
            status = {"state": "unreadable"}

    issues = []
    cycles = len(recs)
    failed = [r for r in recs if not r.get("ok")]
    # Split: core (6 users x 4 software) failure vs chaos-probe failure.
    core_failed = [r for r in recs if int(r.get("software_runs_passed") or 0) < 24 or int(r.get("users_passed") or 0) < 6]
    chaos_only_failed = [r for r in failed if r not in core_failed]
    sw_total = sum(int(r.get("software_runs_passed") or 0) for r in recs)
    chaos_fail = [r for r in recs if not (r.get("chaos") or {}).get("ok")]
    mem_peaks = [float(r.get("mem_peak_mb") or 0.0) for r in recs]
    mem_cur = [float(r.get("mem_current_mb") or 0.0) for r in recs]
    cycle_s = [float(r.get("cycle_s") or 0.0) for r in recs]
    elapsed_min = max([float(r.get("elapsed_min") or 0.0) for r in recs] or [0.0])

    # chaos probe distribution
    probe_stats = {}
    for r in recs:
        c = r.get("chaos") or {}
        name = c.get("probe", "unknown")
        d = probe_stats.setdefault(name, {"runs": 0, "ok": 0, "fail": 0})
        d["runs"] += 1
        if c.get("ok"):
            d["ok"] += 1
        else:
            d["fail"] += 1

    # stall detection: gap between consecutive cycles
    max_gap = 0.0
    for i in range(1, len(recs)):
        prev = float(recs[i - 1].get("elapsed_min") or 0.0)
        cur = float(recs[i].get("elapsed_min") or 0.0)
        gap = (cur - prev) * 60.0
        if gap > max_gap:
            max_gap = gap

    # memory drift: use "current" (live) memory, NOT peak.
    # Peak is monotonic non-decreasing by definition, so a peak-based drift always looks positive.
    mem_drift = None
    mem_slope_per_1k = None
    mem_proj_3x = None
    if len(mem_cur) >= 20:
        k = max(2, len(mem_cur) // 5)
        mem_drift = sum(mem_cur[-k:]) / float(k) - sum(mem_cur[:k]) / float(k)
        n = len(mem_cur)
        mx = (n - 1) / 2.0
        my = sum(mem_cur) / float(n)
        den = sum((i - mx) ** 2 for i in range(n))
        if den > 0:
            slope = sum((i - mx) * (mem_cur[i] - my) for i in range(n)) / den
            mem_slope_per_1k = slope * 1000.0
            # extrapolate to 3x the observed duration (8h run -> 24h) as a boundedness check
            mem_proj_3x = mem_cur[-1] + slope * (n * 2)

    if core_failed:
        issues.append(
            {
                "id": "I-01",
                "severity": "high",
                "title": "本体流程失败（6 用户 x 4 软件未全通）",
                "detail": "失败 %d 轮：%s" % (len(core_failed), [r.get("cycle") for r in core_failed][:20]),
            }
        )
    if chaos_only_failed:
        agg = {}
        for r in chaos_only_failed:
            name = (r.get("chaos") or {}).get("probe", "unknown")
            agg[name] = agg.get(name, 0) + 1
        issues.append(
            {
                "id": "I-02",
                "severity": "medium",
                "title": "混沌探针命中弱点（本体 24/24 已通过）",
                "detail": "共 %d 轮由探针判负，按探针：%s" % (len(chaos_only_failed), agg),
            }
        )
    if mem_slope_per_1k is not None and mem_drift is not None and mem_slope_per_1k > 0.2 and mem_drift > 1.0:
        issues.append(
            {
                "id": "I-03",
                "severity": "low",
                "title": "内存线性漂移（无平台期，长跑需观察）",
                "detail": "每千轮 +%.2f MB，8h 内上涨 %.2f MB，按同一斜率外推 24h 约 %.1f MB；"
                "已定位到一个确定来源：_TARGET_LOCKS 按目标路径登记 RLock 且从不淘汰"
                % (mem_slope_per_1k or 0.0, mem_drift or 0.0, mem_proj_3x or 0.0),
            }
        )
    if max_gap > 300.0:
        issues.append(
            {
                "id": "I-04",
                "severity": "medium",
                "title": "轮次间隔异常拉长",
                "detail": "最大间隔 %.0f 秒，疑似被挂起或磁盘/锁阻塞" % max_gap,
            }
        )
    state = status.get("state", "missing")
    if state == "running" and elapsed_min < TARGET_MIN:
        issues.append(
            {
                "id": "I-05",
                "severity": "info",
                "title": "压测尚未跑满 8 小时",
                "detail": "当前 state=running，已跑 %.1f 分钟 / 目标 %.0f 分钟" % (elapsed_min, TARGET_MIN),
            }
        )
    if state == "finished" and status.get("stopped_reason") != "max_minutes_reached":
        issues.append(
            {
                "id": "I-06",
                "severity": "medium",
                "title": "非时长到点退出",
                "detail": "stopped_reason=%s，未跑满目标时长" % status.get("stopped_reason"),
            }
        )

    rollup = {
        "schema_version": "1.38",
        "daemon_state": state,
        "stopped_reason": status.get("stopped_reason"),
        "target_minutes": TARGET_MIN,
        "elapsed_minutes": round(elapsed_min, 2),
        "coverage_pct": round(min(100.0, elapsed_min / TARGET_MIN * 100.0), 2),
        "cycles": cycles,
        "failed_cycles": len(failed),
        "core_failed_cycles": len(core_failed),
        "chaos_only_failed_cycles": len(chaos_only_failed),
        "software_runs_passed": sw_total,
        "chaos_runs": len(recs),
        "chaos_failed": len(chaos_fail),
        "probe_stats": probe_stats,
        "cycle_s_avg": round(sum(cycle_s) / len(cycle_s), 2) if cycle_s else None,
        "cycle_s_max": round(max(cycle_s), 2) if cycle_s else None,
        "mem_peak_mb": round(max(mem_peaks), 2) if mem_peaks else None,
        "mem_drift_mb": round(mem_drift, 2) if mem_drift is not None else None,
        "mem_slope_mb_per_1k": round(mem_slope_per_1k, 4) if mem_slope_per_1k is not None else None,
        "mem_proj_3x_mb": round(mem_proj_3x, 2) if mem_proj_3x is not None else None,
        "max_cycle_gap_s": round(max_gap, 1),
        "issues": issues,
        "records_tail": recs[-3:],
    }
    return rollup


def render_md(r):
    L = []
    L.append("# ATSV v1.38 8 小时后台过夜压测 — 结果汇总")
    L.append("")
    L.append("- 守护状态：`%s`" % r["daemon_state"])
    L.append("- 退出原因：`%s`" % r["stopped_reason"])
    L.append(
        "- 时长：%.2f 分钟 / 目标 %.0f 分钟（覆盖 %.2f%%）"
        % (r["elapsed_minutes"], r["target_minutes"], r["coverage_pct"])
    )
    L.append("")
    L.append("## 关键指标")
    L.append("")
    L.append("| 指标 | 数值 |")
    L.append("|---|---|")
    L.append("| 完成轮次 | %d |" % r["cycles"])
    L.append("| 失败轮次（合计） | %d |" % r["failed_cycles"])
    L.append("| 本体失败轮次（<24 遍） | %d |" % r["core_failed_cycles"])
    L.append("| 仅探针判负轮次 | %d |" % r["chaos_only_failed_cycles"])
    L.append("| 累计软件流程通过 | %d 遍 |" % r["software_runs_passed"])
    L.append("| 混沌攻击 | %d 次 / 失败 %d 次 |" % (r["chaos_runs"], r["chaos_failed"]))
    L.append("| 单轮耗时 均值/最大 | %s / %s 秒 |" % (_fmt(r["cycle_s_avg"]), _fmt(r["cycle_s_max"])))
    L.append("| 峰值内存 | %s MB |" % _fmt(r["mem_peak_mb"]))
    L.append("| 内存漂移（当前占用，末段-首段） | %s MB |" % _fmt(r["mem_drift_mb"]))
    L.append("| 内存斜率 | %s MB / 千轮 |" % _fmt(r["mem_slope_mb_per_1k"]))
    L.append("| 同斜率外推 24h | %s MB |" % _fmt(r["mem_proj_3x_mb"]))
    L.append("| 最大轮次间隔 | %.1f 秒 |" % r["max_cycle_gap_s"])
    L.append("")
    L.append("## 混沌探针分布")
    L.append("")
    L.append("| 探针 | 次数 | 防住 | 失败 |")
    L.append("|---|---|---|---|")
    for name in sorted(r["probe_stats"]):
        d = r["probe_stats"][name]
        L.append("| %s | %d | %d | %d |" % (name, d["runs"], d["ok"], d["fail"]))
    L.append("")
    L.append("## 问题清单")
    L.append("")
    if r["issues"]:
        L.append("| 编号 | 级别 | 问题 | 说明 |")
        L.append("|---|---|---|---|")
        for i in r["issues"]:
            L.append("| %s | %s | %s | %s |" % (i["id"], i["severity"], i["title"], i["detail"]))
    else:
        L.append("无。全部轮次与混沌攻击均通过。")
    L.append("")
    return "\n".join(L)


def main():
    r = build()
    out_json = REPO / "output" / "_v138_8h_result_summary.json"
    out_md = REPO / "output" / "_v138_8h_result_summary.md"
    out_json.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text(render_md(r), encoding="utf-8")
    print("state=%s cycles=%d failed=%d sw=%d elapsed=%.1fmin issues=%d"
          % (r["daemon_state"], r["cycles"], r["failed_cycles"],
             r["software_runs_passed"], r["elapsed_minutes"], len(r["issues"])))
    print("-> %s" % out_md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
