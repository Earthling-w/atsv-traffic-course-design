# -*- coding: utf-8 -*-
"""
ATSV v1.37 VISSIM 2026 INPX Equal-Demand & Seed Watchdog with Strict Finite Guard (Q-02 fix).
Python 3.8.10 compatible.
"""
from __future__ import annotations

import math
import re
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MAX_REASONABLE_VOLUME = 1e7
SEED_DB_RE = re.compile(r"^(\d+)\.db$", re.IGNORECASE)


def _norm_timeint_key(raw: str) -> Optional[Tuple[float, ...]]:
    tokens = str(raw or "").strip().split()
    if not tokens:
        return None
    out: List[float] = []
    for tok in tokens:
        try:
            fv = float(tok)
        except ValueError:
            return None
        if not math.isfinite(fv):
            return None
        out.append(round(fv, 6))
    return tuple(out)


def inspect_inpx_v137(inpx_path: Any) -> Dict[str, Any]:
    if not isinstance(inpx_path, (str, Path)) or not str(inpx_path).strip():
        return {"ok": False, "error_code": "ATSV-VIS-INPX-EMPTY-PATH", "profiles": {}, "sim_period": 0.0}
    p = Path(str(inpx_path))
    if not p.exists() or not p.is_file():
        return {"ok": False, "error_code": "ATSV-VIS-INPX-MISSING", "profiles": {}, "sim_period": 0.0}

    try:
        root = ET.parse(str(p)).getroot()
    except Exception as exc:
        return {"ok": False, "error_code": "ATSV-VIS-INPX-PARSE-ERROR", "detail": str(exc), "profiles": {}, "sim_period": 0.0}

    sim_period = 0.0
    for elem in root.iter():
        if elem.tag.split("}", 1)[-1] == "simulation":
            try:
                sim_period = float(elem.attrib.get("simPeriod", "0"))
            except ValueError:
                return {"ok": False, "error_code": "ATSV-VIS-INVALID-SIM-PERIOD", "profiles": {}, "sim_period": 0.0}

    if (not math.isfinite(sim_period)) or sim_period <= 0.0:
        return {"ok": False, "error_code": "ATSV-VIS-NONFINITE-PERIOD" if not math.isfinite(sim_period) else "ATSV-VIS-INVALID-SIM-PERIOD", "profiles": {}, "sim_period": 0.0}

    profiles: Dict[str, Dict[Tuple[float, ...], float]] = {}
    for vi in root.iter():
        if vi.tag.split("}", 1)[-1] != "vehicleInput":
            continue
        vid = str(vi.attrib.get("no", "")).strip() or str(vi.attrib.get("link", "")).strip()
        prof: Dict[Tuple[float, ...], float] = {}
        for tvi in vi.iter():
            if tvi.tag.split("}", 1)[-1] != "timeIntVehVolume":
                continue
            ti_key = _norm_timeint_key(tvi.attrib.get("timeInt", ""))
            if ti_key is None:
                return {"ok": False, "error_code": "ATSV-VIS-INVALID-TIMEINT", "profiles": {}, "sim_period": sim_period}
            try:
                vol = float(tvi.attrib.get("volume", "0"))
            except ValueError:
                return {"ok": False, "error_code": "ATSV-VIS-INVALID-VOLUME", "profiles": {}, "sim_period": sim_period}
            if (not math.isfinite(vol)) or abs(vol) > MAX_REASONABLE_VOLUME:
                return {"ok": False, "error_code": "ATSV-VIS-NONFINITE-VOLUME", "profiles": {}, "sim_period": sim_period}
            if vol < 0.0:
                return {"ok": False, "error_code": "ATSV-VIS-NEGATIVE-VOLUME", "profiles": {}, "sim_period": sim_period}
            if vol > 0.0:
                prof[ti_key] = round(vol, 4)
        profiles[vid] = prof

    return {"ok": True, "error_code": None, "profiles": profiles, "sim_period": sim_period}


def verify_equal_demand_v137(base_inpx: Any, opt_inpx: Any) -> Dict[str, Any]:
    a = inspect_inpx_v137(base_inpx)
    if not a["ok"]:
        return {"ok": False, "error_code": a["error_code"], "side": "base"}
    b = inspect_inpx_v137(opt_inpx)
    if not b["ok"]:
        return {"ok": False, "error_code": b["error_code"], "side": "opt"}
    if abs(a["sim_period"] - b["sim_period"]) > 1e-6:
        return {"ok": False, "error_code": "ATSV-VIS-PERIOD-MISMATCH"}
    if a["profiles"] != b["profiles"]:
        return {"ok": False, "error_code": "ATSV-VIS-DEMAND-PROFILE-MISMATCH"}
    return {"ok": True, "error_code": None, "sim_period": a["sim_period"]}


def verify_vissim_seeds_v137(
    results_dir: Any,
    expected_seeds: Any = 3,
    require_contiguous_ids: bool = True,
) -> Dict[str, Any]:
    if isinstance(expected_seeds, bool) or not isinstance(expected_seeds, int) or expected_seeds <= 0:
        return {"ok": False, "error_code": "ATSV-VIS-SEED-EXPECTATION-INVALID", "valid_seed_ids": []}
    if not isinstance(results_dir, (str, Path)) or not str(results_dir).strip():
        return {"ok": False, "error_code": "ATSV-VIS-RESULTS-DIR-EMPTY", "valid_seed_ids": []}
    rdir = Path(str(results_dir))
    if not rdir.exists() or not rdir.is_dir():
        return {"ok": False, "error_code": "ATSV-VIS-RESULTS-DIR-MISSING", "valid_seed_ids": []}

    valid_ids: List[int] = []
    invalid_files: List[str] = []
    for f in sorted(rdir.iterdir()):
        if not f.is_file():
            continue
        m = SEED_DB_RE.match(f.name)
        if not m:
            continue
        sid = int(m.group(1))
        if f.stat().st_size == 0:
            invalid_files.append(f.name)
            continue
        try:
            conn = sqlite3.connect(str(f))
            try:
                row = conn.execute("PRAGMA integrity_check;").fetchone()
                if not row or str(row[0]).lower() != "ok":
                    invalid_files.append(f.name)
                    continue
            finally:
                conn.close()
        except Exception:
            invalid_files.append(f.name)
            continue
        valid_ids.append(sid)

    if invalid_files:
        return {"ok": False, "error_code": "ATSV-VIS-SEED-CORRUPT", "valid_seed_ids": sorted(valid_ids), "invalid_files": invalid_files}
    if len(valid_ids) != expected_seeds:
        return {"ok": False, "error_code": "ATSV-VIS-SEED-COUNT-MISMATCH", "valid_seed_ids": sorted(valid_ids), "expected_seeds": expected_seeds}
    if require_contiguous_ids and sorted(valid_ids) != list(range(1, expected_seeds + 1)):
        return {"ok": False, "error_code": "ATSV-VIS-SEED-SEQUENCE-GAP", "valid_seed_ids": sorted(valid_ids)}
    return {"ok": True, "error_code": None, "valid_seed_ids": sorted(valid_ids), "expected_seeds": expected_seeds}
