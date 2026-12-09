# -*- coding: utf-8 -*-
"""
core/auto_reflection_hook.py (Python 3.8+)
Closes the Self-Learning Loop in ATSV v1.03:
  1. capture_failure_draft(): Called automatically whenever a pipeline stage raises AtsvError
     or AdapterGateError, writing a deduplicated candidate lesson draft atomically to
     knowledge/pending_lessons.json (never loses a hard-won failure context).
  2. promote_draft_to_kb(): Once the bug is fixed and verified, promotes the candidate draft
     into knowledge/known_pitfalls.json (using atomic write + max+1 ID) and re-renders
     knowledge/KNOWN_PITFALLS.md.
"""
import os
import json
import tempfile
from datetime import datetime

def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ref-", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            try:
                os.fsync(f.fileno())
            except (OSError, AttributeError):
                pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

def _load_json(path, default_obj):
    if not os.path.isfile(path):
        return default_obj
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def capture_failure_draft(pending_db_path, software, stage, error_code, message, context=None):
    """Automatically records a failure draft (deduplicated by software+error_code+message)."""
    db = _load_json(pending_db_path, {"version": "1.03", "drafts": []})
    sig = f"{software}|{error_code}|{message[:80]}"
    for d in db["drafts"]:
        if d.get("signature") == sig and d.get("status") == "open":
            d["occurrences"] = d.get("occurrences", 1) + 1
            d["last_seen"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            _atomic_write_json(pending_db_path, db)
            return d

    next_num = max([int(d["draft_id"].split("-")[-1]) for d in db["drafts"] if "-" in d.get("draft_id", "")] + [0]) + 1
    draft = {
        "draft_id": f"DRAFT-{next_num:03d}",
        "signature": sig,
        "software": software,
        "stage": stage,
        "error_code": error_code,
        "symptom": message,
        "context": context or {},
        "status": "open",
        "occurrences": 1,
        "first_seen": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "last_seen": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    db["drafts"].append(draft)
    _atomic_write_json(pending_db_path, db)
    return draft

def promote_draft_to_kb(pending_db_path, knowledge_db_path, draft_id, title, reasoning, root_cause, verified_fix, md_out=None):
    """Promotes a verified draft into knowledge/known_pitfalls.json using max+1 ID & atomic write."""
    pdb = _load_json(pending_db_path, {"version": "1.03", "drafts": []})
    target = None
    for d in pdb["drafts"]:
        if d.get("draft_id") == draft_id:
            target = d
            break
    if target is None:
        raise ValueError(f"Pending draft not found: {draft_id}")

    kdb = _load_json(knowledge_db_path, {"version": "1.03", "lessons": []})
    existing_nums = []
    for l in kdb.get("lessons", []):
        parts = str(l.get("id", "")).split("-")
        if len(parts) == 2 and parts[1].isdigit():
            existing_nums.append(int(parts[1]))
    new_id = f"PIT-{(max(existing_nums) if existing_nums else 0) + 1:03d}"

    lesson = {
        "id": new_id,
        "software": target["software"],
        "title": title,
        "symptom": target["symptom"],
        "reasoning_process": reasoning,
        "root_cause": root_cause,
        "verified_fix": verified_fix,
        "hit_count": max(1, int(target.get("occurrences", 1))),
        "updated_at": datetime.now().strftime("%Y-%m-%d"),
    }
    kdb["lessons"].append(lesson)
    _atomic_write_json(knowledge_db_path, kdb)

    target["status"] = "promoted"
    target["promoted_id"] = new_id
    target["promoted_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    _atomic_write_json(pending_db_path, pdb)

    if md_out:
        lessons = sorted(kdb["lessons"], key=lambda x: (-x.get("hit_count", 0), x.get("id", "")))
        lines = ["# 交通仿真课设实机排雷经验库（自学习动态更新）", ""]
        for ls in lessons:
            lines.append(f"## [{ls['id']}] {ls['software']} — {ls['title']}（已复用 {ls.get('hit_count', 1)} 次）")
            lines.append(f"- **异常现象**：{ls['symptom']}")
            lines.append(f"- **排查思路产生过程**：{ls['reasoning_process']}")
            lines.append(f"- **根源定位**：{ls['root_cause']}")
            lines.append(f"- **已验证标准解法**：{ls['verified_fix']}")
            lines.append("")
        os.makedirs(os.path.dirname(os.path.abspath(md_out)) or ".", exist_ok=True)
        with open(md_out, "w", encoding="utf-8") as mf:
            mf.write("\n".join(lines))

    return lesson
