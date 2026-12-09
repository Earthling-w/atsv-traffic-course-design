#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Canonical Transportation Intermediate Representation (ATSV-IR v2)."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class NodeIR:
    node_id: int
    name: str
    utm_x: float
    utm_y: float
    control_type: str = "signalized"  # signalized | unsignalized | centroid
    external_ids: Dict[str, str] = field(default_factory=dict)


@dataclass
class LinkIR:
    link_id: int
    name: str
    from_node: int
    to_node: int
    length_m: float
    lanes: int
    free_flow_speed_kmh: float
    capacity_pcu_h: float
    bpr_alpha: float = 0.15
    bpr_beta: float = 4.0
    assigned_flow_pcu_h: float = 0.0
    external_ids: Dict[str, str] = field(default_factory=dict)


@dataclass
class TurningVolumeIR:
    int_id: int
    volumes: Dict[str, float]  # EBL, EBT, EBR, WBL, WBT, WBR, NBL, NBT, NBR, SBL, SBT, SBR
    phf: float = 0.92
    heavy_vehicle_pct: float = 0.05
    data_source: str = "field_survey"


@dataclass
class SignalPhaseIR:
    phase_id: int
    ring: int
    barrier: int
    movements: List[str]
    green_s: float
    yellow_s: float = 3.5
    all_red_s: float = 1.5
    min_green_s: float = 7.0


@dataclass
class SignalPlanIR:
    int_id: int
    cycle_s: float
    offset_s: float
    phases: List[SignalPhaseIR] = field(default_factory=list)


@dataclass
class NetworkIR:
    project_id: str
    crs_epsg: str = "EPSG:32649"
    origin_utm_x: float = 297000.0
    origin_utm_y: float = 3788000.0
    nodes: List[NodeIR] = field(default_factory=list)
    links: List[LinkIR] = field(default_factory=list)
    od_matrix: Dict[str, Dict[str, float]] = field(default_factory=dict)
    turning_volumes: List[TurningVolumeIR] = field(default_factory=list)
    signal_plans: List[SignalPlanIR] = field(default_factory=list)
    lineage: Dict[str, Any] = field(default_factory=dict)

    def utm_to_local(self, utm_x: float, utm_y: float) -> Tuple[float, float]:
        return (round(utm_x - self.origin_utm_x, 3), round(utm_y - self.origin_utm_y, 3))

    def local_to_utm(self, local_x: float, local_y: float) -> Tuple[float, float]:
        return (round(local_x + self.origin_utm_x, 3), round(local_y + self.origin_utm_y, 3))

    def validate_invariants(self) -> Dict[str, Any]:
        """Run strict topological, physical, conservation, and signal-safety invariants."""
        errors: List[str] = []
        node_ids: Set[int] = {n.node_id for n in self.nodes}

        # 1. Link endpoint and physical checks
        adj: Dict[int, List[int]] = {nid: [] for nid in node_ids}
        for lk in self.links:
            if lk.from_node not in node_ids or lk.to_node not in node_ids:
                errors.append("Link {} references missing node ({}->{})".format(lk.link_id, lk.from_node, lk.to_node))
            else:
                adj[lk.from_node].append(lk.to_node)
            if lk.length_m <= 0:
                errors.append("Link {} has non-positive length: {}".format(lk.link_id, lk.length_m))
            if lk.lanes <= 0 or lk.capacity_pcu_h <= 0:
                errors.append("Link {} has invalid lanes/capacity".format(lk.link_id))
            if lk.assigned_flow_pcu_h < 0:
                errors.append("Link {} has negative flow".format(lk.link_id))

        # 2. OD matrix non-negativity & total sum
        od_total = 0.0
        for o, row in self.od_matrix.items():
            for d, val in row.items():
                if val < 0:
                    errors.append("OD ({}->{}) has negative value: {}".format(o, d, val))
                od_total += float(val)

        # 3. Turning volumes non-placeholder & non-negative
        for tv in self.turning_volumes:
            if "PLACEHOLDER" in tv.data_source.upper() or "TBD" in tv.data_source.upper():
                errors.append("Intersection {} uses placeholder data_source '{}'".format(tv.int_id, tv.data_source))
            if not (0.5 <= tv.phf <= 1.0):
                errors.append("Intersection {} has out-of-range PHF: {}".format(tv.int_id, tv.phf))
            for mv, v in tv.volumes.items():
                if v < 0:
                    errors.append("Intersection {} movement {} has negative volume".format(tv.int_id, mv))

        # 4. Signal plan ring-cycle sum check
        for sp in self.signal_plans:
            ring_sums: Dict[int, float] = {}
            for ph in sp.phases:
                if ph.green_s < ph.min_green_s:
                    errors.append("Int {} phase {} green {} < min {}".format(sp.int_id, ph.phase_id, ph.green_s, ph.min_green_s))
                ring_sums[ph.ring] = ring_sums.get(ph.ring, 0.0) + ph.green_s + ph.yellow_s + ph.all_red_s
            for ring_id, total_s in ring_sums.items():
                if abs(total_s - sp.cycle_s) > 0.5:
                    errors.append("Int {} ring {} sum {:.1f}s != cycle {:.1f}s".format(sp.int_id, ring_id, total_s, sp.cycle_s))

        # 5. Bounding box area vs VISSIM 1 km2 student limit
        area_km2 = 0.0
        if len(self.nodes) >= 2:
            xs = [n.utm_x for n in self.nodes]
            ys = [n.utm_y for n in self.nodes]
            area_km2 = ((max(xs) - min(xs)) * (max(ys) - min(ys))) / 1e6

        return {
            "ok": len(errors) == 0,
            "error_count": len(errors),
            "errors": errors,
            "node_count": len(self.nodes),
            "link_count": len(self.links),
            "od_total": round(od_total, 4),
            "bbox_area_km2": round(area_km2, 4),
            "within_vissim_1km2": area_km2 <= 1.0,
        }

    def fingerprint(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def save_json(self, out_path: Path) -> str:
        data = asdict(self)
        data["ir_sha256"] = self.fingerprint()
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data["ir_sha256"]

    @classmethod
    def load_json(cls, in_path: Path) -> "NetworkIR":
        raw = json.loads(Path(in_path).read_text(encoding="utf-8"))
        nodes = [NodeIR(**n) for n in raw.get("nodes", [])]
        links = [LinkIR(**l) for l in raw.get("links", [])]
        tvs = [TurningVolumeIR(**t) for t in raw.get("turning_volumes", [])]
        sps: List[SignalPlanIR] = []
        for sp in raw.get("signal_plans", []):
            phases = [SignalPhaseIR(**ph) for ph in sp.get("phases", [])]
            sps.append(SignalPlanIR(int_id=sp["int_id"], cycle_s=sp["cycle_s"], offset_s=sp["offset_s"], phases=phases))
        return cls(
            project_id=raw["project_id"],
            crs_epsg=raw.get("crs_epsg", "EPSG:32649"),
            origin_utm_x=float(raw.get("origin_utm_x", 297000.0)),
            origin_utm_y=float(raw.get("origin_utm_y", 3788000.0)),
            nodes=nodes,
            links=links,
            od_matrix=raw.get("od_matrix", {}),
            turning_volumes=tvs,
            signal_plans=sps,
            lineage=raw.get("lineage", {}),
        )
