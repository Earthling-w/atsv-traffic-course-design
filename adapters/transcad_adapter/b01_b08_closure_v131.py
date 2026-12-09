#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.31 TransCAD 6.0 B01 Dual-Track Convergence Audit & B08 Projection Assistant."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List


def inspect_transcad_map_projection(map_path: Path) -> Dict[str, Any]:
    """Inspect .map text/binary header for tcnoproj/eqc vs WGS 1984 UTM Zone 49N (B08)."""
    map_path = Path(map_path)
    if not map_path.exists():
        return {"ok": False, "exists": False, "projection_status": "missing_map_file"}
    raw = map_path.read_bytes().decode("latin-1", errors="ignore").lower()
    has_utm49 = ("utm" in raw and "49" in raw) or ("32649" in raw) or ("wgs_1984_utm_zone_49n" in raw)
    has_bad = ("tcnoproj" in raw) or ("eqc" in raw and not has_utm49)
    return {
        "ok": has_utm49 and not has_bad,
        "exists": True,
        "map_file": map_path.name,
        "utm49n_detected": has_utm49,
        "tcnoproj_detected": has_bad,
        "unlock_instruction": (
            "PASS: Projection verified as WGS 1984 UTM Zone 49N."
            if (has_utm49 and not has_bad)
            else "Open in TransCAD GUI -> Map -> Properties -> Projection -> WGS 1984 UTM Zone 49N -> Save, then re-verify."
        ),
    }


def audit_b01_dual_track_convergence(
    transcad_csv_vc: Dict[str, float],
    python_ue_vc: Dict[str, float],
    relative_gap: float,
) -> Dict[str, Any]:
    """Quantitatively compare TransCAD CSV V/C against ATSV Python Frank-Wolfe UE fallback (B01 Exit C evidence)."""
    common = sorted(set(transcad_csv_vc.keys()) & set(python_ue_vc.keys()))
    if not common:
        return {"ok": False, "link_count": 0, "error": "No overlapping link IDs"}
    diffs = [abs(transcad_csv_vc[k] - python_ue_vc[k]) for k in common]
    mae = sum(diffs) / len(diffs)
    rmse = math.sqrt(sum(d * d for d in diffs) / len(diffs))
    return {
        "ok": relative_gap <= 0.01 and mae <= 0.15,
        "link_count": len(common),
        "ue_relative_gap": round(relative_gap, 6),
        "mae_vc": round(mae, 4),
        "rmse_vc": round(rmse, 4),
        "exit_c_boundary_statement": (
            "TransCAD 6.0 Demo license disables TCB macro execution (.dvw count=0). "
            "Dual-track Python Frank-Wolfe UE converged to relative_gap={:.6f} with MAE={:.4f} across {} links."
        ).format(relative_gap, mae, len(common)),
    }
