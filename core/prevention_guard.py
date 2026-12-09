# -*- coding: utf-8 -*-
"""
core/prevention_guard.py (Python 3.8+)
ATSV v1.05 Active Prevention Engine ("防重犯引擎")

Upgrades ATSV self-learning from passive post-mortem logging to active pre-flight
prevention across all 4 traffic software platforms (ArcGIS 10.8, TransCAD 6.0,
VISSIM 2026 Student, Synchro 11) plus DOCX/ZIP delivery, Windows .cmd scripts,
and repository hygiene.

Key capabilities:
1. Executable rule engine backed by knowledge/prevention_rules.json.
2. Atomic hit tracking (`prevented_count` + `last_prevented_at`) so the platform
   measures how many repeat mistakes were actively stopped before causing damage.
3. `synthesize_rule_from_pitfall()` to convert promoted pitfalls into structured
   prevention rules automatically.
4. Zero `assert` runtime gates; every check returns structured machine-readable
   findings with severity (`block` | `warn`) and concrete remediation guidance.
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageStat

DEFAULT_RULES_REL = Path("knowledge") / "prevention_rules.json"

# v1.05 deployment adjustment: hygiene rules (GUARD-HYG-*) follow the repository's
# established wording-redline scope (tests/test_workbuddy_rulings_and_sim_v100.py).
# Third-party bundles, historical archives, generated outputs, the agent memory
# directory and the documents that *define* the redline are out of scope -- otherwise
# archived legacy documents make a repo-wide hygiene gate impossible to ever pass,
# and the gate gets switched off instead of being trusted.
REPO_SCOPE_EXCLUDE_DIRS = frozenset({
    ".venv", ".git", "__pycache__", ".workbuddy",
    "vendor_imported", "kits_imported",
    "05_archive_runs", "04_archive_runs", "output", "_week2_kit",
})
REPO_SCOPE_EXCLUDE_FILES = frozenset({
    "test_atsv_v1_00_suite.py",     # asserts the redline, must contain the terms
    "test_course_design_v1_00.py",  # same
    "00_高效Agent提示词库与实战分析.md",  # the prompt library that defines the marker ban
})


def _utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_guard_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, str(path))
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def load_prevention_rules(rules_path: Path | str) -> Dict[str, Any]:
    rp = Path(rules_path).resolve()
    if not rp.is_file():
        raise FileNotFoundError(f"Prevention rules file not found: {rp}")
    data = json.loads(rp.read_text(encoding="utf-8"))
    if "rules" not in data or not isinstance(data["rules"], list):
        raise ValueError(f"Invalid prevention_rules.json schema in {rp}")
    return data


def _scan_files_by_ext(target: Path, extensions: Tuple[str, ...],
                       repo_scope: bool = False) -> List[Path]:
    exts = tuple(e.lower() for e in extensions)
    if target.is_file():
        if repo_scope and target.name in REPO_SCOPE_EXCLUDE_FILES:
            return []
        return [target] if target.suffix.lower() in exts else []
    if not target.is_dir():
        return []
    found: List[Path] = []
    for root, dirs, files in os.walk(target):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", ".venv")]
        if repo_scope:
            dirs[:] = [d for d in dirs if d not in REPO_SCOPE_EXCLUDE_DIRS]
        for fn in sorted(files):
            if repo_scope and fn in REPO_SCOPE_EXCLUDE_FILES:
                continue
            if fn.lower().endswith(exts):
                found.append(Path(root) / fn)
    return found


def _scan_zip_or_dir_forbidden_ext(target: Path, forbidden_exts: List[str]) -> List[str]:
    bad_exts = tuple(e.lower() for e in forbidden_exts)
    hits: List[str] = []
    if target.is_file() and target.suffix.lower() == ".zip":
        with zipfile.ZipFile(target, "r") as zf:
            for name in zf.namelist():
                if name.lower().endswith(bad_exts):
                    hits.append(name)
    elif target.is_dir():
        for p in _scan_files_by_ext(target, bad_exts):
            hits.append(str(p.relative_to(target)).replace("\\", "/"))
    elif target.is_file() and target.suffix.lower() in bad_exts:
        hits.append(target.name)
    return hits


def zip_entry_names_raw(zip_path: Path | str) -> List[str]:
    """
    Read entry names straight from the ZIP central directory.

    CPython's ``zipfile`` rebuilds every name through ``ZipInfo()``, whose __init__
    rewrites ``os.sep`` to "/". On Windows that means a genuinely backslashed entry
    (exactly what makes Word report a corrupt .docx) reads back as clean, so
    ``namelist()`` is the wrong witness here. The byte-level view is the truthful one.
    """
    raw = Path(zip_path).read_bytes()
    names: List[str] = []
    sig = b"PK\x01\x02"
    pos = 0
    while True:
        idx = raw.find(sig, pos)
        if idx < 0 or idx + 46 > len(raw):
            break
        name_len = int.from_bytes(raw[idx + 28:idx + 30], "little")
        extra_len = int.from_bytes(raw[idx + 30:idx + 32], "little")
        comment_len = int.from_bytes(raw[idx + 32:idx + 34], "little")
        names.append(raw[idx + 46:idx + 46 + name_len].decode("utf-8", errors="replace"))
        pos = idx + 46 + name_len + extra_len + comment_len
    return names


def _parse_vissim_inpx_basic(inpx_path: Path) -> Dict[str, Any]:
    tree = ET.parse(str(inpx_path))
    root = tree.getroot()
    sim_period: Optional[float] = None
    num_runs: Optional[int] = None
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag == "simulation":
            if "simperiod" in {k.lower() for k in elem.attrib}:
                for k, v in elem.attrib.items():
                    if k.lower() == "simperiod":
                        sim_period = float(v)
                    elif k.lower() == "numruns":
                        num_runs = int(float(v))
    total_vol = 0.0
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag in ("timeintervalvehvolume", "vehicleinput"):
            for k, v in elem.attrib.items():
                if k.lower() == "volume":
                    total_vol += float(v)
    return {
        "path": str(inpx_path),
        "sim_period_sec": sim_period,
        "num_runs": num_runs,
        "total_demand_veh_h": round(total_vol, 3),
    }


def _evaluate_rule(
    rule: Dict[str, Any],
    target: Optional[Path] = None,
    base_inpx: Optional[Path] = None,
    opt_inpx: Optional[Path] = None,
) -> Dict[str, Any]:
    check_type = rule.get("check_type", "")
    params = rule.get("params", {}) or {}
    base_res: Dict[str, Any] = {
        "rule_id": rule["rule_id"],
        "pitfall_id": rule.get("pitfall_id", ""),
        "software": rule.get("software", "ATSV"),
        "severity": rule.get("severity", "block"),
        "title": rule.get("title", ""),
        "status": "skip",
        "detail": "",
        "remediation": rule.get("remediation", ""),
    }

    # --- ArcGIS rules ---
    if check_type == "arcgis_shp_utm49n":
        if not target or not target.exists():
            return base_res
        shps = _scan_files_by_ext(target, (".shp",))
        if not shps:
            base_res["detail"] = "No .shp files found under target"
            return base_res
        missing_prj: List[str] = []
        wrong_crs: List[str] = []
        for shp in shps:
            prj = shp.with_suffix(".prj")
            if not prj.is_file():
                missing_prj.append(shp.name)
            else:
                txt = prj.read_text(encoding="utf-8", errors="ignore").lower()
                if ("utm_zone_49n" not in txt) and ("32649" not in txt) and ("zone 49n" not in txt):
                    wrong_crs.append(shp.name)
        if missing_prj or wrong_crs:
            base_res["status"] = "triggered"
            base_res["detail"] = f"missing_prj={missing_prj}, wrong_crs={wrong_crs}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(shps)} .shp verified UTM Zone 49N"
        return base_res

    if check_type == "arcgis_shp_sidecars":
        if not target or not target.exists():
            return base_res
        shps = _scan_files_by_ext(target, (".shp",))
        if not shps:
            return base_res
        missing_sidecars: List[str] = []
        for shp in shps:
            for ext in (".dbf", ".shx"):
                if not shp.with_suffix(ext).is_file():
                    missing_sidecars.append(f"{shp.stem}{ext}")
        if missing_sidecars:
            base_res["status"] = "triggered"
            base_res["detail"] = f"Missing shapefile sidecars: {missing_sidecars}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(shps)} shapefiles have complete .dbf/.shx sidecars"
        return base_res

    if check_type == "image_non_blank_stddev":
        if not target or not target.exists():
            return base_res
        imgs = _scan_files_by_ext(target, (".png", ".jpg", ".jpeg"))
        if not imgs:
            return base_res
        min_w = int(params.get("min_width_px", 800))
        min_std = float(params.get("min_gray_stddev", 2.0))
        bad: List[str] = []
        for img_p in imgs:
            with Image.open(img_p) as im:
                w, _h = im.size
                std = float(ImageStat.Stat(im.convert("L")).stddev[0])
                if w < min_w or std <= min_std:
                    bad.append(f"{img_p.name} (w={w}, stddev={std:.2f})")
        if bad:
            base_res["status"] = "triggered"
            base_res["detail"] = f"Blank or low-res image(s): {bad}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(imgs)} image(s) passed width>={min_w} & stddev>{min_std}"
        return base_res

    # --- TransCAD rules ---
    if check_type == "transcad_map_utm49n_b08":
        if not target or not target.exists():
            return base_res
        maps = _scan_files_by_ext(target, (".map",))
        if not maps:
            return base_res
        bad_maps: List[str] = []
        for mp in maps:
            raw = mp.read_bytes()
            ascii_txt = " ".join(
                m.decode("ascii", errors="ignore")
                for m in re.findall(rb"[ -~]{4,}", raw)
            ).lower()
            has_noproj = "tcnoproj" in ascii_txt
            has_eqc = ("eqc" in ascii_txt) and ("lon_0=0" in ascii_txt or "eqc(0" in ascii_txt)
            has_utm = "utm" in ascii_txt
            has_49 = any(tok in ascii_txt for tok in ("zone=49", "zone 49", "lon_0=111", "32649"))
            if has_noproj or has_eqc or not (has_utm and has_49):
                bad_maps.append(f"{mp.name} (tcnoproj={has_noproj}, eqc={has_eqc}, utm49={has_utm and has_49})")
        if bad_maps:
            base_res["status"] = "triggered"
            base_res["detail"] = f"B08 projection mismatch: {bad_maps}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(maps)} .map file(s) verified UTM Zone 49N"
        return base_res

    if check_type == "forbidden_extensions":
        if not target or not target.exists():
            return base_res
        exts = list(params.get("extensions", []))
        hits = _scan_zip_or_dir_forbidden_ext(target, exts)
        if hits:
            base_res["status"] = "triggered"
            base_res["detail"] = f"Forbidden file(s) detected ({exts}): {hits[:10]}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"0 forbidden files ({exts})"
        return base_res

    if check_type == "transcad_od_csv_sanity":
        if not target or not target.exists():
            return base_res
        csvs = [p for p in _scan_files_by_ext(target, (".csv",)) if "od" in p.name.lower()]
        if not csvs:
            return base_res
        bad_csvs: List[str] = []
        for cp in csvs:
            with cp.open("r", encoding="utf-8-sig", errors="ignore") as fh:
                reader = list(csv.reader(fh))
            if len(reader) < 2:
                bad_csvs.append(f"{cp.name}: empty")
                continue
            for r_idx, row in enumerate(reader[1:], start=2):
                for cell in row[1:]:
                    val_s = cell.strip()
                    if not val_s:
                        continue
                    try:
                        val = float(val_s)
                    except ValueError:
                        continue
                    if val < -1e-9 or val != val:  # negative or NaN
                        bad_csvs.append(f"{cp.name} row {r_idx}: invalid value {val_s}")
                        break
        if bad_csvs:
            base_res["status"] = "triggered"
            base_res["detail"] = "; ".join(bad_csvs[:8])
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(csvs)} OD CSV(s) non-negative & finite"
        return base_res

    # --- VISSIM rules ---
    if check_type == "vissim_student_600s":
        inpx_files: List[Path] = []
        for p in (base_inpx, opt_inpx):
            if p and p.is_file():
                inpx_files.append(p)
        if not inpx_files and target and target.exists():
            inpx_files = _scan_files_by_ext(target, (".inpx",))
        if not inpx_files:
            return base_res
        max_sec = float(params.get("max_sim_sec", 600.0))
        violations: List[str] = []
        for f in inpx_files:
            info = _parse_vissim_inpx_basic(f)
            sp = info["sim_period_sec"]
            if sp is not None and sp > max_sec:
                violations.append(f"{f.name}: simPeriod={sp}s > {max_sec}s")
        if violations:
            base_res["status"] = "triggered"
            base_res["detail"] = "; ".join(violations)
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(inpx_files)} .inpx within {max_sec}s Student limit"
        return base_res

    if check_type == "vissim_equal_demand":
        if not (base_inpx and opt_inpx and base_inpx.is_file() and opt_inpx.is_file()):
            return base_res
        tol = float(params.get("tolerance_veh_h", 1e-3))
        b = _parse_vissim_inpx_basic(base_inpx)
        o = _parse_vissim_inpx_basic(opt_inpx)
        diff = abs(b["total_demand_veh_h"] - o["total_demand_veh_h"])
        if diff > tol:
            base_res["status"] = "triggered"
            base_res["detail"] = (
                f"Unequal demand: BASE={b['total_demand_veh_h']} veh/h vs "
                f"OPT={o['total_demand_veh_h']} veh/h (diff={diff:.3f})"
            )
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"Equal demand verified: {b['total_demand_veh_h']} = {o['total_demand_veh_h']} veh/h"
        return base_res

    # --- Synchro UTDF 5-file completeness ---
    if check_type == "synchro_utdf_five_files":
        if not target or not target.is_dir():
            return base_res
        required = ("LAYOUT.CSV", "LANES.CSV", "VOLUMES.CSV", "TIMING.CSV", "PHASING.CSV")
        existing_upper = {p.name.upper(): p for p in target.iterdir() if p.is_file()}
        if not any(r in existing_upper for r in required):
            return base_res
        missing_or_empty: List[str] = []
        for req in required:
            if req not in existing_upper:
                missing_or_empty.append(f"{req}(missing)")
            else:
                lines = [
                    ln for ln in existing_upper[req].read_text(encoding="utf-8", errors="ignore").splitlines()
                    if ln.strip()
                ]
                if len(lines) < 3:
                    missing_or_empty.append(f"{req}(empty_rows={max(0, len(lines)-2)})")
        if missing_or_empty:
            base_res["status"] = "triggered"
            base_res["detail"] = f"Incomplete UTDF bundle: {missing_or_empty}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = "All 5 UTDF CSV tables present and non-empty"
        return base_res

    # --- DOCX rules ---
    if check_type == "docx_posix_ooxml":
        if not target or not target.exists():
            return base_res
        docs = _scan_files_by_ext(target, (".docx",))
        if not docs:
            return base_res
        bad_docs: List[str] = []
        for dp in docs:
            bad_entries = [n for n in zip_entry_names_raw(dp) if "\\" in n]
            if bad_entries:
                bad_docs.append(f"{dp.name} ({len(bad_entries)} backslash entries)")
        if bad_docs:
            base_res["status"] = "triggered"
            base_res["detail"] = "; ".join(bad_docs)
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(docs)} .docx passed POSIX OOXML check (0 backslashes)"
        return base_res

    if check_type == "docx_max_size_mb":
        if not target or not target.exists():
            return base_res
        docs = _scan_files_by_ext(target, (".docx",))
        if not docs:
            return base_res
        limit_mb = float(params.get("max_mb", 4.4))
        oversize: List[str] = []
        for dp in docs:
            mb = dp.stat().st_size / (1024.0 * 1024.0)
            if mb > limit_mb:
                oversize.append(f"{dp.name} ({mb:.2f} MB > {limit_mb} MB)")
        if oversize:
            base_res["status"] = "triggered"
            base_res["detail"] = "; ".join(oversize)
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(docs)} .docx within {limit_mb} MB limit"
        return base_res

    # --- CMD non-ASCII rule (PIT-019) ---
    if check_type == "cmd_ascii_only":
        if not target or not target.exists():
            return base_res
        cmds = _scan_files_by_ext(target, (".cmd", ".bat"))
        if not cmds:
            return base_res
        bad_cmds: List[str] = []
        for cp in cmds:
            raw = cp.read_text(encoding="utf-8", errors="ignore")
            non_ascii = [ch for ch in raw if ord(ch) > 127]
            if non_ascii:
                bad_cmds.append(f"{cp.name} ({len(non_ascii)} non-ASCII chars)")
        if bad_cmds:
            base_res["status"] = "triggered"
            base_res["detail"] = f"OEM codepage risk in .cmd/.bat: {bad_cmds}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(cmds)} .cmd/.bat script(s) strictly ASCII"
        return base_res

    # --- Hygiene rules ---
    if check_type == "no_todo_placeholders":
        if not target or not target.exists():
            return base_res
        files = _scan_files_by_ext(target, (".py", ".md", ".json"), repo_scope=True)
        if not files:
            return base_res
        cp_list = params.get("marker_codepoints", [[47, 47, 32, 84, 79, 68, 79], [35, 32, 84, 79, 68, 79]])
        markers = list(params.get("markers", [])) or ["".join(chr(c) for c in seq) for seq in cp_list]
        hits: List[str] = []
        for fp in files:
            txt = fp.read_text(encoding="utf-8", errors="ignore")
            for mk in markers:
                if mk in txt:
                    hits.append(f"{fp.name}:{mk}")
        if hits:
            base_res["status"] = "triggered"
            base_res["detail"] = f"Placeholder markers found: {hits[:10]}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(files)} file(s) free of unfinished placeholder markers"
        return base_res

    if check_type == "forbidden_terms_scan":
        if not target or not target.exists():
            return base_res
        files = _scan_files_by_ext(target, (".py", ".md", ".json"), repo_scope=True)
        if not files:
            return base_res
        # Decode unicode codepoints dynamically so this module never embeds literal restricted terms
        codepoints = params.get("term_codepoints", [])
        terms = ["".join(chr(c) for c in seq) for seq in codepoints]
        hits: List[str] = []
        for fp in files:
            txt = fp.read_text(encoding="utf-8", errors="ignore")
            for term in terms:
                if term and (term in txt or term in fp.name):
                    hits.append(f"{fp.name}")
                    break
        if hits:
            base_res["status"] = "triggered"
            base_res["detail"] = f"Restricted closure wording found in: {hits[:10]}"
        else:
            base_res["status"] = "pass"
            base_res["detail"] = f"{len(files)} file(s) passed wording hygiene"
        return base_res

    return base_res


def run_prevention_guard(
    rules_path: Path | str,
    software: str = "all",
    target: Optional[Path | str] = None,
    base_inpx: Optional[Path | str] = None,
    opt_inpx: Optional[Path | str] = None,
    record_hits: bool = False,
) -> Dict[str, Any]:
    rp = Path(rules_path).resolve()
    db = load_prevention_rules(rp)
    sw_norm = software.strip().lower()

    t_path = Path(target).resolve() if target else None
    b_path = Path(base_inpx).resolve() if base_inpx else None
    o_path = Path(opt_inpx).resolve() if opt_inpx else None

    results: List[Dict[str, Any]] = []
    blocked: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    passed: List[Dict[str, Any]] = []
    dirty = False
    now_iso = _utc_now_iso()

    for rule in db["rules"]:
        if not rule.get("enabled", True):
            continue
        r_sw = str(rule.get("software", "")).strip().lower()
        if sw_norm != "all" and r_sw != sw_norm:
            continue
        ev = _evaluate_rule(rule, target=t_path, base_inpx=b_path, opt_inpx=o_path)
        results.append(ev)
        if ev["status"] == "triggered":
            if ev["severity"] == "block":
                blocked.append(ev)
            else:
                warnings.append(ev)
            if record_hits:
                rule["prevented_count"] = int(rule.get("prevented_count", 0)) + 1
                rule["last_prevented_at"] = now_iso
                dirty = True
        elif ev["status"] == "pass":
            passed.append(ev)

    if dirty:
        db["updated_at"] = now_iso
        _atomic_write_json(rp, db)

    return {
        "ok": len(blocked) == 0,
        "software": software,
        "rules_path": str(rp),
        "checked_at": now_iso,
        "summary": {
            "evaluated": len(results),
            "passed": len(passed),
            "warnings": len(warnings),
            "blocked": len(blocked),
            "skipped": len(results) - len(passed) - len(warnings) - len(blocked),
        },
        "blocked": blocked,
        "warnings": warnings,
        "passed": passed,
        "results": results,
    }


def synthesize_rule_from_pitfall(
    rules_path: Path | str,
    pitfall_id: str,
    software: str,
    title: str,
    check_type: str,
    remediation: str,
    severity: str = "block",
    params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Promotes a verified pitfall into an executable prevention rule in
    knowledge/prevention_rules.json (atomic write, deduplicated by pitfall_id + check_type).
    """
    rp = Path(rules_path).resolve()
    db = load_prevention_rules(rp)
    for existing in db["rules"]:
        if existing.get("pitfall_id") == pitfall_id and existing.get("check_type") == check_type:
            return {"created": False, "rule": existing}

    sw_code = re.sub(r"[^A-Z0-9]", "", software.upper())[:3] or "GEN"
    max_num = 0
    for r in db["rules"]:
        m = re.search(r"(\d+)$", str(r.get("rule_id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))
    new_rule = {
        "rule_id": f"GUARD-{sw_code}-{max_num + 1:03d}",
        "pitfall_id": pitfall_id,
        "software": software.lower(),
        "severity": severity if severity in ("block", "warn") else "block",
        "enabled": True,
        "title": title,
        "check_type": check_type,
        "params": params or {},
        "remediation": remediation,
        "prevented_count": 0,
        "last_prevented_at": None,
    }
    db["rules"].append(new_rule)
    db["updated_at"] = _utc_now_iso()
    _atomic_write_json(rp, db)
    return {"created": True, "rule": new_rule}
