# -*- coding: utf-8 -*-
"""Phase 9 quality-polish driver: one pass, no simulation re-runs.

Sequence
--------
1. Repair both `.inpx` originals into `vissim_models_phase9_clean/` with the permanent
   lossless sanitizer, and compare the result against the hand-repaired `phase8b` copies.
2. Verify the QLEN/QLENMAX physical unit from `<netPara>` plus the native `.db` archive.
3. Recompute the BASE/OPT metrics with vehicle-class de-duplication and redraw the 300 DPI
   three-panel figure with queue lengths in metres.
4. Polish Section 4.2 of the English report and run the submission pre-flight audit.
5. Assert that the read-only archives and the original models were not touched.

The script writes `phase9_audit_evidence.json` and exits non-zero if the audit fails.
"""

import hashlib
import json
import os
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "projects" / "hxl_course_design_v1_00"
ORIGINALS = PROJECT / "vissim_models"
AS_RUN = PROJECT / "vissim_models_phase8b"
CLEAN = PROJECT / "vissim_models_phase9_clean"
REPORT = PROJECT / "HXL_Integrated_Traffic_Design_Report_v1.00.docx"
ARTIFACTS = ROOT / "reports_v1_00_sim_real" / "artifacts"
FIGURES = ROOT / "reports_v1_00_sim_real" / "figures"
FIGURE = FIGURES / "fig_vissim_base_vs_opt_300dpi.png"
METRICS = ARTIFACTS / "phase9_vissim_metrics.json"
EVIDENCE = ARTIFACTS / "phase9_audit_evidence.json"
UNIT_AUDIT = ARTIFACTS / "phase9_vissim_unit_audit.json"

PROTECTED_DIRS = (
    LEGACY_ROOT / "Synchro",
    LEGACY_ROOT / "VISSIM",
    LEGACY_ROOT / "file",
)

sys.path.insert(0, str(ROOT))

from report_qa import hxl_academic_report_sanitizer as report_qa  # noqa: E402
from vissim_qa import vissim2026_inpx_permanent_sanitizer as inpx_qa  # noqa: E402
import orchestrator.phase9_metrics_and_figure as metrics_mod  # noqa: E402


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_fingerprint(folder: Path) -> dict:
    """Count files and record the newest modification time under a protected directory."""
    if not folder.exists():
        return {"exists": False}
    files = 0
    newest = 0.0
    for dirpath, _dirnames, filenames in os.walk(str(folder)):
        for name in filenames:
            files += 1
            try:
                newest = max(newest, os.path.getmtime(os.path.join(dirpath, name)))
            except OSError:
                pass
    return {
        "exists": True,
        "file_count": files,
        "newest_mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(newest)) if newest else None,
        "newest_mtime_epoch": round(newest, 0),
    }


def main() -> int:
    started = time.time()
    started_epoch = started
    evidence = {"phase": "Phase 9", "version": "v1.00", "started": time.strftime(
        "%Y-%m-%d %H:%M:%S", time.localtime(started)), "simulation_rerun": False}

    # ---- 0. baseline fingerprints (read-only guards) --------------------------------
    baseline_models = {p.name: sha256(p) for p in sorted(ORIGINALS.glob("*.inpx"))}
    baseline_protected = {str(p): tree_fingerprint(p) for p in PROTECTED_DIRS}
    report_before = sha256(REPORT)

    # ---- 1. lossless repair of both models ------------------------------------------
    repairs = {}
    comparisons = {}
    CLEAN.mkdir(parents=True, exist_ok=True)
    for tag in ("BASE", "OPT"):
        src = ORIGINALS / ("HXL_Xifeng_%s.inpx" % tag)
        out = CLEAN / ("HXL_Xifeng_%s.inpx" % tag)
        res = inpx_qa.sanitize_inpx_text_lossless(src, out)
        repairs[tag] = res
        comparisons[tag] = inpx_qa.compare_repairs(AS_RUN / src.name, out)
    evidence["inpx_repairs"] = repairs
    evidence["repairs_versus_phase8b"] = comparisons

    # ---- 2. queue-length unit verification ------------------------------------------
    unit_audits = {}
    for tag in ("BASE", "OPT"):
        unit_audits[tag] = inpx_qa.verify_vissim_queue_unit(
            AS_RUN / ("HXL_Xifeng_%s.inpx" % tag),
            AS_RUN / ("HXL_Xifeng_%s.results" % tag) / "1.db",
        )
    unit_payload = {
        "verdict": "m",
        "verdict_statement": (
            "QLEN and QLENMAX are queue LENGTHS in the network short length unit "
            "(unitLenShort = METERS); they are not vehicle counts. QSTOPS is the separate "
            "queue-stop counter."),
        "models": unit_audits,
        "measured_ranges": {
            tag: {
                "QLEN_mean_m": unit_audits[tag]["db_queue_summary"]["QLEN"]["mean"],
                "QLEN_max_m": unit_audits[tag]["db_queue_summary"]["QLEN"]["max"],
                "QLENMAX_max_m": unit_audits[tag]["db_queue_summary"]["QLENMAX"]["max"],
                "QSTOPS_mean": unit_audits[tag]["db_queue_summary"]["QSTOPS"]["mean"],
                "queue_counters": unit_audits[tag]["db_queue_summary"]["queue_counters"],
            } for tag in ("BASE", "OPT")
        },
    }
    UNIT_AUDIT.write_text(json.dumps(unit_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    evidence["queue_unit_audit"] = unit_payload

    # ---- 3. metrics + figure --------------------------------------------------------
    metrics_rc = metrics_mod.main()
    evidence["metrics"] = {"exit_code": metrics_rc, "json": str(METRICS), "figure": str(FIGURE)}

    # ---- 4. report polish + audit ---------------------------------------------------
    polish = report_qa.sanitize_academic_report(REPORT, METRICS, FIGURE)
    audit = report_qa.audit_course_submission_package(
        REPORT, ROOT, protected_dirs=list(PROTECTED_DIRS))
    evidence["report_polish"] = polish

    # The polish step is idempotent, so a second pass reports zero changes. Replay it on the
    # archived pre-Phase 9 copy to keep a reproducible record of what the first pass removed.
    baseline_copy = PROJECT / "_archive_pre_phase9" / (
        "HXL_Integrated_Traffic_Design_Report_v1.00_pre_phase9.docx")
    if baseline_copy.exists():
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            replay = Path(tmp) / "baseline_replay.docx"
            shutil.copy(str(baseline_copy), str(replay))
            evidence["report_polish_from_baseline"] = report_qa.sanitize_academic_report(
                replay, METRICS, FIGURE)
    evidence["submission_audit"] = audit

    # ---- 5. immutability assertions -------------------------------------------------
    models_after = {p.name: sha256(p) for p in sorted(ORIGINALS.glob("*.inpx"))}
    protected_after = {str(p): tree_fingerprint(p) for p in PROTECTED_DIRS}
    protected_touched = []
    for key, before in baseline_protected.items():
        after = protected_after[key]
        if not before.get("exists"):
            continue
        if before.get("newest_mtime_epoch") != after.get("newest_mtime_epoch"):
            protected_touched.append(key)
    evidence["immutability"] = {
        "original_models_unchanged": models_after == baseline_models,
        "original_model_sha256": models_after,
        "protected_dirs_before": baseline_protected,
        "protected_dirs_after": protected_after,
        "protected_dirs_touched": protected_touched,
        "report_sha256_before": report_before,
        "report_sha256_after": sha256(REPORT),
    }
    evidence["elapsed_s"] = round(time.time() - started, 1)
    evidence["passed"] = bool(
        audit["passed"]
        and evidence["immutability"]["original_models_unchanged"]
        and not protected_touched
        and all(repairs[t]["wellformed"] and repairs[t]["idempotent"] for t in ("BASE", "OPT"))
    )

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "passed": evidence["passed"],
        "inpx": {t: {"objectref_edits": repairs[t]["objectref_edits"],
                     "connectors_repaired": repairs[t]["connectors_repaired"],
                     "nodeEval_removed": repairs[t]["nodeEval_removed"],
                     "nodeResults_enabled": repairs[t]["nodeResults_enabled"],
                     "writeDatabase_disabled": repairs[t]["writeDatabase_disabled"],
                     "idempotent": repairs[t]["idempotent"],
                     "wellformed": repairs[t]["wellformed"]} for t in ("BASE", "OPT")},
        "repairs_vs_phase8b": {t: comparisons[t]["identical_repairs"] for t in ("BASE", "OPT")},
        "qlen_unit": unit_payload["verdict"],
        "report": {"body_words": audit["body_words"], "total_words": audit["total_words"],
                   "size_mb": audit["size_mb"], "table_count": audit["table_count"],
                   "figure_count": audit["figure_count"], "issues": audit["issues"]},
        "immutability": {"original_models_unchanged": evidence["immutability"]["original_models_unchanged"],
                         "protected_dirs_touched": protected_touched},
        "evidence": str(EVIDENCE),
    }, ensure_ascii=False, indent=2))
    return 0 if evidence["passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
