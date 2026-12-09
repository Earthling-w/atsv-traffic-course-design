# -*- coding: utf-8 -*-
"""
adapters/vissim_adapter.py (Python 3.8+)
Unified PTV VISSIM 2026 Student Adapter (zero COM dependency):
  1. Parses native VISSIM .inpx XML files to verify Student-Edition limits
     (simPeriod <= 600 s) before launching any simulation batch.
  2. Enforces the Equal-Demand Red Line (audit_vissim_inpx_pair): sums all
     <vehicleInputs><vehicleInput><timeIntVehVols> volumes in Base.inpx vs. Opt.inpx
     and raises AdapterGateError if total input demand differs (e.g., locking 3,600 = 3,600 veh/h).
  3. Enforces the Guidebook p. 15 forbidden '*.mer' exclusion gate on submission folders/ZIPs.
"""
import os
import zipfile
import xml.etree.ElementTree as ET
from .base_adapter import BaseTrafficAdapter, AdapterGateError

STUDENT_MAX_SIM_SEC = 600.0

def parse_inpx_metadata(inpx_path):
    """Parses simPeriod (s), numRuns, and total vehicle input volume (veh/h) from a VISSIM .inpx XML."""
    if not os.path.isfile(inpx_path):
        raise AdapterGateError("VISSIM", "ATSV-V101", f".inpx file not found: {inpx_path}")
    try:
        tree = ET.parse(inpx_path)
        root = tree.getroot()
    except ET.ParseError as exc:
        raise AdapterGateError("VISSIM", "ATSV-V102", f"Invalid .inpx XML: {exc}", {"path": inpx_path})

    sim_period = None
    num_runs = 1
    sim_el = root.find(".//simulation")
    if sim_el is not None:
        sp = sim_el.attrib.get("simPeriod")
        nr = sim_el.attrib.get("numRuns")
        if sp is not None:
            sim_period = float(sp)
        if nr is not None:
            num_runs = int(float(nr))

    total_veh_input = 0.0
    input_count = 0
    for vi in root.findall(".//vehicleInput"):
        # VISSIM stores volumes either on <timeIntervalVehVolume volume="..."/> or directly on vehicleInput
        vols = vi.findall(".//timeIntervalVehVolume")
        if vols:
            for tv in vols:
                v = tv.attrib.get("volume")
                if v is not None:
                    total_veh_input += float(v)
                    input_count += 1
        elif "volume" in vi.attrib:
            total_veh_input += float(vi.attrib["volume"])
            input_count += 1

    return {
        "path": os.path.abspath(inpx_path),
        "sim_period_sec": sim_period,
        "num_runs": num_runs,
        "vehicle_input_entries": input_count,
        "total_demand_veh_h": round(total_veh_input, 2),
    }

def audit_vissim_inpx_pair(base_inpx, opt_inpx, max_sim_sec=STUDENT_MAX_SIM_SEC, tol_veh_h=1e-3):
    """Enforces Student-Edition simPeriod <= 600 s AND equal-demand (Base == Opt) red line."""
    b = parse_inpx_metadata(base_inpx)
    o = parse_inpx_metadata(opt_inpx)

    for tag, info in (("BASE", b), ("OPT", o)):
        sp = info["sim_period_sec"]
        if sp is not None and sp > max_sim_sec:
            raise AdapterGateError(
                "VISSIM", "ATSV-V103",
                f"{tag} simPeriod ({sp}s) exceeds VISSIM Student limit ({max_sim_sec}s).",
                {"scenario": tag, "sim_period_sec": sp, "limit_sec": max_sim_sec},
            )

    diff = abs(b["total_demand_veh_h"] - o["total_demand_veh_h"])
    if diff > tol_veh_h:
        raise AdapterGateError(
            "VISSIM", "ATSV-V104",
            f"Equal-demand gate FAILED: BASE={b['total_demand_veh_h']} veh/h vs OPT={o['total_demand_veh_h']} veh/h.",
            {"base_demand": b["total_demand_veh_h"], "opt_demand": o["total_demand_veh_h"], "diff": round(diff, 3)},
        )

    return {
        "ok": True,
        "equal_demand_veh_h": b["total_demand_veh_h"],
        "base": b,
        "opt": o,
    }

class VISSIMAdapter(BaseTrafficAdapter):
    software_name = "VISSIM"

    def preflight(self):
        exe = self._get_machine_path("vissim_exe")
        return {
            "software": self.software_name,
            "vissim_exe": exe,
            "vissim_exe_exists": bool(exe and os.path.exists(exe)),
            "student_max_sim_sec": STUDENT_MAX_SIM_SEC,
        }

    def validate_inputs(self, base_inpx, opt_inpx):
        return audit_vissim_inpx_pair(base_inpx, opt_inpx)

    def verify_outputs(self, submission_dir_or_zip):
        """Rejects any VISSIM submission containing forbidden *.mer raw trajectory files."""
        mer_files = []
        inpx_files = []
        if os.path.isfile(submission_dir_or_zip) and submission_dir_or_zip.lower().endswith(".zip"):
            with zipfile.ZipFile(submission_dir_or_zip, "r") as zf:
                for name in zf.namelist():
                    low = name.lower()
                    if low.endswith(".mer"):
                        mer_files.append(name)
                    elif low.endswith(".inpx"):
                        inpx_files.append(name)
        elif os.path.isdir(submission_dir_or_zip):
            for root, _, files in os.walk(submission_dir_or_zip):
                for f in files:
                    low = f.lower()
                    if low.endswith(".mer"):
                        mer_files.append(os.path.join(root, f))
                    elif low.endswith(".inpx"):
                        inpx_files.append(os.path.join(root, f))
        else:
            raise AdapterGateError(self.software_name, "ATSV-V201", f"Path not found: {submission_dir_or_zip}")

        if mer_files:
            raise AdapterGateError(
                self.software_name, "ATSV-V202",
                f"Forbidden *.mer files detected in VISSIM submission ({len(mer_files)} files).",
                {"mer_files": mer_files[:10]},
            )
        if not inpx_files:
            raise AdapterGateError(self.software_name, "ATSV-V203", "No .inpx simulation files found in submission.")
        return {"ok": True, "inpx_count": len(inpx_files), "mer_count": 0}
