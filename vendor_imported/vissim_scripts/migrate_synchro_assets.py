# -*- coding: utf-8 -*-
"""
migrate_synchro_assets.py — 将 Synchro 工作区的自动化底座、路网结构与模型参数完整迁移到 VISSIM 项目。

用法：
    python scripts/migrate_synchro_assets.py            # 执行迁移 + 校验
    python scripts/migrate_synchro_assets.py --validate-only   # 仅复核已迁移数据

迁移内容：
  1. skills/universal-desktop-automation/  通用自动化底座（解压自 output/universal_desktop_automation_kit.zip）
  2. data/from_synchro/utdf/               UTDF 路网源文件（exp1~exp4，含备份场景）
  3. data/from_synchro/data_processed/     实验参数与结果 CSV
  4. data/from_synchro/normalized/         节点、路段、车道组、信号计划、相位、行为参数
  5. data/from_synchro/vissim_import/      每场景一份 VISSIM 中性交换 JSON

安全约束：不修改 VISSIM 既有 experiments/deliverables/data 等资产；迁移前后对既有文件做哈希基线比对。
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent.parent)))

import shutil
import sys
import zipfile

SYNCHRO = str(LEGACY_ROOT / "Synchro")
VISSIM = str(LEGACY_ROOT / "VISSIM")
KIT_ZIP = os.path.join(SYNCHRO, "output", "universal_desktop_automation_kit.zip")
KIT_DIR = os.path.join(VISSIM, "skills", "universal-desktop-automation")
SRC_UTDF = os.path.join(SYNCHRO, "generated_utdf")
SRC_PROC = os.path.join(SYNCHRO, "data_processed")
DST_ROOT = os.path.join(VISSIM, "data", "from_synchro")
DST_UTDF = os.path.join(DST_ROOT, "utdf")
DST_PROC = os.path.join(DST_ROOT, "data_processed")
DST_NORM = os.path.join(DST_ROOT, "normalized")
DST_IMPORT = os.path.join(DST_ROOT, "vissim_import")


def apply_root_override(synchro_root=None, vissim_root=None):
    """CLI 参数化：允许在调用时覆盖写死的 Synchro/VISSIM 根目录。"""
    global SYNCHRO, VISSIM, KIT_ZIP, KIT_DIR
    global SRC_UTDF, SRC_PROC, DST_ROOT, DST_UTDF, DST_PROC, DST_NORM, DST_IMPORT
    if synchro_root:
        SYNCHRO = os.path.abspath(synchro_root)
    if vissim_root:
        VISSIM = os.path.abspath(vissim_root)
    KIT_ZIP = os.path.join(SYNCHRO, "output", "universal_desktop_automation_kit.zip")
    KIT_DIR = os.path.join(VISSIM, "skills", "universal-desktop-automation")
    SRC_UTDF = os.path.join(SYNCHRO, "generated_utdf")
    SRC_PROC = os.path.join(SYNCHRO, "data_processed")
    DST_ROOT = os.path.join(VISSIM, "data", "from_synchro")
    DST_UTDF = os.path.join(DST_ROOT, "utdf")
    DST_PROC = os.path.join(DST_ROOT, "data_processed")
    DST_NORM = os.path.join(DST_ROOT, "normalized")
    DST_IMPORT = os.path.join(DST_ROOT, "vissim_import")

PROCESSED_KEEP_PREFIX = ("exp1_", "exp2_", "exp3_", "exp4_")

# 不可变数据资产：--allow-code-changes 下仅对这些路径保持零改动强校验。
IMMUTABLE_DATA_PREFIXES = ("experiments/", "deliverables/", "data/from_synchro/utdf/")


def is_immutable_data_asset(rel_path):
    norm = str(rel_path).replace("\\", "/")
    return norm.startswith(IMMUTABLE_DATA_PREFIXES)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot(root, exclude_prefixes=()):
    snap = {}
    for dp, dns, fns in os.walk(root):
        for fn in fns:
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, root).replace("\\", "/")
            if any(rel.startswith(p) for p in exclude_prefixes):
                continue
            snap[rel] = {"bytes": os.path.getsize(fp), "sha256": sha256(fp)}
    return snap


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def split_sections(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    sections, cur = {}, None
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            cur = s[1:-1]
            sections[cur] = []
        elif cur is not None:
            sections[cur].append(ln)
    return sections


def csv_rows(lines, header_index=None):
    """返回 (header, rows)；header_index 为 None 时自动找含逗号的表头行。"""
    cleaned = [ln for ln in lines if ln.strip() != ""]
    if not cleaned:
        return [], []
    if header_index is None:
        header_index = 0
        for i, ln in enumerate(cleaned[:3]):
            if "," in ln:
                header_index = i
                break
    header = next(csv.reader([cleaned[header_index]]))
    header = [h.strip() for h in header]
    rows = []
    for ln in cleaned[header_index + 1:]:
        vals = next(csv.reader([ln]))
        if not vals or not vals[0].strip():
            continue
        rows.append(vals)
    return header, rows


def num(v, default=0.0):
    try:
        s = str(v).strip()
        return float(s) if s not in ("", "None") else default
    except Exception:
        return default


def parse_utdf(path, scenario):
    sec = split_sections(path)
    out = {"scenario": scenario, "nodes": [], "links": [], "lane_groups": [],
           "signal_plans": [], "signal_phases": [], "network_params": []}

    # [Network]
    if "Network" in sec:
        _, rows = csv_rows(sec["Network"])
        for r in rows:
            if len(r) >= 2 and r[0].strip() not in ("RECORDNAME", ""):
                out["network_params"].append({"param": r[0].strip(), "value": r[1].strip()})

    # [Nodes]
    if "Nodes" in sec:
        header, rows = csv_rows(sec["Nodes"])
        idx = {name: i for i, name in enumerate(header)}
        for r in rows:
            try:
                node_id = int(float(r[idx["INTID"]]))
            except Exception:
                continue
            rec = {
                "node_id": node_id,
                "type": r[idx["TYPE"]].strip() if "TYPE" in idx else "",
                "x": num(r[idx["X"]]) if "X" in idx else 0.0,
                "y": num(r[idx["Y"]]) if "Y" in idx else 0.0,
                "z": num(r[idx["Z"]]) if "Z" in idx else 0.0,
                "description": r[idx["DESCRIPTION"]].strip() if "DESCRIPTION" in idx else "",
                "cbd": r[idx["CBD"]].strip() if "CBD" in idx else "",
            }
            out["nodes"].append(rec)

    # [Links]：属性行 × 4 方向
    if "Links" in sec:
        header, rows = csv_rows(sec["Links"])
        dirs = header[2:6] if len(header) >= 6 else ["NB", "SB", "EB", "WB"]
        link_attrs = {}
        for r in rows:
            attr = r[0].strip()
            if attr in ("RECORDNAME", ""):
                continue
            try:
                link_id = int(float(r[1]))
            except Exception:
                continue
            link_attrs.setdefault(link_id, {})[attr] = r[2:2 + len(dirs)]
        for link_id, attrs in sorted(link_attrs.items()):
            for di, d in enumerate(dirs):
                up = (attrs.get("Up ID", [""] * len(dirs))[di] if "Up ID" in attrs else "").strip()
                if up == "":
                    continue
                def a(name):
                    vals = attrs.get(name)
                    return vals[di].strip() if vals and di < len(vals) else ""
                out["links"].append({
                    "link_id": link_id,
                    "direction": d,
                    "from_node": int(float(up)),
                    "to_node": link_id,
                    "lanes": int(float(a("Lanes") or 0)),
                    "length_m": num(a("Distance")),
                    "speed_kph": num(a("Speed")),
                    "travel_time_s": num(a("Time")),
                    "median_m": num(a("Median")),
                    "twltl": a("TWLTL"),
                })

    # [Lanes]：每个节点的 12 个转向车道组
    movements = ["NBL", "NBT", "NBR", "SBL", "SBT", "SBR", "EBL", "EBT", "EBR", "WBL", "WBT", "WBR"]
    if "Lanes" in sec:
        header, rows = csv_rows(sec["Lanes"])
        recs = {}
        for r in rows:
            name = r[0].strip()
            if name in ("RECORDNAME", ""):
                continue
            try:
                node_id = int(float(r[1]))
            except Exception:
                continue
            recs.setdefault(node_id, {})[name] = r[2:]
        for node_id, attrs in sorted(recs.items()):
            for mi, mv in enumerate(movements):
                def a(name):
                    vals = attrs.get(name)
                    return vals[mi].strip() if vals and mi < len(vals) else ""
                if a("Lanes") == "" and a("Volume") == "":
                    continue
                out["lane_groups"].append({
                    "node_id": node_id,
                    "direction": mv[:2],
                    "movement": mv[2],
                    "movement_code": mv,
                    "lanes": int(float(a("Lanes") or 0)),
                    "volume_vph": num(a("Volume")),
                    "sat_flow": num(a("SatFlow")),
                    "phase": a("Phase1"),
                    "shared": a("Shared"),
                    "width_m": num(a("Width")),
                })

    # [Timeplans]（部分场景为 RefPoint 版）
    if "Timeplans" in sec:
        _, rows = csv_rows(sec["Timeplans"])
        plan = {}
        for r in rows:
            if len(r) < 3:
                continue
            name = r[0].strip()
            try:
                node_id = int(float(r[1]))
            except Exception:
                continue
            plan.setdefault(node_id, {})[name] = r[2].strip()
        for node_id, attrs in sorted(plan.items()):
            out["signal_plans"].append({
                "node_id": node_id,
                "control_type": int(num(attrs.get("Control Type"))),
                "cycle_s": num(attrs.get("Cycle Length")),
                "offset_s": num(attrs.get("Offset")),
                "reference_phase": attrs.get("Reference Phase", attrs.get("RefPoint", "")),
                "lock_timings": attrs.get("Lock Timings", ""),
            })

    # [Phases] / [Timing]
    phase_sec = sec.get("Phases") or sec.get("Timing")
    if phase_sec:
        _, rows = csv_rows(phase_sec)
        table = {}
        for r in rows:
            if len(r) < 3:
                continue
            name = r[0].strip()
            try:
                node_id = int(float(r[1]))
            except Exception:
                continue
            table.setdefault(node_id, {})[name] = r[2:10]
        for node_id, attrs in sorted(table.items()):
            for pi in range(8):
                def a(name):
                    vals = attrs.get(name)
                    return vals[pi].strip() if vals and pi < len(vals) else ""
                out["signal_phases"].append({
                    "node_id": node_id,
                    "phase_index": pi + 1,
                    "brp": a("BRP"),
                    "min_green_s": num(a("MinGreen")),
                    "max_green_s": num(a("MaxGreen")),
                    "yellow_s": num(a("Yellow")),
                    "all_red_s": num(a("AllRed")),
                    "split_start_s": num(a("Start")),
                    "split_end_s": num(a("End")),
                    "recall": a("Recall"),
                    "ped_walk_s": num(a("Walk")),
                    "ped_dontwalk_s": num(a("DontWalk")),
                })
    # 几何/车道补全：exp4 等场景的 [Links] 仅记录 Up ID 与 Speed，
    # 长度由节点坐标推算，车道数由目标节点同方向车道组求和补齐（不引入外源假设）。
    node_pos = {n["node_id"]: (n["x"], n["y"]) for n in out["nodes"]}
    lanes_by_dir = {}
    for g in out["lane_groups"]:
        key = (g["node_id"], g["direction"])
        lanes_by_dir[key] = lanes_by_dir.get(key, 0) + g["lanes"]
    for l in out["links"]:
        if l["length_m"] <= 0 and l["from_node"] in node_pos and l["to_node"] in node_pos:
            x1, y1 = node_pos[l["from_node"]]
            x2, y2 = node_pos[l["to_node"]]
            l["length_m"] = round(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5, 3)
            l["length_source"] = "derived_from_node_coords"
        else:
            l["length_source"] = "utdf_link_record"
        if l["lanes"] <= 0:
            l["lanes"] = lanes_by_dir.get((l["to_node"], l["direction"]), 0)
    return out


def to_vissim_neutral(data, source_rel):
    controllers = []
    phases_by_node = {}
    for p in data["signal_phases"]:
        phases_by_node.setdefault(p["node_id"], []).append(p)
    for sp in data["signal_plans"]:
        controllers.append({
            "node_id": sp["node_id"],
            "cycle_s": sp["cycle_s"],
            "offset_s": sp["offset_s"],
            "control_type": sp["control_type"],
            "reference_phase": sp["reference_phase"],
            "phases": phases_by_node.get(sp["node_id"], []),
        })
    inputs = {}
    for lg in data["lane_groups"]:
        key = (lg["node_id"], lg["direction"])
        inputs[key] = inputs.get(key, 0.0) + lg["volume_vph"]
    vehicle_inputs = [
        {"node_id": k[0], "approach": k[1], "volume_vph": round(v, 3)}
        for k, v in sorted(inputs.items())
    ]
    params = {p["param"]: p["value"] for p in data["network_params"]}
    return {
        "schema": "vissim-neutral-network/1.0",
        "scenario": data["scenario"],
        "source_utdf": source_rel,
        "description": "UTDF 解析结果到 VISSIM 的中性交换描述：Nodes→Links→Connectors；Timeplans→Signal Controllers；Lanes.Volume→Vehicle Inputs；Network→Driver Behavior。",
        "nodes": data["nodes"],
        "links": data["links"],
        "lane_groups": data["lane_groups"],
        "signal_controllers": controllers,
        "vehicle_inputs": vehicle_inputs,
        "behavior_parameters": params,
    }


def deploy_kit():
    os.makedirs(os.path.dirname(KIT_DIR), exist_ok=True)
    if os.path.isdir(KIT_DIR) and os.listdir(KIT_DIR):
        return {"extracted": False, "reason": "target_exists"}
    with zipfile.ZipFile(KIT_ZIP, "r") as zf:
        zf.extractall(KIT_DIR)
    return {"extracted": True, "files": sum(len(f) for _, _, f in os.walk(KIT_DIR))}


def migrate_sources():
    copied = []
    for dp, _dns, fns in os.walk(SRC_UTDF):
        for fn in fns:
            src = os.path.join(dp, fn)
            rel = os.path.relpath(src, SRC_UTDF)
            dst = os.path.join(DST_UTDF, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(("utdf/" + rel.replace("\\", "/"), src, dst))
    for fn in sorted(os.listdir(SRC_PROC)):
        if not fn.endswith(".csv") or not fn.startswith(PROCESSED_KEEP_PREFIX):
            continue
        src = os.path.join(SRC_PROC, fn)
        dst = os.path.join(DST_PROC, fn)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(("data_processed/" + fn, src, dst))
    return copied


def build_normalized():
    nodes, links, lane_groups, plans, phases, params, scenarios = [], [], [], [], [], [], []
    import_files = 0
    for dp, _dns, fns in os.walk(DST_UTDF):
        for fn in sorted(fns):
            if not fn.lower().endswith(".csv"):
                continue
            path = os.path.join(dp, fn)
            rel = os.path.relpath(path, DST_UTDF).replace("\\", "/")
            scenario = os.path.splitext(rel)[0].replace("/", "__")
            data = parse_utdf(path, scenario)
            for n in data["nodes"]:
                nodes.append([scenario, n["node_id"], n["type"], n["x"], n["y"], n["z"], n["description"]])
            for l in data["links"]:
                links.append([scenario, l["link_id"], l["direction"], l["from_node"], l["to_node"],
                              l["lanes"], l["length_m"], l["speed_kph"], l["travel_time_s"], l["median_m"]])
            for g in data["lane_groups"]:
                lane_groups.append([scenario, g["node_id"], g["movement_code"], g["direction"], g["movement"],
                                    g["lanes"], g["volume_vph"], g["sat_flow"], g["phase"], g["shared"], g["width_m"]])
            for p in data["signal_plans"]:
                plans.append([scenario, p["node_id"], p["control_type"], p["cycle_s"], p["offset_s"],
                              p["reference_phase"], p["lock_timings"]])
            for ph in data["signal_phases"]:
                phases.append([scenario, ph["node_id"], ph["phase_index"], ph["brp"], ph["min_green_s"],
                               ph["max_green_s"], ph["yellow_s"], ph["all_red_s"], ph["split_start_s"],
                               ph["split_end_s"], ph["ped_walk_s"], ph["ped_dontwalk_s"]])
            for p in data["network_params"]:
                params.append([scenario, p["param"], p["value"]])
            neutral = to_vissim_neutral(data, "data/from_synchro/utdf/" + rel)
            out_json = os.path.join(DST_IMPORT, scenario + ".json")
            os.makedirs(os.path.dirname(out_json), exist_ok=True)
            with open(out_json, "w", encoding="utf-8", newline="\n") as f:
                json.dump(neutral, f, indent=2, ensure_ascii=False)
            import_files += 1
            scenarios.append({
                "scenario": scenario,
                "source_utdf": "data/from_synchro/utdf/" + rel,
                "nodes": len(data["nodes"]),
                "links": len(data["links"]),
                "lane_groups": len(data["lane_groups"]),
                "signal_controllers": len(data["signal_plans"]),
                "signal_phases": len(data["signal_phases"]),
                "vehicle_inputs": len(neutral["vehicle_inputs"]),
            })

    write_csv(os.path.join(DST_NORM, "nodes.csv"),
              ["scenario", "node_id", "type", "x", "y", "z", "description"], nodes)
    write_csv(os.path.join(DST_NORM, "links.csv"),
              ["scenario", "link_id", "direction", "from_node", "to_node", "lanes", "length_m",
               "speed_kph", "travel_time_s", "median_m"], links)
    write_csv(os.path.join(DST_NORM, "lane_groups.csv"),
              ["scenario", "node_id", "movement_code", "direction", "movement", "lanes",
               "volume_vph", "sat_flow", "phase", "shared", "width_m"], lane_groups)
    write_csv(os.path.join(DST_NORM, "signal_plans.csv"),
              ["scenario", "node_id", "control_type", "cycle_s", "offset_s", "reference_phase", "lock_timings"], plans)
    write_csv(os.path.join(DST_NORM, "signal_phases.csv"),
              ["scenario", "node_id", "phase_index", "brp", "min_green_s", "max_green_s", "yellow_s",
               "all_red_s", "split_start_s", "split_end_s", "ped_walk_s", "ped_dontwalk_s"], phases)
    write_csv(os.path.join(DST_NORM, "network_params.csv"), ["scenario", "param", "value"], params)

    index = {
        "schema": "synchro-vissim-migration/1.0",
        "generated_at": __import__("time").strftime("%Y-%m-%d %H:%M:%S"),
        "scenario_count": len(scenarios),
        "totals": {
            "nodes": len(nodes), "links": len(links), "lane_groups": len(lane_groups),
            "signal_plans": len(plans), "signal_phases": len(phases),
            "network_params": len(params), "vissim_import_files": import_files,
        },
        "scenarios": scenarios,
    }
    with open(os.path.join(DST_ROOT, "scenarios.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)
    return index


def validate(pre_snapshot, copied, allow_code_changes=False):
    errors, checks = [], []

    # 1) 既有资产未被修改（--allow-code-changes 时只强校验不可变数据资产）
    post = snapshot(VISSIM)
    changed = []
    for rel, meta in pre_snapshot.items():
        now = post.get(rel)
        if now is None or now["sha256"] != meta["sha256"]:
            changed.append(rel)
    code_changed = []
    if allow_code_changes:
        code_changed = [r for r in changed if not is_immutable_data_asset(r)]
        changed = [r for r in changed if is_immutable_data_asset(r)]
    checks.append({
        "name": "既有数据资产零改动" if allow_code_changes else "既有资产零改动",
        "ok": not changed,
        "detail": changed[:10],
        "code_changes_allowed": len(code_changed) if allow_code_changes else 0,
    })

    # 2) 源文件哈希一致
    bad_hash = []
    for rel, src, dst in copied:
        if sha256(src) != sha256(dst):
            bad_hash.append(rel)
    checks.append({"name": "源文件复制哈希一致", "ok": not bad_hash, "detail": {"files": len(copied), "bad": bad_hash[:10]}})

    # 3) 场景数、文件数一致
    src_csv = []
    for dp, _d, fns in os.walk(SRC_UTDF):
        src_csv += [os.path.join(dp, f) for f in fns if f.lower().endswith(".csv")]
    dst_csv = []
    for dp, _d, fns in os.walk(DST_UTDF):
        dst_csv += [os.path.join(dp, f) for f in fns if f.lower().endswith(".csv")]
    index_path = os.path.join(DST_ROOT, "scenarios.json")
    with open(index_path, "r", encoding="utf-8") as f:
        index = json.load(f)
    checks.append({"name": "UTDF 场景数量一致", "ok": len(src_csv) == len(dst_csv) == index["scenario_count"],
                   "detail": {"source": len(src_csv), "copied": len(dst_csv), "parsed": index["scenario_count"]}})

    # 4) 引用完整性 + 无数据丢失
    by_scenario = {}
    for s in index["scenarios"]:
        by_scenario[s["scenario"]] = s
    ref_errors, loss_errors = [], []
    for s in index["scenarios"]:
        path = os.path.join(DST_UTDF, s["source_utdf"].split("data/from_synchro/utdf/", 1)[1].replace("/", os.sep))
        data = parse_utdf(path, s["scenario"])
        node_ids = {n["node_id"] for n in data["nodes"]}
        for l in data["links"]:
            if l["from_node"] not in node_ids or l["to_node"] not in node_ids:
                ref_errors.append("{} link={} {}->{}".format(s["scenario"], l["link_id"], l["from_node"], l["to_node"]))
        for p in data["signal_plans"]:
            if p["node_id"] not in node_ids:
                ref_errors.append("{} signal node {} 不存在".format(s["scenario"], p["node_id"]))
        for g in data["lane_groups"]:
            if g["node_id"] not in node_ids:
                ref_errors.append("{} lane group node {} 不存在".format(s["scenario"], g["node_id"]))
        if (len(data["nodes"]), len(data["links"]), len(data["lane_groups"]),
                len(data["signal_plans"]), len(data["signal_phases"])) != (
                s["nodes"], s["links"], s["lane_groups"], s["signal_controllers"], s["signal_phases"]):
            loss_errors.append(s["scenario"])
        jp = os.path.join(DST_IMPORT, s["scenario"] + ".json")
        with open(jp, "r", encoding="utf-8") as f:
            j = json.load(f)
        if j["schema"] != "vissim-neutral-network/1.0" or len(j["nodes"]) != s["nodes"]:
            loss_errors.append("json:" + s["scenario"])
        vol_src = sum(g["volume_vph"] for g in data["lane_groups"])
        vol_out = sum(v["volume_vph"] for v in j["vehicle_inputs"])
        if abs(vol_src - vol_out) > 1e-6:
            loss_errors.append("volume:" + s["scenario"])
    checks.append({"name": "节点/路段/信号引用完整", "ok": not ref_errors, "detail": ref_errors[:10]})
    checks.append({"name": "迁移无数据丢失", "ok": not loss_errors, "detail": loss_errors[:10]})

    # 5) 格式：无 BOM、LF、可解析
    fmt_errors = []
    for root in (DST_NORM, DST_IMPORT):
        for dp, _d, fns in os.walk(root):
            for fn in fns:
                fp = os.path.join(dp, fn)
                with open(fp, "rb") as f:
                    raw = f.read()
                if raw.startswith(b"\xef\xbb\xbf") or b"\r\n" in raw or b"\x00" in raw:
                    fmt_errors.append(os.path.relpath(fp, DST_ROOT))
    checks.append({"name": "输出编码/换行格式统一", "ok": not fmt_errors, "detail": fmt_errors[:10]})

    # 6) 数值合法性
    num_errors = []
    for s in index["scenarios"]:
        base = os.path.join(DST_IMPORT, s["scenario"] + ".json")
        with open(base, "r", encoding="utf-8") as f:
            j = json.load(f)
        for c in j["signal_controllers"]:
            if c["cycle_s"] <= 0 or c["offset_s"] < 0:
                num_errors.append("{} cycle/offset".format(s["scenario"]))
        for l in j["links"]:
            if l["length_m"] <= 0 or l["lanes"] <= 0 or l["speed_kph"] <= 0:
                num_errors.append("{} link {}".format(s["scenario"], l["link_id"]))
    checks.append({"name": "信号周期/偏移/路段几何数值合法", "ok": not num_errors, "detail": num_errors[:10]})

    ok = all(c["ok"] for c in checks)
    return {"ok": ok, "checks": checks, "index": index}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--allow-code-changes", action="store_true",
                        help="仅强校验不可变数据资产（experiments/、deliverables/、data/from_synchro/utdf/），放行代码文件变更")
    parser.add_argument("--synchro-root", default=None, help="覆盖 Synchro 工作区根目录")
    parser.add_argument("--vissim-root", default=None, help="覆盖 VISSIM 项目根目录")
    args = parser.parse_args()

    apply_root_override(args.synchro_root, args.vissim_root)

    if not args.validate_only:
        os.makedirs(DST_ROOT, exist_ok=True)
        pre = snapshot(VISSIM, exclude_prefixes=(
            "data/from_synchro/",
            "skills/universal-desktop-automation/",
        ))
        kit = deploy_kit()
        copied = migrate_sources()
        index = build_normalized()

        manifest = {
            "migrated_at": __import__("time").strftime("%Y-%m-%d %H:%M:%S"),
            "sources": {
                "UTDF": "<legacy-root>/Synchro/generated_utdf",
                "data_processed": "<legacy-root>/Synchro/data_processed",
                "automation_kit": "<legacy-root>/Synchro/output/universal_desktop_automation_kit.zip",
            },
            "kit_deployment": kit,
            "files": [{"relative": rel, "bytes": os.path.getsize(dst), "sha256": sha256(dst)} for rel, _s, dst in copied],
            "scenarios": index["scenario_count"],
            "totals": index["totals"],
            "pre_existing_snapshot": pre,
        }
        with open(os.path.join(DST_ROOT, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
        result = validate(pre, copied, allow_code_changes=args.allow_code_changes)
    else:
        with open(os.path.join(DST_ROOT, "manifest.json"), "r", encoding="utf-8") as f:
            manifest = json.load(f)
        copied = [(x["relative"], os.path.join(SYNCHRO, "generated_utdf", x["relative"].split("/", 1)[1])
                   if x["relative"].startswith("utdf/") else os.path.join(SRC_PROC, os.path.basename(x["relative"])),
                   os.path.join(DST_ROOT, x["relative"])) for x in manifest["files"]]
        result = validate(manifest["pre_existing_snapshot"], copied, allow_code_changes=args.allow_code_changes)

    print(json.dumps({"ok": result["ok"], "checks": result["checks"],
                      "scenario_count": result["index"]["scenario_count"],
                      "totals": result["index"]["totals"]}, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
