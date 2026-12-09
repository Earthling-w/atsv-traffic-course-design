# -*- coding: utf-8 -*-
"""
core/rule_health_auditor.py (Python 3.8+)
ATSV v1.08 Self-Learning Rule Health & Recurring-Failure Recommender.

Inspects the 3 active memory files in `knowledge/`:
  - `known_pitfalls.json`
  - `pending_lessons.json`
  - `prevention_rules.json`

Produces actionable governance telemetry:
  1. Unlinked pitfalls: verified lessons in `known_pitfalls.json` that do not yet
     have an executable `GUARD-*` rule in `prevention_rules.json`.
  2. Dormant rules: active rules with `prevented_count == 0` (to monitor coverage).
  3. Recurring open drafts (`occurrences >= 2`) with automated candidate
     `GUARD_CHECK_TYPES` recommendations so repeat pain points get promoted faster.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

KEYWORD_TO_CHECK_TYPE = (
    ("tcnoproj", "transcad_map_utm49n_b08"),
    ("eqc", "transcad_map_utm49n_b08"),
    ("utm", "arcgis_shp_utm49n"),
    (".prj", "arcgis_shp_utm49n"),
    ("600", "vissim_student_600s"),
    ("demand", "vissim_equal_demand"),
    (".mer", "forbidden_extensions"),
    (".hst", "forbidden_extensions"),
    (".lok", "forbidden_extensions"),
    ("utdf", "synchro_utdf_five_files"),
    ("backslash", "docx_posix_ooxml"),
    ("4.4", "docx_max_size_mb"),
    (".cmd", "cmd_ascii_only"),
)


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _recommend_check_type(symptom: str, software: str) -> Optional[str]:
    low = f"{software} {symptom}".lower()
    for kw, ctype in KEYWORD_TO_CHECK_TYPE:
        if kw in low:
            return ctype
    return None


def audit_self_learning_health(root_dir: Path | str) -> Dict[str, Any]:
    root = Path(root_dir).resolve()
    kb = root / "knowledge"

    pitfalls_db = _read_json(kb / "known_pitfalls.json")
    pending_db = _read_json(kb / "pending_lessons.json")
    rules_db = _read_json(kb / "prevention_rules.json")

    lessons = pitfalls_db.get("lessons", [])
    drafts = pending_db.get("drafts", [])
    rules = rules_db.get("rules", [])

    linked_pitfalls = {str(r.get("pitfall_id", "")).strip() for r in rules if r.get("enabled", True)}
    unlinked_pitfalls = [
        {"id": p.get("id"), "software": p.get("software"), "title": p.get("title")}
        for p in lessons
        if str(p.get("id", "")).strip() not in linked_pitfalls
    ]

    active_rules = [r for r in rules if r.get("enabled", True)]
    dormant_rules = [
        {"rule_id": r.get("rule_id"), "software": r.get("software"), "title": r.get("title")}
        for r in active_rules
        if int(r.get("prevented_count", 0)) == 0
    ]
    triggered_rules = [
        {
            "rule_id": r.get("rule_id"),
            "software": r.get("software"),
            "prevented_count": int(r.get("prevented_count", 0)),
        }
        for r in active_rules
        if int(r.get("prevented_count", 0)) > 0
    ]

    recurring_open_drafts: List[Dict[str, Any]] = []
    for d in drafts:
        if d.get("status") != "open":
            continue
        occ = int(d.get("occurrences", 1))
        rec_ctype = _recommend_check_type(str(d.get("symptom", "")), str(d.get("software", "")))
        if occ >= 2 or rec_ctype is not None:
            recurring_open_drafts.append(
                {
                    "draft_id": d.get("draft_id"),
                    "software": d.get("software"),
                    "error_code": d.get("error_code"),
                    "occurrences": occ,
                    "recommended_check_type": rec_ctype,
                    "symptom_preview": str(d.get("symptom", ""))[:100],
                }
            )

    coverage_ratio = (
        round((len(lessons) - len(unlinked_pitfalls)) / len(lessons), 3) if lessons else 1.0
    )
    return {
        "ok": True,
        "root_dir": str(root),
        "counts": {
            "verified_pitfalls": len(lessons),
            "active_rules": len(active_rules),
            "triggered_rules": len(triggered_rules),
            "dormant_rules": len(dormant_rules),
            "unlinked_pitfalls": len(unlinked_pitfalls),
            "recurring_or_actionable_drafts": len(recurring_open_drafts),
        },
        "pitfall_to_rule_coverage_ratio": coverage_ratio,
        "triggered_rules": triggered_rules,
        "unlinked_pitfalls": unlinked_pitfalls,
        "dormant_rules": dormant_rules,
        "recurring_open_drafts": recurring_open_drafts,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ATSV v1.08 Self-Learning Rule Health Auditor")
    ap.add_argument("--root", default=".", help="ATSV repository root")
    args = ap.parse_args(argv)
    rep = audit_self_learning_health(args.root)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
