# -*- coding: utf-8 -*-
"""ATSV x Gemini Dual-Channel Submitter (Q7/Q8/Q11/Q12 rulings locked)."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from bridge.gemini_api_client import ask_gemini_rest
from bridge.gemini_exit_codes import (
    EXIT_CODE_NAMES,
    EXIT_INPUT,
    EXIT_NET,
    EXIT_OK,
    EXIT_QUOTA,
    EXIT_SEND_OR_AUTH,
    EXIT_TRUNCATED,
    classify_reply,
)

# Q8 ruling: strict model-scoped copy-anchor (NO depth<=2 relaxation)
RESPONSE_SELECTORS = [
    ("message-content", "message-content"),
    ("model-response", "model-response"),
    ("response-container", "response-container"),
    ("testid-model", "[data-test-id='model-response'], [data-message-author-role='model']"),
    ("article", "main article"),
    ("copy-anchor-strict-model", "__COPY_ANCHOR__"),
]

RESPONSE_PROBE_JS = r"""(sels) => {
  const visible = el => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length));
  const isComposer = el => !!(el && el.querySelector && el.querySelector('[contenteditable="true"], textarea'));
  const hasUserTurn = el => !!(el && el.querySelector && el.querySelector("[data-message-author-role='user'], user-query"));

  for (const pair of sels) {
    const name = pair[0], sel = pair[1];
    let nodes = [];
    if (sel === '__COPY_ANCHOR__') {
      const btns = Array.from(document.querySelectorAll(
        "button[aria-label*='复制'], button[aria-label*='Copy']"
      )).filter(visible);
      if (btns.length > 0) {
        const lastBtn = btns[btns.length - 1];
        let p = lastBtn.parentElement;
        for (let depth = 0; depth < 6 && p; depth++) {
          const isModelScoped = p.matches("[data-message-author-role='model'], [aria-live], model-response, message-content")
            || !!p.querySelector("[data-message-author-role='model'], message-content, [aria-live]");
          if (!isComposer(p) && !hasUserTurn(p) && isModelScoped && (p.innerText || '').trim().length > 0) {
            nodes.push(p);
            break;
          }
          p = p.parentElement;
        }
      }
    } else {
      try {
        nodes = Array.from(document.querySelectorAll(sel)).filter(el => visible(el) && !isComposer(el) && !hasUserTurn(el));
      } catch (e) { continue; }
    }
    if (!nodes.length) continue;
    const last = nodes[nodes.length - 1];
    const text = (last.innerText || '').trim();
    if (!text) continue;
    return {strategy: name, count: nodes.length, text: text, html: (last.innerHTML || '').slice(0, 200000)};
  }
  return {strategy: null, count: 0, text: '', html: ''};
}"""

SEND_SELECTORS = [
    "button[aria-label*='发送']",
    "button[aria-label*='Send']",
    "button.send-button",
    "button[aria-label*='提交']",
]

BUSY_SELECTORS = [
    "button[aria-label*='停止']",
    "button[aria-label*='Stop']",
    "[aria-busy='true']",
    "mat-progress-bar",
    "progress",
]

QUOTA_BANNER_SELECTORS = [
    "[role='alert']",
    "[role='dialog']",
    ".mat-mdc-snack-bar-container",
    "[class*='toast']",
    "[class*='banner']",
    "[class*='quota']",
    "[class*='limit']",
]
QUOTA_KEYWORDS = ("达到上限", "已达上限", "请登录", "sign in to continue", "rate limit", "too many requests", "limit reached")

# Q7 & Q12 rulings
IDLE_STALL_FAST_FAIL_SEC = 60
SAFE_CHUNK_MAX_CHARS = 18000
MINIMAL_LIVE_VERIFY_PROMPT = "请仅回复以下两行用于接口探活：\nSTATUS: OK\nECHO: ATSV_V1_00"


def split_markdown_safely(text: str, max_chars: int = SAFE_CHUNK_MAX_CHARS) -> List[str]:
    """Q12 ruling: split long Markdown documents by '## ' headings into <=18k safe chunks."""
    if len(text) <= max_chars:
        return [text]
    sections = text.split("\n## ")
    chunks: List[str] = []
    cur = sections[0]
    for sec in sections[1:]:
        piece = "\n## " + sec
        if len(cur) + len(piece) <= max_chars:
            cur += piece
        else:
            if cur.strip():
                chunks.append(cur.strip())
            # If single section still exceeds max_chars, slice cleanly by lines
            if len(piece) > max_chars:
                buf = ""
                for ln in piece.splitlines(True):
                    if len(buf) + len(ln) > max_chars and buf:
                        chunks.append(buf.strip())
                        buf = ln
                    else:
                        buf += ln
                cur = buf
            else:
                cur = piece
    if cur.strip():
        chunks.append(cur.strip())
    total = len(chunks)
    return ["[Part %d/%d]\n%s" % (i + 1, total, c) for i, c in enumerate(chunks)]


def any_visible(page: Any, selectors: List[str]) -> bool:
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                return True
        except Exception:
            continue
    return False


def page_quota_hit(page: Any, network_429_seen: bool = False) -> Optional[str]:
    if network_429_seen:
        return "http_429_network_response"
    for sel in QUOTA_BANNER_SELECTORS:
        try:
            loc = page.locator(sel)
            for i in range(min(loc.count(), 5)):
                if loc.nth(i).is_visible():
                    txt = loc.nth(i).inner_text().lower()
                    for kw in QUOTA_KEYWORDS:
                        if kw in txt:
                            return kw
        except Exception:
            continue
    return None


def probe_response(page: Any) -> Dict[str, Any]:
    try:
        data = page.evaluate(RESPONSE_PROBE_JS, RESPONSE_SELECTORS)
    except Exception:
        data = {"strategy": None, "count": 0, "text": "", "html": ""}
    data["busy"] = any_visible(page, BUSY_SELECTORS)
    return data


def clean_stale_state_files(target_dir: Path, max_age_hours: float = 24.0) -> int:
    d = Path(target_dir)
    if not d.exists():
        return 0
    cutoff = time.time() - max_age_hours * 3600.0
    removed = 0
    for pattern in ("state_*.json", "partial_*.txt", "*.tmp"):
        for p in d.glob(pattern):
            try:
                if p.stat().st_mtime <= cutoff:
                    p.unlink()
                    removed += 1
            except Exception:
                pass
    return removed


def run_web_fallback(
    text: str,
    out_path: Path,
    resume: bool = False,
    storage_state: Optional[Path] = None,
    generate_timeout_sec: int = 300,
    run_id: Optional[str] = None,
) -> int:
    from playwright.sync_api import sync_playwright  # type: ignore

    rid = run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(out_path)
    out_dir = out_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    clean_stale_state_files(out_dir, max_age_hours=24.0)

    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    browser = ctx = page = None
    net_429 = {"hit": False}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome",
                headless=False,
                args=["--new-window", "--no-first-run", "--no-default-browser-check"],
            )
            ctx_kwargs: Dict[str, Any] = {"viewport": {"width": 1280, "height": 900}, "locale": "zh-CN"}
            if storage_state and Path(storage_state).exists():
                ctx_kwargs["storage_state"] = str(storage_state)
            ctx = browser.new_context(**ctx_kwargs)
            page = ctx.new_page()
            page.on("response", lambda resp: net_429.__setitem__("hit", True) if resp.status == 429 else None)

            page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=45000)
            editor = page.locator("div[contenteditable='true']").first
            editor.wait_for(state="visible", timeout=20000)
            if page_quota_hit(page, net_429["hit"]):
                return EXIT_QUOTA

            before = probe_response(page)["count"]
            editor.click()
            page.keyboard.insert_text(text)
            page.wait_for_timeout(1500)
            if len(editor.inner_text()) < int(0.98 * len(text)):
                return EXIT_INPUT

            clicked = False
            for sel in SEND_SELECTORS:
                btn = page.locator(sel)
                if btn.count() > 0 and btn.first.is_enabled():
                    btn.first.click()
                    clicked = True
                    break
            if not clicked:
                page.keyboard.press("Enter")

            deadline = time.time() + generate_timeout_sec
            last_len, stable = -1, 0
            last_activity = time.time()
            while time.time() < deadline:
                page.wait_for_timeout(2000)
                if page_quota_hit(page, net_429["hit"]):
                    return EXIT_QUOTA
                probe = probe_response(page)
                if probe["busy"] or (probe["count"] > before and len(probe["text"]) != last_len):
                    last_activity = time.time()
                # Q7 ruling: 60s idle stall fast-fail when no response & not busy
                if probe["count"] <= before and not probe["busy"] and (time.time() - last_activity) >= IDLE_STALL_FAST_FAIL_SEC:
                    return EXIT_QUOTA
                if probe["count"] <= before or not probe["text"]:
                    continue
                if probe["busy"]:
                    stable, last_len = 0, len(probe["text"])
                    continue
                if len(probe["text"]) == last_len:
                    stable += 1
                    if stable >= 2:
                        break
                else:
                    stable, last_len = 0, len(probe["text"])

            final_probe = probe_response(page)
            verdict = classify_reply(final_probe["text"], still_busy=bool(final_probe["busy"]), strict_truncation_exit=True)
            meta = {
                "channel": "web",
                "run_id": rid,
                "doc_sha256": sha,
                "dom_strategy": final_probe["strategy"],
                "verdict": verdict["verdict"],
                "exit_code": verdict["exit_code"],
                "url": page.url,
            }
            out_path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
            if verdict["exit_code"] in (EXIT_OK, EXIT_TRUNCATED):
                out_path.write_text(final_probe["text"], encoding="utf-8")
            return int(verdict["exit_code"])
    except Exception:
        return EXIT_NET
    finally:
        for obj in (ctx, browser):
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass


def self_check() -> Dict[str, Any]:
    return {
        "python_version": sys.version.split()[0],
        "gemini_api_key_set": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "resume_default": False,
        "safe_chunk_max_chars": SAFE_CHUNK_MAX_CHARS,
        "idle_stall_fast_fail_sec": IDLE_STALL_FAST_FAIL_SEC,
        "exit_codes": EXIT_CODE_NAMES,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="ATSV x Gemini Submitter v1.00")
    parser.add_argument("doc", nargs="?")
    parser.add_argument("out", nargs="?")
    parser.add_argument("--channel", choices=["auto", "rest", "web"], default="auto")
    parser.add_argument("--model", default="gemini-2.5-flash")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--verify-live-minimal", action="store_true", help="Single 1-shot 60-char live probe (Q12)")
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args(argv)

    if args.self_check:
        print(json.dumps(self_check(), indent=2, ensure_ascii=False))
        return EXIT_OK
    if args.verify_live_minimal:
        out_p = Path(args.out) if args.out else (KIT_ROOT / "sandbox_tests" / "live_minimal_reply.txt")
        return run_web_fallback(MINIMAL_LIVE_VERIFY_PROMPT, out_p, resume=False, generate_timeout_sec=90)
    if not args.doc or not args.out:
        parser.error("Provide <doc> <out> or --self-check / --verify-live-minimal")
    text = Path(args.doc).read_text(encoding="utf-8-sig")
    has_key = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    if args.channel == "rest" or (args.channel == "auto" and has_key):
        code, meta = ask_gemini_rest(text, Path(args.out), model=args.model)
        print(json.dumps(meta, ensure_ascii=False))
        return code
    return run_web_fallback(text, Path(args.out), resume=args.resume)


if __name__ == "__main__":
    sys.exit(main())
