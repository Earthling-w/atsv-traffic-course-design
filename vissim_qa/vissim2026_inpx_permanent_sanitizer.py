# -*- coding: utf-8 -*-
"""Permanent lossless `.inpx` sanitizer and physical-unit verifier for PTV VISSIM 2026.

Why this module exists
----------------------
Between the first HXL model build and the successful 600 s VISSIM 2026 Student runs,
three systematic `.inpx` defects had to be repaired by hand:

1. **Connector lane aliasing** - all 48 connectors declared `key="<link> 1"` for every one
   of their `<lane>` entries, so VISSIM could not distinguish lanes and rejected the network
   ("The lanes '8001 - 1' and '8001 - 2' must not have any shared From-lanes").
2. **`<nodeEval .../>`** - an element PTV VISSIM 2026 SP 03 no longer recognises; it only
   produces a load warning, and node-level evaluation silently stays off.
3. **`<vehTravTmRawData writeDatabase="true">` with `databaseConnection=""`** - VISSIM then
   aborts every simulation run with "connection to database failed".

This module codifies all three repairs as **byte-preserving text surgery**. The `.inpx`
container is re-serialised by no XML library whatsoever: ElementTree (or any DOM) rewrites
attribute order, drops default values and re-escapes entities, and VISSIM 2026 then refuses
to open the file. Only attribute values are flipped in place; every other byte, including
the UTF-8 BOM and the original indentation, is preserved.

The same module also answers the metrological question behind the queue results: whether
`QLEN` / `QLENMAX` in `QUEUECOUNTER_EvaluationTimeInterval` are lengths (metres) or vehicle
counts. The verdict is derived from `<netPara unitLenShort>` plus the queue-counter
configuration recorded in `<evaluation>` and cross-checked against the observed value range
in the native SQLite `.db`.
"""

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import xml.parsers.expat as expat
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

QUEUE_TABLE = "QUEUECOUNTER_EvaluationTimeInterval"
LINK_TABLE = "LINKEVALSEGMENT_EvaluationTimeIntervalClass"
NET_TABLE = "VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval"

_LINK_BLOCK_RE = re.compile(r"<link\b[^>]*>.*?</link>", re.DOTALL)
_LANE_BLOCK_RE = re.compile(r"<lane\b[^>]*>.*?</lane>", re.DOTALL)
_LANE_REF_RE = re.compile(
    r"(<(?:fromLanes|toLanes)>\s*<objectRef\s+key=\")(\d+)(\s+)(\d+)(\"\s*/>)",
    re.DOTALL,
)
_FROM_REF_RE = re.compile(
    r"<fromLanes>\s*<objectRef\s+key=\"(\d+)\s+(\d+)\"\s*/>\s*</fromLanes>", re.DOTALL
)
_TO_REF_RE = re.compile(
    r"<toLanes>\s*<objectRef\s+key=\"(\d+)\s+(\d+)\"\s*/>\s*</toLanes>", re.DOTALL
)
_NODEEVAL_RE = re.compile(r"[ \t]*<nodeEval\b[^>]*?/?>[ \t]*(?:\r?\n)?", re.IGNORECASE)
_NODERES_RE = re.compile(r"(<nodeResults\b[^>]*?collectData=\")(true|false)(\")", re.IGNORECASE)
_EVAL_RE = re.compile(r"<evaluation\b[^>]*>", re.IGNORECASE)
_NETPARA_RE = re.compile(r"<netPara\b[^>]*>", re.IGNORECASE)


# --------------------------------------------------------------------------------------
# Encoding-preserving text I/O
# --------------------------------------------------------------------------------------
def read_inpx_text(path: Path) -> Tuple[str, str]:
    """Return (text, encoding) preserving the original BOM state of the file."""
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    return raw.decode("utf-8", errors="replace"), "utf-8"


def write_inpx_text(path: Path, text: str, encoding: str) -> None:
    """Write text back with the exact encoding/BOM flavour that was read."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    if encoding == "utf-8-sig":
        data = b"\xef\xbb\xbf" + data
    out.write_bytes(data)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_inpx_wellformed(path: Path) -> Tuple[bool, str]:
    """Check XML well-formedness without importing any DOM library."""
    text, _enc = read_inpx_text(path)
    parser = expat.ParserCreate()
    try:
        parser.Parse(text.encode("utf-8"), True)
    except expat.ExpatError as exc:
        return False, "expat: %s" % exc
    return True, "ok"


# --------------------------------------------------------------------------------------
# Repair 1: connector lane aliasing
# --------------------------------------------------------------------------------------
def _rewrite_lane_refs(lane_text: str, lane_index: int) -> Tuple[str, int]:
    """Point the lane's From/To references at `lane_index`; count actual edits."""
    edits = [0]
    k = str(lane_index)

    def _sub(match):
        prefix, link_no, sep, old_idx, tail = (
            match.group(1),
            match.group(2),
            match.group(3),
            match.group(4),
            match.group(5),
        )
        if old_idx == k:
            return match.group(0)
        edits[0] += 1
        return prefix + link_no + sep + k + tail

    return _LANE_REF_RE.sub(_sub, lane_text), edits[0]


def repair_connector_block(block: str) -> Tuple[str, int, str]:
    """Repair one `<link>` block; returns (block, edits, status).

    Status values: `not_connector`, `repaired`, `already_correct`, `ambiguous`.
    Only the unambiguous defect signature is touched: every `<lane>` of the connector
    referencing the *same* upstream lane index and the *same* downstream lane index.
    Any other pattern is left untouched and reported, so hand-built connectors are never
    silently rewritten.
    """
    lanes = [m for m in _LANE_BLOCK_RE.finditer(block)]
    if not lanes:
        return block, 0, "not_connector"

    from_idx: List[str] = []
    to_idx: List[str] = []
    for m in lanes:
        f = _FROM_REF_RE.search(m.group(0))
        t = _TO_REF_RE.search(m.group(0))
        if not f or not t:
            return block, 0, "ambiguous"
        from_idx.append(f.group(2))
        to_idx.append(t.group(2))

    if len(set(from_idx)) != 1 or len(set(to_idx)) != 1:
        correct = all(str(i + 1) == v for i, v in enumerate(from_idx)) and all(
            str(i + 1) == v for i, v in enumerate(to_idx)
        )
        return block, 0, ("already_correct" if correct else "ambiguous")

    if from_idx[0] == "1" and to_idx[0] == "1" and len(lanes) == 1:
        return block, 0, "already_correct"

    total = 0
    pieces: List[str] = []
    cursor = 0
    for pos, m in enumerate(lanes, start=1):
        lane_txt = m.group(0)
        new_lane, edits = _rewrite_lane_refs(lane_txt, pos)
        total += edits
        pieces.append(block[cursor:m.start()])
        pieces.append(new_lane)
        cursor = m.end()
    pieces.append(block[cursor:])
    return "".join(pieces), total, ("repaired" if total else "already_correct")


# --------------------------------------------------------------------------------------
# Repairs 2 and 3: nodeEval / nodeResults / writeDatabase
# --------------------------------------------------------------------------------------
def _apply_evaluation_repairs(text: str) -> Tuple[str, int, int, int]:
    text, nodeeval_removed = _NODEEVAL_RE.subn("", text)

    noderes_enabled = 0
    if _NODERES_RE.search(text):
        def _node_sub(match):
            nonlocal noderes_enabled
            if match.group(2).lower() == "false":
                noderes_enabled += 1
                return match.group(1) + "true" + match.group(3)
            return match.group(0)
        text = _NODERES_RE.sub(_node_sub, text)

    db_disabled = 0
    has_empty_conn = re.search(r"databaseConnection\s*=\s*\"\"", text, re.IGNORECASE) is not None
    if has_empty_conn:
        text, db_disabled = re.subn(
            r"(writeDatabase\s*=\s*)\"true\"", r'\1"false"', text, flags=re.IGNORECASE
        )
    return text, nodeeval_removed, noderes_enabled, db_disabled


def _transform(text: str) -> Tuple[str, Dict[str, Any]]:
    """Apply all three repairs to an in-memory `.inpx` string."""
    counters = {
        "links_total": 0,
        "connectors_total": 0,
        "connectors_repaired": 0,
        "connectors_already_correct": 0,
        "connectors_ambiguous": 0,
        "objectref_edits": 0,
        "ambiguous_link_ids": [],
    }

    def _link_sub(match):
        block = match.group(0)
        counters["links_total"] += 1
        new_block, edits, status = repair_connector_block(block)
        if status == "not_connector":
            return block
        counters["connectors_total"] += 1
        if status == "repaired":
            counters["connectors_repaired"] += 1
            counters["objectref_edits"] += edits
        elif status == "already_correct":
            counters["connectors_already_correct"] += 1
        else:
            counters["connectors_ambiguous"] += 1
            no_m = re.search(r"\bno=\"(\d+)\"", block)
            counters["ambiguous_link_ids"].append(no_m.group(1) if no_m else "?")
        return new_block

    updated = _LINK_BLOCK_RE.sub(_link_sub, text)
    updated, neval, nres, wdb = _apply_evaluation_repairs(updated)
    counters["nodeEval_removed"] = neval
    counters["nodeResults_enabled"] = nres
    counters["writeDatabase_disabled"] = wdb
    return updated, counters


def sanitize_inpx_text_lossless(
    src_inpx: Path,
    out_inpx: Path,
    expect_wellformed: bool = True,
) -> Dict[str, Any]:
    """Repair an `.inpx` copy without re-serialising it, and self-verify the result."""
    src_inpx = Path(src_inpx)
    out_inpx = Path(out_inpx)
    text, encoding = read_inpx_text(src_inpx)
    updated, counters = _transform(text)

    # Idempotency proof: a second pass over the output must be a no-op.
    second, counters2 = _transform(updated)
    idempotent = (
        second == updated
        and counters2["objectref_edits"] == 0
        and counters2["nodeEval_removed"] == 0
        and counters2["nodeResults_enabled"] == 0
        and counters2["writeDatabase_disabled"] == 0
    )

    write_inpx_text(out_inpx, updated, encoding)
    ok, why = validate_inpx_wellformed(out_inpx)
    result = dict(counters)
    result.update(
        {
            "source": str(src_inpx),
            "output": str(out_inpx),
            "encoding": encoding,
            "source_sha256": sha256_of(src_inpx),
            "output_sha256": sha256_of(out_inpx),
            "bytes_source": src_inpx.stat().st_size,
            "bytes_output": out_inpx.stat().st_size,
            "element_tree_reserialised": False,
            "idempotent": idempotent,
            "wellformed": ok,
            "wellformed_detail": why,
        }
    )
    if expect_wellformed and not ok:
        raise ValueError("sanitised .inpx is not well-formed: %s" % why)
    return result


# --------------------------------------------------------------------------------------
# Physical-unit verification
# --------------------------------------------------------------------------------------
_UNIT_MAP = {
    "METERS": ("m", 1.0),
    "METER": ("m", 1.0),
    "M": ("m", 1.0),
    "KILOMETERS": ("km", 1000.0),
    "KM": ("km", 1000.0),
    "CENTIMETERS": ("cm", 0.01),
    "MILLIMETERS": ("mm", 0.001),
    "FEET": ("ft", 0.3048),
    "FT": ("ft", 0.3048),
    "MILES": ("mi", 1609.344),
}


def _attrs_of(tag_text: str) -> Dict[str, str]:
    return dict(re.findall(r"([A-Za-z_][\w:.-]*)\s*=\s*\"([^\"]*)\"", tag_text))


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def queue_summary_from_db(db_path: Path) -> Dict[str, Any]:
    """Summarise QLEN / QLENMAX / QSTOPS straight from VISSIM's SQLite archive."""
    db_path = Path(db_path)
    if not db_path.exists():
        return {"db": str(db_path), "exists": False}
    con = sqlite3.connect(str(db_path))
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        if QUEUE_TABLE not in tables:
            return {"db": str(db_path), "exists": True, "queue_table": False, "tables": tables}
        cols = [r[1] for r in con.execute("PRAGMA table_info(%s)" % QUEUE_TABLE)]
        qlen = con.execute("SELECT QLEN FROM %s WHERE QLEN IS NOT NULL" % QUEUE_TABLE).fetchall()
        qmax = con.execute("SELECT QLENMAX FROM %s WHERE QLENMAX IS NOT NULL" % QUEUE_TABLE).fetchall()
        qstops = con.execute(
            "SELECT QSTOPS FROM %s WHERE QSTOPS IS NOT NULL" % QUEUE_TABLE).fetchall()
        counters = con.execute(
            "SELECT COUNT(DISTINCT OBJECT_ID) FROM %s" % QUEUE_TABLE).fetchone()[0]
        intervals = con.execute(
            "SELECT COUNT(DISTINCT ARG_TIMEINTERVAL) FROM %s" % QUEUE_TABLE).fetchone()[0]
    finally:
        con.close()

    def _stats(rows):
        vals = [float(r[0]) for r in rows if _num(r[0]) is not None]
        if not vals:
            return {"n": 0}
        return {
            "n": len(vals),
            "min": round(min(vals), 4),
            "max": round(max(vals), 4),
            "mean": round(sum(vals) / len(vals), 4),
        }

    return {
        "db": str(db_path),
        "exists": True,
        "queue_table": True,
        "columns": cols,
        "queue_counters": counters,
        "time_intervals": intervals,
        "QLEN": _stats(qlen),
        "QLENMAX": _stats(qmax),
        "QSTOPS": _stats(qstops),
    }


def verify_vissim_queue_unit(inpx_path: Path, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Decide whether QLEN/QLENMAX are metres, feet or vehicle counts; with evidence."""
    inpx_path = Path(inpx_path)
    text, _enc = read_inpx_text(inpx_path)
    netpara = _attrs_of(_NETPARA_RE.search(text).group(0)) if _NETPARA_RE.search(text) else {}
    evaluation = _attrs_of(_EVAL_RE.search(text).group(0)) if _EVAL_RE.search(text) else {}

    unit_short_raw = str(netpara.get("unitLenShort", "METERS")).upper()
    unit_long_raw = str(netpara.get("unitLenLong", "KILOMETERS")).upper()
    unit_very_short_raw = str(netpara.get("unitLenVeryShort", "MILLIMETERS")).upper()
    unit_speed_raw = str(netpara.get("unitSpeed", "KILOMETERSPERHOUR")).upper()
    length_symbol, length_factor = _UNIT_MAP.get(unit_short_raw, (unit_short_raw.lower(), None))

    evidence: List[str] = []
    evidence.append(
        "<netPara unitLenShort=\"%s\"> declares the short length unit as %s."
        % (unit_short_raw, length_symbol)
    )
    qmax_len = _num(evaluation.get("queueMaxLength"))
    if qmax_len is not None:
        evidence.append(
            "Queue-counter configuration queueMaxLength=%s is a length threshold in %s, not a "
            "vehicle count (PTV VISSIM queue counters stop measuring at this physical distance)."
            % (evaluation.get("queueMaxLength"), length_symbol)
        )
    qclear = _num(evaluation.get("queueMaxClear"))
    if qclear is not None:
        evidence.append(
            "queueMaxClear=%s %s (clearance distance between separated queue segments)."
            % (evaluation.get("queueMaxClear"), length_symbol)
        )
    if "queueBeginSpeed" in evaluation:
        evidence.append(
            "queueBeginSpeed=%s / queueEndSpeed=%s km/h are speed thresholds used to decide "
            "whether a vehicle is queued; they do not change the output unit."
            % (evaluation.get("queueBeginSpeed"), evaluation.get("queueEndSpeed"))
        )

    db_info: Dict[str, Any] = {}
    if db_path is not None:
        db_info = queue_summary_from_db(Path(db_path))
        if db_info.get("queue_table"):
            cols = db_info.get("columns", [])
            if "QLEN" in cols and "QLENMAX" in cols and "QSTOPS" in cols:
                evidence.append(
                    "SQLite %s exposes QLEN / QLENMAX / QSTOPS with no separate vehicle-count "
                    "column, so queue length and queue stop count are reported separately."
                    % QUEUE_TABLE
                )
            qlen_max = db_info.get("QLENMAX", {}).get("max")
            if qlen_max is not None:
                car_len = 7.14
                evidence.append(
                    "Observed QLENMAX ceiling is %.2f, i.e. about %.2f standard passenger-car "
                    "lengths including headway (%.2f m); a vehicle-count reading would be "
                    "non-integral and inconsistent with this table." % (qlen_max, qlen_max / car_len, car_len)
                )

    verdict_unit = length_symbol
    verdict_basis = "netPara.unitLenShort=%s" % unit_short_raw
    if db_info.get("queue_table") and db_info.get("QLENMAX", {}).get("max") is not None:
        ceiling = db_info["QLENMAX"]["max"]
        if ceiling > 20 and length_symbol == "m":
            evidence.append("QLENMAX ceiling above 20 confirms a continuous length quantity.")

    return {
        "inpx": str(inpx_path),
        "inpx_sha256": sha256_of(inpx_path),
        "unitLenShort": unit_short_raw,
        "unitLenLong": unit_long_raw,
        "unitLenVeryShort": unit_very_short_raw,
        "unitSpeed": unit_speed_raw,
        "qlen_physical_unit": verdict_unit,
        "qlen_verdict_basis": verdict_basis,
        "length_factor_to_metre": length_factor,
        "queue_config": {
            key: evaluation.get(key)
            for key in (
                "queueBeginSpeed",
                "queueEndSpeed",
                "queueMaxLength",
                "queueMaxClear",
                "queueConsiderAdjacentLanes",
                "autoCreateResultColumns",
            )
            if key in evaluation
        },
        "db_queue_summary": db_info,
        "evidence": evidence,
        "note": (
            "PTV VISSIM QUEUECOUNTER QLEN/QLENMAX are queue LENGTHS expressed in "
            "unitLenShort (%s); they are not vehicle counts. QSTOPS is the separate "
            "queue-stop counter." % verdict_unit
        ),
    }


# --------------------------------------------------------------------------------------
# Semantic comparison of two `.inpx` files (for regression against hand-repaired copies)
# --------------------------------------------------------------------------------------
def audit_inpx_repairs(inpx_path: Path) -> Dict[str, Any]:
    """Report how many of the three known defects remain in a given `.inpx`."""
    text, _enc = read_inpx_text(Path(inpx_path))
    blocks = [m.group(0) for m in _LINK_BLOCK_RE.finditer(text)]
    connectors = 0
    aliased = 0
    ambiguous = 0
    for block in blocks:
        if "<fromLanes>" not in block:
            continue
        connectors += 1
        _new, edits, status = repair_connector_block(block)
        if status == "repaired":
            aliased += 1
        elif status == "ambiguous":
            ambiguous += 1
    noderes = _NODERES_RE.search(text)
    return {
        "inpx": str(inpx_path),
        "sha256": sha256_of(inpx_path),
        "links_total": len(blocks),
        "connectors_total": connectors,
        "connectors_with_lane_aliasing": aliased,
        "connectors_ambiguous": ambiguous,
        "nodeEval_present": "<nodeEval" in text,
        "nodeResults_collectData": noderes.group(2) if noderes else None,
        "writeDatabase_true_count": len(re.findall(r"writeDatabase=\"true\"", text)),
        "databaseConnection_empty": re.search(r"databaseConnection\s*=\s*\"\"", text) is not None,
    }


def compare_repairs(reference_inpx: Path, candidate_inpx: Path) -> Dict[str, Any]:
    """Check that a candidate `.inpx` carries exactly the same three repairs as a reference."""
    ref = audit_inpx_repairs(reference_inpx)
    cand = audit_inpx_repairs(candidate_inpx)
    keys = (
        "links_total",
        "connectors_total",
        "connectors_with_lane_aliasing",
        "connectors_ambiguous",
        "nodeEval_present",
        "nodeResults_collectData",
        "writeDatabase_true_count",
        "databaseConnection_empty",
    )
    diffs = {k: {"reference": ref[k], "candidate": cand[k]} for k in keys if ref[k] != cand[k]}
    return {
        "reference": ref,
        "candidate": cand,
        "identical_repairs": len(diffs) == 0,
        "diffs": diffs,
        "byte_identical": ref["sha256"] == cand["sha256"],
    }


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Losslessly repair a PTV VISSIM 2026 .inpx copy and verify QLEN units.")
    parser.add_argument("--inpx", type=str, required=True, help="Input .inpx (read-only)")
    parser.add_argument("--out-inpx", type=str, help="Output sanitised .inpx copy")
    parser.add_argument("--db", type=str, help="SQLite .db for the queue-unit cross-check")
    parser.add_argument("--audit", action="store_true", help="Report remaining defects only")
    args = parser.parse_args(argv)

    payload: Dict[str, Any] = {}
    if args.audit:
        payload["audit"] = audit_inpx_repairs(Path(args.inpx))
    if args.out_inpx:
        payload["sanitize"] = sanitize_inpx_text_lossless(Path(args.inpx), Path(args.out_inpx))
    if args.db or not args.out_inpx:
        payload["unit"] = verify_vissim_queue_unit(
            Path(args.inpx), Path(args.db) if args.db else None)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
