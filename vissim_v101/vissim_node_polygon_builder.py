# -*- coding: utf-8 -*-
"""Lossless intersection <node> polygon builder and native node-movement extractor.

The Phase 10 database archives created the `MOVEMENT_EvaluationTimeInterval` tables but left
them empty because the network had no explicit `<node>` objects. This module inserts three
70 m x 70 m evaluation polygons at the three signalized-intersection centroids using text-level
attribute/element edits only. It follows the VISSIM 2026 inpx schema observed in the installed
example networks:

    <nodes>
      <node ... useForEval="true" useForDynAssign="false" useForMeso="false">
        <geometry><points><point x="..." y="..."/> ...</points></geometry>
      </node>
    </nodes>

`<nodes>` belongs between `netPara` and `occupancyDistributions`. The legacy `<nodeEval>` tag is
removed, `<nodeResults>` is set to the valid 120/480/600 s window, and no XML library is used to
re-serialize the document.
"""

import argparse
import json
import re
import sqlite3
import xml.parsers.expat as expat
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

QUEUE_TABLE = "QUEUECOUNTER_EvaluationTimeInterval"
LINK_TABLE = "LINKEVALSEGMENT_EvaluationTimeIntervalClass"
NET_TABLE = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass"
MOVEMENT_TABLE = "MOVEMENT_EvaluationTimeInterval"
MOVEMENT_CLASS_TABLE = "MOVEMENT_EvaluationTimeIntervalClass"

_LINK_BLOCK_RE = re.compile(r"<link\b[^>]*>.*?</link>", re.DOTALL | re.IGNORECASE)
_POINT_RE = re.compile(r'<linkPolyPoint\b[^>]*?x="([-0-9.]+)"[^>]*?y="([-0-9.]+)"', re.IGNORECASE)
_ALT_POINT_RE = re.compile(r'<point3D\b[^>]*?x="([-0-9.]+)"[^>]*?y="([-0-9.]+)"', re.IGNORECASE)


def read_text_preserving_bom(path: Path) -> Tuple[str, str]:
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    return raw.decode("utf-8", errors="replace"), "utf-8"


def write_text_preserving_bom(path: Path, text: str, encoding: str) -> None:
    data = text.encode("utf-8")
    if encoding == "utf-8-sig":
        data = b"\xef\xbb\xbf" + data
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)


def validate_inpx(path: Path) -> Tuple[bool, str]:
    text, _ = read_text_preserving_bom(path)
    parser = expat.ParserCreate()
    try:
        parser.Parse(text.encode("utf-8"), True)
    except expat.ExpatError as exc:
        return False, str(exc)
    return True, "ok"


def estimate_intersection_centers(inpx_text: str, max_nodes: int = 3) -> List[Tuple[float, float]]:
    """Cluster connector-geometry centroids into the three signalized-intersection centres."""
    pts: List[Tuple[float, float]] = []
    for match in _LINK_BLOCK_RE.finditer(inpx_text):
        block = match.group(0)
        if "<fromLanes>" not in block or "<geometry>" not in block:
            continue
        coords = _POINT_RE.findall(block) or _ALT_POINT_RE.findall(block)
        if not coords:
            continue
        xs = [float(x) for x, _y in coords]
        ys = [float(y) for _x, y in coords]
        pts.append((round(sum(xs) / len(xs), 3), round(sum(ys) / len(ys), 3)))

    if not pts:
        return []
    pts.sort(key=lambda p: p[0])
    clusters: List[List[Tuple[float, float]]] = []
    for point in pts:
        if not clusters or abs(point[0] - clusters[-1][-1][0]) > 90.0:
            clusters.append([point])
        else:
            clusters[-1].append(point)
    clusters.sort(key=len, reverse=True)
    top = clusters[:max_nodes]
    top.sort(key=lambda c: sum(p[0] for p in c) / len(c))
    return [
        (round(sum(p[0] for p in c) / len(c), 3),
         round(sum(p[1] for p in c) / len(c), 3))
        for c in top
    ]


def build_nodes_xml(centers: List[Tuple[float, float]], half_size_m: float = 35.0) -> str:
    """Build a schema-correct `<nodes>` block for closed 70 m x 70 m evaluation polygons."""
    lines = ["\t<nodes>"]
    for idx, (cx, cy) in enumerate(centers, 1):
        x1, x2 = round(cx - half_size_m, 3), round(cx + half_size_m, 3)
        y1, y2 = round(cy - half_size_m, 3), round(cy + half_size_m, 3)
        lines.extend([
            '\t\t<node anmConnNodeNo="0" anmConnZoneNo="0" anmZoneNo="0" '
            'hasUserDefOrient="false" name="HXL_Intersection_%d" no="%d" '
            'showClsfValues="true" showTurnValVisual="true" turnValVisualSize="70" '
            'useForDynAssign="false" useForEval="true" useForMeso="false">' % (idx, idx),
            "\t\t\t<geometry>", "\t\t\t\t<points>",
            '\t\t\t\t\t<point x="%.3f" y="%.3f" />' % (x1, y1),
            '\t\t\t\t\t<point x="%.3f" y="%.3f" />' % (x2, y1),
            '\t\t\t\t\t<point x="%.3f" y="%.3f" />' % (x2, y2),
            '\t\t\t\t\t<point x="%.3f" y="%.3f" />' % (x1, y2),
            "\t\t\t\t</points>", "\t\t\t</geometry>", "\t\t</node>",
        ])
    lines.append("\t</nodes>")
    return "\n".join(lines)


def inject_intersection_nodes_lossless(
    src_inpx: Path,
    out_inpx: Path,
    explicit_centers: Optional[List[Tuple[float, float]]] = None,
    half_size_m: float = 35.0,
) -> Dict[str, Any]:
    """Inject three no-warning evaluation nodes while preserving all other bytes."""
    text, encoding = read_text_preserving_bom(Path(src_inpx))
    updated, nodeeval_removed = re.subn(r"[ \t]*<nodeEval\b[^>]*?/?>[ \t]*(?:\r?\n)?", "", text)

    updated, node_results_updated = re.subn(
        r"<nodeResults\b[^>]*/>",
        '<nodeResults collectData="true" fromTime="120" interval="480" toTime="600" />',
        updated, flags=re.IGNORECASE)
    updated, delays_updated = re.subn(
        r"<delays\b[^>]*/>",
        '<delays collectData="true" fromTime="120" interval="480" toTime="600" />',
        updated, flags=re.IGNORECASE)

    existing = re.findall(r"<node\b[^>]*>", updated, re.IGNORECASE)
    centers = explicit_centers or estimate_intersection_centers(updated, max_nodes=3)
    if len(centers) != 3:
        raise ValueError("expected 3 intersection centres, detected %d" % len(centers))

    nodes_injected = 0
    if not existing:
        block = build_nodes_xml(centers, half_size_m=half_size_m)
        if re.search(r"<nodes\s*/>", updated, re.IGNORECASE):
            updated, n = re.subn(r"<nodes\s*/>", block, updated, count=1, flags=re.IGNORECASE)
            nodes_injected = n * len(centers)
        elif re.search(r"</links>(?:\r?\n)?", updated, re.IGNORECASE):
            # VISSIM 2026 SP03 (schema 1403) silently ignores <nodes> immediately after
            # <netPara>; placing it after </links> is accepted without any warning.
            m = re.search(r"</links>(?:\r?\n)?", updated, re.IGNORECASE)
            updated = updated[:m.end()] + block + "\n" + updated[m.end():]
            nodes_injected = len(centers)
        else:
            raise ValueError("no schema insertion anchor (<netPara>) found")

    write_text_preserving_bom(out_inpx, updated, encoding)
    ok, why = validate_inpx(out_inpx)
    result = {
        "source": str(src_inpx),
        "output": str(out_inpx),
        "encoding": encoding,
        "existing_nodes_before": len(existing),
        "nodes_injected": nodes_injected,
        "node_centers": centers,
        "polygon_size_m": round(half_size_m * 2.0, 1),
        "nodeEval_removed": nodeeval_removed,
        "nodeResults_updated": node_results_updated,
        "delays_updated": delays_updated,
        "useForEval_nodes": len(re.findall(r'useForEval="true"', updated)),
        "bytes_source": Path(src_inpx).stat().st_size,
        "bytes_output": Path(out_inpx).stat().st_size,
        "wellformed": ok,
        "wellformed_detail": why,
    }
    if not ok:
        raise ValueError("generated .inpx is not well-formed: %s" % why)
    return result


def extract_vissim_node_movement_metrics(db_paths: List[Path],
                                         los_thresholds: Tuple[float, ...] = (30.0, 55.0, 80.0, 110.0)) -> Dict[str, Any]:
    """Extract VEHDELAY / QLEN / VEHS from native MOVEMENT tables with ALL-class filtering."""
    runs: List[Dict[str, Any]] = []
    delays, queues, vehicles = [], [], []
    for db in db_paths:
        con = sqlite3.connect(str(db))
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            rec: Dict[str, Any] = {"db": str(db)}
            table = None
            for candidate in (MOVEMENT_TABLE, MOVEMENT_CLASS_TABLE):
                if candidate in tables:
                    table = candidate
                    break
            if not table:
                rec["rows"] = 0
                runs.append(rec)
                continue
            cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % table)]
            where = "WHERE ARG_VEHICLECLASS='ALL'" if "ARG_VEHICLECLASS" in cols else ""
            rows = int(con.execute('SELECT COUNT(*) FROM "%s" %s' % (table, where)).fetchone()[0])
            rec.update({"table": table, "rows": rows, "columns": cols})
            if rows:
                for col, key, sink in (("VEHDELAY", "avg_veh_delay_s", delays),
                                       ("QLEN", "avg_qlen_m", queues),
                                       ("VEHS", "total_vehicles", vehicles)):
                    if col in cols:
                        val = con.execute(
                            'SELECT SUM(%s) / COUNT(*) FROM "%s" %s' % (col, table, where)).fetchone()[0]
                        if val is not None:
                            rec[key] = round(float(val), 4)
                            sink.append(float(val))
            runs.append(rec)
        finally:
            con.close()

    total_rows = sum(r.get("rows", 0) for r in runs)
    avg_delay = sum(delays) / len(delays) if delays else None
    return {
        "has_node_records": total_rows > 0,
        "total_movement_rows": total_rows,
        "mean_node_veh_delay_s": round(avg_delay, 2) if avg_delay is not None else None,
        "mean_node_qlen_m": round(sum(queues) / len(queues), 3) if queues else None,
        "mean_movement_vehicles": round(sum(vehicles) / len(vehicles), 2) if vehicles else None,
        "los_thresholds_s": list(los_thresholds),
        "los_by_mean_delay": _los(avg_delay, los_thresholds) if avg_delay is not None else None,
        "runs": runs,
    }


def _los(delay: Optional[float], thresholds: Tuple[float, ...]) -> Optional[str]:
    if delay is None:
        return None
    for idx, upper in enumerate(thresholds):
        if delay <= upper:
            return "ABCD"[idx]
    return "E"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inject node polygons or extract movement metrics.")
    parser.add_argument("--inpx")
    parser.add_argument("--out-inpx")
    parser.add_argument("--dbs", nargs="*")
    args = parser.parse_args(argv)
    out: Dict[str, Any] = {}
    if args.inpx and args.out_inpx:
        out["inject"] = inject_intersection_nodes_lossless(Path(args.inpx), Path(args.out_inpx))
    if args.dbs:
        out["node_metrics"] = extract_vissim_node_movement_metrics([Path(d) for d in args.dbs])
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
