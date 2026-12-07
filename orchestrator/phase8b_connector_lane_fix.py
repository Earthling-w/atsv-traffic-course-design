# -*- coding: utf-8 -*-
"""Phase 8b: lossless text repair of VISSIM 2026 connector lane transitions.

Root cause found via the revealed '消息' window: every connector link declares three
lanes that all share the SAME From-lane and To-lane ("A 1" / "B 1"), which VISSIM 2026
rejects with 10 blocking lane errors and then refuses to read the .inpx.

Repair rule (deterministic, k = 1..n lane index):
    connector lane k  ->  <fromLanes key="A k"> and <toLanes key="B k">
Only applied when the connector lane count equals BOTH endpoint lane counts.
Writes fresh copies; originals are never touched. No ElementTree, no XML re-serialisation.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent.parent / "projects" / "hxl_course_design_v1_00" / "vissim_models"
DST_DIR = Path(__file__).resolve().parent.parent / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase8b"
LOG = Path(__file__).resolve().parent.parent / "reports_v1_00_sim_real" / "artifacts" / "phase8b_connector_lane_fix.json"

LINK_RE = re.compile(r'<link\b[^>]*\bno="(\d+)".*?</link>', re.S)
LANES_RE = re.compile(r'<lanes>.*?</lanes>', re.S)
LANE_RE = re.compile(r'<lane\b[^>]*>.*?</lane>', re.S)
FROM_RE = re.compile(r'(<fromLanes>)\s*(<objectRef key="[^"]+" />)\s*(</fromLanes>)')
TO_RE = re.compile(r'(<toLanes>)\s*(<objectRef key="[^"]+" />)\s*(</toLanes>)')


def count_lanes(block: str) -> int:
    """Count <lane .../> and <lane ...>...</lane> alike (plain links use self-closing lanes)."""
    lm = LANES_RE.search(block)
    return len(re.findall(r'<lane\b', lm.group(0))) if lm else 0


def repair_document(raw: str) -> Dict[str, Any]:
    lane_counts: Dict[str, int] = {}
    spans: List[Any] = []
    for m in LINK_RE.finditer(raw):
        lane_counts[m.group(1)] = count_lanes(m.group(0))
        spans.append(m)

    fixed: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    out = []
    cursor = 0
    for m in spans:
        no, block = m.group(1), m.group(0)
        frm = re.search(r'<fromLinkEndPt link="(\d+)"', block)
        to = re.search(r'<toLinkEndPt link="(\d+)"', block)
        lm = LANES_RE.search(block)
        if not (frm and to and lm):
            continue
        a, b = frm.group(1), to.group(1)
        n_c = count_lanes(block)
        n_a, n_b = lane_counts.get(a, 0), lane_counts.get(b, 0)
        lane_blocks = list(LANE_RE.finditer(lm.group(0)))
        froms = [FROM_RE.search(lb.group(0)) for lb in lane_blocks]
        if any(f is None for f in froms):
            skipped.append({"link": no, "reason": "multi_or_missing_from_lanes"})
            continue
        current = [FROM_RE.search(lb.group(0)).group(2) for lb in lane_blocks]
        if len(set(current)) == n_c and n_c == n_a == n_b:
            continue
        if not (n_c == n_a == n_b):
            skipped.append({"link": no, "reason": "lane_count_mismatch",
                            "connector": n_c, "from": n_a, "to": n_b})
            continue

        new_lanes_xml = lm.group(0)
        for k, lb in enumerate(lane_blocks, start=1):
            lane_xml = lb.group(0)
            new_lane = FROM_RE.sub(
                lambda mm: '%s\n\t\t\t\t\t\t<objectRef key="%s %d" />\n\t\t\t\t\t%s' % (mm.group(1), a, k, mm.group(3)),
                lane_xml, count=1)
            new_lane = TO_RE.sub(
                lambda mm: '%s\n\t\t\t\t\t\t<objectRef key="%s %d" />\n\t\t\t\t\t%s' % (mm.group(1), b, k, mm.group(3)),
                new_lane, count=1)
            if new_lane == lane_xml:
                skipped.append({"link": no, "lane": k, "reason": "regex_no_match"})
            new_lanes_xml = new_lanes_xml.replace(lane_xml, new_lane, 1)

        new_block = block.replace(lm.group(0), new_lanes_xml, 1)
        fixed.append({"link": no, "name": re.search(r'name="([^"]*)"', block.split('>')[0]).group(1),
                      "lanes": n_c, "from_link": a, "to_link": b,
                      "old_refs": sorted(set(current)),
                      "new_refs": ["%s %d -> %s %d" % (a, k, b, k) for k in range(1, n_c + 1)]})

        start = m.start()
        out.append(raw[cursor:start])
        out.append(new_block)
        cursor = m.end()

    out.append(raw[cursor:])
    return {"text": "".join(out), "fixed": fixed, "skipped": skipped}


def disable_db_output(raw: str) -> Dict[str, Any]:
    """VISSIM 2026 refused to start sim run 1 with '连接数据库失败' because
    <vehTravTmRawData writeDatabase="true"> needs a database connection.
    Flip that single flag to false at text level (the .err message's own advice)."""
    n = len(re.findall(r'writeDatabase="true"', raw))
    new = raw.replace('writeDatabase="true"', 'writeDatabase="false"')
    return {"text": new, "flipped": n}


def main() -> int:
    DST_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"):
        src = SRC_DIR / name
        raw = src.read_bytes().decode("utf-8-sig")
        res = repair_document(raw)
        db = disable_db_output(res["text"])
        res["text"] = db["text"]
        dst = DST_DIR / name
        dst.write_text(res["text"], encoding="utf-8-sig")
        before = src.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        after = res["text"].splitlines()
        changed = [l for l in after if l not in before]
        non_ref = [l for l in changed if "objectRef key=" not in l and "writeDatabase" not in l]
        rows.append({
            "model": name,
            "fixed_connectors": len(res["fixed"]),
            "db_output_disabled": db["flipped"],
            "skipped": res["skipped"],
            "changed_lines": len(changed),
            "non_objectref_changed_lines": non_ref[:10],
            "out": str(dst),
        })
        print("[FIX] %s connectors=%d db_flip=%d skipped=%d changed_lines=%d non_ref=%d" % (
            name, len(res["fixed"]), db["flipped"], len(res["skipped"]),
            len(changed), len(non_ref)), flush=True)

    LOG.write_text(json.dumps({"destination": str(DST_DIR), "models": rows}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print("[FIX] log -> %s" % LOG, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
