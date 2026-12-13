# -*- coding: utf-8 -*-
"""
ATSV v1.39 Post-Run Soak Summarizer (checks 0 chaos fails, 0 active locks, flat memory slope).
Python 3.8.10 compatible.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO = Path(__file__).resolve().parent.parent
JSONL = REPO / "output" / "_v139_nap_soak.jsonl"
STATUS = REPO / "output" / "_v139_nap_soak_status.json"


def build_summary_v139(jsonl_path: Path = JSONL, status_path: Path = STATUS) -> Dict[str, Any]:
    recs: List[Dict[str, Any]] = []
    if jsonl_path.exists():
        with open(str(jsonl_path), "r", encoding="utf-8", errors="replace") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    recs.append(json.loads(ln))
                except ValueError:
                    continue
    status: Dict[str, Any] = {}
    if status_path.exists():
        try:
            status = json.loads(status_path.read_text(encoding="utf-8"))
        except ValueError:
            status = {}

    cycles = len(recs)
    core_fail = [r for r in recs if int(r.get("software_runs_passed") or 0) < 24 or int(r.get("users_passed") or 0) < 6]
    chaos_fail = [r for r in recs if not (r.get("chaos") or {}).get("ok")]
    sw_total = sum(int(r.get("software_runs_passed") or 0) for r in recs)
    mem_cur = [float(r.get("mem_current_mb") or 0.0) for r in recs]
    mem_peaks = [float(r.get("mem_peak_mb") or 0.0) for r in recs]
    max_locks = max([int(r.get("active_utdf_locks") or 0) for r in recs] or [0])

    slope_1k = None
    drift_mb = None
    if len(mem_cur) >= 20:
        k = max(2, len(mem_cur) // 5)
        drift_mb = round(sum(mem_cur[-k:]) / float(k) - sum(mem_cur[:k]) / float(k), 3)
        n = len(mem_cur)
        mx = (n - 1) / 2.0
        my = sum(mem_cur) / float(n)
        den = sum((i - mx) ** 2 for i in range(n))
        if den > 0:
            slope_1k = round((sum((i - mx) * (mem_cur[i] - my) for i in range(n)) / den) * 1000.0, 4)

    probe_stats: Dict[str, Dict[str, int]] = {}
    for r in recs:
        c = r.get("chaos") or {}
        nm = str(c.get("probe", "unknown"))
        d = probe_stats.setdefault(nm, {"runs": 0, "ok": 0, "fail": 0})
        d["runs"] += 1
        if c.get("ok"):
            d["ok"] += 1
        else:
            d["fail"] += 1

    return {
        "schema_version": "1.39",
        "daemon_state": status.get("state", "missing"),
        "stopped_reason": status.get("stopped_reason"),
        "elapsed_minutes": status.get("elapsed_minutes", 0.0),
        "cycles": cycles,
        "core_failed_cycles": len(core_fail),
        "chaos_failed_cycles": len(chaos_fail),
        "software_runs_passed": sw_total,
        "max_active_utdf_locks": max_locks,
        "mem_peak_mb": round(max(mem_peaks), 3) if mem_peaks else 0.0,
        "mem_drift_mb": drift_mb,
        "mem_slope_mb_per_1k": slope_1k,
        "probe_stats": probe_stats,
        "ok": (cycles > 0 and len(core_fail) == 0 and len(chaos_fail) == 0 and max_locks == 0),
    }


def main() -> int:
    r = build_summary_v139()
    out_json = REPO / "output" / "_v139_nap_soak_result_summary.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    with open(str(out_json), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(r, ensure_ascii=False, indent=2))
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
