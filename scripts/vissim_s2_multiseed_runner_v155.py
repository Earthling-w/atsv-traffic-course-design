# -*- coding: utf-8 -*-
"""ATSV v1.55 S2 3-seed real-GUI VISSIM runner (seed 42/77/108).

Runs ONLY the S2 (Geometry + Webster split + two-way green wave) After model,
reusing the verified v1.53 Before (S0) and After (S1) 3-seed runs as read-only
inputs. Fresh-process retries; a seed is accepted only when a fresh native .fzp
written in this launch reaches the full 720 s horizon (600 s + 120 s warm-up).

Python 3.8.10 compatible. Windows only.
"""
from __future__ import print_function

import datetime
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.vissim_foreground_driver_v153 import run_one_clean
from scripts.vissim_alt_runner_v152 import set_inpx_seed
from scripts.vissim_xml_and_kpi_v146 import parse_vissim_fzp_kpis
from scripts.per_facility_kpi_and_report_v147 import extract_per_facility_fzp_kpis

OUT = REPO_ROOT / "output" / "week3_vissim_v155"
BASE = OUT / "vissim_multiseed"
S2_SRC = OUT / "0662-DemoStudent-After.inpx"
SEEDS = (42, 77, 108)
SUMMARY = OUT / "ATSV_v155_S2_MultiSeed_KPI.json"


def fzp_last_t(fzp):
    mx = 0.0
    with open(str(fzp), "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("*") or ";" not in line:
                continue
            cols = line.split(";")
            if len(cols) > 1:
                try:
                    mx = max(mx, float(cols[1]))
                except ValueError:
                    pass
    return mx


def set_seed(inpx, seed):
    set_inpx_seed(inpx, seed)
    root = ET.parse(str(inpx)).getroot()
    sim = root.find(".//simulation")
    if str(sim.attrib.get("randSeed")) != str(seed):
        raise RuntimeError("randSeed not applied")


def run_s2_seed(seed, max_attempts=3):
    sdir = BASE / ("seed_%d" % seed)
    sdir.mkdir(parents=True, exist_ok=True)
    inpx = sdir / "0662-DemoStudent-After.inpx"
    inpx.write_bytes(S2_SRC.read_bytes())
    set_seed(inpx, seed)
    shot = OUT / ("real_f5_S2_seed%d.png" % seed)
    runj = sdir / "run_after_s2.json"

    for attempt in range(1, max_attempts + 1):
        if runj.exists():
            prior = json.loads(runj.read_text(encoding="utf-8"))
            fp = [Path(p) for p in prior.get("fzp_paths", []) if Path(p).exists()]
            if fp and prior.get("quickmode_sent") and prior.get("f5_sent"):
                mx = fzp_last_t(max(fp, key=lambda p: p.stat().st_mtime))
                if mx >= 720.0 and max(p.stat().st_size for p in fp) > 1000000:
                    print("    seed={} S2 : SKIP (verified fzp last_t={:.0f}s)".format(seed, mx), flush=True)
                    return prior
        print(">>> seed={} S2 : real GUI run (attempt {}/{}) ...".format(seed, attempt, max_attempts), flush=True)
        res = run_one_clean(inpx, shot, run_wait_s=260.0)
        res["attempt"] = attempt
        fp = [Path(p) for p in res.get("fzp_paths", []) if Path(p).exists()]
        ok = False
        if fp and res.get("quickmode_sent") and res.get("f5_sent"):
            fzp = max(fp, key=lambda p: p.stat().st_mtime)
            mx = fzp_last_t(fzp) if fzp.stat().st_size > 1000000 else 0.0
            res["fzp_last_t"] = mx
            ok = mx >= 720.0
        runj.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print("    seed={} S2 : attempt={} ok={} fzp_last_t={} dialog/err={}".format(
            seed, attempt, ok, res.get("fzp_last_t"), res.get("error")), flush=True)
        if ok:
            return res
        for p in inpx.parent.glob("%s*.fzp" % inpx.stem):
            p.unlink()
        for p in inpx.parent.glob("%s*.err" % inpx.stem):
            p.unlink()
        rd = inpx.parent / (inpx.stem + ".results")
        if rd.exists():
            for p in rd.glob("*.fzp"):
                p.unlink()
    raise RuntimeError("Real S2 run failed after {} attempts: seed {}".format(max_attempts, seed))


def extract_s2_kpis(seed):
    sdir = BASE / ("seed_%d" % seed)
    rj = json.loads((sdir / "run_after_s2.json").read_text(encoding="utf-8"))
    fzps = [Path(p) for p in rj.get("fzp_paths", []) if Path(p).exists()]
    fzp = max(fzps, key=lambda p: p.stat().st_mtime)
    net = parse_vissim_fzp_kpis(fzp)
    fac = extract_per_facility_fzp_kpis(fzp)
    rec = {
        "seed": seed,
        "network_after": net,
        "per_facility": {"After": fac},
        "source": "REAL_GUI_F5_FZP v1.55 S2 seed={} (geometry+S1 kept; C=80 s Webster split; offsets 0/40/0 green wave)".format(seed),
        "fzp": {"After": {"file": str(fzp), "bytes": fzp.stat().st_size, "last_t": fzp_last_t(fzp)}},
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    kp = sdir / ("ATSV_v155_S2_seed%d_KPI.json" % seed)
    kp.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return rec


def main():
    seeds = SEEDS
    if len(sys.argv) > 1:
        seeds = tuple(int(x) for x in sys.argv[1].split(","))
    BASE.mkdir(parents=True, exist_ok=True)
    log = []
    for seed in seeds:
        run_s2_seed(seed)
        rec = extract_s2_kpis(seed)
        log.append({
            "seed": seed,
            "network_after_delay": rec["network_after"]["avg_delay_s"],
            "network_after_throughput": rec["network_after"]["throughput_veh"],
            "fzp_bytes": rec["fzp"]["After"]["bytes"],
            "fzp_last_t": rec["fzp"]["After"]["last_t"],
        })
        print("<<< seed={} S2 KPI: net_delay={}s throughput={} fzp_last_t={}".format(
            seed, rec["network_after"]["avg_delay_s"], rec["network_after"]["throughput_veh"],
            rec["fzp"]["After"]["last_t"]), flush=True)
    (OUT / ("v155_s2_runs_%s.json" % "_".join(str(s) for s in seeds))).write_text(
        json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print("ALL REQUESTED SEEDS DONE", flush=True)


if __name__ == "__main__":
    main()
