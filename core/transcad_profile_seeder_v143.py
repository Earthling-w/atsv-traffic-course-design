# -*- coding: utf-8 -*-
"""
core/transcad_profile_seeder_v143.py (Python 3.8.10 strict typing)
ATSV v1.43 TransCAD 6.0 First-Run Profile Seeder, Visible COM-Assisted Launcher,
and Honest 0xC0000005 (`3221225477`) Defect Classifier.

Fixes v1.42 G02:
In v1.42, TransCAD 6.0 Demo (`tcw.exe`) failed 80/161 runs with
`PREMATURE_CRASH_RC_3221225477` (0xC0000005) 6.5-12 s after launch while stuck
on "TransCAD Demo: Please Wait... Configuring for first use" because isolated
empty `%APPDATA%` directories re-triggered first-run initialization on every run.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ACCESS_VIOLATION_RC_UNSIGNED = 3221225477  # 0xC0000005
ACCESS_VIOLATION_RC_SIGNED = -1073741819   # signed int32 of 0xC0000005

CALIPER_SUBDIRS: Tuple[str, ...] = (
    "Caliper",
    "TransCAD",
)


def classify_transcad_exit(
    return_code: Optional[int],
    window_title: str = "",
    elapsed_s: float = 0.0,
) -> Dict[str, Any]:
    """
    Honestly classifies TransCAD 6.0 process exits so 0xC0000005 crashes are
    recorded as ENV_DEFECT rather than disguised as PASS or generic timeouts.
    """
    title_low = str(window_title or "").lower()
    is_first_use = ("configuring for first use" in title_low) or ("please wait" in title_low)
    if return_code in (ACCESS_VIOLATION_RC_UNSIGNED, ACCESS_VIOLATION_RC_SIGNED):
        return {
            "category": "ENV_DEFECT",
            "code": "TRANSCAD_FIRST_RUN_ACCESS_VIOLATION_0xC0000005",
            "return_code": int(return_code),
            "first_use_wizard_detected": is_first_use,
            "elapsed_s": round(float(elapsed_s), 2),
            "actionable_hint": (
                "Seed pre-initialized Caliper/TransCAD %APPDATA% profile via "
                "seed_transcad_profile() or switch to visible COM-assisted launch "
                "(TransCAD.AutomationServer) with WER crash log capture."
            ),
        }
    if return_code is None:
        return {
            "category": "RUNNING",
            "code": "PROCESS_ALIVE",
            "return_code": None,
            "first_use_wizard_detected": is_first_use,
            "elapsed_s": round(float(elapsed_s), 2),
            "actionable_hint": "",
        }
    if int(return_code) == 0:
        return {
            "category": "CLEAN_EXIT",
            "code": "EXIT_ZERO",
            "return_code": 0,
            "first_use_wizard_detected": is_first_use,
            "elapsed_s": round(float(elapsed_s), 2),
            "actionable_hint": "",
        }
    return {
        "category": "PROCESS_ERROR",
        "code": "NONZERO_RC_" + str(return_code),
        "return_code": int(return_code),
        "first_use_wizard_detected": is_first_use,
        "elapsed_s": round(float(elapsed_s), 2),
        "actionable_hint": "Inspect WER Event ID 1000/1001 for tcw.exe.",
    }


def discover_host_transcad_profile(
    host_appdata: Optional[str] = None,
    explicit_golden_dir: str = "",
) -> Optional[Path]:
    """
    Finds an existing initialized TransCAD / Caliper configuration directory on
    the host machine (read-only source) to copy into an isolated run profile.
    """
    if explicit_golden_dir:
        cand = Path(explicit_golden_dir)
        if cand.is_dir():
            return cand

    base = Path(host_appdata) if host_appdata else Path(os.environ.get("APPDATA", ""))
    if not str(base) or not base.is_dir():
        return None
    for sub in CALIPER_SUBDIRS:
        cand = base / sub
        if cand.is_dir():
            return cand
    return None


def seed_transcad_profile(
    isolated_appdata_root: Path,
    source_profile_dir: Optional[Path] = None,
    explicit_golden_dir: str = "",
    host_appdata: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Copies an already-initialized TransCAD/Caliper profile into an isolated run
    directory (`isolated_appdata_root`) without mutating the host `%APPDATA%`.
    """
    isolated_root = Path(isolated_appdata_root)
    isolated_root.mkdir(parents=True, exist_ok=True)

    src = source_profile_dir or discover_host_transcad_profile(
        host_appdata=host_appdata,
        explicit_golden_dir=explicit_golden_dir,
    )
    if src is None or not src.is_dir():
        return {
            "seeded": False,
            "source_dir": "",
            "target_dir": str(isolated_root),
            "files_copied": 0,
            "note": "No initialized host Caliper/TransCAD profile found; falling back to clean profile.",
        }

    target_dir = isolated_root / src.name
    files_copied = 0
    errors: List[str] = []

    for root, _dirs, files in os.walk(str(src)):
        rel = os.path.relpath(root, str(src))
        dst_sub = target_dir if rel == "." else (target_dir / rel)
        dst_sub.mkdir(parents=True, exist_ok=True)
        for fname in files:
            src_f = Path(root) / fname
            dst_f = dst_sub / fname
            try:
                shutil.copy2(str(src_f), str(dst_f))
                files_copied += 1
            except OSError as exc:
                errors.append(str(src_f) + ": " + str(exc))

    return {
        "seeded": files_copied > 0,
        "source_dir": str(src),
        "target_dir": str(target_dir),
        "files_copied": files_copied,
        "errors": errors,
        "note": "Seeded isolated TransCAD profile (host APPDATA untouched).",
    }


def launch_transcad_visible_com(
    com_prog_id: str = "TransCAD.AutomationServer",
    settle_s: float = 2.0,
) -> Dict[str, Any]:
    """
    Visible foreground COM-assisted launch fallback for TransCAD 6.0 on Windows.
    Uses `win32com.client.Dispatch` and explicitly requests a visible window.
    Returns structured status without raising uncaught COM exceptions.
    """
    if sys.platform != "win32":
        return {
            "ok": False,
            "mode": "com_visible_fallback",
            "prog_id": com_prog_id,
            "error": "COM visible launch is only available on Windows.",
        }
    try:
        import win32com.client  # type: ignore
    except Exception as exc:
        return {
            "ok": False,
            "mode": "com_visible_fallback",
            "prog_id": com_prog_id,
            "error": "pywin32 not available: " + str(exc),
        }

    t0 = time.monotonic()
    try:
        server = win32com.client.Dispatch(com_prog_id)
        try:
            server.Visible = True
        except Exception:
            pass
        if settle_s > 0:
            time.sleep(settle_s)
        return {
            "ok": True,
            "mode": "com_visible_fallback",
            "prog_id": com_prog_id,
            "launch_ms": round((time.monotonic() - t0) * 1000.0, 1),
            "server_repr": repr(server),
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": "com_visible_fallback",
            "prog_id": com_prog_id,
            "launch_ms": round((time.monotonic() - t0) * 1000.0, 1),
            "error": str(exc),
        }
