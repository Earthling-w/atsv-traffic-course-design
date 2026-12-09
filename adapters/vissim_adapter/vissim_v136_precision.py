# -*- coding: utf-8 -*-
"""
ATSV v1.36 VISSIM 2026 INPX Equal-Demand & Seed Watchdog (Python 3.8.10 compatible).
Fixes N-04 bool residual, N-11 non-numeric timeInt collision, and inspect_inpx error_code key.
"""
from __future__ import annotations

import re
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _norm_timeint_key(raw: str) -> Optional[Tuple[float, ...]]:
    """
    Normalize timeInt string ('1 0' == '1.0 0.0') to a float tuple.
    Returns None if empty or contains non-numeric tokens (prevents sentinel collision).
    """
    tokens = str(raw or "").strip().split()
    if not tokens:
        return None
    out: List[float] = []
    for tok in tokens:
        try:
            out.append(round(float(tok), 6))
        except ValueError:
            return None
    return tuple(out)


def inspect_inpx_v136(inpx_path: Any) -> Dict[str, Any]:
    """
    Parse VISSIM .inpx XML and extract normalized vehicleInput demand profiles.
    Always includes 'error_code' (None on success, structured code on failure).
    """
    if not isinstance(inpx_path, (str, Path)) or not str(inpx_path).strip():
        return {"ok": False, "error_code": "ATSV-VIS-INPX-EMPTY-PATH", "profiles": {}, "sim_period": 0.0}

    p = Path(str(inpx_path))
    if not p.exists() or not p.is_file():
        return {"ok": False, "error_code": "ATSV-VIS-INPX-MISSING", "profiles": {}, "sim_period": 0.0}

    try:
        tree = ET.parse(str(p))
        root = tree.getroot()
    except Exception as exc:
        return {
            "ok": False,
            "error_code": "ATSV-VIS-INPX-PARSE-ERROR",
            "detail": str(exc),
            "profiles": {},
            "sim_period": 0.0,
        }

    sim_period = 0.0
    for elem in root.iter():
        tag = elem.tag.split("}", 1)[-1]
        if tag == "simulation":
            try:
                sim_period = float(elem.attrib.get("simPeriod", "0"))
            except ValueError:
                sim_period = -1.0

    if sim_period <= 0.0:
        return {
            "ok": False,
            "error_code": "ATSV-VIS-INVALID-SIM-PERIOD",
            "profiles": {},
            "sim_period": sim_period,
        }

    profiles: Dict[str, Dict[Tuple[float, ...], float]] = {}
    for vi in root.iter():
        if vi.tag.split("}", 1)[-1] != "vehicleInput":
            continue
        vid = str(vi.attrib.get("no", "")).strip() or str(vi.attrib.get("link", "")).strip()
        prof: Dict[Tuple[float, ...], float] = {}
        for tvi in vi.iter():
            if tvi.tag.split("}", 1)[-1] != "timeIntVehVolume":
                continue
            raw_ti = tvi.attrib.get("timeInt", "")
            ti_key = _norm_timeint_key(raw_ti)
            if ti_key is None:
                return {
                    "ok": False,
                    "error_code": "ATSV-VIS-INVALID-TIMEINT",
                    "detail": "Non-numeric timeInt: %r" % (raw_ti,),
                    "profiles": {},
                    "sim_period": sim_period,
                }
            try:
                vol = float(tvi.attrib.get("volume", "0"))
            except ValueError:
                return {
                    "ok": False,
                    "error_code": "ATSV-VIS-INVALID-VOLUME",
                    "profiles": {},
                    "sim_period": sim_period,
                }
            if vol < 0.0:
                return {
                    "ok": False,
                    "error_code": "ATSV-VIS-NEGATIVE-VOLUME",
                    "profiles": {},
                    "sim_period": sim_period,
                }
            # Omit zero-volume padding intervals
            if vol > 0.0:
                prof[ti_key] = round(vol, 4)
        profiles[vid] = prof

    return {
        "ok": True,
        "error_code": None,
        "profiles": profiles,
        "sim_period": sim_period,
    }


def verify_equal_demand_v136(base_inpx: Any, opt_inpx: Any) -> Dict[str, Any]:
    """Compare two VISSIM .inpx files for exact equal time-varying demand profiles."""
    a = inspect_inpx_v136(base_inpx)
    if not a["ok"]:
        return {"ok": False, "error_code": a["error_code"], "side": "base", "detail": a.get("detail")}
    b = inspect_inpx_v136(opt_inpx)
    if not b["ok"]:
        return {"ok": False, "error_code": b["error_code"], "side": "opt", "detail": b.get("detail")}

    if abs(a["sim_period"] - b["sim_period"]) > 1e-6:
        return {"ok": False, "error_code": "ATSV-VIS-PERIOD-MISMATCH"}

    if a["profiles"] != b["profiles"]:
        return {"ok": False, "error_code": "ATSV-VIS-DEMAND-PROFILE-MISMATCH"}

    return {"ok": True, "error_code": None, "sim_period": a["sim_period"]}


SEED_DB_RE = re.compile(r"^(\d+)\.db$", re.IGNORECASE)


def verify_vissim_seeds_v136(
    results_dir: Any,
    expected_seeds: Any = 3,
    require_contiguous_ids: bool = True,
) -> Dict[str, Any]:
    """
    Verify VISSIM multi-seed SQLite outputs (1.db..N.db).
    N-04 residual fix: explicitly rejects bool for expected_seeds (bool is a subclass of int).
    """
    if isinstance(expected_seeds, bool) or not isinstance(expected_seeds, int) or expected_seeds <= 0:
        return {
            "ok": False,
            "error_code": "ATSV-VIS-SEED-EXPECTATION-INVALID",
            "valid_seed_ids": [],
        }

    if not isinstance(results_dir, (str, Path)) or not str(results_dir).strip():
        return {
            "ok": False,
            "error_code": "ATSV-VIS-RESULTS-DIR-EMPTY",
            "valid_seed_ids": [],
        }

    rdir = Path(str(results_dir))
    if not rdir.exists() or not rdir.is_dir():
        return {
            "ok": False,
            "error_code": "ATSV-VIS-RESULTS-DIR-MISSING",
            "valid_seed_ids": [],
        }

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
                cur = conn.execute("PRAGMA integrity_check;")
                row = cur.fetchone()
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
        return {
            "ok": False,
            "error_code": "ATSV-VIS-SEED-CORRUPT",
            "valid_seed_ids": sorted(valid_ids),
            "invalid_files": invalid_files,
        }

    if len(valid_ids) != expected_seeds:
        return {
            "ok": False,
            "error_code": "ATSV-VIS-SEED-COUNT-MISMATCH",
            "valid_seed_ids": sorted(valid_ids),
            "expected_seeds": expected_seeds,
        }

    if require_contiguous_ids:
        expected_seq = list(range(1, expected_seeds + 1))
        if sorted(valid_ids) != expected_seq:
            return {
                "ok": False,
                "error_code": "ATSV-VIS-SEED-SEQUENCE-GAP",
                "valid_seed_ids": sorted(valid_ids),
                "expected_sequence": expected_seq,
            }

    return {
        "ok": True,
        "error_code": None,
        "valid_seed_ids": sorted(valid_ids),
        "expected_seeds": expected_seeds,
    }
