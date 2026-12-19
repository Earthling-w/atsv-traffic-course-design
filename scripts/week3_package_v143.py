# -*- coding: utf-8 -*-
"""ATSV v1.43 Week-3 submission packager: VISSIM ZIP and Drawings ZIP (new files only)."""
from __future__ import print_function

import json
import shutil
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.week3_cad_and_submission_v143 import package_vissim_submission_zip
WEEK3 = REPO_ROOT / "output" / "ATSV_v143_week3"
VISSIM_SOURCE = REPO_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase10_eq3600"


def _append_text_to_zip(zip_path, arcname, text):
    with zipfile.ZipFile(str(zip_path), "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(arcname, text)


def package_vissim(week3_dir=WEEK3):
    # type: (Path) -> dict
    out = Path(week3_dir)
    stage = out / "vissim_stage"
    stage.mkdir(parents=True, exist_ok=True)
    pairs = [
        ("HXL_Xifeng_BASE.inpx", "0662-DemoStudent-Before.inpx"),
        ("HXL_Xifeng_OPT_eq3600.inpx", "0662-DemoStudent-After.inpx"),
    ]
    for src_name, dst_name in pairs:
        src = VISSIM_SOURCE / src_name
        if not src.exists():
            raise RuntimeError("Missing VISSIM source model: %s" % src)
        shutil.copy2(str(src), str(stage / dst_name))

    zip_path = out / "0662-DemoStudent-VISSIM.zip"
    result = package_vissim_submission_zip(stage, zip_path)
    if result["excluded_mer"]:
        raise RuntimeError("Unexpected *.mer files in VISSIM source: %s" % result["excluded_mer"])
    readme = (
        "0662-DemoStudent VISSIM 2026 Student submission\n"
        "============================================\n"
        "Before = 0662-DemoStudent-Before.inpx (existing signal timing)\n"
        "After  = 0662-DemoStudent-After.inpx (existing signal timing)\n"
        "Demand: 24 vehicle inputs, 3,600 veh/h in BOTH scenarios (equal-demand red line).\n"
        "Run: simPeriod=600 s, numRuns=3, randSeed 42/43/44.\n"
        "Excluded: all *.mer simulation cache files (blocked by packager).\n"
        "Source: projects/hxl_course_design_v1_00/vissim_models_phase10_eq3600/\n"
    )
    _append_text_to_zip(zip_path, "00_README.txt", readme)
    return {"zip": str(zip_path), "packager": result, "readme": "00_README.txt"}


def package_drawings(week3_dir=WEEK3):
    # type: (Path) -> dict
    out = Path(week3_dir)
    drawings = out / "week3_drawings_10"
    dxf_dir = drawings / "cad_dxf_10"
    png_dir = drawings / "images_300dpi_10"
    dxf_files = sorted(dxf_dir.glob("*.dxf"))
    png_files = sorted(png_dir.glob("*.png"))
    if len(dxf_files) != 10 or len(png_files) != 10:
        raise RuntimeError("Expected 10 DXF and 10 PNG, got %d / %d" % (len(dxf_files), len(png_files)))

    zip_path = out / "0662-DemoStudent-Drawings.zip"
    root = "0662-DemoStudent-Drawings"
    entries = []  # type: list
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for folder, files in (("01_CAD_DXF", dxf_files), ("02_Images_300DPI", png_files)):
            for f in files:
                arc = "%s/%s/%s" % (root, folder, f.name)
                zf.write(str(f), arcname=arc)
                entries.append(arc)
        scr = dxf_dir / "batch_dxf_to_dwg.scr"
        if scr.exists():
            zf.write(str(scr), arcname="%s/01_CAD_DXF/batch_dxf_to_dwg.scr" % root)
            entries.append("%s/01_CAD_DXF/batch_dxf_to_dwg.scr" % root)
        readme = (
            "0662-DemoStudent Week-3 Drawings\n"
            "==============================\n"
            "10 DXF engineering drawings (A3 GB/T title block) + 10 matching 300 DPI PNG.\n"
            "F01 parking garage entrance/exit, F02 Xifeng Rd. segment,\n"
            "F03/F04 upstream/downstream intersections, F05 secondary bottleneck.\n"
            "Each facility has a Before and an After drawing.\n"
            "AutoCAD was not detected on this machine: batch_dxf_to_dwg.scr is supplied\n"
            "for one-click DXF -> DWG conversion on a licensed workstation.\n"
        )
        zf.writestr("%s/00_README.txt" % root, readme)
        entries.append("%s/00_README.txt" % root)
    return {"zip": str(zip_path), "entries": len(entries), "dxf": len(dxf_files), "png": len(png_files)}


def main():
    result = {"vissim": package_vissim(), "drawings": package_drawings()}
    manifest = WEEK3 / "ATSV_v143_Week3_Packaging_Manifest.json"
    manifest.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
