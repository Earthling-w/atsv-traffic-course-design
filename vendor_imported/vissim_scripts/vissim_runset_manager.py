"""Atomic Run-Set Isolation Manager for PTV Vissim 2026.

Resolves S16 C-04 (stale .db triggering instant false completion), C-05
(old/new run contamination), C-07 (half-written .db & unchecked .err),
E-02 (hash-bound resume state), and E-03 (pre-run archive & manifest).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from vissim_sqlite_verifier import check_db_integrity


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class RunsetManager:
    """Isolates each VISSIM run batch into a clean, auditable run_manifest.json."""

    def __init__(self, runs_root: Path | str, config: Optional[Dict[str, Any]] = None) -> None:
        self.runs_root = Path(runs_root)
        self.runs_root.mkdir(parents=True, exist_ok=True)
        self.config = config or {}
        rv = self.config.get("result_verification", {})
        self.expected_runs = int(rv.get("expected_runs", 5))
        self.min_db_bytes = int(rv.get("min_db_bytes", 8192))
        self.fatal_patterns = [
            re.compile(p)
            for p in rv.get(
                "err_fatal_patterns",
                [
                    r"(?i)cannot initialize",
                    r"(?i)has more than one from-lane",
                    r"(?i)route.*incomplete",
                    r"(?i)fatal",
                    r"无法初始化",
                    r"不完整",
                    r"无法解决对于特征属性.*相对流量",
                ],
            )
        ]
        self.warning_patterns = [
            re.compile(p)
            for p in rv.get(
                "err_warning_patterns",
                [r"(?i)waiting for lane change", r"(?i)removed from network", r"(?i)warning", r"警告"],
            )
        ]

    def _results_dir_for(self, inpx_path: Path) -> Path:
        return inpx_path.parent / f"{inpx_path.stem}.results"

    def prepare_runset(self, inpx_path: Path | str, isolate_layx: bool = True) -> Dict[str, Any]:
        """Archive any pre-existing .results directory so the new run starts 100% clean."""
        model = Path(inpx_path).resolve()
        if not model.exists():
            raise FileNotFoundError(f"Model not found: {model}")

        model_sha = sha256_file(model)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{model.stem}_{ts}_{model_sha[:8]}"
        run_dir = self.runs_root / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        results_dir = self._results_dir_for(model)
        archived_prev: Optional[str] = None
        if results_dir.exists():
            archive_target = run_dir / "archive_prev_results"
            shutil.move(str(results_dir), str(archive_target))
            archived_prev = str(archive_target)

        # Archive pre-existing .err files next to the model so we only audit new errors
        archived_errs: List[str] = []
        for err_file in model.parent.glob(f"{model.stem}*.err"):
            err_archive_dir = run_dir / "archive_prev_err"
            err_archive_dir.mkdir(exist_ok=True)
            dst = err_archive_dir / err_file.name
            shutil.move(str(err_file), str(dst))
            archived_errs.append(str(dst))

        # Optionally isolate sidecar .layx to prevent Quick Mode toggle inversion (Q9)
        layx_backup: Optional[str] = None
        layx_path = model.with_suffix(".layx")
        if isolate_layx and layx_path.exists():
            layx_backup_path = run_dir / f"{layx_path.name}.bak"
            shutil.move(str(layx_path), str(layx_backup_path))
            layx_backup = str(layx_backup_path)

        ctx = {
            "run_id": run_id,
            "run_dir": str(run_dir),
            "model_path": str(model),
            "model_sha256": model_sha,
            "results_dir": str(results_dir),
            "archived_prev_results": archived_prev,
            "archived_prev_err": archived_errs,
            "layx_backup": layx_backup,
            "started_at_utc": ts,
            "start_monotonic": time.monotonic(),
        }
        return ctx

    def restore_layx(self, ctx: Dict[str, Any]) -> None:
        bak = ctx.get("layx_backup")
        if bak and Path(bak).exists():
            model = Path(ctx["model_path"])
            dst = model.with_suffix(".layx")
            if not dst.exists():
                shutil.move(bak, str(dst))

    def audit_err_files(self, model_path: Path) -> Tuple[List[str], List[str]]:
        """Return (fatal_errors, warnings) from .err files generated during this run."""
        fatals: List[str] = []
        warnings: List[str] = []
        for err_file in sorted(model_path.parent.glob(f"{model_path.stem}*.err")):
            content = err_file.read_text(encoding="utf-8", errors="replace")
            for line in content.splitlines():
                s = line.strip()
                if not s:
                    continue
                if any(p.search(s) for p in self.fatal_patterns):
                    fatals.append(f"{err_file.name}: {s}")
                elif any(p.search(s) for p in self.warning_patterns):
                    warnings.append(f"{err_file.name}: {s}")
        return fatals, warnings

    def verify_and_seal(
        self,
        ctx: Dict[str, Any],
        expected_runs: Optional[int] = None,
        min_db_bytes: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Verify 5-gate completion contract and write immutable run_manifest.json."""
        exp_n = expected_runs if expected_runs is not None else self.expected_runs
        min_bytes = min_db_bytes if min_db_bytes is not None else self.min_db_bytes
        results_dir = Path(ctx["results_dir"])
        model_path = Path(ctx["model_path"])
        run_dir = Path(ctx["run_dir"])

        errors: List[str] = []
        db_records: List[Dict[str, Any]] = []

        if not results_dir.exists():
            errors.append(f"Results directory was not created: {results_dir}")
            dbs: List[Path] = []
        else:
            dbs = sorted(results_dir.glob("*.db"))

        if len(dbs) != exp_n:
            errors.append(f"Expected exactly {exp_n} .db files in isolated runset, found {len(dbs)}.")

        for db in dbs:
            size = db.stat().st_size
            ok_int, int_msg = check_db_integrity(db)
            if size < min_bytes:
                errors.append(f"{db.name} size {size} B < min_db_bytes ({min_bytes} B).")
            if not ok_int:
                errors.append(f"{db.name} failed SQLite integrity check: {int_msg}")
            db_records.append(
                {
                    "name": db.name,
                    "path": str(db.resolve()),
                    "size_bytes": size,
                    "sha256": sha256_file(db),
                    "integrity_ok": ok_int,
                }
            )

        err_fatals, err_warnings = self.audit_err_files(model_path)
        errors.extend(err_fatals)

        elapsed = round(time.monotonic() - float(ctx.get("start_monotonic", time.monotonic())), 2)
        status = "COMPLETE" if not errors else "FAILED"

        manifest = {
            "schema_version": "vissim-run-manifest/1.0",
            "run_id": ctx["run_id"],
            "status": status,
            "ok": status == "COMPLETE",
            "model_path": ctx["model_path"],
            "model_sha256": ctx["model_sha256"],
            "results_dir": ctx["results_dir"],
            "archived_prev_results": ctx.get("archived_prev_results"),
            "expected_runs": exp_n,
            "actual_runs": len(dbs),
            "elapsed_sec": elapsed,
            "db_files": db_records,
            "warnings": err_warnings,
            "errors": errors,
            "sealed_at_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        }

        manifest_path = run_dir / "run_manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest["manifest_path"] = str(manifest_path)

        # Also write structured JSONL run log entry (S16 E-04)
        log_path = self.runs_root / "run.log.jsonl"
        with log_path.open("a", encoding="utf-8") as lf:
            lf.write(
                json.dumps(
                    {
                        "run_id": ctx["run_id"],
                        "model": model_path.name,
                        "status": status,
                        "actual_runs": len(dbs),
                        "elapsed_sec": elapsed,
                        "error_count": len(errors),
                        "warning_count": len(err_warnings),
                        "sealed_at_utc": manifest["sealed_at_utc"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        return manifest
