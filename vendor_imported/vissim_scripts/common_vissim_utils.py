#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VISSIM 2026 (SP03) 学生版公共工具库
功能：
1. 外科式 XML 改写工具（保留底模基础字典，防 Vissim 2026 Schema 报错）
2. 统一仿真与评价窗口配置（600 s / 5 次 / 种子 42-46 / 120-600 s 评价窗 / ×7.5 口径）
3. 自省式 SQLite (.results/*.db) 读取器（自动匹配表名与列名，防止 KeyError / no such table）
4. 统一 5 次均值 ± 样本标准差 (ddof=1) 统计与中文字体绘图初始化
"""

from __future__ import annotations

import math
import re
import shutil
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

HOURLY_FACTOR = 7.5  # 3600 / 480 (120-600 s 评价窗)
DEFAULT_SIM_PERIOD = "600"
DEFAULT_NUM_RUNS = "5"
DEFAULT_RAND_SEED = "42"
DEFAULT_RAND_SEED_INCR = "1"
EVAL_FROM_TIME = "120"
EVAL_TO_TIME = "600"
EVAL_INTERVAL = "480"


# ---------------------------------------------------------------------------
# 1. XML 外科式编辑辅助
# ---------------------------------------------------------------------------

def load_inpx(path: str | Path) -> Tuple[ET.ElementTree, ET.Element]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到 .inpx 底模文件: {path}")
    tree = ET.parse(path)
    root = tree.getroot()
    return tree, root


def save_inpx(tree: ET.ElementTree, out_path: str | Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(ET, "indent"):
        ET.indent(tree, space="  ")
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    return out_path


def backup_file(src: str | Path, backup_dir: str | Path) -> Path:
    src = Path(src)
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    dst = backup_dir / src.name
    if not dst.exists():
        shutil.copy2(src, dst)
    return dst


def get_or_create_child(parent: ET.Element, tag: str) -> ET.Element:
    child = parent.find(tag)
    if child is None:
        child = ET.SubElement(parent, tag)
    return child


def clear_and_get_child(parent: ET.Element, tag: str) -> ET.Element:
    child = parent.find(tag)
    if child is None:
        child = ET.SubElement(parent, tag)
    else:
        child.clear()
    return child


def enforce_simulation_settings(
    root: ET.Element,
    sim_period: str = DEFAULT_SIM_PERIOD,
    num_runs: str = DEFAULT_NUM_RUNS,
    rand_seed: str = DEFAULT_RAND_SEED,
    rand_seed_incr: str = DEFAULT_RAND_SEED_INCR,
) -> ET.Element:
    """强制统一仿真参数：600s, 5次, 种子42起步长1, 全核最大速度。"""
    sim = get_or_create_child(root, "simulation")
    sim.set("simPeriod", str(sim_period))
    sim.set("numRuns", str(num_runs))
    sim.set("randSeed", str(rand_seed))
    sim.set("randSeedIncr", str(rand_seed_incr))
    sim.set("simRes", sim.get("simRes", "10"))
    sim.set("useMaxSimSpeed", "true")
    sim.set("useAllCores", "true")
    return sim


def enforce_evaluation_settings(
    root: ET.Element,
    enable_ped: bool = False,
    from_time: str = EVAL_FROM_TIME,
    to_time: str = EVAL_TO_TIME,
    interval: str = EVAL_INTERVAL,
) -> ET.Element:
    """统一开启 120-600s 评价并强制写出 SQLite 结果库。"""
    ev = get_or_create_child(root, "evaluation")
    ev.set("keepPrevResults", "KEEPALL")
    ev.set("evalOutDir", ".")

    veh_blocks = [
        "vehNetPerf",
        "vehTravTm",
        "dataColl",
        "linkEval",
        "queue",
    ]
    # 只改写底模已存在的评价子标签，避免写入 Vissim 不识别的元素或破坏元素顺序
    for tag in veh_blocks:
        el = ev.find(tag)
        if el is None:
            continue
        el.set("collectData", "true")
        el.set("fromTime", from_time)
        el.set("toTime", to_time)
        if tag in ("vehTravTm", "dataColl", "linkEval", "queue"):
            el.set("interval", interval)

    if enable_ped:
        # Vissim 实际标签为 pedNetPerf / pedTravTms / areaMeasResults
        for tag in ("pedNetPerf", "pedTravTms", "areaMeasResults"):
            el = ev.find(tag)
            if el is None:
                continue
            el.set("collectData", "true")
            el.set("fromTime", from_time)
            el.set("toTime", to_time)
            if tag in ("pedTravTms", "areaMeasResults"):
                el.set("interval", interval)
    return ev


def disable_coop_lane_change(root: ET.Element) -> int:
    """将所有 drivingBehavior 的 coopLnChg 置为 false，规避学生版静态路径报错。"""
    changed = 0
    for db in root.findall(".//drivingBehavior"):
        if db.get("coopLnChg", "").lower() == "true":
            db.set("coopLnChg", "false")
            changed += 1
    return changed


def ensure_speed_distribution(
    root: ET.Element,
    no: int,
    name: str,
    vmin_kmh: float,
    vmax_kmh: float,
) -> None:
    """若底模缺少指定期望速度分布，则补写标准线性分布。"""
    container = get_or_create_child(root, "desSpeedDistributions")
    for el in container.findall("desSpeedDistribution"):
        if el.get("no") == str(no):
            el.set("name", name)
            pts = clear_and_get_child(el, "speedDistrDatPts")
            ET.SubElement(pts, "speedDistributionDataPoint", x=f"{vmin_kmh:.1f}", fx="0")
            ET.SubElement(pts, "speedDistributionDataPoint", x=f"{vmax_kmh:.1f}", fx="1")
            return
    el = ET.SubElement(container, "desSpeedDistribution", no=str(no), name=name)
    pts = ET.SubElement(el, "speedDistrDatPts")
    ET.SubElement(pts, "speedDistributionDataPoint", x=f"{vmin_kmh:.1f}", fx="0")
    ET.SubElement(pts, "speedDistributionDataPoint", x=f"{vmax_kmh:.1f}", fx="1")


def ensure_vehicle_composition(
    root: ET.Element,
    no: int,
    name: str,
    flows: Sequence[Tuple[int, int, float]],
) -> None:
    """
    写入或更新车辆组成。
    flows: [(vehType, desSpeedDistr, relFlow), ...]
    """
    container = get_or_create_child(root, "vehicleCompositions")
    target = None
    for el in container.findall("vehicleComposition"):
        if el.get("no") == str(no):
            target = el
            break
    if target is None:
        target = ET.SubElement(container, "vehicleComposition", no=str(no), name=name)
    else:
        target.set("name", name)
    rel_box = clear_and_get_child(target, "vehCompRelFlows")
    for veh_type, speed_id, rel_flow in flows:
        ET.SubElement(
            rel_box,
            "vehicleCompositionRelativeFlow",
            vehType=str(veh_type),
            desSpeedDistr=str(speed_id),
            relFlow=f"{rel_flow:.4f}",
        )


def make_straight_link(
    no: int,
    name: str,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    num_lanes: int,
    lane_width: float = 3.5,
    behav_type: str = "3",
) -> ET.Element:
    """构造标准直行路段 XML（带 linkEvalAct/netPerfEvalAct）。"""
    link = ET.Element(
        "link",
        no=str(no),
        name=name,
        linkBehavType=str(behav_type),
        linkEvalAct="true",
        netPerfEvalAct="true",
        displayType="1",
        level="1",
    )
    geom = ET.SubElement(link, "geometry")
    pts = ET.SubElement(geom, "linkPolyPts")
    ET.SubElement(pts, "linkPolyPoint", x=f"{x1:.3f}", y=f"{y1:.3f}", zOffset="0")
    ET.SubElement(pts, "linkPolyPoint", x=f"{x2:.3f}", y=f"{y2:.3f}", zOffset="0")
    lanes = ET.SubElement(link, "lanes")
    for _ in range(num_lanes):
        ET.SubElement(lanes, "lane", width=f"{lane_width:.2f}")
    return link


def make_connector(
    no: int,
    name: str,
    from_link: int,
    from_pos: float,
    to_link: int,
    to_pos: float,
    lane_pairs: Sequence[Tuple[int, int]],
    behav_type: str = "3",
    ln_chg_dist: float = 200.0,
    emer_stop_dist: float = 5.0,
    pts_xy: Optional[Sequence[Tuple[float, float]]] = None,
) -> ET.Element:
    """
    构造严格符合 Vissim 2026 Schema 的连接器：一车道一 <lane> 映射。
    lane_pairs: [(from_lane_1based, to_lane_1based), ...]
    """
    conn = ET.Element(
        "link",
        no=str(no),
        name=name,
        linkBehavType=str(behav_type),
        linkEvalAct="true",
        netPerfEvalAct="true",
        displayType="1",
        lnChgDist=f"{ln_chg_dist:.1f}",
        lnChgDistIsPerLn="false",
        emerStopDist=f"{emer_stop_dist:.1f}",
    )
    if pts_xy:
        geom = ET.SubElement(conn, "geometry")
        pts = ET.SubElement(geom, "linkPolyPts")
        for x, y in pts_xy:
            ET.SubElement(pts, "linkPolyPoint", x=f"{x:.3f}", y=f"{y:.3f}", zOffset="0")
    ET.SubElement(
        conn,
        "fromLinkEndPt",
        link=str(from_link),
        pos=f"{from_pos:.3f}",
    )
    ET.SubElement(
        conn,
        "toLinkEndPt",
        link=str(to_link),
        pos=f"{to_pos:.3f}",
    )
    lanes = ET.SubElement(conn, "lanes")
    for fl, tl in lane_pairs:
        lane_el = ET.SubElement(lanes, "lane", markingType="1")
        from_lanes = ET.SubElement(lane_el, "fromLanes")
        ET.SubElement(from_lanes, "objectRef", key=f"{from_link} {fl}")
        to_lanes = ET.SubElement(lane_el, "toLanes")
        ET.SubElement(to_lanes, "objectRef", key=f"{to_link} {tl}")
    return conn


def ensure_connector_geometry(root: ET.Element) -> None:
    """为缺少 <geometry> 的连接器按起终点链路坐标自动补几何折线（Vissim 2026 必需）。"""
    link_map = {l.get("no"): l for l in root.findall("./links/link")}
    for conn in root.findall("./links/link"):
        f = conn.find("fromLinkEndPt")
        t = conn.find("toLinkEndPt")
        if f is None or t is None or conn.find("geometry") is not None:
            continue
        src = link_map.get(f.get("link"))
        dst = link_map.get(t.get("link"))
        if src is None or dst is None:
            continue
        src_pts = src.findall("./geometry/linkPolyPts/linkPolyPoint")
        dst_pts = dst.findall("./geometry/linkPolyPts/linkPolyPoint")
        if not src_pts or not dst_pts:
            continue
        geom = ET.Element("geometry")
        pts = ET.SubElement(geom, "linkPolyPts")
        ET.SubElement(
            pts, "linkPolyPoint",
            x=src_pts[-1].get("x"), y=src_pts[-1].get("y"), zOffset="0",
        )
        ET.SubElement(
            pts, "linkPolyPoint",
            x=dst_pts[0].get("x"), y=dst_pts[0].get("y"), zOffset="0",
        )
        conn.insert(0, geom)


def validate_inpx_basic(path: str | Path, calibers_path: str | Path | None = None) -> List[str]:
    """基础 XML 合法性与项目硬约束校验，返回错误列表（空列表表示通过）。

    仿真参数（simPeriod / numRuns / randSeed）与评价开关统一委托给
    scripts/vissim_inpx_validator.py，由 config/calibers.json 单一源驱动；
    本函数不再硬编码 randSeed == "42"。
    """
    errors: List[str] = []
    try:
        from vissim_inpx_validator import validate_inpx
    except ImportError:  # pragma: no cover - 直接以脚本目录运行时兜底
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        from vissim_inpx_validator import validate_inpx

    if calibers_path is None:
        calibers_path = (
            Path(__file__).resolve().parent.parent
            / "skills" / "universal-desktop-automation" / "config" / "calibers.json"
        )
    val = validate_inpx(path, calibers_path)
    errors.extend(val.get("errors", []))

    tree, root = load_inpx(path)

    # 检查是否残留 coopLnChg="true"
    for db in root.findall(".//drivingBehavior"):
        if db.get("coopLnChg", "").lower() == "true":
            errors.append(f"drivingBehavior no={db.get('no')} 仍开启 coopLnChg=true")

    # 检查连接器几何（validator 不覆盖的本地硬约束）
    for link in root.findall(".//links/link"):
        if link.find("fromLinkEndPt") is not None and link.find("geometry") is None:
            errors.append(f"连接器 {link.get('no')} 缺少 <geometry>")

    # 检查路网尺寸 <= 1000m × 1000m
    xs, ys = [], []
    for pt in root.findall(".//linkPolyPoint"):
        try:
            xs.append(float(pt.get("x", "0")))
            ys.append(float(pt.get("y", "0")))
        except ValueError:
            pass
    if xs and ys:
        dx = max(xs) - min(xs)
        dy = max(ys) - min(ys)
        if dx > 1000.0 or dy > 1000.0:
            errors.append(f"路网跨度超限: dx={dx:.1f}m, dy={dy:.1f}m（学生版上限 1000m）")

    return errors


# ---------------------------------------------------------------------------
# 2. 自省式 VISSIM SQLite (.results/*.db) 读取器
# ---------------------------------------------------------------------------

def find_result_dbs(model_inpx: str | Path) -> List[Path]:
    """根据模型路径定位同目录 <stem>.results 下的全部 .db 结果文件。"""
    model_inpx = Path(model_inpx)
    results_dir = model_inpx.with_suffix(".results")
    if not results_dir.exists():
        # 兼容部分版本命名为 <stem>_results
        alt = model_inpx.parent / f"{model_inpx.stem}.results"
        if alt.exists():
            results_dir = alt
        else:
            return []
    dbs = sorted(results_dir.glob("*.db"))
    return dbs


def _list_tables(conn: sqlite3.Connection) -> List[str]:
    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    return [r[0] for r in cur.fetchall()]


def _pick_table(tables: Sequence[str], keywords: Sequence[str]) -> Optional[str]:
    for kw in keywords:
        kw_low = kw.lower()
        for t in tables:
            if kw_low in t.lower():
                return t
    return None


def _pick_column(columns: Sequence[str], candidates: Sequence[str]) -> Optional[str]:
    col_map = {c.lower(): c for c in columns}
    for cand in candidates:
        if cand.lower() in col_map:
            return col_map[cand.lower()]
    for cand in candidates:
        c_low = cand.lower()
        for col in columns:
            if c_low in col.lower():
                return col
    return None


_EVAL_INTERVAL_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*(?:s|sec)?\s*$", re.IGNORECASE
)


def _filter_eval_window(df: pd.DataFrame) -> pd.DataFrame:
    """严格数值区间筛选 120-600 s 评价窗（不再使用 ``"120" in s`` 子串匹配）。

    兼容三种真实库形态：
    1. 文本区间列（TIMEINT="120-600"）→ 精确数值匹配，未命中则返回空表（fail-closed）；
    2. ARG_TIMEINTERVAL 索引列（VISSIM 2026 每个评价区间一个库）→ 视为已标定窗口，原样返回；
    3. 纯数值时间列（SIMSEC）→ 按 (from, to] 过滤。
    """
    if df.empty:
        return df
    tcol = _pick_column(df.columns, ["TIMEINT", "TIMEINTERVAL", "TIME_INTERVAL", "ARG_TIMEINTERVAL", "SIMSEC", "INTERVAL"])
    if tcol is None:
        return df
    if str(tcol).upper() == "ARG_TIMEINTERVAL":
        return df

    vals = df[tcol].astype(str)

    def _is_eval_window(raw: str) -> Optional[bool]:
        m = _EVAL_INTERVAL_RE.match(raw)
        if not m:
            return None
        return abs(float(m.group(1)) - float(EVAL_FROM_TIME)) <= 1e-3 and abs(float(m.group(2)) - float(EVAL_TO_TIME)) <= 1e-3

    flags = vals.map(_is_eval_window)
    if flags.notna().any():
        return df[flags.fillna(False)].copy()

    numeric = pd.to_numeric(vals, errors="coerce")
    if numeric.notna().all():
        return df[(numeric > float(EVAL_FROM_TIME)) & (numeric <= float(EVAL_TO_TIME))].copy()

    return df.iloc[0:0]


def _table_columns(conn: sqlite3.Connection, table: str) -> List[str]:
    return [d[1] for d in conn.execute(f'PRAGMA table_info("{table}")').fetchall()]


def _pick_table_with_cols(conn: sqlite3.Connection, tables: Sequence[str],
                          keywords: Sequence[str], required: Sequence[str]) -> Optional[str]:
    """优先选择同时包含 required 列的匹配表（避免误选 *_EvaluationTimeInterval 汇总表）。"""
    fallback = None
    for kw in keywords:
        kw_low = kw.lower()
        for t in tables:
            if kw_low not in t.lower():
                continue
            cols_low = {c.lower() for c in _table_columns(conn, t)}
            if all(r.lower() in cols_low for r in required):
                return t
            if fallback is None:
                fallback = t
    return fallback


def read_veh_net_perf(db_path: Path) -> Dict[str, float]:
    """读取单次运行的全网车辆绩效（平均速度 km/h、平均延误 s、到达辆数、小时通过量）。"""
    out: Dict[str, float] = {}
    with sqlite3.connect(db_path) as conn:
        tables = _list_tables(conn)
        tbl = _pick_table_with_cols(
            conn,
            tables,
            [
                "VEHICLENETWORKPERFORMANCEMEASUREMENT",
                "VEHNETPERF",
                "NETWORKPERFORMANCE",
            ],
            ["DELAYAVG", "VEHARR"],
        )
        if tbl is None:
            return out
        df = pd.read_sql_query(f'SELECT * FROM "{tbl}"', conn)
        df = _filter_eval_window(df)
        if df.empty:
            return out
        # 只保留全部车型的汇总行（避免 ALL/10/20/60 重复累加）
        cls_col = _pick_column(df.columns, ["ARG_VEHICLECLASS", "VEHICLECLASS"])
        if cls_col is not None:
            sub = df[df[cls_col].astype(str).str.upper() == "ALL"]
            if not sub.empty:
                df = sub

        speed_col = _pick_column(df.columns, ["SPEEDAVG", "SPEED", "AVGSPEED"])
        delay_col = _pick_column(df.columns, ["DELAYAVG", "DELAY", "AVGDELAY"])
        stops_col = _pick_column(df.columns, ["STOPSAVG", "STOPS"])
        arr_col = _pick_column(df.columns, ["VEHARR", "ARRIVED", "VEHSARRIVED"])

        if speed_col:
            out["speed_kmh"] = float(pd.to_numeric(df[speed_col], errors="coerce").mean())
        if delay_col:
            out["delay_s"] = float(pd.to_numeric(df[delay_col], errors="coerce").mean())
        if stops_col:
            out["stops"] = float(pd.to_numeric(df[stops_col], errors="coerce").mean())
        if arr_col:
            arrived = float(pd.to_numeric(df[arr_col], errors="coerce").sum())
            out["arrived_veh"] = arrived
            out["throughput_vph"] = arrived * HOURLY_FACTOR
    return out


def read_data_collection(db_path: Path) -> Dict[int, Dict[str, float]]:
    """读取断面数据采集器（按 measurement no 返回车辆数、小时流量、平均速度）。"""
    out: Dict[int, Dict[str, float]] = {}
    with sqlite3.connect(db_path) as conn:
        tables = _list_tables(conn)
        tbl = _pick_table(
            tables,
            ["DATACOLLECTIONMEASUREMENT", "DATACOLLECTION", "DATACOLL"],
        )
        if tbl is None:
            return out
        df = pd.read_sql_query(f'SELECT * FROM "{tbl}"', conn)
        df = _filter_eval_window(df)
        if df.empty:
            return out
        cls_col = _pick_column(df.columns, ["ARG_VEHICLECLASS", "VEHICLECLASS"])
        if cls_col is not None:
            sub = df[df[cls_col].astype(str).str.upper() == "ALL"]
            if not sub.empty:
                df = sub

        id_col = _pick_column(df.columns, ["DATACOLLECTIONMEASUREMENT", "OBJECTNO", "NO", "ID"])
        veh_col = _pick_column(df.columns, ["VEHS", "VEHICLES", "COUNT"])
        spd_col = _pick_column(df.columns, ["SPEED", "SPEEDAVG"])
        if id_col is None:
            return out

        for meas_id, grp in df.groupby(id_col):
            try:
                mid = int(float(meas_id))
            except (ValueError, TypeError):
                continue
            rec: Dict[str, float] = {}
            if veh_col:
                cnt = float(pd.to_numeric(grp[veh_col], errors="coerce").sum())
                rec["vehs"] = cnt
                rec["flow_vph"] = cnt * HOURLY_FACTOR
            if spd_col:
                rec["speed_kmh"] = float(pd.to_numeric(grp[spd_col], errors="coerce").mean())
            out[mid] = rec
    return out


def read_ped_net_perf(db_path: Path) -> Dict[str, float]:
    """读取单次运行的行人网络绩效（平均行程时间 s、平均延误 s、平均速度 m/s、通过人数）。"""
    out: Dict[str, float] = {}
    with sqlite3.connect(db_path) as conn:
        tables = _list_tables(conn)
        tbl = _pick_table(
            tables,
            [
                "PEDESTRIANNETWORKPERFORMANCEMEASUREMENT",
                "PEDNETPERF",
                "PEDESTRIANTRAVELTIMEMEASUREMENT",
            ],
        )
        if tbl is None:
            return out
        df = pd.read_sql_query(f'SELECT * FROM "{tbl}"', conn)
        df = _filter_eval_window(df)
        if df.empty:
            return out
        cls_col = _pick_column(df.columns, ["ARG_VEHICLECLASS", "VEHICLECLASS"])
        if cls_col is not None:
            sub = df[df[cls_col].astype(str).str.upper() == "ALL"]
            if not sub.empty:
                df = sub

        tt_col = _pick_column(df.columns, ["TRAVTM", "TRAVELTIME", "TRAVTIMEAVG"])
        delay_col = _pick_column(df.columns, ["DELAYAVG", "DELAY"])
        spd_col = _pick_column(df.columns, ["SPEEDAVG", "SPEED"])
        arr_col = _pick_column(df.columns, ["PEDARR", "PEDS", "ARRIVED"])

        if tt_col:
            out["travt_s"] = float(pd.to_numeric(df[tt_col], errors="coerce").mean())
        if delay_col:
            out["delay_s"] = float(pd.to_numeric(df[delay_col], errors="coerce").mean())
        if spd_col:
            # 行人网络绩效库中 SPEEDAVG 单位为 km/h，统一换算为 m/s
            out["speed_ms"] = float(pd.to_numeric(df[spd_col], errors="coerce").mean()) / 3.6
        if arr_col:
            arr = float(pd.to_numeric(df[arr_col], errors="coerce").sum())
            out["arrived_ped"] = arr
            out["throughput_pph"] = arr * HOURLY_FACTOR
        den_col = _pick_column(df.columns, ["DENSAVG", "DENSITYAVG", "DENSITY"])
        if den_col:
            out["density_p_m2"] = float(pd.to_numeric(df[den_col], errors="coerce").mean())
    return out


PED_DESIRED_SPEED_MS = 1.34  # Viswalk 默认行人期望速度均值（m/s）


def read_ped_travel_times(db_path: Path) -> Dict[int, Tuple[float, int]]:
    """读取行人行程时间检测表，返回 {检测器编号: (平均行程时间 s, 样本人数)}。"""
    out: Dict[int, Tuple[float, int]] = {}
    with sqlite3.connect(db_path) as conn:
        tables = _list_tables(conn)
        tbl = _pick_table(tables, ["PEDESTRIANTRAVELTIMEMEASUREMENT"])
        if tbl is None:
            return out
        df = pd.read_sql_query(f'SELECT * FROM "{tbl}"', conn)
        df = _filter_eval_window(df)
        if df.empty:
            return out
        id_col = _pick_column(df.columns, ["OBJECT_ID", "OBJECTNO", "NO", "ID"])
        tt_col = _pick_column(df.columns, ["TRAVTM", "TRAVELTIME", "TRAVTIMEAVG"])
        n_col = _pick_column(df.columns, ["PEDS", "PEDESTRIANS", "COUNT"])
        if id_col is None or tt_col is None:
            return out
        for meas_id, grp in df.groupby(id_col):
            try:
                mid = int(float(meas_id))
            except (ValueError, TypeError):
                continue
            tt = float(pd.to_numeric(grp[tt_col], errors="coerce").mean())
            n = int(pd.to_numeric(grp[n_col], errors="coerce").sum()) if n_col else 0
            if not math.isnan(tt):
                out[mid] = (tt, n)
    return out


def mean_sd(values: Sequence[float]) -> Tuple[float, float]:
    arr = np.array([v for v in values if v is not None and not math.isnan(v)], dtype=float)
    if len(arr) == 0:
        return float("nan"), float("nan")
    if len(arr) == 1:
        return float(arr[0]), 0.0
    return float(arr.mean()), float(arr.std(ddof=1))


# ---------------------------------------------------------------------------
# 3. Matplotlib 中文字体统一配置
# ---------------------------------------------------------------------------

def setup_chinese_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    preferred = [
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK SC",
        "Noto Serif CJK SC",
        "WenQuanYi Micro Hei",
        "PingFang SC",
        "DejaVu Sans",
    ]
    available = {f.name for f in font_manager.fontManager.ttflist}
    chosen = [f for f in preferred if f in available]
    if not chosen:
        chosen = ["DejaVu Sans"]
    plt.rcParams["font.sans-serif"] = chosen
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 180
    return plt
