# -*- coding: utf-8 -*-
"""v1.01 dual MOVEMENT table re-check and clean submission bundle build.

Reads the six existing v1.01 VISSIM archives (no simulation is re-run), queries the
MOVEMENT main table and the vehicle-class table together, records the audit trail, and
then assembles the stand-alone course-design submission folder whose manifest is audited
against the Chang'an University constraints.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from submission_v101 import hxl_v101_submission_bundler as bundler  # noqa: E402
from vissim_v101 import vissim_dual_movement_table_extractor as dual  # noqa: E402

PROJECT = ROOT / "projects"
V100 = PROJECT / "hxl_course_design_v1_00"
V101 = PROJECT / "hxl_course_design_v1_01"

MODEL_DIR = V100 / "vissim_models_v1_01"
BASE_DIR = MODEL_DIR / "HXL_Xifeng_BASE.results"
OPT_DIR = MODEL_DIR / "HXL_Xifeng_OPT_eq3600.results"
REPORT = V101 / "HXL_Integrated_Traffic_Design_Report_v1.01.docx"
REPORT_V100 = V100 / "HXL_Integrated_Traffic_Design_Report_v1.00.docx"
BUNDLE = V101 / "submission_bundle_v1.01"

FIG_DIRS = (
    V101 / "figures",
    V100 / "figures",
    V100 / "gis_bus" / "viz" / "figures_upgraded",
    ROOT / "reports_v1_00_sim_real" / "figures",
)

AUDIT_JSON = ROOT / "reports_v1_00_sim_real" / "artifacts" / "v101" / "v101_dual_movement_audit.json"
BUNDLE_JSON = ROOT / "reports_v1_00_sim_real" / "artifacts" / "v101" / "v101_bundle_audit.json"

# BASE run set is 2/3/4 (seeds 42/43/44); 1.db is a stray duplicate of seed 42 left by the
# first launch and is deliberately excluded from every aggregate.
BASE_RUN_SET = ("2.db", "3.db", "4.db")
OPT_RUN_SET = ("1.db", "2.db", "3.db")


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _seed(db: Path) -> int:
    conn = sqlite3.connect(str(db))
    try:
        return int(conn.execute("SELECT RANDSEED FROM SIMULATIONRUN").fetchone()[0])
    finally:
        conn.close()


def inventory(folder: Path):
    return [
        {"file": p.name, "bytes": p.stat().st_size,
         "seed": _seed(p), "sha256_16": _sha(p)[:16]}
        for p in sorted(folder.glob("*.db"))
    ]


def main() -> int:
    base_dbs = [BASE_DIR / n for n in BASE_RUN_SET]
    opt_dbs = [OPT_DIR / n for n in OPT_RUN_SET]
    for path in base_dbs + opt_dbs:
        if not path.exists():
            raise SystemExit("missing archive: %s" % path)

    dual_result = dual.aggregate_dual_movement_runs(base_dbs, opt_dbs)
    dual_result["run_set"] = {
        "base": [str(p.relative_to(ROOT)) for p in base_dbs],
        "opt": [str(p.relative_to(ROOT)) for p in opt_dbs],
        "base_seeds": [_seed(p) for p in base_dbs],
        "opt_seeds": [_seed(p) for p in opt_dbs],
        "note": "BASE 1.db duplicates seed 42 and is excluded from the three-run aggregate.",
    }
    dual_result["db_inventory"] = {
        "base": inventory(BASE_DIR),
        "opt": inventory(OPT_DIR),
    }
    dual_result["simulation_rerun"] = False
    AUDIT_JSON.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_JSON.write_text(json.dumps(dual_result, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = bundler.build_v101_submission_bundle(
        REPORT, list(FIG_DIRS), MODEL_DIR, BUNDLE)

    payload = {
        "bundle": manifest,
        "v1_00_report_sha256": _sha(REPORT_V100),
        "v1_01_report_sha256": _sha(REPORT),
        "dual_table": {
            "has_class_vehdelay": dual_result["has_class_vehdelay"],
            "summary": dual_result["summary"],
            "per_run": {
                "base": [r["class_table"] for r in dual_result["base_runs"]],
                "opt": [r["class_table"] for r in dual_result["opt_runs"]],
            },
        },
    }
    BUNDLE_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "passed": manifest["passed"],
        "issues": manifest["issues"],
        "bundle": str(BUNDLE.relative_to(ROOT)),
        "figures": manifest["copied_figures_count"],
        "models": manifest["copied_models_count"],
        "words": manifest["report"]["word_count"],
        "size_mb": manifest["report"]["size_mb"],
        "has_class_vehdelay": dual_result["has_class_vehdelay"],
        "summary": dual_result["summary"],
    }, ensure_ascii=False, indent=2))
    return 0 if manifest["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
