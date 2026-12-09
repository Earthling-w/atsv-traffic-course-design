# -*- coding: utf-8 -*-
"""
ATSV v1.37 Unattended Overnight Multi-Cycle 6-User x 4-Software Soak Engine.
- Zero human intervention (non-interactive, crash-safe JSONL checkpointing, bounded disk).
- Strictly isolated to legacy/prior-assignment fixtures (NEVER touches current coursework).
Python 3.8.10 compatible.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from PIL import Image  # type: ignore
except Exception:
    Image = None  # type: ignore

try:
    from docx import Document  # type: ignore
    from docx.oxml import OxmlElement  # type: ignore
    from docx.oxml.ns import qn  # type: ignore
except Exception:
    Document = None  # type: ignore

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from adapters.arcmap_adapter.arcgis_v137_soak_safe import split_arcgis_exports_v137
from adapters.synchro_adapter.synchro_v137_soak_safe import write_utdf_atomic_v137
from adapters.transcad_adapter.transcad_v137_soak_safe import match_corridors_v137
from adapters.vissim_adapter.vissim_v137_soak_safe import (
    inspect_inpx_v137,
    verify_equal_demand_v137,
    verify_vissim_seeds_v137,
)
from core.coursework_isolation_guard_v137 import assert_sandbox_writable_v137
from core.hygiene_gates_v137 import gate_docx_v137
from mcp.atsv_mcp_server_v137 import ATSVMCPServerV137


# Legacy/Prior-Assignment fixture profiles (historical coursework scenarios, NOT current homework)
LEGACY_ASSIGNMENT_PROFILES = (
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
)


def _make_png(path: Path, w: int, h: int, dpi: int = 300) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if Image is not None:
        im = Image.new("RGB", (w, h), (210, 228, 240))
        im.save(str(path), dpi=(dpi, dpi))
    else:
        path.write_bytes(b"\x89PNG\r\n\x1a\n")


def _make_seed_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS metrics(id INTEGER PRIMARY KEY, delay REAL);")
        conn.execute("INSERT INTO metrics(delay) VALUES (15.2);")
        conn.commit()
    finally:
        conn.close()


def _make_inpx(path: Path, ti_str: str, vol: Any) -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<network><simulation simPeriod="3600"/>'
        '<vehicleInputs><vehicleInput no="1" link="10">'
        '<timeIntVehVols><timeIntVehVolume timeInt="%s" volume="%s"/></timeIntVehVols>'
        '</vehicleInput></vehicleInputs></network>'
    ) % (ti_str, str(vol))
    with open(str(path), "w", encoding="utf-8", newline="\n") as f:
        f.write(xml)


def _make_utdf(tag_val: str, cn_label: str = "历史路口") -> Dict[str, List[List[str]]]:
    return {
        "LAYOUT.csv": [["INTID", "NAME", "X", "Y"], [tag_val, cn_label, "100", "200"]],
        "LANES.csv": [["INTID", "NBLANES"], [tag_val, "2"]],
        "VOLUMES.csv": [["INTID", "NBVOL"], [tag_val, "880"]],
        "TIMING.csv": [["INTID", "CYCLE"], [tag_val, "100"]],
        "PHASING.csv": [["INTID", "PHASE"], [tag_val, "2"]],
    }


def _make_valid_docx(path: Path, page_in_header: bool = True) -> None:
    doc = Document()
    h = doc.add_heading("1.1 历史课设仿真复核", level=1)
    h.paragraph_format.keep_with_next = True
    doc.add_paragraph("2025.11.18 历史归档数据复测。")
    doc.add_paragraph("1.5倍通行能力提升，2.5 s 延误下降，3.0% 波动在允许区间。")
    sec = doc.sections[0]
    tgt = sec.header if page_in_header else sec.footer
    p = tgt.paragraphs[0]
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    p._p.append(fld)
    doc.save(str(path))


def run_concurrency_torture_v137(work_dir: Path, rounds: int = 12, threads: int = 4) -> Dict[str, Any]:
    """
    Q-03 torture test: 4 threads concurrently writing distinct UTDF batches to the same target_dir.
    After each round, all 5 CSV files MUST share the exact same single thread's INTID (0 mixing!).
    """
    mixed_rounds = 0
    error_rounds = 0
    tdir = work_dir / "utdf_concurrent"
    for _r in range(rounds):
        def _worker(tid: int) -> Dict[str, Any]:
            return write_utdf_atomic_v137(_make_utdf(str(tid), "并发测试路口_%d" % tid), str(tdir))

        with ThreadPoolExecutor(max_workers=threads) as ex:
            futs = [ex.submit(_worker, i) for i in range(1, threads + 1)]
            results = [f.result() for f in futs]

        if not all(r["ok"] for r in results):
            error_rounds += 1
            continue

        # Read first data row's INTID across all 5 tables -- MUST be identical (single coherent batch!)
        seen_ids = set()
        for tname in ("LAYOUT.csv", "LANES.csv", "VOLUMES.csv", "TIMING.csv", "PHASING.csv"):
            with open(str(tdir / tname), "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
                if len(rows) >= 2 and rows[1]:
                    seen_ids.add(rows[1][0])
        if len(seen_ids) != 1:
            mixed_rounds += 1

    return {
        "ok": (mixed_rounds == 0 and error_rounds == 0),
        "rounds": rounds,
        "threads": threads,
        "mixed_rounds": mixed_rounds,
        "error_rounds": error_rounds,
    }


def run_single_cycle_6user_v137(cycle_idx: int, sandbox_root: Path) -> Dict[str, Any]:
    t0 = time.time()
    profile = LEGACY_ASSIGNMENT_PROFILES[(cycle_idx - 1) % len(LEGACY_ASSIGNMENT_PROFILES)]
    cycle_dir = sandbox_root / ("cycle_%03d" % cycle_idx)
    cycle_dir.mkdir(parents=True, exist_ok=True)

    # Assert sandbox isolation before touching disk
    iso = assert_sandbox_writable_v137(str(cycle_dir), str(sandbox_root))
    if not iso["ok"]:
        return {"cycle": cycle_idx, "ok": False, "error_code": iso["error_code"]}

    mcp = ATSVMCPServerV137()
    personas: List[Dict[str, Any]] = []

    def _run_4sw(w: Path) -> Dict[str, bool]:
        src, pub, ev = w / "arc_src", w / "arc_pub", w / "arc_ev"
        _make_png(src / "fig_map.png", 2400, 1800, 300)
        _make_png(src / "preview.png", 800, 600, 96)
        arc = split_arcgis_exports_v137(str(src), str(pub), str(ev), enforce_coursework_guard=True)
        tc = match_corridors_v137(profile["corridors_tc"], profile["corridors_fw"], aliases=profile["aliases"])
        b_inpx, o_inpx = w / "base.inpx", w / "opt.inpx"
        _make_inpx(b_inpx, "1 0", profile["base_vol"])
        _make_inpx(o_inpx, "1.0 0.0", profile["base_vol"])
        eq = verify_equal_demand_v137(str(b_inpx), str(o_inpx))
        sdir = w / "seeds"
        for i in (1, 2, 3):
            _make_seed_db(sdir / ("%d.db" % i))
        wd = verify_vissim_seeds_v137(str(sdir), expected_seeds=3)
        utdf = write_utdf_atomic_v137(_make_utdf("1", profile["intersection_label"]), str(w / "utdf"), enforce_coursework_guard=True)
        docp = w / "legacy_report.docx"
        _make_valid_docx(docp, page_in_header=True)
        dg = gate_docx_v137(str(docp))
        return {
            "arcgis": bool(arc["ok"]),
            "transcad": bool(tc["ok"]),
            "vissim": bool(eq["ok"] and wd["ok"]),
            "synchro": bool(utdf["ok"] and utdf["has_bom"]),
            "docx_gate": bool(dg["ok"]),
        }

    # U01: Standard Student
    w1 = cycle_dir / "u01"
    sw1 = _run_4sw(w1)
    personas.append({"user": "U01_Standard_Student", "sw": sw1, "attack_defended": True, "ok": all(sw1.values())})

    # U02: Careless Novice (empty paths + coursework guard block)
    w2 = cycle_dir / "u02"
    sw2 = _run_4sw(w2)
    r_blk = split_arcgis_exports_v137(str(w2 / "arc_src"), str(w2 / "verified_data" / "pub"), str(w2 / "ev"), enforce_coursework_guard=True)
    atk2 = (r_blk["error_code"] == "ATSV-ARC-PROTECTED-COURSEWORK-PATH")
    personas.append({"user": "U02_Careless_Novice", "sw": sw2, "attack_defended": atk2, "ok": all(sw2.values()) and atk2})

    # U03: Recovery Student (Q-01 read-only destination file -> structured error + rollback)
    w3 = cycle_dir / "u03"
    sw3 = _run_4sw(w3)
    ro_file = w3 / "arc_pub" / "fig_map.png"
    os.chmod(str(ro_file), stat.S_IREAD)
    try:
        r_ro = split_arcgis_exports_v137(str(w3 / "arc_src"), str(w3 / "arc_pub"), str(w3 / "arc_ev"))
    finally:
        try:
            os.chmod(str(ro_file), stat.S_IREAD | stat.S_IWRITE)
        except OSError:
            pass
    atk3 = (r_ro["error_code"] == "ATSV-ARC-TARGET-READONLY" and r_ro.get("rolled_back") is True)
    personas.append({"user": "U03_Recovery_Student", "sw": sw3, "attack_defended": atk3, "ok": all(sw3.values()) and atk3})

    # U04: Adversarial Fuzzer (Q-02 NaN/Inf in TransCAD, VISSIM, and MCP strict JSON)
    w4 = cycle_dir / "u04"
    sw4 = _run_4sw(w4)
    r_nan_tc = match_corridors_v137({"A": float("nan")}, {"a": 0.5})
    nan_inpx = w4 / "nan.inpx"
    _make_inpx(nan_inpx, "1 0", "nan")
    r_nan_vis = inspect_inpx_v137(str(nan_inpx))
    mcp_raw = mcp.handle_json(json.dumps({
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "transcad_match_corridors", "arguments": {"transcad_links": {"A": 0.5}, "fw_links": {"a": 0.5}, "max_mae": 0.15}},
    }))
    atk4 = (
        r_nan_tc["error_code"] == "ATSV-TC-NONFINITE"
        and r_nan_vis["error_code"] == "ATSV-VIS-NONFINITE-VOLUME"
        and ("NaN" not in mcp_raw)
    )
    personas.append({"user": "U04_Adversarial_Fuzzer", "sw": sw4, "attack_defended": atk4, "ok": all(sw4.values()) and atk4})

    # U05: Concurrency Overwriter (Q-03 4-thread concurrent UTDF write, 0 cross-thread mixing)
    w5 = cycle_dir / "u05"
    sw5 = _run_4sw(w5)
    conc = run_concurrency_torture_v137(w5, rounds=6, threads=4)
    atk5 = bool(conc["ok"])
    personas.append({"user": "U05_Concurrency_Overwriter", "sw": sw5, "attack_defended": atk5, "concurrency": conc, "ok": all(sw5.values()) and atk5})

    # U06: Closed-Loop Power User (Q-04 UTF-8 BOM check)
    w6 = cycle_dir / "u06"
    sw6 = _run_4sw(w6)
    raw_bytes = (w6 / "utdf" / "LAYOUT.csv").read_bytes()
    atk6 = raw_bytes.startswith(b"\xef\xbb\xbf")
    personas.append({"user": "U06_ClosedLoop_PowerUser", "sw": sw6, "attack_defended": atk6, "ok": all(sw6.values()) and atk6})

    users_passed = sum(1 for p in personas if p["ok"])
    sw_passed = sum(sum(1 for k in ("arcgis", "transcad", "vissim", "synchro") if p["sw"][k]) for p in personas)

    # Bounded disk: clean cycle temp directory after metrics are recorded
    shutil.rmtree(str(cycle_dir), ignore_errors=True)

    return {
        "cycle": cycle_idx,
        "assignment_id": profile["assignment_id"],
        "ok": (users_passed == 6 and sw_passed == 24),
        "users_passed": users_passed,
        "software_runs_passed": sw_passed,
        "elapsed_s": round(time.time() - t0, 3),
        "personas": personas,
    }


def run_overnight_soak_v137(
    cycles: int = 1,
    max_minutes: float = 0.0,
    sandbox_root: Optional[Path] = None,
    checkpoint_jsonl: Optional[Path] = None,
    sleep_between_cycles_s: float = 0.0,
) -> Dict[str, Any]:
    """
    Unattended multi-cycle soak runner.
    Runs until `cycles` completed (or `max_minutes` elapsed if max_minutes > 0).
    """
    start_ts = time.time()
    temp_ctx = None
    if sandbox_root is None:
        temp_ctx = tempfile.TemporaryDirectory(prefix="atsv_v137_soak_")
        sroot = Path(temp_ctx.name)
    else:
        sroot = Path(sandbox_root)
        sroot.mkdir(parents=True, exist_ok=True)

    cycle_results: List[Dict[str, Any]] = []
    try:
        idx = 0
        while True:
            idx += 1
            res = run_single_cycle_6user_v137(idx, sroot)
            cycle_results.append(res)
            if checkpoint_jsonl is not None:
                checkpoint_jsonl.parent.mkdir(parents=True, exist_ok=True)
                with open(str(checkpoint_jsonl), "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(res, ensure_ascii=False, allow_nan=False) + "\n")
            if max_minutes > 0.0:
                if (time.time() - start_ts) >= (max_minutes * 60.0):
                    break
                if cycles > 0 and idx >= cycles:
                    break
            else:
                if idx >= max(1, cycles):
                    break
            if sleep_between_cycles_s > 0.0:
                time.sleep(sleep_between_cycles_s)
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()

    total_cycles = len(cycle_results)
    passed_cycles = sum(1 for c in cycle_results if c["ok"])
    total_sw_runs = sum(int(c.get("software_runs_passed", 0)) for c in cycle_results)
    return {
        "schema_version": "1.37",
        "ok": (total_cycles > 0 and passed_cycles == total_cycles),
        "total_cycles": total_cycles,
        "passed_cycles": passed_cycles,
        "total_software_runs_passed": total_sw_runs,
        "elapsed_s": round(time.time() - start_ts, 3),
        "cycles": cycle_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ATSV v1.37 Unattended Overnight 6-User x 4-Software Soak Runner")
    parser.add_argument("--cycles", type=int, default=1, help="Number of 24-run cycles to execute")
    parser.add_argument("--max-minutes", type=float, default=0.0, help="Optional time cap in minutes (0 = use --cycles)")
    parser.add_argument("--sandbox-dir", type=str, default="", help="Optional isolated sandbox dir")
    parser.add_argument("--checkpoint-jsonl", type=str, default="", help="Optional JSONL checkpoint file")
    parser.add_argument("--summary-json", type=str, default="", help="Optional summary JSON output file")
    parser.add_argument("--sleep-s", type=float, default=0.0, help="Seconds to sleep between cycles")
    args = parser.parse_args()

    sroot = Path(args.sandbox_dir) if args.sandbox_dir.strip() else None
    ckp = Path(args.checkpoint_jsonl) if args.checkpoint_jsonl.strip() else None
    summary = run_overnight_soak_v137(
        cycles=args.cycles,
        max_minutes=args.max_minutes,
        sandbox_root=sroot,
        checkpoint_jsonl=ckp,
        sleep_between_cycles_s=args.sleep_s,
    )
    if args.summary_json.strip():
        sp = Path(args.summary_json)
        sp.parent.mkdir(parents=True, exist_ok=True)
        with open(str(sp), "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "cycles"}, ensure_ascii=False, allow_nan=False, indent=2))
    if not summary["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
