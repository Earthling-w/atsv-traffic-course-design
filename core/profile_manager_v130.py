#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Dual-Layer Machine/Project Profile Manager & Environment Doctor."""

from __future__ import annotations

import json
import platform
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


REQUIRED_MACHINE_KEYS = ["repo_root", "software_paths", "process_whitelist"]
REQUIRED_PROJECT_KEYS = ["project_id", "study_site", "crs_epsg", "student", "vissim_limits"]


def load_dual_profile(machine_path: Path, project_path: Path) -> Dict[str, Any]:
    """Load decoupled machine & project profiles with strict schema checks."""
    machine = json.loads(Path(machine_path).read_text(encoding="utf-8"))
    project = json.loads(Path(project_path).read_text(encoding="utf-8"))
    for k in REQUIRED_MACHINE_KEYS:
        if k not in machine:
            raise KeyError("machine_profile missing required key: {}".format(k))
    for k in REQUIRED_PROJECT_KEYS:
        if k not in project:
            raise KeyError("project_profile missing required key: {}".format(k))
    return {"machine": machine, "project": project}


def migrate_legacy_profile(legacy_path: Path, out_machine: Path, out_project: Path) -> Dict[str, str]:
    """Split legacy machine_env_profile.json into decoupled machine + project profiles."""
    legacy = json.loads(Path(legacy_path).read_text(encoding="utf-8"))
    machine = {
        "schema_version": "1.30",
        "repo_root": legacy.get("repo_root", "<repo-root>"),
        "python38_exe": legacy.get("python38_exe", "C:\path\to\software\\pycharm\\python\\3.8.10\\python.exe"),
        "arcgis_py27_exe": legacy.get(
            "arcgis_py27_exe", "C:\path\to\software\\pycharm\\python\\ArcGISpython27\\ArcGIS10.8\\python.exe"
        ),
        "software_paths": legacy.get(
            "software_paths",
            {
                "arcgis": "C:\path\to\software\\traffic\\ArcGIS\\Desktop10.8\\bin\\ArcMap.exe",
                "transcad": "C:\path\to\software\\traffic\\TransCAD6.0\\tcw.exe",
                "vissim": "C:\path\to\software\\traffic\\VISSIM\\Exe\\Vissim260.exe",
                "synchro": "C:\path\to\software\\traffic\\Synchro11\\Synchro11.exe",
            },
        ),
        "process_whitelist": ["ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe"],
    }
    project = {
        "schema_version": "1.30",
        "project_id": legacy.get("project_id", "HXL_Coursework_2026"),
        "study_site": legacy.get("study_site", "Hailiang Xinyingli (HXL) Residential Development, Southwestern Xi'an"),
        "crs_epsg": legacy.get("crs_epsg", "EPSG:32649"),
        "crs_name": "WGS_1984_UTM_Zone_49N",
        "student": legacy.get(
            "student",
            {
                "name": "Wang Demo (示例学生)",
                "student_id": "2024000062",
                "class": "2024000106",
                "school": "School of Transportation Engineering (运输工程学院)",
                "instructors": "Instructor One (指导教师甲); Instructor Two (指导教师乙)",
            },
        ),
        "vissim_limits": {"max_period_s": 600.0, "max_area_km2": 1.0, "equal_demand_veh_h": 3600.0},
    }
    out_machine.parent.mkdir(parents=True, exist_ok=True)
    out_project.parent.mkdir(parents=True, exist_ok=True)
    out_machine.write_text(json.dumps(machine, ensure_ascii=False, indent=2), encoding="utf-8")
    out_project.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"machine_profile": str(out_machine), "project_profile": str(out_project)}


def run_environment_doctor(machine_profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Read-only environment health check across Python, libraries, and configured software paths."""
    libs: Dict[str, bool] = {}
    for mod in ["docx", "matplotlib", "numpy", "sqlite3", "xml.etree.ElementTree"]:
        try:
            __import__(mod)
            libs[mod] = True
        except Exception:
            libs[mod] = False

    sw_status: Dict[str, Dict[str, Any]] = {}
    if machine_profile and "software_paths" in machine_profile:
        for name, raw_p in machine_profile["software_paths"].items():
            p = Path(raw_p)
            sw_status[name] = {"path": raw_p, "exists": p.exists()}

    return {
        "schema_version": "1.30",
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "libraries": libs,
        "libreoffice_available": shutil.which("libreoffice") is not None,
        "software_paths": sw_status,
        "ok": all(libs.values()),
    }
