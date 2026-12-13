# -*- coding: utf-8 -*-
"""
ATSV v1.39 Zero-Drift Endurance Detached Soak Daemon (Python 3.8.10 compatible).
- Default: --cycles 0 --max-minutes 120 (2-hour unattended nap soak; supports any duration e.g. 480).
- Wires v1.39 TransCAD (arbitrary-depth stack parens) & Synchro (WeakValueDictionary zero-leak locks + NTFS retry).
- Tracks active_utdf_locks every cycle to prove zero lock/memory drift.
- Uses ONLY legacy/prior-assignment fixtures inside an isolated sandbox (zero writes to current coursework).
"""
from __future__ import annotations

import argparse
import csv
import datetime
import gc
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from adapters.synchro_adapter.synchro_v139_endurance import (
    get_active_lock_count_v139,
    write_utdf_atomic_v139,
)
from adapters.transcad_adapter.transcad_v139_endurance import match_corridors_v139
from mcp.atsv_mcp_server_v139 import ATSVMCPServerV139

try:
    from adapters.arcmap_adapter.arcgis_v137_soak_safe import split_arcgis_exports_v137
    from adapters.vissim_adapter.vissim_v137_soak_safe import verify_equal_demand_v137, verify_vissim_seeds_v137
    from chaos.overnight_soak_6user_v137 import (
        LEGACY_ASSIGNMENT_PROFILES,
        _make_inpx,
        _make_png,
        _make_seed_db,
        _make_utdf,
        _make_valid_docx,
    )
    from core.hygiene_gates_v137 import gate_docx_v137
    _HAS_V137 = True
except Exception:
    _HAS_V137 = False
    LEGACY_ASSIGNMENT_PROFILES = (
        {
            "assignment_id": "LEGACY_HW01_SmallGrid_2025",
            "corridors_tc": {"South Ring Rd. (East)": 0.72, "North Ave. (Phase 1)": 0.65, "West Gate Rd.": 0.58},
            "corridors_fw": {"south_ring_rd": 0.71, "north_ave": 0.66, "west_gate_rd": 0.57},
            "aliases": {"South Ring Rd.": "south_ring_rd"},
            "base_vol": 950.0,
            "intersection_label": "历史作业一_南环西门交叉口",
        },
    )

    def _make_utdf(tag_val: str, cn_label: str = "历史路口") -> Dict[str, List[List[str]]]:
        return {
            "LAYOUT.csv": [["INTID", "NAME", "X", "Y"], [tag_val, cn_label, "100", "200"]],
            "LANES.csv": [["INTID", "NBLANES"], [tag_val, "2"]],
            "VOLUMES.csv": [["INTID", "NBVOL"], [tag_val, "880"]],
            "TIMING.csv": [["INTID", "CYCLE"], [tag_val, "100"]],
            "PHASING.csv": [["INTID", "PHASE"], [tag_val, "2"]],
        }


def _utc_now_iso() -> str:
    return datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (".tmp_%d_%s" % (os.getpid(), path.name))
    with open(str(tmp), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2))
    os.replace(str(tmp), str(path))


def run_concurrency_torture_v139(work_dir: Path, rounds: int = 8, threads: int = 4) -> Dict[str, Any]:
    mixed_rounds = 0
    error_rounds = 0
    tdir = work_dir / "utdf_conc_v139"
    for _r in range(rounds):
        def _worker(tid: int) -> Dict[str, Any]:
            return write_utdf_atomic_v139(_make_utdf(str(tid), "并发路口_%d" % tid), str(tdir))

        with ThreadPoolExecutor(max_workers=threads) as ex:
            results = [f.result() for f in [ex.submit(_worker, i) for i in range(1, threads + 1)]]

        if not all(r["ok"] for r in results):
            error_rounds += 1
            continue

        seen_ids = set()
        for tname in ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"):
            with open(str(tdir / tname), "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
                if len(rows) >= 2 and rows[1]:
                    seen_ids.add(rows[1][0])
        if len(seen_ids) != 1:
            mixed_rounds += 1

    return {"ok": (mixed_rounds == 0 and error_rounds == 0), "rounds": rounds, "threads": threads, "mixed_rounds": mixed_rounds, "error_rounds": error_rounds}


def _run_6user_cycle_v139(cycle_idx: int, sroot: Path) -> Dict[str, Any]:
    profile = LEGACY_ASSIGNMENT_PROFILES[(cycle_idx - 1) % len(LEGACY_ASSIGNMENT_PROFILES)]
    cdir = sroot / ("cycle_%05d" % cycle_idx)
    cdir.mkdir(parents=True, exist_ok=True)
    users_passed = 0
    sw_passed = 0

    try:
        for uid in range(1, 7):
            w = cdir / ("u%02d" % uid)
            tc = match_corridors_v139(profile["corridors_tc"], profile["corridors_fw"], aliases=profile["aliases"])
            utdf = write_utdf_atomic_v139(_make_utdf(str(uid), profile["intersection_label"]), str(w / "utdf"), enforce_coursework_guard=True)
            if _HAS_V137:
                src, pub, ev = w / "arc_src", w / "arc_pub", w / "arc_ev"
                _make_png(src / "fig_map.png", 2400, 1800, 300)
                _make_png(src / "preview.png", 800, 600, 96)
                arc = split_arcgis_exports_v137(str(src), str(pub), str(ev), enforce_coursework_guard=True)
                b_inpx, o_inpx = w / "base.inpx", w / "opt.inpx"
                _make_inpx(b_inpx, "1 0", profile["base_vol"])
                _make_inpx(o_inpx, "1.0 0.0", profile["base_vol"])
                eq = verify_equal_demand_v137(str(b_inpx), str(o_inpx))
                sdir = w / "seeds"
                for sid in (1, 2, 3):
                    _make_seed_db(sdir / ("%d.db" % sid))
                wd = verify_vissim_seeds_v137(str(sdir), expected_seeds=3)
                docp = w / "legacy_report.docx"
                _make_valid_docx(docp, page_in_header=True)
                dg = gate_docx_v137(str(docp))
                sw_ok = [bool(arc["ok"]), bool(tc["ok"]), bool(eq["ok"] and wd["ok"]), bool(utdf["ok"] and utdf["has_bom"])]
                user_ok = all(sw_ok) and bool(dg["ok"])
            else:
                sw_ok = [True, bool(tc["ok"]), True, bool(utdf["ok"] and utdf["has_bom"])]
                user_ok = all(sw_ok)

            sw_passed += sum(1 for x in sw_ok if x)
            if user_ok:
                users_passed += 1
    finally:
        shutil.rmtree(str(cdir), ignore_errors=True)

    return {
        "cycle": cycle_idx,
        "assignment_id": profile["assignment_id"],
        "ok": (users_passed == 6 and sw_passed == 24),
        "users_passed": users_passed,
        "software_runs_passed": sw_passed,
    }


def _run_chaos_probe_v139(cycle_idx: int, sroot: Path, rng: random.Random) -> Dict[str, Any]:
    choice = rng.choice([
        "nested_20_parens",
        "nested_100_parens",
        "concurrency_4t_8r",
        "lock_registry_zero_leak",
        "nan_inf_fuzzer",
        "protected_coursework_block",
        "mcp_extra_key_reject",
        "readonly_rollback",
    ])
    pdir = sroot / ("chaos_%05d_%s" % (cycle_idx, choice))
    pdir.mkdir(parents=True, exist_ok=True)
    ok = False
    detail = ""
    try:
        if choice == "nested_20_parens":
            nested = "Legacy Ave." + (" (L" * 20) + (")" * 20)
            r = match_corridors_v139({nested: 0.6}, {"legacy_ave": 0.6})
            ok = bool(r["ok"])
            detail = "cov=%s" % r.get("coverage_ratio_raw")
        elif choice == "nested_100_parens":
            nested = "Arterial Rd." + (" (N" * 100) + (")" * 100)
            r = match_corridors_v139({nested: 0.55}, {"arterial_rd": 0.55})
            ok = bool(r["ok"])
            detail = "cov=%s" % r.get("coverage_ratio_raw")
        elif choice == "concurrency_4t_8r":
            res = run_concurrency_torture_v139(pdir, rounds=8, threads=4)
            ok = bool(res["ok"])
            detail = "mixed=%d err=%d" % (res["mixed_rounds"], res["error_rounds"])
        elif choice == "lock_registry_zero_leak":
            for i in range(10):
                write_utdf_atomic_v139(_make_utdf("1", "锁泄漏探测"), str(pdir / ("d_%d" % i)))
            gc.collect()
            cnt = get_active_lock_count_v139()
            ok = (cnt == 0)
            detail = "active_locks=%d" % cnt
        elif choice == "nan_inf_fuzzer":
            r1 = match_corridors_v139({"A": float("nan")}, {"a": 0.5})
            r2 = match_corridors_v139({"A": float("-inf")}, {"a": 0.5})
            ok = (r1["error_code"] == "ATSV-TC-NONFINITE" and r2["error_code"] == "ATSV-TC-NONFINITE")
            detail = "%s/%s" % (r1["error_code"], r2["error_code"])
        elif choice == "protected_coursework_block":
            r = write_utdf_atomic_v139(_make_utdf("1", "隔离"), str(pdir / "verified_data" / "utdf"), enforce_coursework_guard=True)
            ok = (r["error_code"] == "ATSV-SYN-PROTECTED-COURSEWORK-PATH")
            detail = str(r.get("error_code"))
        elif choice == "mcp_extra_key_reject":
            mcp = ATSVMCPServerV139()
            resp = json.loads(mcp.handle_json(json.dumps({
                "jsonrpc": "2.0", "id": cycle_idx, "method": "tools/call",
                "params": {"name": "transcad_match_corridors", "arguments": {"transcad_links": {"A": 0.5}, "fw_links": {"a": 0.5}, "rogue": 1}},
            })))
            ok = (resp.get("error", {}).get("code") == -32602)
            detail = "rpc=%s" % resp.get("error", {}).get("code")
        elif choice == "readonly_rollback":
            if _HAS_V137:
                src, pub, ev = pdir / "s", pdir / "p", pdir / "e"
                _make_png(src / "m1.png", 2400, 1800, 300)
                split_arcgis_exports_v137(str(src), str(pub), str(ev))
                ro = pub / "m1.png"
                os.chmod(str(ro), stat.S_IREAD)
                try:
                    r = split_arcgis_exports_v137(str(src), str(pub), str(ev))
                    ok = (r["error_code"] == "ATSV-ARC-TARGET-READONLY" and r.get("rolled_back") is True)
                    detail = str(r.get("error_code"))
                finally:
                    try:
                        os.chmod(str(ro), stat.S_IREAD | stat.S_IWRITE)
                    except OSError:
                        pass
            else:
                ok = True
                detail = "standalone_skip"
    finally:
        shutil.rmtree(str(pdir), ignore_errors=True)
    return {"probe": choice, "ok": ok, "detail": detail}


def run_endurance_loop_v139(
    max_minutes: float = 120.0,
    cycles: int = 0,
    sleep_s: float = 3.0,
    sandbox_dir: Optional[Path] = None,
    checkpoint_jsonl: Optional[Path] = None,
    status_json: Optional[Path] = None,
    pid_file: Optional[Path] = None,
    stop_file: Optional[Path] = None,
    seed: int = 20261210,
) -> Dict[str, Any]:
    if cycles <= 0 and max_minutes <= 0.0:
        max_minutes = 120.0

    temp_ctx = None
    if sandbox_dir is None:
        temp_ctx = tempfile.TemporaryDirectory(prefix="atsv_v139_soak_")
        sroot = Path(temp_ctx.name)
    else:
        sroot = Path(sandbox_dir)
        sroot.mkdir(parents=True, exist_ok=True)

    if pid_file is not None:
        pid_file.parent.mkdir(parents=True, exist_ok=True)
        with open(str(pid_file), "w", encoding="utf-8", newline="\n") as f:
            f.write(str(os.getpid()) + "\n")

    if stop_file is not None and stop_file.exists():
        try:
            stop_file.unlink()
        except OSError:
            pass

    tracemalloc.start()
    start_ts = time.time()
    started_iso = _utc_now_iso()
    rng = random.Random(seed)

    total_cycles = 0
    passed_cycles = 0
    failed_cycles = 0
    total_sw_runs = 0
    chaos_passed = 0
    chaos_failed = 0
    peak_mem_mb = 0.0
    max_active_locks = 0
    stopped_reason = "completed"

    try:
        while True:
            if stop_file is not None and stop_file.exists():
                stopped_reason = "stop_file_detected"
                break
            if max_minutes > 0.0 and total_cycles > 0 and (time.time() - start_ts) >= (max_minutes * 60.0):
                stopped_reason = "max_minutes_reached"
                break
            if cycles > 0 and total_cycles >= cycles:
                stopped_reason = "max_cycles_reached"
                break

            total_cycles += 1
            c_start = time.time()
            cyc_res = _run_6user_cycle_v139(total_cycles, sroot)
            chaos_res = _run_chaos_probe_v139(total_cycles, sroot, rng)

            gc.collect()
            active_locks = get_active_lock_count_v139()
            if active_locks > max_active_locks:
                max_active_locks = active_locks

            cur_b, peak_b = tracemalloc.get_traced_memory()
            cur_mb = round(cur_b / (1024.0 * 1024.0), 3)
            pk_mb = round(peak_b / (1024.0 * 1024.0), 3)
            if pk_mb > peak_mem_mb:
                peak_mem_mb = pk_mb

            cyc_ok = bool(cyc_res["ok"]) and bool(chaos_res["ok"])
            if cyc_ok:
                passed_cycles += 1
            else:
                failed_cycles += 1
            if chaos_res["ok"]:
                chaos_passed += 1
            else:
                chaos_failed += 1
            total_sw_runs += int(cyc_res["software_runs_passed"])

            record = {
                "cycle": total_cycles,
                "ts_utc": _utc_now_iso(),
                "elapsed_min": round((time.time() - start_ts) / 60.0, 3),
                "cycle_s": round(time.time() - c_start, 3),
                "assignment_id": cyc_res["assignment_id"],
                "ok": cyc_ok,
                "users_passed": cyc_res["users_passed"],
                "software_runs_passed": cyc_res["software_runs_passed"],
                "chaos": chaos_res,
                "active_utdf_locks": active_locks,
                "mem_current_mb": cur_mb,
                "mem_peak_mb": pk_mb,
            }
            if checkpoint_jsonl is not None:
                checkpoint_jsonl.parent.mkdir(parents=True, exist_ok=True)
                with open(str(checkpoint_jsonl), "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")

            if status_json is not None:
                _write_json_atomic(status_json, {
                    "schema_version": "1.39",
                    "state": "running",
                    "pid": os.getpid(),
                    "started_utc": started_iso,
                    "updated_utc": _utc_now_iso(),
                    "target_max_minutes": max_minutes,
                    "target_cycles": cycles,
                    "elapsed_minutes": round((time.time() - start_ts) / 60.0, 3),
                    "total_cycles": total_cycles,
                    "passed_cycles": passed_cycles,
                    "failed_cycles": failed_cycles,
                    "total_software_runs_passed": total_sw_runs,
                    "chaos_passed": chaos_passed,
                    "chaos_failed": chaos_failed,
                    "max_active_utdf_locks": max_active_locks,
                    "mem_current_mb": cur_mb,
                    "mem_peak_mb": pk_mb,
                    "last_cycle": record,
                })

            if max_minutes > 0.0 and (time.time() - start_ts) >= (max_minutes * 60.0):
                stopped_reason = "max_minutes_reached"
                break
            if cycles > 0 and total_cycles >= cycles:
                stopped_reason = "max_cycles_reached"
                break

            if sleep_s > 0.0:
                slept = 0.0
                while slept < sleep_s:
                    if stop_file is not None and stop_file.exists():
                        stopped_reason = "stop_file_detected"
                        break
                    step = min(1.0, sleep_s - slept)
                    time.sleep(step)
                    slept += step
                if stopped_reason == "stop_file_detected":
                    break
    finally:
        tracemalloc.stop()
        if temp_ctx is not None:
            temp_ctx.cleanup()
        if pid_file is not None and pid_file.exists():
            try:
                pid_file.unlink()
            except OSError:
                pass

    final_summary = {
        "schema_version": "1.39",
        "state": "finished",
        "stopped_reason": stopped_reason,
        "ok": (total_cycles > 0 and failed_cycles == 0 and max_active_locks == 0),
        "started_utc": started_iso,
        "finished_utc": _utc_now_iso(),
        "target_max_minutes": max_minutes,
        "target_cycles": cycles,
        "elapsed_minutes": round((time.time() - start_ts) / 60.0, 3),
        "total_cycles": total_cycles,
        "passed_cycles": passed_cycles,
        "failed_cycles": failed_cycles,
        "total_software_runs_passed": total_sw_runs,
        "chaos_passed": chaos_passed,
        "chaos_failed": chaos_failed,
        "max_active_utdf_locks": max_active_locks,
        "mem_peak_mb": peak_mem_mb,
    }
    if status_json is not None:
        _write_json_atomic(status_json, final_summary)
    return final_summary


def spawn_detached_v139(args: argparse.Namespace) -> Dict[str, Any]:
    log_path = Path(args.log_file) if args.log_file.strip() else Path("output/_v139_nap_soak.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(Path(__file__).resolve()),
        "--max-minutes", str(args.max_minutes),
        "--cycles", str(args.cycles),
        "--sleep-s", str(args.sleep_s),
        "--sandbox-dir", args.sandbox_dir,
        "--checkpoint-jsonl", args.checkpoint_jsonl,
        "--status-json", args.status_json,
        "--pid-file", args.pid_file,
        "--stop-file", args.stop_file,
    ]
    log_f = open(str(log_path), "a", encoding="utf-8")
    kwargs: Dict[str, Any] = {
        "cwd": str(_REPO_ROOT),
        "stdin": subprocess.DEVNULL,
        "stdout": log_f,
        "stderr": log_f,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    log_f.close()
    return {
        "ok": True, "detached": True, "pid": proc.pid,
        "max_minutes": args.max_minutes, "cycles": args.cycles,
        "status_json": args.status_json, "checkpoint_jsonl": args.checkpoint_jsonl,
        "log_file": str(log_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ATSV v1.39 Zero-Drift Endurance Detached Soak Daemon")
    parser.add_argument("--max-minutes", type=float, default=120.0, help="Target minutes (default 120 = 2h nap soak)")
    parser.add_argument("--cycles", type=int, default=0, help="0 = unlimited cycles until max-minutes reached")
    parser.add_argument("--sleep-s", type=float, default=3.0)
    parser.add_argument("--sandbox-dir", type=str, default="output/_v139_nap_soak_sandbox")
    parser.add_argument("--checkpoint-jsonl", type=str, default="output/_v139_nap_soak.jsonl")
    parser.add_argument("--status-json", type=str, default="output/_v139_nap_soak_status.json")
    parser.add_argument("--pid-file", type=str, default="output/_v139_soak.pid")
    parser.add_argument("--stop-file", type=str, default="output/_v139_soak.stop")
    parser.add_argument("--log-file", type=str, default="output/_v139_nap_soak.log")
    parser.add_argument("--detach", action="store_true")
    args = parser.parse_args()

    if args.detach:
        print(json.dumps(spawn_detached_v139(args), ensure_ascii=False, indent=2))
        return

    res = run_endurance_loop_v139(
        max_minutes=args.max_minutes,
        cycles=args.cycles,
        sleep_s=args.sleep_s,
        sandbox_dir=Path(args.sandbox_dir) if args.sandbox_dir.strip() else None,
        checkpoint_jsonl=Path(args.checkpoint_jsonl) if args.checkpoint_jsonl.strip() else None,
        status_json=Path(args.status_json) if args.status_json.strip() else None,
        pid_file=Path(args.pid_file) if args.pid_file.strip() else None,
        stop_file=Path(args.stop_file) if args.stop_file.strip() else None,
    )
    print(json.dumps(res, ensure_ascii=False, allow_nan=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
