# -*- coding: utf-8 -*-
"""探测 Gemini 网页在独立 Playwright 配置下是否可无登录直接提问。"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROFILE = Path(__file__).resolve().parent / "pw_profile"
PROFILE.mkdir(parents=True, exist_ok=True)

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE), headless=False, channel="chrome",
        args=["--no-first-run", "--no-default-browser-check"],
        viewport={"width": 1280, "height": 900},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(6000)
    print("URL:", page.url)
    print("TITLE:", page.title())
    body = page.inner_text("body")[:1200]
    print("BODY_HEAD:")
    print(body)
    editable = page.query_selector("div[contenteditable='true'], textarea")
    print("EDITABLE_FOUND:", bool(editable))
    page.screenshot(path=str(Path(__file__).resolve().parent / "gemini_probe.png"))
    ctx.close()
