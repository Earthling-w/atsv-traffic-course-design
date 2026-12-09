# -*- coding: utf-8 -*-
"""
adapters/synchro_adapter.py (Python 3.8+)
Unified Synchro 11 / SimTraffic 11 Adapter (B10 official UTDF + GUI native route):
  1. Generates genuine Synchro 11 Universal Traffic Data Format (UTDF) 5-file CSV bundles
     (LAYOUT.CSV, LANES.CSV, VOLUMES.CSV, TIMING.CSV, PHASING.CSV) from corridor/intersection
     JSON specs for direct File -> Combine/Import into Synchro 11.
  2. Parses exported Synchro 11 text summary reports for Cycle Length, Control Delay, and LOS.
  3. Enforces the Guidebook p. 17 forbidden '*.hst' exclusion gate on submission folders/ZIPs.
"""
import os
import re
import csv
import zipfile
from .base_adapter import BaseTrafficAdapter, AdapterGateError

UTDF_MOVEMENTS = ["EBL", "EBT", "EBR", "WBL", "WBT", "WBR", "NBL", "NBT", "NBR", "SBL", "SBT", "SBR"]

def generate_utdf_bundle(intersections, out_dir):
    """
    Writes a valid Synchro 11 UTDF 5-file CSV bundle into out_dir.
    Each item in `intersections` is a dict:
      {
        "int_id": 101,
        "name": "Xifeng Rd & Yanhuan Rd",
        "x_m": 303230, "y_m": 3784620,
        "cycle_s": 120,
        "lanes": {"EBL":1,"EBT":2,"EBR":1, ...},
        "volumes": {"EBL":120,"EBT":540,"EBR":90, ...},
        "splits": {"P2":42,"P4":30,"P6":42,"P8":30}
      }
    """
    if not intersections:
        raise AdapterGateError("Synchro", "ATSV-S101", "Cannot generate UTDF bundle from empty intersection list.")
    os.makedirs(out_dir, exist_ok=True)
    created = []

    # 1. LAYOUT.CSV
    p_layout = os.path.join(out_dir, "LAYOUT.CSV")
    with open(p_layout, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["[Layout]"])
        w.writerow(["INTID", "INTNAME", "X", "Y", "TYPE"])
        for it in intersections:
            w.writerow([it["int_id"], it["name"], it.get("x_m", 0), it.get("y_m", 0), 0])
    created.append(p_layout)

    # 2. LANES.CSV
    p_lanes = os.path.join(out_dir, "LANES.CSV")
    with open(p_lanes, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["[Lanes]"])
        w.writerow(["RECORDNAME", "INTID"] + UTDF_MOVEMENTS)
        for it in intersections:
            ln = it.get("lanes", {})
            w.writerow(["Lanes", it["int_id"]] + [int(ln.get(m, 0)) for m in UTDF_MOVEMENTS])
    created.append(p_lanes)

    # 3. VOLUMES.CSV
    p_vol = os.path.join(out_dir, "VOLUMES.CSV")
    with open(p_vol, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["[Volumes]"])
        w.writerow(["RECORDNAME", "INTID"] + UTDF_MOVEMENTS)
        for it in intersections:
            vl = it.get("volumes", {})
            w.writerow(["Volume", it["int_id"]] + [int(vl.get(m, 0)) for m in UTDF_MOVEMENTS])
    created.append(p_vol)

    # 4. TIMING.CSV
    p_tim = os.path.join(out_dir, "TIMING.CSV")
    with open(p_tim, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["[Timing]"])
        w.writerow(["RECORDNAME", "INTID", "CYCLE", "OFFSET", "CONTROLTYPE"])
        for it in intersections:
            w.writerow(["Timing", it["int_id"], int(it.get("cycle_s", 120)), int(it.get("offset_s", 0)), "Actuated-Coordinated"])
    created.append(p_tim)

    # 5. PHASING.CSV
    p_pha = os.path.join(out_dir, "PHASING.CSV")
    with open(p_pha, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["[Phasing]"])
        w.writerow(["RECORDNAME", "INTID", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"])
        for it in intersections:
            sp = it.get("splits", {})
            w.writerow(["Split", it["int_id"]] + [int(sp.get(f"P{k}", 0)) for k in range(1, 9)])
    created.append(p_pha)

    return {"ok": True, "utdf_dir": os.path.abspath(out_dir), "files": created, "intersection_count": len(intersections)}

def parse_synchro_summary_text(report_txt_path):
    """Extracts Cycle Length, Control Delay (s/veh), and HCM LOS from a Synchro 11 text report."""
    if not os.path.isfile(report_txt_path):
        raise AdapterGateError("Synchro", "ATSV-S201", f"Synchro report file not found: {report_txt_path}")
    with open(report_txt_path, "r", encoding="utf-8", errors="ignore") as f:
        txt = f.read()

    m_cyc = re.search(r"Cycle Length:\s*([\d.]+)", txt, re.IGNORECASE)
    m_del = re.search(r"(?:HCM\s+(?:2010|6th|2000)\s+)?(?:Control\s+)?Delay\s*\(s(?:/veh)?\)\s*[:=]?\s*([\d.]+)", txt, re.IGNORECASE)
    m_los = re.search(r"(?:HCM\s+(?:2010|6th|2000)\s+)?LOS\s*[:=]?\s*([A-F])\b", txt, re.IGNORECASE)
    return {
        "path": os.path.abspath(report_txt_path),
        "cycle_length_s": float(m_cyc.group(1)) if m_cyc else None,
        "control_delay_s_veh": float(m_del.group(1)) if m_del else None,
        "los": m_los.group(1).upper() if m_los else None,
    }

class SynchroAdapter(BaseTrafficAdapter):
    software_name = "Synchro"

    def preflight(self):
        exe = self._get_machine_path("synchro_exe")
        return {
            "software": self.software_name,
            "synchro_exe": exe,
            "synchro_exe_exists": bool(exe and os.path.exists(exe)),
            "automation_mode": "UTDF_CSV_generation_plus_native_GUI",
        }

    def validate_inputs(self, intersections):
        if not intersections or not isinstance(intersections, list):
            raise AdapterGateError(self.software_name, "ATSV-S102", "Intersections input must be a non-empty list.")
        for it in intersections:
            if "int_id" not in it or "name" not in it:
                raise AdapterGateError(self.software_name, "ATSV-S103", "Each intersection requires 'int_id' and 'name'.")
        return {"ok": True, "intersection_count": len(intersections)}

    def verify_outputs(self, submission_dir_or_zip):
        """Enforces Guidebook p. 17 forbidden '*.hst' exclusion gate and checks for *.syn presence."""
        hst_files = []
        syn_files = []
        if os.path.isfile(submission_dir_or_zip) and submission_dir_or_zip.lower().endswith(".zip"):
            with zipfile.ZipFile(submission_dir_or_zip, "r") as zf:
                for name in zf.namelist():
                    low = name.lower()
                    if low.endswith(".hst"):
                        hst_files.append(name)
                    elif low.endswith(".syn"):
                        syn_files.append(name)
        elif os.path.isdir(submission_dir_or_zip):
            for root, _, files in os.walk(submission_dir_or_zip):
                for f in files:
                    low = f.lower()
                    if low.endswith(".hst"):
                        hst_files.append(os.path.join(root, f))
                    elif low.endswith(".syn"):
                        syn_files.append(os.path.join(root, f))
        else:
            raise AdapterGateError(self.software_name, "ATSV-S202", f"Path not found: {submission_dir_or_zip}")

        if hst_files:
            raise AdapterGateError(
                self.software_name, "ATSV-S203",
                f"Forbidden *.hst history files detected in Synchro submission ({len(hst_files)} files).",
                {"hst_files": hst_files[:10]},
            )
        if not syn_files:
            raise AdapterGateError(self.software_name, "ATSV-S204", "No .syn scenario files found in submission.")
        return {"ok": True, "syn_count": len(syn_files), "hst_count": 0}
