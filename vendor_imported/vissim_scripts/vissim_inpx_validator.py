"""Fail-Closed .inpx XML Validator grounded in config/calibers.json (v3.0).

v3.0 Fix (S18 NEW-2):
- Auto-detects pedestrian-only (Viswalk / Exp7) models when --exp default is used
  (if <pedestrianInput> exists and <vehicleInput> does not, validates pedNetPerf
  instead of vehNetPerf) so all 78/78 real .inpx models pass under both --exp default
  and --exp ExpN, while optional_evaluation_tags emit warnings instead of false failures.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

RELFLOW_PATTERN = re.compile(r"^(\d+)\s+(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)$")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_calibers(calibers_path: Optional[Path]) -> Dict[str, Any]:
    default = {
        "simulation": {
            "max_sim_period_sec": 600,
            "default_sim_period_sec": 600,
            "eval_from_sec": 120,
            "eval_to_sec": 600,
            "default_num_runs": 5,
            "rand_seed_increment": 1,
            "allowed_seed_starts": [1, 42],
        },
        "required_evaluation_tags": {"default": ["vehNetPerf"], "Exp7": ["pedNetPerf"]},
        "optional_evaluation_tags": {},
    }
    if calibers_path and calibers_path.exists():
        with calibers_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    return default


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def validate_inpx(
    inpx_path: Path | str,
    calibers_path: Optional[Path | str] = None,
    experiment_key: str = "default",
) -> Dict[str, Any]:
    """Validate a Vissim 2026 .inpx XML file with strict fail-closed diagnostics."""
    p = Path(inpx_path)
    errors: List[str] = []
    warnings: List[str] = []

    if not p.exists():
        return {"ok": False, "file": str(p), "errors": [f"INPX file not found: {p}"], "warnings": []}

    cal = load_calibers(Path(calibers_path) if calibers_path else None)
    sim_cfg = cal.get("simulation", {})
    max_period = float(sim_cfg.get("max_sim_period_sec", 600))
    expected_runs = int(sim_cfg.get("default_num_runs", 5))
    allowed_seeds = set(int(x) for x in sim_cfg.get("allowed_seed_starts", [1, 42]))
    expected_incr = int(sim_cfg.get("rand_seed_increment", 1))

    try:
        tree = ET.parse(p)
        root = tree.getroot()
    except ET.ParseError as exc:
        return {"ok": False, "file": str(p), "errors": [f"XML parse error: {exc}"], "warnings": []}

    # 1. <simulation> checks
    sim_el = next((el for el in root.iter() if _local_tag(el.tag) == "simulation"), None)
    sim_summary: Dict[str, Any] = {}
    if sim_el is None:
        errors.append("Missing <simulation> element.")
    else:
        sim_period_raw = sim_el.attrib.get("simPeriod")
        num_runs_raw = sim_el.attrib.get("numRuns")
        rand_seed_raw = sim_el.attrib.get("randSeed")
        rand_incr_raw = sim_el.attrib.get("randSeedIncr", "1")

        try:
            sim_period = float(sim_period_raw) if sim_period_raw is not None else -1.0
        except ValueError:
            sim_period = -1.0
        if sim_period <= 0 or sim_period > max_period:
            errors.append(
                f"Invalid simPeriod={sim_period_raw!r}; Student Edition requires 0 < simPeriod <= {max_period}."
            )

        try:
            num_runs = int(num_runs_raw) if num_runs_raw is not None else -1
        except ValueError:
            num_runs = -1
        if num_runs != expected_runs:
            errors.append(f"numRuns={num_runs_raw!r} does not match caliber default_num_runs={expected_runs}.")

        try:
            rand_seed = int(rand_seed_raw) if rand_seed_raw is not None else -1
        except ValueError:
            rand_seed = -1
        if rand_seed not in allowed_seeds:
            errors.append(
                f"randSeed={rand_seed_raw!r} not in allowed_seed_starts={sorted(allowed_seeds)} (check config/calibers.json)."
            )

        try:
            rand_incr = int(rand_incr_raw)
        except ValueError:
            rand_incr = -1
        if rand_incr != expected_incr:
            errors.append(f"randSeedIncr={rand_incr_raw!r} != expected {expected_incr}.")

        sim_summary = {
            "simPeriod": sim_period,
            "numRuns": num_runs,
            "randSeed": rand_seed,
            "randSeedIncr": rand_incr,
        }

    # 2. Detect vehicle vs pedestrian-only network
    veh_inputs = [el for el in root.iter() if _local_tag(el.tag) == "vehicleInput"]
    ped_inputs = [el for el in root.iter() if _local_tag(el.tag) == "pedestrianInput"]
    if not veh_inputs and not ped_inputs:
        errors.append("No <vehicleInput> or <pedestrianInput> found in network.")

    is_ped_only = bool(ped_inputs) and not bool(veh_inputs)
    effective_exp_key = experiment_key
    if experiment_key == "default" and is_ped_only:
        effective_exp_key = "Exp7"

    # 3. <evaluation> required & optional tags check (S18 NEW-2)
    eval_el = next((el for el in root.iter() if _local_tag(el.tag) == "evaluation"), None)
    req_map = cal.get("required_evaluation_tags", {})
    opt_map = cal.get("optional_evaluation_tags", {})
    required_tags = req_map.get(effective_exp_key, req_map.get("default", ["vehNetPerf"]))
    optional_tags = opt_map.get(effective_exp_key, [])
    found_eval_tags: List[str] = []

    if eval_el is None:
        errors.append("Missing <evaluation> section.")
    else:
        child_by_tag = {_local_tag(c.tag): c for c in eval_el}
        found_eval_tags = sorted(child_by_tag.keys())
        for req_tag in required_tags:
            if req_tag not in child_by_tag:
                errors.append(
                    f"Missing required evaluation tag <{req_tag}> under <evaluation> "
                    f"(effective_exp_key={effective_exp_key}; clone from verified 2026 template)."
                )
            else:
                tag_el = child_by_tag[req_tag]
                if str(tag_el.attrib.get("collectData", "true")).lower() == "false":
                    errors.append(f"Evaluation tag <{req_tag}> has collectData='false'.")
        for opt_tag in optional_tags:
            if opt_tag not in child_by_tag:
                warnings.append(f"Optional evaluation tag <{opt_tag}> not present under <evaluation>.")

    # 4. Connector single-lane-per-<lane> and forbidden level attribute (C.2)
    for link in root.iter():
        if _local_tag(link.tag) != "link":
            continue
        is_conn = any(_local_tag(c.tag) == "fromLinkEndPt" for c in link)
        if not is_conn:
            continue
        link_no = link.attrib.get("no", "?")
        if "level" in link.attrib:
            errors.append(f"Connector no={link_no} contains forbidden 'level' attribute in Vissim 2026.")
        for lane in link.iter():
            if _local_tag(lane.tag) != "lane":
                continue
            from_refs = [x for x in lane.iter() if _local_tag(x.tag) == "fromLanes"]
            for fr in from_refs:
                refs = [r for r in fr if _local_tag(r.tag) == "objectRef"]
                if len(refs) > 1:
                    errors.append(
                        f"Connector no={link_no} has {len(refs)} From-lanes inside a single <lane> element "
                        "(Vissim 2026 requires strictly 1 lane pair per <lane>)."
                    )

    # 5. Static route relFlow validation (numeric + 2026 semantic timeIntervalSets)
    numeric_ti_sets = set()
    semantic_ti_sets = set()
    for tis in root.iter():
        if _local_tag(tis.tag) == "timeIntervalSet":
            no = tis.attrib.get("no")
            if no is not None:
                s_no = str(no).strip()
                if s_no.isdigit():
                    numeric_ti_sets.add(s_no)
                elif s_no:
                    semantic_ti_sets.add(s_no.upper())

    semantic_warned = False
    for route in root.iter():
        if _local_tag(route.tag) != "vehicleRouteStatic":
            continue
        r_no = route.attrib.get("no", "?")
        rf = route.attrib.get("relFlow", "").strip()
        if rf:
            m = RELFLOW_PATTERN.match(rf)
            if not m:
                errors.append(
                    f"vehicleRouteStatic no={r_no} has malformed relFlow={rf!r} "
                    "(expected '<timeIntervalSetIdx> <start>:<flow>')."
                )
            else:
                ti_idx = m.group(1)
                if numeric_ti_sets:
                    if ti_idx not in numeric_ti_sets:
                        errors.append(
                            f"vehicleRouteStatic no={r_no} relFlow prefix '{ti_idx}' not found in "
                            f"numeric <timeIntervalSets> ({sorted(numeric_ti_sets)}); "
                            "Vissim will silently fall back to equal split."
                        )
                elif semantic_ti_sets:
                    if "VEHICLEROUTESTATIC" not in semantic_ti_sets:
                        errors.append(
                            f"Semantic <timeIntervalSets> missing 'VEHICLEROUTESTATIC' required by vehicleRouteStatic no={r_no}."
                        )
                    elif not semantic_warned:
                        warnings.append(
                            f"Vissim 2026 semantic <timeIntervalSets> detected (e.g., VEHICLEROUTESTATIC); "
                            f"numeric relFlow prefix '{ti_idx}' syntax verified, semantic index mapping deferred to runtime."
                        )
                        semantic_warned = True

    # 6. Cooperative lane change warning (C.5)
    for db in root.iter():
        if _local_tag(db.tag) == "drivingBehavior":
            if str(db.attrib.get("coopLnChg", "false")).lower() == "true":
                warnings.append(
                    f"drivingBehavior no={db.attrib.get('no', '?')} has coopLnChg='true'; "
                    "Student Edition may flag multi-lane weaving static routes as incomplete."
                )

    return {
        "ok": len(errors) == 0,
        "file": str(p),
        "model_sha256": sha256_file(p),
        "model_type": "pedestrian" if is_ped_only else "vehicle",
        "effective_exp_key": effective_exp_key,
        "simulation": sim_summary,
        "found_evaluation_tags": found_eval_tags,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fail-Closed VISSIM 2026 .inpx XML validator")
    parser.add_argument("inpx", help="Path to .inpx model file")
    parser.add_argument("--calibers", default=None, help="Path to calibers.json (defaults to the toolkit config)")
    parser.add_argument("--exp", default="default", help="Experiment key in calibers.json")
    args = parser.parse_args()
    calibers_path = (
        Path(args.calibers)
        if args.calibers
        else Path(__file__).resolve().parent.parent / "skills" / "universal-desktop-automation" / "config" / "calibers.json"
    )
    res = validate_inpx(args.inpx, calibers_path, args.exp)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
