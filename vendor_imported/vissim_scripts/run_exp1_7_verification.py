"""Isolated End-to-End Rerun Verification Runner for Experiments 1–7.

Features:
- 100% Read-Only on experiments/ and deliverables/: copies target .inpx models into
  runs/e2e_exp1_7_rerun/<UTC_ts>/models/ before running.
- Supports --scope representative (12 models spanning Exp 1, 2, 3, 4.1, 4.2, 5.1, 5.2,
  5.3, 6.1, 6.2, and Exp 7 PlanA/PlanB) OR --scope full (all runnable models across Exp 1-7).
- Supports --dry-run (offline validation & sandbox verification) and --live (real Vissim 2026).
- Fixes S19 NEW-5 by explicitly reporting both speed_kmh and speed_ms (= speed_kmh / 3.6)
  for pedestrian Exp7 models, and NEW-6 by using pure Python (zero bash heredocs).
- Automatically compares rerun metrics against sealed baseline CSVs and writes
  rerun_verification_report.md + rerun_metrics.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPRESENTATIVE_STEMS = (
    "Exp1_A1_Bike00",
    "Exp1_C1_NoOpening",
    "Exp2_MMN_Low400",
    "Exp2_Bulk_450",
    "Exp3_CA",
    "Exp4_High_Diff_S",
    "Exp4_Corridor_LagLag",
    "Exp5_Gap_800",
    "Exp5_WV_080",
    "Exp5_MG_2500",
    "Exp6_1_OD",
    "Exp6_2_High_Acc",
    "Exp7_PlanA_Mid",
    "Exp7_PlanB_Mid",
)

EXCLUDED_MODEL_STEMS = {"Exp1_Separated"}


def discover_models(repo_root: Path, scope: str) -> List[Tuple[str, Path]]:
    """Return list of (exp_tag, inpx_path) across experiments/Exp*/models/*.inpx."""
    all_models: List[Tuple[str, Path]] = []
    for p in sorted(repo_root.glob("experiments/Exp*/models/*.inpx")):
        if p.stem in EXCLUDED_MODEL_STEMS:
            continue
        exp_tag = p.parents[1].name  # e.g., Exp1, Exp5, Exp7
        all_models.append((exp_tag, p))

    if scope == "full":
        return all_models

    rep_set = set(REPRESENTATIVE_STEMS)
    selected = [(tag, p) for tag, p in all_models if p.stem in rep_set]
    # Fallback: if naming differs, pick first 2 models per experiment folder
    if not selected and all_models:
        by_exp: Dict[str, List[Tuple[str, Path]]] = {}
        for tag, p in all_models:
            by_exp.setdefault(tag, []).append((tag, p))
        for tag in sorted(by_exp):
            selected.extend(by_exp[tag][:2])
    return selected


def load_baseline_index(repo_root: Path) -> Dict[str, Dict[str, float]]:
    """Load sealed baseline metrics from results/all_summary.csv or summary_*.csv if present."""
    index: Dict[str, Dict[str, float]] = {}
    candidates = list(repo_root.glob("results/all_summary.csv")) + list(repo_root.glob("**/summary_*.csv"))
    for cp in candidates:
        if "runs" in cp.parts or "incoming_pack" in str(cp):
            continue
        try:
            with cp.open("r", encoding="utf-8-sig", errors="replace") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    scen = (row.get("scenario") or row.get("model") or "").strip()
                    if not scen:
                        continue
                    rec: Dict[str, float] = {}
                    for k, target in (
                        ("speed_mean", "speed_mean"),
                        ("speed_all_mean", "speed_mean"),
                        ("speed_ms", "speed_ms"),
                        ("delay_mean", "delay_mean"),
                        ("delay_all_mean", "delay_mean"),
                        ("travt_mean", "travt_mean"),
                        ("throughput_mean", "throughput_mean"),
                        ("throughput", "throughput_mean"),
                    ):
                        raw = row.get(k)
                        if raw not in (None, ""):
                            try:
                                rec[target] = float(raw)
                            except ValueError:
                                pass
                    if rec:
                        index[scen] = rec
        except Exception:
            continue
    return index


def run_verification(
    repo_root: Path,
    scope: str = "representative",
    live: bool = False,
    fail_fast: bool = False,
    tolerance_pct: float = 5.0,
) -> Dict[str, Any]:
    kit_root = repo_root / "skills" / "universal-desktop-automation"
    scripts_root = repo_root / "scripts"
    for p in (kit_root, scripts_root):
        if p.exists() and str(p) not in sys.path:
            sys.path.insert(0, str(p))

    from adapters.vissim_reference.adapter import VissimAdapter

    config_root = kit_root / "config"
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    sandbox_root = repo_root / "runs" / "e2e_exp1_7_rerun" / f"{ts}_{scope}"
    sandbox_models = sandbox_root / "models"
    sandbox_runs = sandbox_root / "runsets"
    sandbox_models.mkdir(parents=True, exist_ok=True)
    sandbox_runs.mkdir(parents=True, exist_ok=True)

    models = discover_models(repo_root, scope=scope)
    if not models:
        return {"ok": False, "error": f"No .inpx models found under {repo_root / 'experiments'}"}

    baseline = load_baseline_index(repo_root)
    adapter = VissimAdapter(
        config_root=config_root,
        runs_root=sandbox_runs,
        dry_run=not live,
    )

    if live and adapter.resolve_executable() is None:
        return {
            "ok": False,
            "error_code": "VISSIM_NOT_INSTALLED",
            "error": "Cannot run --live: Vissim 2026 executable not found in VISSIM_EXE or config candidates.",
        }

    records: List[Dict[str, Any]] = []
    t_all_start = time.monotonic()

    for idx, (exp_tag, src_inpx) in enumerate(models, start=1):
        dst_inpx = sandbox_models / src_inpx.name
        shutil.copy2(src_inpx, dst_inpx)
        mode = "pedestrian" if exp_tag.lower() == "exp7" else "vehicle"
        exp_key = "Exp7" if mode == "pedestrian" else "default"

        t0 = time.monotonic()
        res = adapter.run_end_to_end(dst_inpx, experiment_key=exp_key)
        elapsed = round(time.monotonic() - t0, 2)

        row: Dict[str, Any] = {
            "index": idx,
            "exp": exp_tag,
            "model": src_inpx.stem,
            "mode": mode,
            "live": live,
            "ok": bool(res.get("ok")),
            "elapsed_sec": elapsed,
            "n_runs": 0,
            "speed_kmh": None,
            "speed_ms": None,
            "delay_s": None,
            "travt_s": None,
            "throughput_vph": None,
            # NEW-5: 行人基线为 m/s（speed_ms_mean），车辆基线为 km/h（speed_mean），不可混用
            "baseline_speed": (
                baseline.get(src_inpx.stem, {}).get("speed_ms")
                if mode == "pedestrian"
                else baseline.get(src_inpx.stem, {}).get("speed_mean")
            ),
            "delta_speed_pct": None,
            "error": "",
        }

        if live and res.get("ok"):
            # Re-parse explicitly with mode (vehicle/pedestrian) so Exp7 uses pedestrian signature
            manifest_path = res.get("run", {}).get("manifest_path")
            parsed = adapter.parse_result(manifest_path=manifest_path, mode=mode)
            if parsed.get("ok"):
                m = parsed.get("metrics", {})
                row["n_runs"] = parsed.get("n_runs", 0)
                spd_raw = m.get("speed_mean")
                row["speed_kmh"] = spd_raw
                row["speed_ms"] = round(spd_raw / 3.6, 4) if spd_raw is not None else None
                row["delay_s"] = m.get("delay_mean")
                row["travt_s"] = m.get("travt_mean")
                row["throughput_vph"] = m.get("throughput_mean")
                b_spd = row["baseline_speed"]
                # NEW-5: 行人统一换算到 m/s 后再与 m/s 基线比较
                cur_spd = row["speed_ms"] if mode == "pedestrian" else spd_raw
                if cur_spd is not None and b_spd and b_spd > 0:
                    row["delta_speed_pct"] = round(((cur_spd - b_spd) / b_spd) * 100.0, 2)
            else:
                row["ok"] = False
                row["error"] = parsed.get("error", "Parse failed")
        elif not res.get("ok"):
            row["error"] = json.dumps(res.get("detail", res), ensure_ascii=False)[:300]

        records.append(row)
        print(f"[{idx}/{len(models)}] {exp_tag}/{src_inpx.stem} -> ok={row['ok']} ({elapsed}s)")
        if not row["ok"] and fail_fast:
            break

    total_elapsed = round(time.monotonic() - t_all_start, 2)
    passed = sum(1 for r in records if r["ok"])
    failed = len(records) - passed

    # Write CSV
    csv_path = sandbox_root / "rerun_metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        fields = [
            "index", "exp", "model", "mode", "live", "ok", "elapsed_sec", "n_runs",
            "speed_kmh", "speed_ms", "delay_s", "travt_s", "throughput_vph",
            "baseline_speed", "delta_speed_pct", "error",
        ]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(records)

    # Write Markdown verification report
    md_path = sandbox_root / "rerun_verification_report.md"
    lines = [
        f"# VISSIM Exp 1–7 Full Automation Rerun Verification Report",
        "",
        f"- **Timestamp (UTC)**: `{ts}`",
        f"- **Mode**: `{'LIVE (Vissim 2026)' if live else 'DRY-RUN (Offline Validation)'}`",
        f"- **Scope**: `{scope}` ({len(records)} models)",
        f"- **Result**: **{passed}/{len(records)} PASS**, {failed} FAIL (Total elapsed: {total_elapsed} s)",
        f"- **Sandbox Directory**: `{sandbox_root}` (`experiments/` and `deliverables/` untouched)",
        "",
        "| # | Exp | Model | Mode | Status | n_runs | Speed (km/h) | Speed (m/s) | Delay / TravT (s) | Throughput (veh/h or ped/h) | Δ vs Baseline | Elapsed (s) |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in records:
        st = "PASS" if r["ok"] else "FAIL"
        dt_val = r["travt_s"] if r["mode"] == "pedestrian" else r["delay_s"]
        delta_str = f"{r['delta_speed_pct']:+.2f}%" if r["delta_speed_pct"] is not None else "—"
        lines.append(
            f"| {r['index']} | {r['exp']} | `{r['model']}` | {r['mode']} | {st} | {r['n_runs']} | "
            f"{r['speed_kmh'] if r['speed_kmh'] is not None else '—'} | "
            f"{r['speed_ms'] if r['speed_ms'] is not None else '—'} | "
            f"{dt_val if dt_val is not None else '—'} | "
            f"{r['throughput_vph'] if r['throughput_vph'] is not None else '—'} | "
            f"{delta_str} | {r['elapsed_sec']} |"
        )
    if failed > 0:
        lines.extend(["", "## Failures", ""])
        for r in records:
            if not r["ok"]:
                lines.append(f"- `{r['exp']}/{r['model']}`: {r['error']}")

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "ok": failed == 0,
        "scope": scope,
        "live": live,
        "total": len(records),
        "passed": passed,
        "failed": failed,
        "elapsed_sec": total_elapsed,
        "report_md": str(md_path),
        "metrics_csv": str(csv_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Isolated Exp 1-7 Automation Verification Rerun")
    parser.add_argument("--repo-root", default=".", help="Path to VISSIM repository root")
    parser.add_argument("--scope", choices=["representative", "full"], default="representative")
    parser.add_argument("--live", action="store_true", help="Execute real Vissim 2026 runs (default: dry-run)")
    parser.add_argument("--fail-fast", action="store_true", help="Stop immediately on first failure")
    args = parser.parse_args()

    res = run_verification(Path(args.repo_root).resolve(), scope=args.scope, live=args.live, fail_fast=args.fail_fast)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
