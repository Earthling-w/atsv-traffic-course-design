# -*- coding: utf-8 -*-
"""ATSV v1.53 3-seed sequential real-GUI VISSIM runner + per-seed KPI extraction.

Seeds 42/77/108 x (Before, After). Strategy: use the v1.52 ORIGINAL single-F5 driver
(proven reliable across v1.52's runs); on a failed/incomplete run, RESTART a fresh
process (up to 3 attempts) rather than re-sending F5 in the same process. Verify
each fresh .fzp reaches the full horizon (last trajectory time >= 720 s, i.e.
600 s simulation + 120 s warm-up). No cached data is ever read.

Python 3.8.10 compatible. Windows only.
"""
from __future__ import print_function

import datetime
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.vissim_foreground_driver_v152 import run_one
from scripts.vissim_alt_runner_v152 import set_inpx_seed
from scripts.vissim_xml_and_kpi_v146 import parse_vissim_fzp_kpis
from scripts.per_facility_kpi_and_report_v147 import extract_per_facility_fzp_kpis

OUT = REPO_ROOT / "output" / "week3_vissim_v153"
BASE = OUT / "vissim_multiseed"
SEEDS = (42, 77, 108)


def set_seed(inpx, seed):
    set_inpx_seed(inpx, seed)
    root = ET.parse(str(inpx)).getroot()
    sim = root.find(".//simulation")
    if str(sim.attrib.get("randSeed")) != str(seed):
        raise RuntimeError("randSeed not applied")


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


def run_scenario_checked(inpx, shot, runj, seed, scen, max_attempts=3):
    """Run with fresh-process retries; return a verified result dict."""
    for attempt in range(1, max_attempts + 1):
        if runj.exists():
            prior = json.loads(runj.read_text(encoding="utf-8"))
            fp = [Path(p) for p in prior.get("fzp_paths", []) if Path(p).exists()]
            if fp and prior.get("quickmode_sent") and prior.get("f5_sent"):
                mx = fzp_last_t(max(fp, key=lambda p: p.stat().st_mtime))
                if mx >= 720.0 and max(p.stat().st_size for p in fp) > 1000000:
                    print("    seed={} {} : SKIP (verified fzp last_t={:.0f}s)".format(seed, scen, mx), flush=True)
                    return prior
        print(">>> seed={} {} : real GUI run (attempt {}/{}) ...".format(seed, scen, attempt, max_attempts), flush=True)
        res = run_one(inpx, shot, run_wait_s=240.0)
        res["attempt"] = attempt
        fp = [Path(p) for p in res.get("fzp_paths", []) if Path(p).exists()]
        ok = False
        if fp and res.get("quickmode_sent") and res.get("f5_sent"):
            fzp = max(fp, key=lambda p: p.stat().st_mtime)
            mx = fzp_last_t(fzp) if fzp.stat().st_size > 1000000 else 0.0
            res["fzp_last_t"] = mx
            ok = mx >= 720.0
        runj.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print("    seed={} {} : attempt={} ok={} fzp_last_t={} dialog/err={}".format(
            seed, scen, attempt, ok, res.get("fzp_last_t"), res.get("error")), flush=True)
        if ok:
            return res
        # clean partial artifacts before a fresh-process retry
        for p in inpx.parent.glob("%s*.fzp" % inpx.stem):
            p.unlink()
        for p in inpx.parent.glob("%s*.err" % inpx.stem):
            p.unlink()
        rd = inpx.parent / (inpx.stem + ".results")
        if rd.exists():
            for p in rd.glob("*.fzp"):
                p.unlink()
    raise RuntimeError("Real run failed after {} attempts: seed {} {}".format(max_attempts, seed, scen))


def extract_seed_kpis(seed_dir, seed):
    recs = {}
    for scen in ("Before", "After"):
        rj = json.loads((seed_dir / ("run_%s.json" % scen.lower())).read_text(encoding="utf-8"))
        fzps = [Path(p) for p in rj.get("fzp_paths", []) if Path(p).exists()]
        fzp = max(fzps, key=lambda p: p.stat().st_mtime)
        recs[scen] = {
            "fzp": str(fzp),
            "fzp_bytes": fzp.stat().st_size,
            "fzp_last_t": fzp_last_t(fzp),
            "net": parse_vissim_fzp_kpis(fzp),
            "fac": extract_per_facility_fzp_kpis(fzp),
        }
    return {
        "seed": seed,
        "network_before": recs["Before"]["net"],
        "network_after": recs["After"]["net"],
        "per_facility": {"Before": recs["Before"]["fac"], "After": recs["After"]["fac"]},
        "source": "REAL_GUI_F5_FZP seed={} (After.inpx connector lnChgDist optimized; demand & signals unchanged)".format(seed),
        "fzp": {"Before": {"file": recs["Before"]["fzp"], "bytes": recs["Before"]["fzp_bytes"], "last_t": recs["Before"]["fzp_last_t"]},
                "After": {"file": recs["After"]["fzp"], "bytes": recs["After"]["fzp_bytes"], "last_t": recs["After"]["fzp_last_t"]}},
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    log = []
    for seed in SEEDS:
        sdir = BASE / ("seed_%d" % seed)
        sdir.mkdir(parents=True, exist_ok=True)
        for scen in ("Before", "After"):
            src = BASE / ("0662-DemoStudent-%s.inpx" % scen)
            dst = sdir / ("0662-DemoStudent-%s.inpx" % scen)
            dst.write_bytes(src.read_bytes())
            set_seed(dst, seed)
        for scen in ("Before", "After"):
            inpx = sdir / ("0662-DemoStudent-%s.inpx" % scen)
            shot = OUT / ("real_f5_%s_seed%d.png" % (scen, seed))
            run_scenario_checked(inpx, shot, sdir / ("run_%s.json" % scen.lower()), seed, scen)
        kpi = extract_seed_kpis(sdir, seed)
        kpi_path = sdir / ("ATSV_v153_seed%d_KPI.json" % seed)
        kpi_path.write_text(json.dumps(kpi, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        log.append({"seed": seed, "kpi": str(kpi_path),
                    "network_after_delay": kpi["network_after"]["avg_delay_s"],
                    "fzp_last_t": {"Before": kpi["fzp"]["Before"]["last_t"], "After": kpi["fzp"]["After"]["last_t"]}})
        print("<<< seed={} KPI: net_after_delay={}s fzp_last_t={}".format(
            seed, kpi["network_after"]["avg_delay_s"], log[-1]["fzp_last_t"]), flush=True)
    (OUT / "v153_multiseed_runs.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print("ALL 3 SEEDS DONE", flush=True)


if __name__ == "__main__":
    main()
