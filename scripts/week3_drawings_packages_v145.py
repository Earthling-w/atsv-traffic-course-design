# -*- coding: utf-8 -*-
"""ATSV v1.45 Week-3: distinct 10 drawings, ordered Before->After, and both submission ZIPs."""
from __future__ import print_function

import json
import shutil
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.week3_cad_and_submission_v143 import (
    render_framed_300dpi_png,
    write_framed_dxf,
)
from scripts.week3_real_vissim_and_report_v145 import (
    build_ordered_drawing_plan_v145,
)

WEEK3 = REPO_ROOT / "output" / "week3_real_vissim_v145"
DRAWINGS = WEEK3 / "drawings_10"
KIND_BY_FID = {"F01": "parking_garage", "F02": "road_segment", "F03": "intersection",
               "F04": "intersection", "F05": "intersection"}


def build_facility(entry):
    # type: (dict) -> dict
    stage = entry["stage"]
    return {
        "fid": entry["fid"],
        "kind": KIND_BY_FID[entry["fid"]],
        "name_en": entry["title"],
        "name_cn": "%s %s" % (entry["fid"], entry["title"]),
        "before_note": "Before: %s" % entry["spec"],
        "after_note": "After: %s" % entry["spec"],
        "scale": "1:500",
    }


def generate_drawings(out_dir=DRAWINGS):
    # type: (Path) -> dict
    out = Path(out_dir)
    cad = out / "cad_dxf_10"
    img = out / "images_300dpi_10"
    cad.mkdir(parents=True, exist_ok=True)
    img.mkdir(parents=True, exist_ok=True)
    plan = build_ordered_drawing_plan_v145()
    produced = []
    for item in plan:
        fac = build_facility(item)
        stem = item["filename"][:-4]
        dxf = cad / (stem + ".dxf")
        png = img / (stem + ".png")
        write_framed_dxf(dxf, fac, item["stage"], "0662-DemoStudent")
        render_framed_300dpi_png(png, fac, item["stage"], "0662-DemoStudent")
        produced.append({"fid": item["fid"], "stage": item["stage"],
                         "spec": item["spec"], "dxf": str(dxf), "png": str(png)})
    scr = cad / "batch_dxf_to_dwg.scr"
    lines = []
    for item in plan:
        stem = item["filename"][:-4]
        lines += ['OPEN "%s.dxf"' % stem, 'SAVEAS 2018 "%s.dwg"' % stem, "CLOSE"]
    scr.write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))
    return {"count": len(produced), "plan": produced, "scr": str(scr)}


def package_drawings(drawing_result):
    # type: (dict) -> Path
    zip_path = WEEK3 / "0662-DemoStudent-Drawings.zip"
    root = "0662-DemoStudent-Drawings"
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in drawing_result["plan"]:
            zf.write(item["dxf"], "%s/01_CAD_DXF/%s" % (root, Path(item["dxf"]).name))
            zf.write(item["png"], "%s/02_Images_300DPI/%s" % (root, Path(item["png"]).name))
        zf.write(drawing_result["scr"], "%s/01_CAD_DXF/batch_dxf_to_dwg.scr" % root)
        zf.writestr("%s/00_README.txt" % root,
                    "0662-DemoStudent Week-3 Drawings (v1.45)\n"
                    "10 GB/T framed DXF + 10 matching 300 DPI PNG, ordered Before then After.\n"
                    "Each facility F01-F05 carries a distinct engineering specification.\n")
    return zip_path


def package_vissim():
    # type: () -> dict
    src = WEEK3
    zip_path = WEEK3 / "0662-DemoStudent-VISSIM.zip"
    allowed = (".inpx", ".inp0", ".sig")
    included = []  # type: list
    excluded = []  # type: list
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(src.iterdir()):
            if not p.is_file():
                continue
            if p.suffix.lower() == ".mer":
                excluded.append(p.name)
                continue
            if p.suffix.lower() in allowed:
                arc = p.name
                if p.name in ("Before.inpx", "After.inpx"):
                    arc = "0662-DemoStudent-" + p.name
                zf.write(str(p), arcname=arc)
                included.append(arc)
        zf.writestr("00_README.txt",
                    "0662-DemoStudent VISSIM 2026 Student (v1.45)\n"
                    "Before.inpx / After.inpx carry the Cal 13.4% x1.078 coupled demand.\n"
                    "Equal demand in both scenarios; simPeriod=600 s; *.mer excluded.\n")
    return {"zip": str(zip_path), "included": included, "excluded_mer": excluded}


def main():
    drawings = generate_drawings()
    dz = package_drawings(drawings)
    vz = package_vissim()
    manifest = {"drawings": {"count": drawings["count"], "zip": str(dz),
                             "order": [{"fid": i["fid"], "stage": i["stage"]} for i in drawings["plan"]]},
                "vissim": vz}
    (WEEK3 / "ATSV_v145_Week3_Package_Manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
