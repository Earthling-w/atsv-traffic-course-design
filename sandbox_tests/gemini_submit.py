# -*- coding: utf-8 -*-
"""将咨询文档全文提交到 Gemini 网页并抓取回复（独立 Playwright 配置，无登录访客模式）。"""
from __future__ import annotations

import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
DOC = ROOT.parent / "ATSV_TransCAD_宏执行挂起_技术问题咨询_20261125.md"
OUT = ROOT / "gemini_reply.txt"
PROFILE = ROOT / "pw_profile"

text = DOC.read_text(encoding="utf-8")
print("PROMPT_CHARS:", len(text))

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE), headless=False, channel="chrome",
        args=["--no-first-run", "--no-default-browser-check"],
        viewport={"width": 1280, "height": 900},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(5000)

    before = page.locator("message-content").count()
    editor = page.locator("div[contenteditable='true']").first
    editor.click()
    page.keyboard.insert_text(text)
    page.wait_for_timeout(1500)

    # 发送：优先 aria-label，其次 Enter
    sent = False
    for sel in ["button[aria-label*='发送']", "button[aria-label*='Send']",
                "button.send-button", "button[aria-label*='提交']"]:
        btn = page.locator(sel)
        if btn.count() > 0 and btn.first.is_enabled():
            btn.first.click()
            sent = True
            break
    if not sent:
        page.keyboard.press("Enter")
    print("SENT:", sent)

    deadline = time.time() + 240
    last_len = -1
    stable = 0
    while time.time() < deadline:
        page.wait_for_timeout(4000)
        cnt = page.locator("message-content").count()
        if cnt <= before:
            continue
        txt = page.locator("message-content").last.inner_text()
        if len(txt) == last_len:
            stable += 1
            if stable >= 3 and len(txt) > 200:
                break
        else:
            stable = 0
            last_len = len(txt)
    reply = page.locator("message-content").last.inner_text() if page.locator("message-content").count() > before else ""
    OUT.write_text(reply, encoding="utf-8")
    page.screenshot(path=str(ROOT / "gemini_reply.png"), full_page=False)
    print("REPLY_CHARS:", len(reply))
    print(json.dumps({"url": page.url, "title": page.title()}, ensure_ascii=False))
    ctx.close()
