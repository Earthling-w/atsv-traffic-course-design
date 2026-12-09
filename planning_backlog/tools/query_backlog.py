#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ATSV 10,000+ Optimization Backlog Query & Sprint Exporter (Python 3.8+ compatible).
Usage:
  python3 tools/query_backlog.py --stats
  python3 tools/query_backlog.py --priority P0 --milestone M1 --software VISSIM-2026-Student --limit 20
  python3 tools/query_backlog.py --pillar P09 --export-md sprint_p09_m1.md
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional


DEFAULT_JSONL = Path(__file__).resolve().parent.parent / "backlog" / "ATSV_10000_Optimizations_Master.jsonl"


def load_items(path: Path) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def filter_items(
    items: List[Dict[str, str]],
    pillar: Optional[str] = None,
    software: Optional[str] = None,
    priority: Optional[str] = None,
    milestone: Optional[str] = None,
    keyword: Optional[str] = None,
) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    kw = keyword.lower() if keyword else None
    for it in items:
        if pillar and it["pillar_code"].upper() != pillar.upper():
            continue
        if software and software.lower() not in it["software"].lower():
            continue
        if priority and it["priority"].upper() != priority.upper():
            continue
        if milestone and it["milestone"].upper() != milestone.upper():
            continue
        if kw:
            blob = " ".join([it["title"], it["action_spec"], it["target_path"], it["acceptance_gate"]]).lower()
            if kw not in blob:
                continue
        out.append(it)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Query and export ATSV 10,000+ optimization backlog.")
    parser.add_argument("--jsonl", type=Path, default=DEFAULT_JSONL, help="Path to master JSONL backlog.")
    parser.add_argument("--stats", action="store_true", help="Show summary counts by pillar, priority, and milestone.")
    parser.add_argument("--pillar", type=str, default=None, help="Filter by pillar code, e.g. P01..P12.")
    parser.add_argument("--software", type=str, default=None, help="Filter by software substring, e.g. VISSIM.")
    parser.add_argument("--priority", type=str, default=None, help="Filter by priority: P0, P1, P2, P3.")
    parser.add_argument("--milestone", type=str, default=None, help="Filter by milestone: M1, M2, M3, M4.")
    parser.add_argument("--keyword", type=str, default=None, help="Case-insensitive keyword search.")
    parser.add_argument("--limit", type=int, default=25, help="Max rows to print (default: 25).")
    parser.add_argument("--export-md", type=Path, default=None, help="Optional Markdown file to export filtered sprint list.")
    args = parser.parse_args()

    items = load_items(args.jsonl)
    if args.stats:
        by_pillar = Counter(it["pillar_code"] for it in items)
        by_prio = Counter(it["priority"] for it in items)
        by_ms = Counter(it["milestone"] for it in items)
        print(json.dumps({
            "total_items": len(items),
            "by_pillar": dict(sorted(by_pillar.items())),
            "by_priority": dict(sorted(by_prio.items())),
            "by_milestone": dict(sorted(by_ms.items())),
        }, ensure_ascii=False, indent=2))
        return 0

    matched = filter_items(
        items,
        pillar=args.pillar,
        software=args.software,
        priority=args.priority,
        milestone=args.milestone,
        keyword=args.keyword,
    )
    print(f"Matched {len(matched)} / {len(items)} optimization items.")
    for it in matched[: max(0, args.limit)]:
        print(f"- {it['id']} [{it['priority']}/{it['milestone']}] {it['title']} -> {it['target_path']}")

    if args.export_md:
        lines = [
            "# ATSV Sprint Optimization Export",
            "",
            f"- Matched items: **{len(matched)}**",
            "",
            "| ID | Priority | Milestone | Software | Target | Optimization Action | Acceptance Gate |",
            "|---|---|---|---|---|---|---|",
        ]
        for it in matched:
            lines.append(
                f"| {it['id']} | {it['priority']} | {it['milestone']} | {it['software']} "
                f"| `{it['target_path']}` | {it['action_spec']} | {it['acceptance_gate']} |"
            )
        args.export_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Exported {len(matched)} items to {args.export_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
