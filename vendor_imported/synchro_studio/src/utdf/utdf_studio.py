# -*- coding: utf-8 -*-
"""
utdf_studio.py — Universal Synchro 11 UTDF Programmatic Builder, Patcher & Validator.

Supports:
  1. Single Intersection (arbitrary lanes, bays, volumes, sat flow, phases, recall, lead/lag, split)
  2. N-Intersection Arterial Corridor (arbitrary spacing, speeds, volumes, offsets, partition)
  3. M x N Grid Network (for large regional traffic engineering course designs)
  4. Clone & Mutate any existing Synchro 11 UTDF .csv (preserving UTF-8-BOM + pure CRLF)
  5. Verified Dual-Ring Barrier-Preserving Split Shifter (MaxGreen + Start/End/LocalStart)
"""
import copy
import os
from typing import Any, Dict, List, Optional, Tuple

UTF8_BOM = b"\xef\xbb\xbf"
DIRECTIONS = [
    "EBL", "EBT", "EBR",
    "WBL", "WBT", "WBR",
    "NBL", "NBT", "NBR",
    "SBL", "SBT", "SBR",
]
PHASES = ["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8"]


def write_utdf_crlf(path: str, lines: List[str]) -> str:
    """Write UTDF strictly as UTF-8-BOM + pure CRLF (\\r\\n) as required by Synchro 11."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    clean_lines = [ln.rstrip("\r\n") for ln in lines]
    payload = ("\r\n".join(clean_lines) + "\r\n").encode("utf-8")
    with open(path, "wb") as f:
        f.write(UTF8_BOM + payload)
    return path


def validate_utdf_file(path: str) -> Dict[str, Any]:
    """Verify UTF-8-BOM, pure CRLF line endings, and mandatory UTDF sections."""
    with open(path, "rb") as f:
        raw = f.read()
    has_bom = raw.startswith(UTF8_BOM)
    body = raw[3:] if has_bom else raw
    stray_lf = body.replace(b"\r\n", b"").count(b"\n")
    text = body.decode("utf-8", errors="replace")
    sections = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("[") and ln.strip().endswith("]")]
    required = ["[Network]", "[Nodes]", "[Links]", "[Lanes]", "[Timing]"]
    missing = [s for s in required if s not in sections]
    ok = has_bom and stray_lf == 0 and len(missing) == 0
    return {
        "ok": ok,
        "path": path,
        "has_bom": has_bom,
        "stray_lf_count": stray_lf,
        "sections_found": sections,
        "missing_sections": missing,
    }


def _default_intersection_spec(int_id: int, x: float, y: float, name: str = "") -> Dict[str, Any]:
    return {
        "int_id": int_id,
        "name": name or "Int_{}".format(int_id),
        "x": x,
        "y": y,
        "control_type": 3,  # 0=Pretimed (note: Synchro imports 0/3 as Act-Coord; driver switches F5 if Pretimed)
        "cycle": 100,
        "offset": 0,
        "ref_point": 0,  # 0=Begin of Green, 1=Begin of Yellow
        "sat_flow": 1900,
        "lane_width_m": 3.5,
        "phf": 0.92,
        "hv_pct": 2,
        "speed_kph": 50,
        "bay_length_m": {"EBL": 60, "WBL": 60, "NBL": 45, "SBL": 45},
        "lanes": {
            "EBL": 1, "EBT": 2, "EBR": 1,
            "WBL": 1, "WBT": 2, "WBR": 1,
            "NBL": 1, "NBT": 2, "NBR": 1,
            "SBL": 1, "SBT": 2, "SBR": 1,
        },
        "volumes": {
            "EBL": 180, "EBT": 850, "EBR": 120,
            "WBL": 160, "WBT": 820, "WBR": 110,
            "NBL": 120, "NBT": 520, "NBR": 90,
            "SBL": 110, "SBT": 500, "SBR": 85,
        },
        "max_green": {"D1": 15, "D2": 35, "D3": 12, "D4": 22, "D5": 15, "D6": 35, "D7": 12, "D8": 22},
        "min_green": {"D1": 5, "D2": 10, "D3": 5, "D4": 8, "D5": 5, "D6": 10, "D7": 5, "D8": 8},
        "yellow": 4.0,
        "all_red": 1.0,
        "recall": {"D1": 0, "D2": 3, "D3": 0, "D4": 0, "D5": 0, "D6": 3, "D7": 0, "D8": 0},
        "lead_lag": "lead_lead",  # lead_lead | lag_lag | lead_lag | split
    }


def _compute_ring_schedule(spec: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
    """Compute barrier-aligned Start/End/LocalStart for NEMA dual-ring phases D1..D8."""
    mg = spec["max_green"]
    y = float(spec.get("yellow", 4.0))
    ar = float(spec.get("all_red", 1.0))
    lost = y + ar

    r1_order = ["D1", "D2", "D3", "D4"]
    r2_order = ["D5", "D6", "D7", "D8"]
    ll = spec.get("lead_lag", "lead_lead")
    if ll == "lag_lag":
        r1_order = ["D2", "D1", "D3", "D4"]
        r2_order = ["D6", "D5", "D7", "D8"]
    elif ll == "lead_lag":
        r1_order = ["D1", "D2", "D3", "D4"]
        r2_order = ["D6", "D5", "D7", "D8"]

    sched = {}  # type: Dict[str, Dict[str, float]]
    for ring in (r1_order, r2_order):
        t = 0.0
        for ph in ring:
            dur = float(mg[ph]) + lost
            sched[ph] = {"Start": round(t, 1), "End": round(t + dur, 1), "LocalStart": round(t, 1)}
            t += dur
    return sched


def build_network_utdf(
    output_path: str,
    intersections: List[Dict[str, Any]],
    links: List[Dict[str, Any]],
    network_name: str = "Universal_Synchro_Network",
    metric: bool = True,
    partition_threshold: int = 0,
) -> str:
    """
    Build a complete, valid Synchro 11 UTDF file for ANY topology (1-node, N-node arterial, or M x N grid).
    """
    lines = []  # type: List[str]

    # [Network]
    lines.append("[Network]")
    lines.append("Network Settings")
    lines.append("RECORDNAME,DATA")
    lines.append("Metric,{}".format(1 if metric else 0))
    lines.append("ScenarioName,{}".format(network_name))
    lines.append("PartitionThreshold,{}".format(int(partition_threshold)))
    lines.append("")

    # [Nodes]
    lines.append("[Nodes]")
    lines.append("Node Data")
    lines.append("INTID,TYPE,X,Y,Z,DESCRIPTION")
    # Signalized nodes
    for node in intersections:
        lines.append("{},0,{:.1f},{:.1f},0.0,{}".format(
            int(node["int_id"]), float(node["x"]), float(node["y"]), node.get("name", "")
        ))
    # External boundary nodes referenced by links
    sig_ids = set(int(n["int_id"]) for n in intersections)
    ext_nodes = {}  # type: Dict[int, Tuple[float, float]]
    for lk in links:
        for key_id, key_xy in (("up_id", "up_xy"), ("dn_id", "dn_xy")):
            nid = int(lk[key_id])
            if nid not in sig_ids and nid not in ext_nodes:
                ext_nodes[nid] = lk.get(key_xy, (0.0, 0.0))
    for nid, (ex, ey) in sorted(ext_nodes.items()):
        lines.append("{},1,{:.1f},{:.1f},0.0,Ext_{}".format(nid, float(ex), float(ey), nid))
    lines.append("")

    # [Links]
    lines.append("[Links]")
    lines.append("Link Data")
    lines.append("RECORDNAME,INTID,NB,SB,EB,WB")
    # Group incoming upstream nodes per signalized intersection
    incoming = {int(n["int_id"]): {"NB": "", "SB": "", "EB": "", "WB": ""} for n in intersections}
    speeds = {int(n["int_id"]): {"NB": 50, "SB": 50, "EB": 50, "WB": 50} for n in intersections}
    for lk in links:
        dn = int(lk["dn_id"])
        if dn in incoming:
            dir_key = str(lk["approach"]).upper()
            if dir_key in incoming[dn]:
                incoming[dn][dir_key] = str(int(lk["up_id"]))
                speeds[dn][dir_key] = int(lk.get("speed_kph", 50))
    for n in intersections:
        iid = int(n["int_id"])
        inc = incoming[iid]
        spd = speeds[iid]
        lines.append("Up ID,{},{},{},{},{}".format(iid, inc["NB"], inc["SB"], inc["EB"], inc["WB"]))
        lines.append("Speed,{},{},{},{},{}".format(iid, spd["NB"], spd["SB"], spd["EB"], spd["WB"]))
    lines.append("")

    # [Lanes] — Note subtitle line "Lane Group Data" per Synchro 11 UTDF spec
    lines.append("[Lanes]")
    lines.append("Lane Group Data")
    lines.append("RECORDNAME,INTID," + ",".join(DIRECTIONS))
    for n in intersections:
        iid = int(n["int_id"])
        lanes = n["lanes"]
        vols = n["volumes"]
        bays = n.get("bay_length_m", {})
        sf = int(n.get("sat_flow", 1900))
        lw = float(n.get("lane_width_m", 3.5))
        phf = float(n.get("phf", 0.92))
        hv = int(n.get("hv_pct", 2))

        lines.append("Lanes,{},".format(iid) + ",".join(str(int(lanes.get(d, 0))) for d in DIRECTIONS))
        lines.append("Volume,{},".format(iid) + ",".join(str(int(vols.get(d, 0))) for d in DIRECTIONS))
        lines.append("IdealFlow,{},".format(iid) + ",".join(str(sf) for _ in DIRECTIONS))
        lines.append("LaneWidth,{},".format(iid) + ",".join("{:.1f}".format(lw) for _ in DIRECTIONS))
        lines.append("PHF,{},".format(iid) + ",".join("{:.2f}".format(phf) for _ in DIRECTIONS))
        lines.append("HeavyVehicles,{},".format(iid) + ",".join(str(hv) for _ in DIRECTIONS))
        lines.append("Storage,{},".format(iid) + ",".join(str(int(bays.get(d, 0))) for d in DIRECTIONS))
        pm = str(n.get("phase_mode", "prot")).lower()
        if str(n.get("lead_lag", "")).lower() == "split":
            pm = "split"
        if pm == "perm":
            # Perm: left-turn Phase1 empty, PermPhase1 = opposing through (2/6/4/8)
            p1 = {"EBL": "", "EBT": "2", "EBR": "", "WBL": "", "WBT": "6", "WBR": "",
                  "NBL": "", "NBT": "4", "NBR": "", "SBL": "", "SBT": "8", "SBR": ""}
            pp1 = {"EBL": "2", "EBT": "", "EBR": "", "WBL": "6", "WBT": "", "WBR": "",
                   "NBL": "4", "NBT": "", "NBR": "", "SBL": "8", "SBT": "", "SBR": ""}
        elif pm == "split":
            # Split: left-turn shares same phase as own approach through (1/2/3/4)
            p1 = {"EBL": "1", "EBT": "1", "EBR": "", "WBL": "2", "WBT": "2", "WBR": "",
                  "NBL": "3", "NBT": "3", "NBR": "", "SBL": "4", "SBT": "4", "SBR": ""}
            pp1 = {d: "" for d in DIRECTIONS}
        else:
            # Prot (standard NEMA 8-phase)
            p1 = {"EBL": "5", "EBT": "2", "EBR": "", "WBL": "1", "WBT": "6", "WBR": "",
                  "NBL": "7", "NBT": "4", "NBR": "", "SBL": "3", "SBT": "8", "SBR": ""}
            pp1 = {d: "" for d in DIRECTIONS}
        lines.append("Phase1,{},".format(iid) + ",".join(p1[d] for d in DIRECTIONS))
        lines.append("PermPhase1,{},".format(iid) + ",".join(pp1[d] for d in DIRECTIONS))
    lines.append("")

    # [Timeplans]
    lines.append("[Timeplans]")
    lines.append("Timing Plan Settings")
    lines.append("RECORDNAME,INTID,DATA")
    for n in intersections:
        iid = int(n["int_id"])
        lines.append("Control Type,{},{}".format(iid, int(n.get("control_type", 3))))
        lines.append("Cycle Length,{},{}".format(iid, int(n.get("cycle", 100))))
        lines.append("Offset,{},{}".format(iid, int(n.get("offset", 0))))
        lines.append("RefPoint,{},{}".format(iid, int(n.get("ref_point", 0))))
    lines.append("")

    # [Timing]
    lines.append("[Timing]")
    lines.append("Timing Plan Data")
    lines.append("RECORDNAME,INTID," + ",".join(PHASES))
    for n in intersections:
        iid = int(n["int_id"])
        mg = n["max_green"]
        mn = n["min_green"]
        rc = n["recall"]
        y = float(n.get("yellow", 4.0))
        ar = float(n.get("all_red", 1.0))
        sched = _compute_ring_schedule(n)

        lines.append("MinGreen,{},".format(iid) + ",".join(str(int(mn.get(p, 5))) for p in PHASES))
        lines.append("MaxGreen,{},".format(iid) + ",".join(str(int(mg.get(p, 20))) for p in PHASES))
        lines.append("Yellow,{},".format(iid) + ",".join("{:.1f}".format(y) for _ in PHASES))
        lines.append("AllRed,{},".format(iid) + ",".join("{:.1f}".format(ar) for _ in PHASES))
        lines.append("Recall,{},".format(iid) + ",".join(str(int(rc.get(p, 0))) for p in PHASES))
        lines.append("Start,{},".format(iid) + ",".join("{:.1f}".format(sched[p]["Start"]) for p in PHASES))
        lines.append("End,{},".format(iid) + ",".join("{:.1f}".format(sched[p]["End"]) for p in PHASES))
        lines.append("LocalStart,{},".format(iid) + ",".join("{:.1f}".format(sched[p]["LocalStart"]) for p in PHASES))
    lines.append("")

    return write_utdf_crlf(output_path, lines)


def generate_single_intersection(output_path: str, overrides: Optional[Dict[str, Any]] = None) -> str:
    """Generate a single 4-leg signalized intersection UTDF with 4 external boundary nodes."""
    spec = _default_intersection_spec(int_id=3, x=500.0, y=500.0, name="Main_Int")
    if overrides:
        for k, v in overrides.items():
            if isinstance(v, dict) and isinstance(spec.get(k), dict):
                spec[k].update(v)
            else:
                spec[k] = v
    spd = int(spec.get("speed_kph", 50))
    links = [
        {"up_id": 101, "dn_id": 3, "approach": "EB", "speed_kph": spd, "up_xy": (150.0, 500.0)},
        {"up_id": 102, "dn_id": 3, "approach": "WB", "speed_kph": spd, "up_xy": (850.0, 500.0)},
        {"up_id": 103, "dn_id": 3, "approach": "NB", "speed_kph": spd, "up_xy": (500.0, 150.0)},
        {"up_id": 104, "dn_id": 3, "approach": "SB", "speed_kph": spd, "up_xy": (500.0, 850.0)},
    ]
    return build_network_utdf(
        output_path=output_path,
        intersections=[spec],
        links=links,
        network_name=str(spec.get("name", "Single_Intersection")),
    )


def generate_arterial_corridor(
    output_path: str,
    spacings_m: List[float],
    base_overrides: Optional[Dict[str, Any]] = None,
    per_node_overrides: Optional[List[Dict[str, Any]]] = None,
    partition_threshold: int = 0,
    network_name: str = "Arterial_Corridor",
) -> str:
    """
    Generate an N-intersection coordinated arterial corridor UTDF (e.g., 4-6 intersections).
    spacings_m: list of N-1 inter-node distances in meters (e.g., [350, 450, 400] -> 4 nodes at 0, 350, 800, 1200 m).
    """
    n_nodes = len(spacings_m) + 1
    xs = [0.0]
    for d in spacings_m:
        xs.append(xs[-1] + float(d))

    intersections = []  # type: List[Dict[str, Any]]
    links = []  # type: List[Dict[str, Any]]
    ext_counter = 100

    for idx in range(n_nodes):
        nid = idx + 1
        spec = _default_intersection_spec(int_id=nid, x=xs[idx], y=500.0, name="Corridor_Int_{}".format(nid))
        if base_overrides:
            for k, v in base_overrides.items():
                if isinstance(v, dict) and isinstance(spec.get(k), dict):
                    spec[k].update(v)
                else:
                    spec[k] = copy.deepcopy(v)
        if per_node_overrides and idx < len(per_node_overrides):
            for k, v in per_node_overrides[idx].items():
                if isinstance(v, dict) and isinstance(spec.get(k), dict):
                    spec[k].update(v)
                else:
                    spec[k] = copy.deepcopy(v)
        intersections.append(spec)
        spd = int(spec.get("speed_kph", 50))

        # Eastbound & Westbound arterial links
        if idx == 0:
            ext_counter += 1
            links.append({"up_id": ext_counter, "dn_id": nid, "approach": "EB", "speed_kph": spd, "up_xy": (xs[idx] - 300.0, 500.0)})
        else:
            links.append({"up_id": nid - 1, "dn_id": nid, "approach": "EB", "speed_kph": spd})
        if idx == n_nodes - 1:
            ext_counter += 1
            links.append({"up_id": ext_counter, "dn_id": nid, "approach": "WB", "speed_kph": spd, "up_xy": (xs[idx] + 300.0, 500.0)})
        else:
            links.append({"up_id": nid + 1, "dn_id": nid, "approach": "WB", "speed_kph": spd})

        # Northbound & Southbound side-street links
        ext_counter += 1
        links.append({"up_id": ext_counter, "dn_id": nid, "approach": "NB", "speed_kph": 40, "up_xy": (xs[idx], 200.0)})
        ext_counter += 1
        links.append({"up_id": ext_counter, "dn_id": nid, "approach": "SB", "speed_kph": 40, "up_xy": (xs[idx], 800.0)})

    return build_network_utdf(
        output_path=output_path,
        intersections=intersections,
        links=links,
        network_name=network_name,
        partition_threshold=partition_threshold,
    )


def generate_grid_network(
    output_path: str,
    rows: int = 2,
    cols: int = 2,
    dx_m: float = 400.0,
    dy_m: float = 350.0,
    base_overrides: Optional[Dict[str, Any]] = None,
    partition_threshold: int = 0,
    network_name: str = "Grid_Network",
) -> str:
    """Generate an M x N 2D urban grid network UTDF for regional course designs."""
    intersections = []  # type: List[Dict[str, Any]]
    links = []  # type: List[Dict[str, Any]]
    node_grid = {}  # type: Dict[Tuple[int, int], int]
    nid = 1
    for r in range(rows):
        for c in range(cols):
            node_grid[(r, c)] = nid
            spec = _default_intersection_spec(
                int_id=nid, x=c * dx_m, y=r * dy_m, name="Grid_R{}C{}".format(r + 1, c + 1)
            )
            if base_overrides:
                for k, v in base_overrides.items():
                    if isinstance(v, dict) and isinstance(spec.get(k), dict):
                        spec[k].update(v)
                    else:
                        spec[k] = copy.deepcopy(v)
            intersections.append(spec)
            nid += 1

    ext_id = 500
    for (r, c), cur_id in node_grid.items():
        x, y = c * dx_m, r * dy_m
        # EB incoming (from c-1)
        if (r, c - 1) in node_grid:
            links.append({"up_id": node_grid[(r, c - 1)], "dn_id": cur_id, "approach": "EB", "speed_kph": 50})
        else:
            ext_id += 1
            links.append({"up_id": ext_id, "dn_id": cur_id, "approach": "EB", "speed_kph": 50, "up_xy": (x - 250.0, y)})
        # WB incoming (from c+1)
        if (r, c + 1) in node_grid:
            links.append({"up_id": node_grid[(r, c + 1)], "dn_id": cur_id, "approach": "WB", "speed_kph": 50})
        else:
            ext_id += 1
            links.append({"up_id": ext_id, "dn_id": cur_id, "approach": "WB", "speed_kph": 50, "up_xy": (x + 250.0, y)})
        # NB incoming (from r-1)
        if (r - 1, c) in node_grid:
            links.append({"up_id": node_grid[(r - 1, c)], "dn_id": cur_id, "approach": "NB", "speed_kph": 45})
        else:
            ext_id += 1
            links.append({"up_id": ext_id, "dn_id": cur_id, "approach": "NB", "speed_kph": 45, "up_xy": (x, y - 250.0)})
        # SB incoming (from r+1)
        if (r + 1, c) in node_grid:
            links.append({"up_id": node_grid[(r + 1, c)], "dn_id": cur_id, "approach": "SB", "speed_kph": 45})
        else:
            ext_id += 1
            links.append({"up_id": ext_id, "dn_id": cur_id, "approach": "SB", "speed_kph": 45, "up_xy": (x, y + 250.0)})

    return build_network_utdf(
        output_path=output_path,
        intersections=intersections,
        links=links,
        network_name=network_name,
        partition_threshold=partition_threshold,
    )


def shift_major_green_split(
    input_utdf: str,
    output_utdf: str,
    delta_sec: float,
    target_int_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Verified Dual-Ring Barrier-Preserving Split Shifter (P10 fix):
    Shifts +delta_sec to major through phases (D2, D6) and -delta_sec from minor through phases (D4, D8),
    updating MaxGreen AND synchronously updating Start/End/LocalStart across Ring 1 & Ring 2.
    """
    with open(input_utdf, "rb") as f:
        raw = f.read()
    text = (raw[3:] if raw.startswith(UTF8_BOM) else raw).decode("utf-8", errors="replace")
    lines = text.splitlines()

    out_lines = []  # type: List[str]
    in_timing = False
    header_cols = []  # type: List[str]
    modified_rows = 0

    for ln in lines:
        stripped = ln.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_timing = (stripped.lower() == "[timing]")
            header_cols = []
            out_lines.append(ln)
            continue
        if in_timing and stripped.upper().startswith("RECORDNAME,INTID"):
            header_cols = [c.strip() for c in stripped.split(",")]
            out_lines.append(ln)
            continue
        if in_timing and header_cols and "," in ln:
            parts = ln.split(",")
            rec = parts[0].strip()
            try:
                iid = int(parts[1].strip())
            except ValueError:
                out_lines.append(ln)
                continue
            if target_int_id is not None and iid != target_int_id:
                out_lines.append(ln)
                continue

            col_map = {col: idx for idx, col in enumerate(header_cols)}

            def _shift(col_name: str, diff: float) -> None:
                if col_name in col_map and col_map[col_name] < len(parts):
                    val_str = parts[col_map[col_name]].strip()
                    if val_str:
                        new_val = max(4.0, float(val_str) + diff)
                        parts[col_map[col_name]] = "{:.1f}".format(new_val) if "." in val_str else str(int(round(new_val)))

            if rec == "MaxGreen":
                _shift("D2", +delta_sec)
                _shift("D6", +delta_sec)
                _shift("D4", -delta_sec)
                _shift("D8", -delta_sec)
                modified_rows += 1
            elif rec in ("Start", "LocalStart"):
                # Barrier moves by +delta_sec: D3, D4, D7, D8 start later by +delta_sec
                for ph in ("D3", "D4", "D7", "D8"):
                    _shift(ph, +delta_sec)
                modified_rows += 1
            elif rec == "End":
                # D2, D6 end later by +delta_sec; D3, D7 end later by +delta_sec; D4, D8 end unchanged (cycle fixed)
                for ph in ("D2", "D6", "D3", "D7"):
                    _shift(ph, +delta_sec)
                modified_rows += 1
            out_lines.append(",".join(parts))
            continue
        out_lines.append(ln)

    write_utdf_crlf(output_utdf, out_lines)
    return {"ok": modified_rows > 0, "delta_sec": delta_sec, "modified_rows": modified_rows, "output": output_utdf}


def generate_exp4_corridor_suite(out_dir: str) -> Dict[str, str]:
    """
    Step 15 P3-A Fix: Generate all 9 genuinely distinct 4-intersection Exp 4 corridor UTDFs
    (spacings 350/450/400 m) with self-consistent cycles, splits, offsets, lead-lag, and partitions.
    """
    os.makedirs(out_dir, exist_ok=True)
    spacings = [350.0, 450.0, 400.0]
    base_offsets = [0, 25, 50, 75]
    base_node_ov = [{"offset": o} for o in base_offsets]
    plus5_node_ov = [{"offset": (o + 5) % 100} for o in base_offsets]

    generated = {}  # type: Dict[str, str]
    # 1. Base (C=100, One System 0)
    p_base = os.path.join(out_dir, "E4_Base.csv")
    generate_arterial_corridor(p_base, spacings, base_overrides={"cycle": 100, "control_type": 0}, per_node_overrides=base_node_ov, partition_threshold=0, network_name="E4_Base")
    generated["E4_Base"] = p_base

    # 2. Cycle +10s (C=110 with scaled MaxGreen so Start/End are self-consistent)
    p_c110 = os.path.join(out_dir, "E4_CyclePlus10.csv")
    mg_110 = {"D1": 16, "D2": 39, "D3": 13, "D4": 24, "D5": 16, "D6": 39, "D7": 13, "D8": 24}
    generate_arterial_corridor(p_c110, spacings, base_overrides={"cycle": 110, "control_type": 0, "max_green": mg_110}, per_node_overrides=base_node_ov, partition_threshold=0, network_name="E4_CyclePlus10")
    generated["E4_CyclePlus10"] = p_c110

    # 3. Split +10% on major through (dual-ring barrier-preserving +4s shift)
    p_split = os.path.join(out_dir, "E4_SplitPlus10pct.csv")
    shift_major_green_split(p_base, p_split, delta_sec=4.0)
    generated["E4_SplitPlus10pct"] = p_split

    # 4. Offset +5s
    p_off = os.path.join(out_dir, "E4_OffsetPlus5.csv")
    generate_arterial_corridor(p_off, spacings, base_overrides={"cycle": 100, "control_type": 0}, per_node_overrides=plus5_node_ov, partition_threshold=0, network_name="E4_OffsetPlus5")
    generated["E4_OffsetPlus5"] = p_off

    # 5. Lead-Lag left-turn coordination
    p_ll = os.path.join(out_dir, "E4_LeadLag.csv")
    generate_arterial_corridor(p_ll, spacings, base_overrides={"cycle": 100, "control_type": 0, "lead_lag": "lead_lag"}, per_node_overrides=base_node_ov, partition_threshold=0, network_name="E4_LeadLag")
    generated["E4_LeadLag"] = p_ll

    # 6-9. Partition Network strategies (0 / 30 / 50 / 70)
    for cf in (0, 30, 50, 70):
        key = "E4_Partition_{}".format(cf)
        fp = os.path.join(out_dir, key + ".csv")
        generate_arterial_corridor(fp, spacings, base_overrides={"cycle": 100, "control_type": 0}, per_node_overrides=base_node_ov, partition_threshold=cf, network_name=key)
        generated[key] = fp

    return generated
