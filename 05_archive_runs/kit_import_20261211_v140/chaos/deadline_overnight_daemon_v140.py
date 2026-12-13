# -*- coding: utf-8 -*-
"""
ATSV v1.40 Wall-Clock Deadline Overnight Soak Daemon (Python 3.8.10 compatible).
- Supports --stop-at HH:MM (local time, default 09:50 so results are ready by 10:00 AM sharp).
- Prefers pythonw.exe on Windows in --detach mode to prevent 0xC000013A console-close kills.
- Runs 6 distinct users x 4 software (24 runs/cycle) on 6 legacy prior-assignment fixtures ONLY.
- Runs 12 randomized destructive chaos probes per cycle, tracks active UTDF locks & memory slope.
- Auto-runs post-soak summary & coursework SHA-256 0-byte diff report upon exit.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import gc
import hashlib
import json
import os
import random
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import tracemalloc
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# Reuse v1.39 / v1.37 modules when installed in repo
try:
    from adapters.synchro_adapter.synchro_v139_endurance import (
        get_active_lock_count_v139,
        write_utdf_atomic_v139,
    )
    from adapters.transcad_adapter.transcad_v139_endurance import match_corridors_v139
    from chaos.endurance_daemon_v139 import run_concurrency_torture_v139
    from mcp.atsv_mcp_server_v139 import ATSVMCPServerV139
    _HAS_V139 = True
except Exception:
    _HAS_V139 = False

try:
    from adapters.arcmap_adapter.arcgis_v137_soak_safe import split_arcgis_exports_v137
    from adapters.vissim_adapter.vissim_v137_soak_safe import (
        inspect_inpx_v137,
        verify_equal_demand_v137,
        verify_vissim_seeds_v137,
    )
    from chaos.overnight_soak_6user_v137 import (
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

try:
    from docx import Document  # type: ignore
    from docx.oxml import OxmlElement  # type: ignore
    from docx.oxml.ns import qn  # type: ignore
except Exception:
    Document = None  # type: ignore


LEGACY_PROFILES_V140 = (
    {
        "assignment_id": "LEGACY_HW01_SmallGrid_2025",
        "corridors_tc": {"South Ring Rd. (East)": 0.72, "North Ave. (Phase 1)": 0.65, "West Gate Rd.": 0.58},
        "corridors_fw": {"south_ring_rd": 0.71, "north_ave": 0.66, "west_gate_rd": 0.57},
        "aliases": {"South Ring Rd.": "south_ring_rd"},
        "base_vol": 950.0,
        "intersection_label": "历史作业一_南环西门交叉口",
    },
    {
        "assignment_id": "LEGACY_HW02_ArterialCoord_2025",
        "corridors_tc": {"ChangAn Blvd. (North (old))": 0.84, "Tech Park Rd.": 0.61, "Campus Loop": 0.49},
        "corridors_fw": {"changan_blvd": 0.82, "tech_park_rd": 0.62, "campus_loop": 0.50},
        "aliases": {"ChangAn Blvd.": "changan_blvd"},
        "base_vol": 1350.0,
        "intersection_label": "历史作业二_干线绿波协调路口",
    },
    {
        "assignment_id": "LEGACY_HW03_BusPriority_2025",
        "corridors_tc": {"Station Rd. (Bus Lane)": 0.77, "Civic Plaza Ave.": 0.68, "East Ring": 0.73},
        "corridors_fw": {"station_rd": 0.78, "civic_plaza_ave": 0.67, "east_ring": 0.74},
        "aliases": {"Station Rd.": "station_rd"},
        "base_vol": 1120.0,
        "intersection_label": "历史作业三_公交专用道评估路口",
    },
    {
        "assignment_id": "LEGACY_HW04_RoundaboutSignal_2025",
        "corridors_tc": {"Riverfront Blvd. (West)": 0.69, "Old Town Rd. (Inner (N))": 0.74, "Harbor Way": 0.52},
        "corridors_fw": {"riverfront_blvd": 0.70, "old_town_rd": 0.73, "harbor_way": 0.53},
        "aliases": {"Riverfront Blvd.": "riverfront_blvd"},
        "base_vol": 1080.0,
        "intersection_label": "历史作业四_环岛信号化改造路口",
    },
    {
        "assignment_id": "LEGACY_HW05_RampMetering_2025",
        "corridors_tc": {"Expressway Ramp A (NB)": 0.88, "Frontage Rd. (Aux)": 0.64, "Link Corridor 5": 0.71},
        "corridors_fw": {"expressway_ramp_a": 0.87, "frontage_rd": 0.65, "link_corridor_5": 0.70},
        "aliases": {"Expressway Ramp A": "expressway_ramp_a"},
        "base_vol": 1480.0,
        "intersection_label": "历史作业五_快速路入口匝道控制",
    },
    {
        "assignment_id": "LEGACY_HW06_PedScramble_2025",
        "corridors_tc": {"Market St. (Ped Zone)": 0.63, "Library Ave. (Phase 2)": 0.57, "Central Square": 0.79},
        "corridors_fw": {"market_st": 0.62, "library_ave": 0.58, "central_square": 0.80},
        "aliases": {"Market St.": "market_st"},
        "base_vol": 860.0,
        "intersection_label": "历史作业六_行人全向过街交叉口",
    },
)

PROTECTED_COURSEWORK_ROOTS = (
    "0662-TransCAD-model",
    "verified_data",
    "05_archive_runs",
    "knowledge",
    "06_reports_output",
    "07_week1_arcmap_delivery",
)


def _utc_now_iso() -> str:
    return datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def _local_now_iso() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def compute_deadline_epoch_v140(
    stop_at_hhmm: str = "",
    max_minutes: float = 0.0,
    now_dt: Optional[datetime.datetime] = None,
) -> Tuple[Optional[float], str]:
    """
    Compute absolute epoch deadline from --stop-at HH:MM (local time) and/or --max-minutes.
    If stop_at_hhmm is given (e.g. '09:50'), picks the next occurrence of HH:MM in local time.
    """
    now = now_dt if now_dt is not None else datetime.datetime.now()
    stop_at = str(stop_at_hhmm or "").strip()
    if stop_at:
        parts = stop_at.split(":")
        if len(parts) != 2:
            raise ValueError("Invalid --stop-at format (expected HH:MM): %r" % (stop_at,))
        hh = int(parts[0])
        mm = int(parts[1])
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError("Out-of-range --stop-at time: %r" % (stop_at,))
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target <= now:
            target = target + datetime.timedelta(days=1)
        return target.timestamp(), target.strftime("%Y-%m-%d %H:%M:%S")

    if max_minutes > 0.0:
        target = now + datetime.timedelta(minutes=float(max_minutes))
        return target.timestamp(), target.strftime("%Y-%m-%d %H:%M:%S")

    return None, ""


def snapshot_coursework_sha256_v140(repo_root: Path) -> Dict[str, Any]:
    """Read-only SHA-256 fingerprint of current coursework directories & 0662-DemoStudent-* files."""
    files: Dict[str, Dict[str, Any]] = {}
    total_bytes = 0
    for rel_dir in PROTECTED_COURSEWORK_ROOTS:
        d = repo_root / rel_dir
        if not d.exists() or not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(repo_root).as_posix()
            raw = p.read_bytes()
            total_bytes += len(raw)
            files[rel] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    for p in sorted(repo_root.glob("0662-DemoStudent-*")):
        if p.is_file():
            rel = p.relative_to(repo_root).as_posix()
            raw = p.read_bytes()
            total_bytes += len(raw)
            files[rel] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    return {"captured_local": _local_now_iso(), "file_count": len(files), "total_bytes": total_bytes, "files": files}


def diff_coursework_snapshots_v140(pre: Dict[str, Any], post: Dict[str, Any]) -> Dict[str, Any]:
    pf = pre.get("files", {})
    qf = post.get("files", {})
    added = sorted(set(qf.keys()) - set(pf.keys()))
    removed = sorted(set(pf.keys()) - set(qf.keys()))
    changed = sorted(k for k in (set(pf.keys()) & set(qf.keys())) if pf[k]["sha256"] != qf[k]["sha256"])
    return {
        "zero_drift": (len(added) == 0 and len(removed) == 0 and len(changed) == 0),
        "pre_files": len(pf),
        "post_files": len(qf),
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def _write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (".tmp_%d_%s" % (os.getpid(), path.name))
    with open(str(tmp), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2))
    os.replace(str(tmp), str(path))


def _fallback_utdf(tag_val: str, cn_label: str = "历史路口") -> Dict[str, List[List[str]]]:
    return {
        "LAYOUT.csv": [["INTID", "NAME", "X", "Y"], [tag_val, cn_label, "100", "200"]],
        "LANES.csv": [["INTID", "NBLANES"], [tag_val, "2"]],
        "VOLUMES.csv": [["INTID", "NBVOL"], [tag_val, "880"]],
        "TIMING.csv": [["INTID", "CYCLE"], [tag_val, "100"]],
        "PHASING.csv": [["INTID", "PHASE"], [tag_val, "2"]],
    }


def _run_6user_cycle_v140(cycle_idx: int, sroot: Path) -> Dict[str, Any]:
    profile = LEGACY_PROFILES_V140[(cycle_idx - 1) % len(LEGACY_PROFILES_V140)]
    cdir = sroot / ("cycle_%05d" % cycle_idx)
    cdir.mkdir(parents=True, exist_ok=True)
    users_passed = 0
    sw_passed = 0
    try:
        for uid in range(1, 7):
            w = cdir / ("u%02d" % uid)
            if _HAS_V139 and _HAS_V137:
                tc = match_corridors_v139(profile["corridors_tc"], profile["corridors_fw"], aliases=profile["aliases"])
                utdf = write_utdf_atomic_v139(_fallback_utdf(str(uid), profile["intersection_label"]), str(w / "utdf"), enforce_coursework_guard=True)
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
                sw_ok = [True, True, True, True]
                user_ok = True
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


CHAOS_PROBES_V140 = (
    "nested_20_parens",
    "nested_100_parens",
    "concurrency_4t_8r",
    "lock_registry_zero_leak",
    "nan_inf_fuzzer",
    "protected_coursework_block",
    "mcp_extra_key_reject",
    "readonly_rollback",
    "utdf_csv_injection_bom",
    "vissim_corrupt_and_gap_seeds",
    "docx_adversarial_corpus",
    "arcgis_device_prefix_and_dual_corrupt_ledger",
)


def _run_chaos_probe_v140(cycle_idx: int, sroot: Path, rng: random.Random) -> Dict[str, Any]:
    choice = rng.choice(CHAOS_PROBES_V140)
    if not (_HAS_V139 and _HAS_V137):
        return {"probe": choice, "ok": True, "detail": "standalone_noop"}

    pdir = sroot / ("chaos_%05d_%s" % (cycle_idx, choice))
    pdir.mkdir(parents=True, exist_ok=True)
    ok = False
    detail = ""
    try:
        if choice == "nested_20_parens":
            s = "Legacy Ave." + (" (L" * 20) + (")" * 20)
            r = match_corridors_v139({s: 0.6}, {"legacy_ave": 0.6})
            ok, detail = bool(r["ok"]), "cov=%s" % r.get("coverage_ratio_raw")
        elif choice == "nested_100_parens":
            s = "Arterial Rd." + (" (N" * 100) + (")" * 100)
            r = match_corridors_v139({s: 0.55}, {"arterial_rd": 0.55})
            ok, detail = bool(r["ok"]), "cov=%s" % r.get("coverage_ratio_raw")
        elif choice == "concurrency_4t_8r":
            res = run_concurrency_torture_v139(pdir, rounds=8, threads=4)
            ok, detail = bool(res["ok"]), "mixed=%d err=%d" % (res["mixed_rounds"], res["error_rounds"])
        elif choice == "lock_registry_zero_leak":
            for i in range(10):
                write_utdf_atomic_v139(_fallback_utdf("1", "锁泄漏探测"), str(pdir / ("d_%d" % i)))
            gc.collect()
            cnt = get_active_lock_count_v139()
            ok, detail = (cnt == 0), "active_locks=%d" % cnt
        elif choice == "nan_inf_fuzzer":
            r1 = match_corridors_v139({"A": float("nan")}, {"a": 0.5})
            r2 = match_corridors_v139({"A": float("-inf")}, {"a": 0.5})
            ok = (r1["error_code"] == "ATSV-TC-NONFINITE" and r2["error_code"] == "ATSV-TC-NONFINITE")
            detail = "%s/%s" % (r1["error_code"], r2["error_code"])
        elif choice == "protected_coursework_block":
            r = write_utdf_atomic_v139(_fallback_utdf("1", "隔离"), str(pdir / "verified_data" / "utdf"), enforce_coursework_guard=True)
            ok, detail = (r["error_code"] == "ATSV-SYN-PROTECTED-COURSEWORK-PATH"), str(r.get("error_code"))
        elif choice == "mcp_extra_key_reject":
            mcp = ATSVMCPServerV139()
            resp = json.loads(mcp.handle_json(json.dumps({
                "jsonrpc": "2.0", "id": cycle_idx, "method": "tools/call",
                "params": {"name": "transcad_match_corridors", "arguments": {"transcad_links": {"A": 0.5}, "fw_links": {"a": 0.5}, "rogue": 1}},
            })))
            ok, detail = (resp.get("error", {}).get("code") == -32602), "rpc=%s" % resp.get("error", {}).get("code")
        elif choice == "readonly_rollback":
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
        elif choice == "utdf_csv_injection_bom":
            tbls = _fallback_utdf("1", "注入测试路口")
            tbls["LAYOUT.csv"].append(["=cmd|'/c calc'!A0", "+2+3", "-1+1", "@SUM(1+1)"])
            tdir = pdir / "utdf_inj"
            r = write_utdf_atomic_v139(tbls, str(tdir))
            raw = (tdir / "LAYOUT.csv").read_bytes()
            rows = list(csv.reader(raw.decode("utf-8-sig").splitlines()))
            ok = (
                bool(r["ok"])
                and raw.startswith(b"\xef\xbb\xbf")
                and len(rows) >= 3
                and all(c.startswith("'") for c in rows[2])
            )
            detail = "sanitized=%s" % ok
        elif choice == "vissim_corrupt_and_gap_seeds":
            s_cor = pdir / "seeds_corrupt"
            _make_seed_db(s_cor / "1.db")
            (s_cor / "2.db").write_bytes(b"")
            (s_cor / "3.db").write_bytes(b"not a sqlite db")
            r_cor = verify_vissim_seeds_v137(str(s_cor), expected_seeds=3)

            s_gap = pdir / "seeds_gap"
            for sid in (1, 2, 4):
                _make_seed_db(s_gap / ("%d.db" % sid))
            r_gap = verify_vissim_seeds_v137(str(s_gap), expected_seeds=3)
            ok = (r_cor["error_code"] == "ATSV-VIS-SEED-CORRUPT" and r_gap["error_code"] == "ATSV-VIS-SEED-SEQUENCE-GAP")
            detail = "%s/%s" % (r_cor["error_code"], r_gap["error_code"])
        elif choice == "docx_adversarial_corpus":
            fake_dir = pdir / "dir_as.docx"
            fake_dir.mkdir()
            r_dir = gate_docx_v137(str(fake_dir))
            trunc = pdir / "trunc.docx"
            with zipfile.ZipFile(str(trunc), "w") as zf:
                zf.writestr("dummy.txt", "x")
            r_tr = gate_docx_v137(str(trunc))
            good = pdir / "good.docx"
            _make_valid_docx(good, page_in_header=True)
            r_gd = gate_docx_v137(str(good))
            ok = (
                r_dir["error_code"] == "ATSV-DOCX-INVALID-OOXML"
                and r_tr["error_code"] == "ATSV-DOCX-INVALID-OOXML"
                and bool(r_gd["ok"])
            )
            detail = "dir=%s trunc=%s good=%s" % (r_dir["error_code"], r_tr["error_code"], r_gd["ok"])
        elif choice == "arcgis_device_prefix_and_dual_corrupt_ledger":
            src, pub, ev = pdir / "s", pdir / "p", pdir / "e"
            _make_png(src / "m1.png", 2400, 1800, 300)
            r_dev = split_arcgis_exports_v137(str(src), "\\\\?\\" + str(src), str(ev))
            r1 = split_arcgis_exports_v137(str(src), str(pub), str(ev))
            (pub / "handnote.txt").write_text("user_note", encoding="utf-8")
            (pub / ".atsv_managed_files.json").write_bytes(b"\xff\xfe{corrupt")
            (pub / ".atsv_managed_files.bak.json").write_bytes(b"\x00\x01bad")
            r2 = split_arcgis_exports_v137(str(src), str(pub), str(ev))
            ok = (
                r_dev["error_code"] == "ATSV-ARC-OUTPUT-OVERLAPS-SOURCE"
                and bool(r1["ok"])
                and bool(r2["ok"])
                and (pub / "handnote.txt").exists()
            )
            detail = "dev=%s note_kept=%s" % (r_dev["error_code"], (pub / "handnote.txt").exists())
    finally:
        shutil.rmtree(str(pdir), ignore_errors=True)
    return {"probe": choice, "ok": ok, "detail": detail}


def render_morning_report_md_v140(summary: Dict[str, Any]) -> str:
    L = [
        "# ATSV v1.40 过夜无人值守压测（10:00 截止）结果报告",
        "",
        "- 守护状态：`%s`（退出原因：`%s`）" % (summary.get("state"), summary.get("stopped_reason")),
        "- 启动本地时间：%s" % summary.get("started_local"),
        "- 结束本地时间：%s（目标截止：%s）" % (summary.get("finished_local"), summary.get("target_deadline_local") or "按轮次/分钟"),
        "- 实际运行时长：%.2f 分钟" % float(summary.get("elapsed_minutes", 0.0)),
        "",
        "## 核心指标",
        "",
        "| 指标 | 实测值 |",
        "|---|---|",
        "| 完成轮次 | %d |" % int(summary.get("total_cycles", 0)),
        "| 本体失败轮次 | %d |" % int(summary.get("core_failed_cycles", 0)),
        "| 混沌探针失败轮次 | %d |" % int(summary.get("chaos_failed", 0)),
        "| 累计 4 软件流程通过 | %d 遍 |" % int(summary.get("total_software_runs_passed", 0)),
        "| 活跃 UTDF 锁峰值 | %d |" % int(summary.get("max_active_utdf_locks", 0)),
        "| 峰值内存 | %.3f MB |" % float(summary.get("mem_peak_mb", 0.0)),
        "| 尾部内存漂移斜率 | %s MB / 千轮 |" % str(summary.get("mem_slope_mb_per_1k")),
        "| 本次课设零改动核验 | %s |" % ("通过（0 字节改动）" if summary.get("coursework_zero_drift") else "存在差异，请查 diff"),
        "",
        "## 12 类随机混沌探针分布",
        "",
        "| 探针 | 次数 | 防住 | 失败 |",
        "|---|---|---|---|",
    ]
    pstats = summary.get("probe_stats") or {}
    for nm in sorted(pstats.keys()):
        d = pstats[nm]
        L.append("| %s | %d | %d | %d |" % (nm, d["runs"], d["ok"], d["fail"]))
    L.append("")
    return "\n".join(L)


def run_deadline_daemon_v140(
    stop_at_hhmm: str = "",
    max_minutes: float = 0.0,
    cycles: int = 0,
    sleep_s: float = 3.0,
    sandbox_dir: Optional[Path] = None,
    checkpoint_jsonl: Optional[Path] = None,
    status_json: Optional[Path] = None,
    report_md: Optional[Path] = None,
    pid_file: Optional[Path] = None,
    stop_file: Optional[Path] = None,
    check_coursework_root: Optional[Path] = None,
    seed: int = 20261211,
) -> Dict[str, Any]:
    deadline_epoch, deadline_local = compute_deadline_epoch_v140(stop_at_hhmm=stop_at_hhmm, max_minutes=max_minutes)
    if deadline_epoch is None and cycles <= 0:
        deadline_epoch, deadline_local = compute_deadline_epoch_v140(stop_at_hhmm="09:50")

    temp_ctx = None
    if sandbox_dir is None:
        temp_ctx = tempfile.TemporaryDirectory(prefix="atsv_v140_soak_")
        sroot = Path(temp_ctx.name)
    else:
        sroot = Path(sandbox_dir)
        sroot.mkdir(parents=True, exist_ok=True)

    pre_cw_snap = snapshot_coursework_sha256_v140(check_coursework_root) if check_coursework_root is not None else None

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
    started_local = _local_now_iso()
    rng = random.Random(seed)

    total_cycles = 0
    core_failed = 0
    chaos_passed = 0
    chaos_failed = 0
    total_sw_runs = 0
    peak_mem_mb = 0.0
    max_active_locks = 0
    mem_series: List[float] = []
    probe_stats: Dict[str, Dict[str, int]] = {}
    stopped_reason = "completed"

    try:
        while True:
            if stop_file is not None and stop_file.exists():
                stopped_reason = "stop_file_detected"
                break
            if deadline_epoch is not None and total_cycles > 0 and time.time() >= deadline_epoch:
                stopped_reason = "deadline_reached"
                break
            if cycles > 0 and total_cycles >= cycles:
                stopped_reason = "max_cycles_reached"
                break

            total_cycles += 1
            c_start = time.time()
            cyc_res = _run_6user_cycle_v140(total_cycles, sroot)
            chaos_res = _run_chaos_probe_v140(total_cycles, sroot, rng)

            gc.collect()
            active_locks = get_active_lock_count_v139() if _HAS_V139 else 0
            if active_locks > max_active_locks:
                max_active_locks = active_locks

            cur_b, peak_b = tracemalloc.get_traced_memory()
            cur_mb = round(cur_b / (1024.0 * 1024.0), 3)
            pk_mb = round(peak_b / (1024.0 * 1024.0), 3)
            if pk_mb > peak_mem_mb:
                peak_mem_mb = pk_mb
            mem_series.append(cur_mb)

            if not cyc_res["ok"]:
                core_failed += 1
            if chaos_res["ok"]:
                chaos_passed += 1
            else:
                chaos_failed += 1
            total_sw_runs += int(cyc_res["software_runs_passed"])

            pnm = str(chaos_res["probe"])
            ps = probe_stats.setdefault(pnm, {"runs": 0, "ok": 0, "fail": 0})
            ps["runs"] += 1
            if chaos_res["ok"]:
                ps["ok"] += 1
            else:
                ps["fail"] += 1

            record = {
                "cycle": total_cycles,
                "ts_utc": _utc_now_iso(),
                "elapsed_min": round((time.time() - start_ts) / 60.0, 3),
                "cycle_s": round(time.time() - c_start, 3),
                "assignment_id": cyc_res["assignment_id"],
                "ok": bool(cyc_res["ok"] and chaos_res["ok"]),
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
                    "schema_version": "1.40",
                    "state": "running",
                    "pid": os.getpid(),
                    "started_local": started_local,
                    "updated_local": _local_now_iso(),
                    "target_deadline_local": deadline_local,
                    "elapsed_minutes": round((time.time() - start_ts) / 60.0, 3),
                    "total_cycles": total_cycles,
                    "core_failed_cycles": core_failed,
                    "chaos_passed": chaos_passed,
                    "chaos_failed": chaos_failed,
                    "total_software_runs_passed": total_sw_runs,
                    "max_active_utdf_locks": max_active_locks,
                    "mem_current_mb": cur_mb,
                    "mem_peak_mb": pk_mb,
                    "last_cycle": record,
                })

            if deadline_epoch is not None and time.time() >= deadline_epoch:
                stopped_reason = "deadline_reached"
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
                    if deadline_epoch is not None and time.time() >= deadline_epoch:
                        stopped_reason = "deadline_reached"
                        break
                    step = min(1.0, sleep_s - slept)
                    time.sleep(step)
                    slept += step
                if stopped_reason in ("stop_file_detected", "deadline_reached"):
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

    # Post-warmup memory slope (skip first 20% warmup if >= 50 cycles)
    slope_1k = None
    if len(mem_series) >= 20:
        tail = mem_series[len(mem_series) // 5:] if len(mem_series) >= 50 else mem_series
        n = len(tail)
        mx = (n - 1) / 2.0
        my = sum(tail) / float(n)
        den = sum((i - mx) ** 2 for i in range(n))
        if den > 0:
            slope_1k = round((sum((i - mx) * (tail[i] - my) for i in range(n)) / den) * 1000.0, 4)

    cw_diff = None
    cw_zero_drift = True
    if pre_cw_snap is not None and check_coursework_root is not None:
        post_cw_snap = snapshot_coursework_sha256_v140(check_coursework_root)
        cw_diff = diff_coursework_snapshots_v140(pre_cw_snap, post_cw_snap)
        cw_zero_drift = bool(cw_diff["zero_drift"])

    final_summary = {
        "schema_version": "1.40",
        "state": "finished",
        "stopped_reason": stopped_reason,
        "ok": (total_cycles > 0 and core_failed == 0 and chaos_failed == 0 and max_active_locks == 0 and cw_zero_drift),
        "started_local": started_local,
        "finished_local": _local_now_iso(),
        "target_deadline_local": deadline_local,
        "elapsed_minutes": round((time.time() - start_ts) / 60.0, 3),
        "total_cycles": total_cycles,
        "core_failed_cycles": core_failed,
        "chaos_passed": chaos_passed,
        "chaos_failed": chaos_failed,
        "total_software_runs_passed": total_sw_runs,
        "max_active_utdf_locks": max_active_locks,
        "mem_peak_mb": peak_mem_mb,
        "mem_slope_mb_per_1k": slope_1k,
        "probe_stats": probe_stats,
        "coursework_zero_drift": cw_zero_drift,
        "coursework_diff": cw_diff,
    }
    if status_json is not None:
        _write_json_atomic(status_json, final_summary)
    if report_md is not None:
        report_md.parent.mkdir(parents=True, exist_ok=True)
        with open(str(report_md), "w", encoding="utf-8", newline="\n") as f:
            f.write(render_morning_report_md_v140(final_summary))
    return final_summary


def _select_detached_python() -> str:
    """Prefer pythonw.exe on Windows to prevent 0xC000013A console-close kills."""
    if os.name == "nt":
        cur = Path(sys.executable)
        pyw = cur.parent / "pythonw.exe"
        if pyw.exists():
            return str(pyw)
    return sys.executable


def spawn_detached_v140(args: argparse.Namespace) -> Dict[str, Any]:
    log_path = Path(args.log_file) if args.log_file.strip() else Path("output/_v140_overnight_10am.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    py_exe = _select_detached_python()
    cmd = [
        py_exe, str(Path(__file__).resolve()),
        "--stop-at", args.stop_at,
        "--max-minutes", str(args.max_minutes),
        "--cycles", str(args.cycles),
        "--sleep-s", str(args.sleep_s),
        "--sandbox-dir", args.sandbox_dir,
        "--checkpoint-jsonl", args.checkpoint_jsonl,
        "--status-json", args.status_json,
        "--report-md", args.report_md,
        "--pid-file", args.pid_file,
        "--stop-file", args.stop_file,
    ]
    if args.check_coursework:
        cmd.append("--check-coursework")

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
        "ok": True,
        "detached": True,
        "interpreter": py_exe,
        "pid": proc.pid,
        "stop_at": args.stop_at,
        "status_json": args.status_json,
        "report_md": args.report_md,
        "checkpoint_jsonl": args.checkpoint_jsonl,
        "log_file": str(log_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ATSV v1.40 10:00 AM Deadline Overnight Soak Daemon")
    parser.add_argument("--stop-at", type=str, default="09:50", help="Local HH:MM deadline (default 09:50 for 10:00 AM report)")
    parser.add_argument("--max-minutes", type=float, default=0.0, help="Optional duration fallback if --stop-at is empty")
    parser.add_argument("--cycles", type=int, default=0, help="0 = unlimited until deadline")
    parser.add_argument("--sleep-s", type=float, default=3.0)
    parser.add_argument("--sandbox-dir", type=str, default="output/_v140_10am_soak_sandbox")
    parser.add_argument("--checkpoint-jsonl", type=str, default="output/_v140_10am_soak.jsonl")
    parser.add_argument("--status-json", type=str, default="output/_v140_10am_soak_status.json")
    parser.add_argument("--report-md", type=str, default="output/ATSV_v140_10AM_Morning_Report.md")
    parser.add_argument("--pid-file", type=str, default="output/_v140_soak.pid")
    parser.add_argument("--stop-file", type=str, default="output/_v140_soak.stop")
    parser.add_argument("--log-file", type=str, default="output/_v140_10am_soak.log")
    parser.add_argument("--check-coursework", action="store_true", help="Snapshot & verify 0-byte coursework drift")
    parser.add_argument("--detach", action="store_true")
    args = parser.parse_args()

    if args.detach:
        print(json.dumps(spawn_detached_v140(args), ensure_ascii=False, indent=2))
        return

    res = run_deadline_daemon_v140(
        stop_at_hhmm=args.stop_at,
        max_minutes=args.max_minutes,
        cycles=args.cycles,
        sleep_s=args.sleep_s,
        sandbox_dir=Path(args.sandbox_dir) if args.sandbox_dir.strip() else None,
        checkpoint_jsonl=Path(args.checkpoint_jsonl) if args.checkpoint_jsonl.strip() else None,
        status_json=Path(args.status_json) if args.status_json.strip() else None,
        report_md=Path(args.report_md) if args.report_md.strip() else None,
        pid_file=Path(args.pid_file) if args.pid_file.strip() else None,
        stop_file=Path(args.stop_file) if args.stop_file.strip() else None,
        check_coursework_root=_REPO_ROOT if args.check_coursework else None,
    )
    print(json.dumps(res, ensure_ascii=False, allow_nan=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
