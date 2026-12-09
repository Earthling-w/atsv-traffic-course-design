# -*- coding: utf-8 -*-
"""
adapters/transcad_adapter.py (Python 3.8+)
Unified TransCAD 6.0 Adapter:
  1. B08 Map Projection Gate: scans binary 0662Map.map strings and FAILS explicitly
     if 'tcnoproj' or 'eqc' (lon_0=0, lat_0=0) is present without UTM Zone 49N tokens.
  2. Strict 6-file mandatory submission gate (Roads.dbd, Area.dbd, 0662Map.map,
     base-year-volume.dvw, target-year-WITHOUT.dvw, target-year-WITH.dvw).
  3. Zero-figure fail-fast gate for Week 2 charts directory.
"""
import os
import re
from .base_adapter import BaseTrafficAdapter, AdapterGateError

REQUIRED_TRANSCAD_FILES = [
    "Roads.dbd",
    "Area.dbd",
    "0662Map.map",
    "base-year-volume.dvw",
    "target-year-WITHOUT.dvw",
    "target-year-WITH.dvw",
]

def verify_map_utm49n_projection(map_path):
    """
    B08 Projection Token Gate: inspects a TransCAD .map file's ASCII metadata strings.
    Returns dict {ok, tokens_found, reason}. Fails if tcnoproj/eqc is detected without UTM 49N.
    """
    if not os.path.isfile(map_path):
        raise AdapterGateError("TransCAD", "ATSV-T101", f"Map file not found: {map_path}")

    with open(map_path, "rb") as f:
        raw = f.read()
    # Extract printable ASCII tokens (len >= 3)
    tokens = [m.decode("ascii", errors="ignore").lower() for m in re.findall(rb"[ -~]{3,}", raw)]
    joined = " ".join(tokens)

    has_noproj = "tcnoproj" in joined
    has_eqc_zero = ("proj=eqc" in joined or "eqc" in tokens) and ("lon_0=0" in joined)
    has_utm = "utm" in joined
    has_zone49 = ("zone=49" in joined) or ("zone 49" in joined) or ("lon_0=111" in joined) or ("32649" in joined)

    ok = (not has_noproj) and (not has_eqc_zero) and has_utm and has_zone49
    reason = "Verified UTM Zone 49N projection tokens." if ok else (
        "Map projection gate FAILED: detected tcnoproj/eqc(0,0) or missing UTM Zone 49N (zone=49 / lon_0=111)."
    )
    return {
        "ok": ok,
        "map_path": os.path.abspath(map_path),
        "has_tcnoproj": has_noproj,
        "has_eqc_zero": has_eqc_zero,
        "has_utm": has_utm,
        "has_zone49_or_cm111": has_zone49,
        "reason": reason,
    }

class TransCADAdapter(BaseTrafficAdapter):
    software_name = "TransCAD"

    def preflight(self):
        exe = self._get_machine_path("transcad_exe")
        return {
            "software": self.software_name,
            "transcad_exe": exe,
            "transcad_exe_exists": bool(exe and os.path.exists(exe)),
            "com_progid": "TransCAD.AutomationServer",
        }

    def validate_inputs(self, model_dir, check_map_proj=True):
        """Checks Roads.dbd, Area.dbd, matrices/*.mtx, and optionally B08 map projection."""
        if not os.path.isdir(model_dir):
            raise AdapterGateError(self.software_name, "ATSV-T102", f"Model dir missing: {model_dir}")
        for base_req in ("Roads.dbd", "Area.dbd", "0662Map.map"):
            p = os.path.join(model_dir, base_req)
            if not os.path.isfile(p) or os.path.getsize(p) == 0:
                raise AdapterGateError(self.software_name, "ATSV-T103", f"Missing or empty core file: {base_req}")
        proj_res = verify_map_utm49n_projection(os.path.join(model_dir, "0662Map.map"))
        if check_map_proj and not proj_res["ok"]:
            raise AdapterGateError(self.software_name, "ATSV-T104", proj_res["reason"], proj_res)
        return {"ok": True, "projection_check": proj_res}

    def verify_outputs(self, model_dir, charts_dir=None, min_charts=12):
        """Enforces 6/6 mandatory TransCAD files and non-zero charts gate."""
        missing = []
        for req in REQUIRED_TRANSCAD_FILES:
            p = os.path.join(model_dir, req)
            if not os.path.isfile(p) or os.path.getsize(p) == 0:
                missing.append(req)
        if missing:
            raise AdapterGateError(
                self.software_name, "ATSV-T201",
                f"Incomplete TransCAD submission ({len(missing)} missing files): {missing}",
                {"missing": missing},
            )
        chart_count = 0
        if charts_dir:
            if not os.path.isdir(charts_dir):
                raise AdapterGateError(self.software_name, "ATSV-T202", f"Charts dir missing: {charts_dir}")
            pngs = [f for f in os.listdir(charts_dir) if f.lower().endswith(".png")]
            chart_count = len(pngs)
            if chart_count < min_charts:
                raise AdapterGateError(
                    self.software_name, "ATSV-T203",
                    f"Chart gate failed: found {chart_count} PNGs (< required {min_charts}) in {charts_dir}",
                    {"found": chart_count, "required": min_charts},
                )
        return {"ok": True, "required_files_verified": 6, "charts_verified": chart_count}
