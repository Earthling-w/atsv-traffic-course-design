# -*- coding: utf-8 -*-
"""
knowledge/learning_feedback_report.py (Python 3.8+)
ATSV Self-Learning & Active Prevention Telemetry Generator.

Reads:
  - knowledge/known_pitfalls.json (verified lessons)
  - knowledge/pending_lessons.json (auto-reflection drafts)
  - knowledge/prevention_rules.json (executable guard rules + prevented_count)
  - presets/manifest_v105.json (or presets/manifest.json)

Outputs structured JSON + human-readable Markdown diagnostics so the user and
Workbuddy can see exact self-learning coverage across all 4 software platforms,
open reflection backlog, and repeat-error prevention counts.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional


def _read_json_optional(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _merge_all_manifests(presets_dir: Path) -> Dict[str, Any]:
    """
    Merge every `presets/manifest*.json` into one software-keyed view.

    v1.05 read `manifest_v105.json` by name, so the moment v1.06 added four new
    runners the telemetry still reported the old counts -- the report said "the
    vault has 2 Python presets per software" while the disk had 3. Globbing keeps
    the telemetry honest without anyone having to remember to edit it again.
    """
    sw_names = ("arcgis", "transcad", "vissim", "synchro")
    merged: Dict[str, Dict[str, List[str]]] = {
        sw: {"json_templates": [], "py_runners": [], "prompt_templates": []} for sw in sw_names
    }
    cross: Dict[str, List[str]] = {"json_templates": [], "py_runners": []}
    manifest_names: List[str] = []

    manifest_paths = sorted(presets_dir.glob("manifest*.json")) if presets_dir.is_dir() else []
    for m_path in manifest_paths:
        manifest_names.append(m_path.name)
        data = json.loads(m_path.read_text(encoding="utf-8"))
        for sw, entry in (data.get("presets") or {}).items():
            key = str(sw).lower()
            if key not in merged:
                continue
            for field, dest in (("json_template", "json_templates"), ("py_runner", "py_runners")):
                val = entry.get(field)
                if val and val not in merged[key][dest]:
                    merged[key][dest].append(val)
        for sw, entry in (data.get("software_presets") or {}).items():
            key = str(sw).lower()
            if key not in merged:
                continue
            for dest in ("json_templates", "py_runners", "prompt_templates"):
                for val in entry.get(dest, []):
                    if val not in merged[key][dest]:
                        merged[key][dest].append(val)
        c_entry = data.get("cross_software_presets") or {}
        for dest in ("json_templates", "py_runners"):
            for val in c_entry.get(dest, []):
                if val not in cross[dest]:
                    cross[dest].append(val)

    return {"software": merged, "cross": cross, "manifest_files": manifest_names,
            "vault_version": _max_vault_version(manifest_paths)}


def _max_vault_version(paths: List[Path]) -> str:
    """取所有 manifest 里最大的 vault_version；读不到就退到当前平台版本。"""
    def _key(v: str) -> List[int]:
        parts = []
        for chunk in str(v).split("."):
            try:
                parts.append(int(chunk))
            except ValueError:
                parts.append(0)
        return parts

    versions = []
    for p in paths:
        data = _read_json_optional(p)
        v = data.get("vault_version")
        if v:
            versions.append(str(v))
    if not versions:
        return "1.09"
    return sorted(versions, key=_key)[-1]


def build_learning_feedback(
    root_dir: Path | str,
    out_md: Optional[Path | str] = None,
    out_json: Optional[Path | str] = None,
) -> Dict[str, Any]:
    root = Path(root_dir).resolve()
    kb_dir = root / "knowledge"
    presets_dir = root / "presets"

    pitfalls_db = _read_json_optional(kb_dir / "known_pitfalls.json")
    pending_db = _read_json_optional(kb_dir / "pending_lessons.json")
    rules_db = _read_json_optional(kb_dir / "prevention_rules.json")
    vault = _merge_all_manifests(presets_dir)
    manifest_v104 = _read_json_optional(presets_dir / "manifest.json")

    lessons = pitfalls_db.get("lessons", [])
    drafts = pending_db.get("drafts", [])
    rules = rules_db.get("rules", [])

    lessons_by_sw = Counter(str(item.get("software", "Unknown")).lower() for item in lessons)
    rules_by_sw = Counter(str(r.get("software", "unknown")).lower() for r in rules if r.get("enabled", True))
    open_drafts = [d for d in drafts if d.get("status") == "open"]
    promoted_drafts = [d for d in drafts if d.get("status") == "promoted"]
    total_prevented = sum(int(r.get("prevented_count", 0)) for r in rules)

    top_prevented = sorted(
        [r for r in rules if int(r.get("prevented_count", 0)) > 0],
        key=lambda x: int(x.get("prevented_count", 0)),
        reverse=True,
    )[:5]

    four_sw_coverage: Dict[str, Dict[str, Any]] = {}
    for sw in ("arcgis", "transcad", "vissim", "synchro"):
        sw_rules = [r for r in rules if str(r.get("software", "")).lower() == sw and r.get("enabled", True)]
        merged_entry = vault["software"].get(sw, {})
        four_sw_coverage[sw] = {
            "active_prevention_rules": len(sw_rules),
            "prevented_repeat_hits": sum(int(r.get("prevented_count", 0)) for r in sw_rules),
            "json_presets": len(merged_entry.get("json_templates", [])),
            "py_presets": len(merged_entry.get("py_runners", [])),
            "prompt_presets": len(merged_entry.get("prompt_templates", [])),
        }

    generated_at = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    telemetry: Dict[str, Any] = {
        "schema_version": vault["vault_version"],
        "generated_at": generated_at,
        "root_dir": str(root),
        "memory_summary": {
            "verified_pitfalls_count": len(lessons),
            "lessons_by_software": dict(lessons_by_sw),
            "pending_drafts_open": len(open_drafts),
            "pending_drafts_promoted": len(promoted_drafts),
            "open_draft_ids": [d.get("draft_id") for d in open_drafts],
        },
        "prevention_summary": {
            "active_rules_count": sum(1 for r in rules if r.get("enabled", True)),
            "rules_by_software": dict(rules_by_sw),
            "total_prevented_repeats": total_prevented,
            "top_prevented_rules": [
                {
                    "rule_id": r["rule_id"],
                    "software": r["software"],
                    "title": r["title"],
                    "prevented_count": int(r.get("prevented_count", 0)),
                }
                for r in top_prevented
            ],
        },
        "presets_summary": {
            "manifest_files": vault["manifest_files"],
            "v104_registered_software": len((manifest_v104.get("presets") or {})),
            "total_json_templates": sum(len(v["json_templates"]) for v in vault["software"].values())
            + len(vault["cross"]["json_templates"]),
            "total_py_runners": sum(len(v["py_runners"]) for v in vault["software"].values())
            + len(vault["cross"]["py_runners"]),
            "total_prompt_templates": sum(len(v["prompt_templates"]) for v in vault["software"].values()),
        },
        "four_software_coverage": four_sw_coverage,
    }

    md_lines: List[str] = [
        "# ATSV v{} 自学习与防重犯遥测反馈报告".format(vault["vault_version"]),
        "",
        f"- 生成时间（UTC）：`{generated_at}`",
        f"- 已验证经验总数：**{len(lessons)}** 条 | 待复盘草稿（open）：**{len(open_drafts)}** 条 | 已转正：**{len(promoted_drafts)}** 条",
        f"- 活跃防重犯规则：**{telemetry['prevention_summary']['active_rules_count']}** 条 | 累计成功拦截重犯：**{total_prevented}** 次",
        f"- 预制件清单来源：`{', '.join(vault['manifest_files']) or '无'}`（JSON {telemetry['presets_summary']['total_json_templates']} / "
        f"PY {telemetry['presets_summary']['total_py_runners']} / 提示词 {telemetry['presets_summary']['total_prompt_templates']}）",
        "",
        "## 四软件智能化覆盖矩阵",
        "",
        "| 软件平台 | 防重犯规则数 | 已拦截重犯次数 | JSON 预制规范 | Python 预制脚本 | 专项提示词 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for sw in ("arcgis", "transcad", "vissim", "synchro"):
        c = four_sw_coverage[sw]
        md_lines.append(
            f"| {sw.upper()} | {c['active_prevention_rules']} | {c['prevented_repeat_hits']} | "
            f"{c['json_presets']} | {c['py_presets']} | {c['prompt_presets']} |"
        )

    md_lines.extend(["", "## 拦截次数排行（Top 防重犯命中）", ""])
    if top_prevented:
        for r in top_prevented:
            md_lines.append(
                f"- `{r['rule_id']}` ({r['software']}): 已拦截 **{r['prevented_count']}** 次 — {r['title']}"
            )
    else:
        md_lines.append("- 当前尚未累计拦截记录；运行 `atsv.py guard --software all --target <路径> --record-hits` 即可开始记账。")

    md_lines.extend(["", "## 待复盘草稿（Open Backlog）", ""])
    if open_drafts:
        for d in open_drafts:
            md_lines.append(
                f"- `{d.get('draft_id')}` [{d.get('software')}/{d.get('error_code')}]: {str(d.get('symptom', ''))[:100]}"
            )
    else:
        md_lines.append("- 无未闭合草稿。")

    md_text = "\n".join(md_lines) + "\n"
    telemetry["markdown"] = md_text

    if out_md:
        mp = Path(out_md).resolve()
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(md_text, encoding="utf-8")
    if out_json:
        jp = Path(out_json).resolve()
        jp.parent.mkdir(parents=True, exist_ok=True)
        save_copy = {k: v for k, v in telemetry.items() if k != "markdown"}
        jp.write_text(json.dumps(save_copy, ensure_ascii=False, indent=2), encoding="utf-8")

    return telemetry


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Generate ATSV Self-Learning & Prevention Feedback Report")
    ap.add_argument("--root", default=".", help="ATSV repository root directory")
    ap.add_argument("--out-md", default=None, help="Optional output Markdown report path")
    ap.add_argument("--out-json", default=None, help="Optional output JSON telemetry path")
    ap.add_argument("--json", action="store_true", help="Print JSON telemetry to stdout")
    args = ap.parse_args(argv)

    rep = build_learning_feedback(args.root, out_md=args.out_md, out_json=args.out_json)
    if args.json:
        printable = {k: v for k, v in rep.items() if k != "markdown"}
        print(json.dumps(printable, ensure_ascii=False, indent=2))
    else:
        print(rep["markdown"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
