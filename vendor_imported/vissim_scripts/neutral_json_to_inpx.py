"""Consumer for vissim-neutral-network/1.0 JSON -> .inpx & scenario_map.csv.

v2.0 Fix (S17 P1-1 / ISSUE-08):
- Aligns directly with the local real neutral JSON schema:
  * scenario / scenario_id
  * signal_controllers / signals / controllers
  * links[].link_id / links[].id
  * links[].length_source ('utdf_link_record', 'measured', 'utdf' treated as measured;
    'derived_from_node_coords' / 'inferred' treated as derived)
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

SUPPORTED_SCHEMAS = ("vissim-neutral-network/1.0",)
BACKUP_FILTER_TOKENS = ("__backup_high_old__", "__backup__", ".bak")
MEASURED_LENGTH_TOKENS = ("", "measured", "utdf", "utdf_link_record", "field")


def is_excluded_backup(filename: str) -> bool:
    low = filename.lower()
    return any(tok in low for tok in BACKUP_FILTER_TOKENS)


def _is_measured_length_source(raw: Any) -> bool:
    s = str(raw or "").strip().lower()
    if s in MEASURED_LENGTH_TOKENS:
        return True
    return "utdf_link" in s or "measured" in s


def inspect_neutral_json(json_path: Path) -> Dict[str, Any]:
    """Audit a single vissim-neutral-network/1.0 JSON file using local real schema keys."""
    data = json.loads(json_path.read_text(encoding="utf-8"))
    nodes = data.get("nodes", [])
    links = data.get("links", [])
    lane_groups = data.get("lane_groups", [])
    signals = (
        data.get("signal_controllers")
        or data.get("signals")
        or data.get("controllers")
        or []
    )
    scenario_id = data.get("scenario") or data.get("scenario_id") or json_path.stem

    zero_vol_lgs = []
    total_volume = 0.0
    for lg in lane_groups:
        vol = float(lg.get("volume_vph", lg.get("volume", 0.0)) or 0.0)
        total_volume += vol
        if vol <= 0.0:
            zero_vol_lgs.append(lg.get("lane_group_id", lg.get("id", lg.get("movement", "unknown"))))

    inferred_links = [
        lk.get("link_id", lk.get("id", "?"))
        for lk in links
        if not _is_measured_length_source(lk.get("length_source", ""))
    ]

    return {
        "scenario_file": json_path.name,
        "scenario_id": str(scenario_id),
        "schema_version": data.get("schema_version", "vissim-neutral-network/1.0"),
        "n_nodes": len(nodes),
        "n_links": len(links),
        "n_lane_groups": len(lane_groups),
        "n_signals": len(signals),
        "total_volume_vph": round(total_volume, 2),
        "zero_volume_lane_groups": zero_vol_lgs,
        "inferred_length_links": inferred_links,
        "excluded_backup": is_excluded_backup(json_path.name),
    }


def build_scenario_map(
    import_dir: Path | str,
    out_map_csv: Path | str,
    warnings_json_out: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Scan vissim_import/*.json, exclude backup snapshots, emit scenario_map.csv & zero-volume warnings."""
    idir = Path(import_dir)
    if not idir.exists():
        return {"ok": False, "error": f"Import directory not found: {idir}"}

    files = sorted(idir.glob("*.json"))
    rows: List[Dict[str, Any]] = []
    excluded: List[str] = []
    zero_vol_warnings: List[Dict[str, Any]] = []

    for jp in files:
        info = inspect_neutral_json(jp)
        if info["excluded_backup"]:
            excluded.append(jp.name)
            continue
        if info["total_volume_vph"] <= 0.0 or info["zero_volume_lane_groups"]:
            zero_vol_warnings.append(
                {
                    "scenario_id": info["scenario_id"],
                    "scenario_file": jp.name,
                    "total_volume_vph": info["total_volume_vph"],
                    "zero_volume_count": len(info["zero_volume_lane_groups"]),
                }
            )
        rows.append(
            {
                "scenario_id": info["scenario_id"],
                "source_json": jp.name,
                "schema_version": info["schema_version"],
                "n_nodes": info["n_nodes"],
                "n_links": info["n_links"],
                "n_lane_groups": info["n_lane_groups"],
                "n_signals": info["n_signals"],
                "total_volume_vph": info["total_volume_vph"],
                "zero_vol_lg_count": len(info["zero_volume_lane_groups"]),
                "inferred_len_count": len(info["inferred_length_links"]),
                "status": "WARN_ZERO_VOLUME" if info["total_volume_vph"] <= 0 else "READY",
            }
        )

    out_csv = Path(out_map_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "scenario_id", "source_json", "schema_version", "n_nodes", "n_links",
        "n_lane_groups", "n_signals", "total_volume_vph", "zero_vol_lg_count",
        "inferred_len_count", "status",
    ]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    if warnings_json_out:
        wp = Path(warnings_json_out)
        wp.parent.mkdir(parents=True, exist_ok=True)
        wp.write_text(json.dumps(zero_vol_warnings, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "supported_schemas": list(SUPPORTED_SCHEMAS),
        "total_scanned": len(files),
        "active_scenarios": len(rows),
        "excluded_backups": excluded,
        "zero_volume_warning_count": len(zero_vol_warnings),
        "scenario_map_csv": str(out_csv),
    }


def convert_neutral_json_to_inpx(
    json_path: Path | str,
    template_inpx: Path | str,
    out_inpx: Path | str,
    calibers: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Surgically clone a verified 2026 template .inpx and inject neutral JSON inputs."""
    jp = Path(json_path)
    tp = Path(template_inpx)
    op = Path(out_inpx)

    if not jp.exists():
        return {"ok": False, "error": f"Neutral JSON not found: {jp}"}
    if not tp.exists():
        return {"ok": False, "error": f"Template .inpx not found: {tp}"}

    audit = inspect_neutral_json(jp)
    if audit["excluded_backup"]:
        return {"ok": False, "error": f"Refusing to convert excluded backup file: {jp.name}"}
    if audit["total_volume_vph"] <= 0.0:
        return {
            "ok": False,
            "error_code": "ZERO_TOTAL_VOLUME",
            "error": f"Scenario {audit['scenario_id']} has total_volume_vph=0; refusing to build empty-flow .inpx.",
        }

    tree = ET.parse(tp)
    root = tree.getroot()

    sim_cfg = (calibers or {}).get("simulation", {})
    sim_el = next((el for el in root.iter() if el.tag.endswith("simulation")), None)
    if sim_el is not None:
        sim_el.attrib["simPeriod"] = str(sim_cfg.get("default_sim_period_sec", 600))
        sim_el.attrib["numRuns"] = str(sim_cfg.get("default_num_runs", 5))
        sim_el.attrib["randSeed"] = str(sim_cfg.get("allowed_seed_starts", [1])[0])
        sim_el.attrib["randSeedIncr"] = str(sim_cfg.get("rand_seed_increment", 1))

    data = json.loads(jp.read_text(encoding="utf-8"))
    lgs = [lg for lg in data.get("lane_groups", []) if float(lg.get("volume_vph", lg.get("volume", 0)) or 0) > 0]
    veh_inputs = [el for el in root.iter() if el.tag.endswith("vehicleInput")]
    updated = 0
    for vi, lg in zip(veh_inputs, lgs):
        vol = float(lg.get("volume_vph", lg.get("volume", 0)))
        for ti in vi.iter():
            if ti.tag.endswith("timeIntVehVol"):
                ti.attrib["volume"] = f"{vol:.1f}"
                updated += 1
                break

    op.parent.mkdir(parents=True, exist_ok=True)
    tree.write(op, encoding="utf-8", xml_declaration=True)
    return {
        "ok": True,
        "scenario_id": audit["scenario_id"],
        "out_inpx": str(op),
        "updated_inputs": updated,
        "total_volume_vph": audit["total_volume_vph"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit & convert vissim-neutral-network/1.0 JSON files")
    parser.add_argument("--import-dir", required=True, help="Directory containing vissim_import/*.json")
    parser.add_argument("--out-map", default="data/from_synchro/scenario_map.csv")
    parser.add_argument("--warnings-out", default="data/from_synchro/zero_volume_warnings.json")
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()

    res = build_scenario_map(args.import_dir, args.out_map, args.warnings_out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
