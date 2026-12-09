# -*- coding: utf-8 -*-
"""
core/self_learning_core.py  (Python 3.8+, v1.02)

轻量自学习排雷引擎：任务前 recall 召回、任务后 record 沉淀、hit 计数、render 生成 Markdown。

v1.02 相对 v1.01 的实质变更：
  1. **原子写**。v1.01 直接 open(w) 覆盖 JSON，一旦在中途崩溃/断电，
     12 条实机经验整库变成半截 JSON，从此每次 recall 都抛 JSONDecodeError。
     现在写 tmp → fsync → os.replace，任何时刻磁盘上都有一份完整文件。
  2. **损坏自愈 + 备份**。读不动的库先备份成 known_pitfalls.corrupt-<ts>.json，
     再以空库继续（不静默丢失原件，也不让整条流水线停摆）。
  3. **ID 不再用 len+1**。v1.01 在删过条目或并发写入后会产出重复 PIT 编号，
     同一个库出现两个 PIT-013，hit 计数就打到错的行上。现在取现有最大编号 +1。
  4. **重复拦截**。同一 (software, title) 再录一次直接拒绝，提示改用 hit；
     确实要新增请换标题或显式 --force。
  5. **字段校验**。录入门禁：7 个字段全非空、长度上限、software 归一化；
     载入门禁：缺字段的脏条目被隔离到 _quarantine 而不是让 recall 抛 KeyError。
  6. **recall 升级**：支持 --tag / --keyword 关键词匹配、--limit、--json 机读输出，
     0 命中时明确提示而不是打印一个空标题了事。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime

try:  # 包内导入：from core import self_learning_core
    from .atsv_errors import AtsvKnowledgeError, AtsvKnowledgeCorruptError
except ImportError:  # 直接执行：python core/self_learning_core.py ...（README 与技能包里的用法）
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from core.atsv_errors import AtsvKnowledgeError, AtsvKnowledgeCorruptError

DB_VERSION = "1.02"
REQUIRED_LESSON_FIELDS = ("id", "software", "title", "symptom",
                          "reasoning_process", "root_cause", "verified_fix")
MAX_FIELD_LEN = 4000
MAX_TITLE_LEN = 160

_RE_ID = re.compile(r"^PIT-(\d{3,})$")


# =====================================================================  读写
def _atomic_write_json(path, data):
    """tmp 写入 + fsync + os.replace，保证任何时刻磁盘上是完整 JSON。"""
    path = os.path.abspath(path)
    parent = os.path.dirname(path) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kp-", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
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


def _empty_db():
    return {"version": DB_VERSION, "lessons": [], "_quarantine": []}


def _validate_lesson(l):
    """返回 (ok, reason)。脏条目进隔离区，不污染 recall。"""
    if not isinstance(l, dict):
        return False, "not an object"
    missing = [k for k in REQUIRED_LESSON_FIELDS if not str(l.get(k, "")).strip()]
    if missing:
        return False, "missing fields: %s" % ",".join(missing)
    if not _RE_ID.match(str(l["id"])):
        return False, "bad id format: %s" % l["id"]
    return True, ""


def load_db(db_path, repair=True, logger=None):
    """
    读取知识库。文件不存在 → 空库（不报错，首次使用即可）。
    文件损坏 → 备份为 .corrupt-<ts>.json，返回空库并打日志（repair=True）
              或抛 AtsvKnowledgeCorruptError（repair=False）。
    """
    db_path = os.path.abspath(db_path)
    if not os.path.exists(db_path):
        return _empty_db()

    try:
        with open(db_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, UnicodeDecodeError) as exc:
        backup = "%s.corrupt-%s.json" % (db_path, datetime.now().strftime("%Y%m%d%H%M%S"))
        try:
            shutil.copy2(db_path, backup)
        except OSError:
            backup = None
        if not repair:
            raise AtsvKnowledgeCorruptError("知识库 JSON 已损坏", db=db_path,
                                            backup=backup, detail=str(exc))
        if logger:
            logger.error("knowledge db corrupt, backed up and reset", extra={
                "db": db_path, "backup": backup, "detail": str(exc)})
        return _empty_db()

    if not isinstance(data, dict) or not isinstance(data.get("lessons"), list):
        raise AtsvKnowledgeCorruptError("知识库结构非法（缺 lessons 数组）", db=db_path)

    # 脏条目隔离
    good, quarantine = [], []
    for l in data["lessons"]:
        ok, reason = _validate_lesson(l)
        (good if ok else quarantine).append(l if ok else {"_reason": reason, "_raw": l})
    data["lessons"] = good
    if quarantine:
        data.setdefault("_quarantine", []).extend(quarantine)
        if logger:
            logger.warning("quarantined %d malformed lesson(s)", len(quarantine))
    data.setdefault("version", DB_VERSION)
    return data


def save_db(db_path, data):
    _atomic_write_json(db_path, data)
    return os.path.abspath(db_path)


def _next_id(lessons):
    """取现有最大编号 +1，避免 v1.01 用 len+1 造成的编号冲突。"""
    mx = 0
    for l in lessons:
        m = _RE_ID.match(str(l.get("id", "")))
        if m:
            mx = max(mx, int(m.group(1)))
    return "PIT-%03d" % (mx + 1)


# =====================================================================  渲染
def render_markdown(data, md_path, logger=None):
    lessons = sorted(data.get("lessons", []),
                     key=lambda x: (-int(x.get("hit_count", 1)), str(x.get("id", ""))))
    lines = [
        "# 交通课设实机排雷经验库（自学习动态更新）",
        "",
        "> 更新时间：%s | 已沉淀高价值经验：**%d 条**（按复用命中次数自动排序）"
        % (datetime.now().strftime("%Y-%m-%d %H:%M"), len(lessons)),
        "> 生成方式：`python core/self_learning_core.py --db knowledge/known_pitfalls.json render --md-out knowledge/KNOWN_PITFALLS.md`",
        "> 不要手工编辑本文件，改 JSON 后重新 render，否则下次 record 会覆盖。",
        "",
    ]
    for ls in lessons:
        lines.append("## [%s] %s — %s（已复用 %s 次）" % (
            ls["id"], ls["software"], ls["title"], ls.get("hit_count", 1)))
        lines.append("- **异常现象**：%s" % ls["symptom"])
        lines.append("- **排查思路产生过程**：%s" % ls["reasoning_process"])
        lines.append("- **根源定位**：%s" % ls["root_cause"])
        lines.append("- **已验证标准解法**：%s" % ls["verified_fix"])
        lines.append("")
    md_path = os.path.abspath(md_path)
    os.makedirs(os.path.dirname(md_path) or ".", exist_ok=True)
    tmp = md_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.replace(tmp, md_path)
    if logger:
        logger.info("rendered knowledge markdown", extra={"path": md_path, "lessons": len(lessons)})
    return {"ok": True, "path": md_path, "lessons": len(lessons)}


# =====================================================================  业务 API
def recall(db_path, software, tag=None, keyword=None, limit=None, logger=None):
    """
    任务前召回。匹配规则（不区分大小写）：
      software: 完全匹配或包含；"all"/"*" 返回全部
      tag     : 命中 title/symptom/root_cause/verified_fix 任一处
      keyword : 同上，多个关键词用空格分隔，全部命中才返回（AND 语义）
    返回按 hit_count 降序的 lesson 列表。
    """
    data = load_db(db_path, logger=logger)
    sw = str(software or "").strip().lower()
    lessons = data.get("lessons", [])

    if sw in ("all", "*", ""):
        out = list(lessons)
    else:
        out = [l for l in lessons if sw in str(l.get("software", "")).lower()]

    if tag:
        t = str(tag).lower()
        blob = lambda l: " ".join(str(l.get(k, "")) for k in
                                   ("title", "symptom", "root_cause", "verified_fix",
                                    "reasoning_process")).lower()
        out = [l for l in out if t in blob(l)]

    if keyword:
        kws = [k.lower() for k in str(keyword).split() if k.strip()]
        for k in kws:
            out = [l for l in out if k in " ".join(str(v) for v in l.values()).lower()]

    out.sort(key=lambda x: (-int(x.get("hit_count", 1)), str(x.get("id", ""))))
    if limit:
        out = out[:int(limit)]
    return out


def record(db_path, software, title, symptom, reasoning, root_cause, fix,
           md_out=None, force=False, logger=None):
    """沉淀一条新经验。同一 (software,title) 重复录入默认拒绝。"""
    fields = {
        "software": software, "title": title, "symptom": symptom,
        "reasoning_process": reasoning, "root_cause": root_cause, "verified_fix": fix,
    }
    empty = [k for k, v in fields.items() if not str(v or "").strip()]
    if empty:
        raise AtsvKnowledgeError("录入字段不得为空", empty=empty)
    too_long = [k for k, v in fields.items() if len(str(v)) > MAX_FIELD_LEN]
    if too_long:
        raise AtsvKnowledgeError("录入字段过长（上限 %d 字符）" % MAX_FIELD_LEN, fields=too_long)
    if len(str(title)) > MAX_TITLE_LEN:
        raise AtsvKnowledgeError("标题过长（上限 %d 字符）" % MAX_TITLE_LEN, length=len(str(title)))

    data = load_db(db_path, logger=logger)
    key = (str(software).strip().lower(), str(title).strip().lower())
    for l in data.get("lessons", []):
        if (str(l.get("software", "")).strip().lower(),
                str(l.get("title", "")).strip().lower()) == key:
            if not force:
                raise AtsvKnowledgeError(
                    "同一软件下已存在同题条目，请改用 hit 累加，或换标题 / 加 --force",
                    existing=l["id"], software=software, title=title)
            if logger:
                logger.warning("duplicate lesson forcibly recorded", extra={"existing": l["id"]})

    new_id = _next_id(data.get("lessons", []))
    lesson = {
        "id": new_id,
        "software": str(software).strip(),
        "title": str(title).strip(),
        "symptom": str(symptom).strip(),
        "reasoning_process": str(reasoning).strip(),
        "root_cause": str(root_cause).strip(),
        "verified_fix": str(fix).strip(),
        "hit_count": 1,
        "created_at": datetime.now().strftime("%Y-%m-%d"),
        "updated_at": datetime.now().strftime("%Y-%m-%d"),
    }
    data.setdefault("lessons", []).append(lesson)
    data["version"] = DB_VERSION
    save_db(db_path, data)
    if md_out:
        render_markdown(data, md_out, logger=logger)
    if logger:
        logger.info("recorded lesson", extra={"id": new_id, "title": lesson["title"]})
    return lesson


def hit(db_path, lesson_id, md_out=None, logger=None):
    """某条经验成功避免了问题 → hit_count+1。"""
    data = load_db(db_path, logger=logger)
    for l in data.get("lessons", []):
        if l.get("id") == lesson_id:
            l["hit_count"] = int(l.get("hit_count", 1)) + 1
            l["updated_at"] = datetime.now().strftime("%Y-%m-%d")
            save_db(db_path, data)
            if md_out:
                render_markdown(data, md_out, logger=logger)
            return {"ok": True, "id": lesson_id, "hit_count": l["hit_count"]}
    raise AtsvKnowledgeError("lesson id 不存在", lesson_id=lesson_id)


def print_recall(lessons, software, as_json=False):
    if as_json:
        print(json.dumps({"software": software,
                          "count": len(lessons),
                          "lessons": [{"id": l["id"], "software": l["software"],
                                       "title": l["title"], "hit_count": l.get("hit_count", 1),
                                       "verified_fix": l["verified_fix"]} for l in lessons]},
                         ensure_ascii=False, indent=2))
        return
    print("=== Pre-Flight Pitfall Recall for [%s] (%d rules) ===" % (software, len(lessons)))
    if not lessons:
        print("   (no matching lesson — 这是新场景，跑完请务必 record 沉淀)")
        return
    for l in lessons:
        print("[%s] (hits=%s) %s" % (l["id"], l.get("hit_count", 1), l["title"]))
        print("   Fix: %s" % l["verified_fix"])


# =====================================================================  CLI
def main(argv=None):
    parser = argparse.ArgumentParser(description="Self-learning pitfall recall & recording engine.")
    parser.add_argument("--db", required=True, help="Path to knowledge/known_pitfalls.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("recall", help="Recall pitfalls for a software before running")
    p_rec.add_argument("--software", required=True,
                       help="e.g., ArcGIS, TransCAD, VISSIM, Synchro, DOCX, Capture, All")
    p_rec.add_argument("--tag", default=None, help="keyword filter inside lessons")
    p_rec.add_argument("--keyword", default=None, help="space separated AND keywords")
    p_rec.add_argument("--limit", type=int, default=None)
    p_rec.add_argument("--json", action="store_true", help="machine readable output")

    p_add = sub.add_parser("record", help="Record a newly discovered pitfall and verified fix")
    p_add.add_argument("--software", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--symptom", required=True)
    p_add.add_argument("--reasoning", required=True)
    p_add.add_argument("--root-cause", required=True)
    p_add.add_argument("--fix", required=True)
    p_add.add_argument("--md-out", default="")
    p_add.add_argument("--force", action="store_true", help="allow duplicate title")

    p_hit = sub.add_parser("hit", help="Increment hit_count for a reused lesson ID")
    p_hit.add_argument("--id", required=True)
    p_hit.add_argument("--md-out", default="")

    p_ren = sub.add_parser("render", help="Render KNOWN_PITFALLS.md from JSON")
    p_ren.add_argument("--md-out", required=True)

    args = parser.parse_args(argv)

    try:
        if args.cmd == "recall":
            lessons = recall(args.db, args.software, tag=args.tag,
                             keyword=args.keyword, limit=args.limit)
            print_recall(lessons, args.software, as_json=args.json)
            return 0 if lessons else 1

        if args.cmd == "record":
            lesson = record(args.db, args.software, args.title, args.symptom,
                            args.reasoning, args.root_cause, args.fix,
                            md_out=args.md_out or None, force=args.force)
            print("[OK] Recorded new lesson %s: %s" % (lesson["id"], lesson["title"]))
            return 0

        if args.cmd == "hit":
            r = hit(args.db, args.id, md_out=args.md_out or None)
            print("[OK] Incremented %s -> hit_count=%d" % (r["id"], r["hit_count"]))
            return 0

        if args.cmd == "render":
            r = render_markdown(load_db(args.db), args.md_out)
            print("[OK] Rendered Markdown knowledge base (%d lessons) -> %s"
                  % (r["lessons"], r["path"]))
            return 0

        parser.error("unknown command")
        return 2
    except AtsvKnowledgeCorruptError as exc:   # 必须先于父类捕获，保证退出码可区分
        print("[FAIL] %s" % exc, file=sys.stderr)
        return 4
    except AtsvKnowledgeError as exc:
        print("[FAIL] %s" % exc, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
