# -*- coding: utf-8 -*-
"""
browser_helper.py — Isolated New-Window Browser Launcher (v3.4.2).

Hard user rule: Whenever a browser is needed (for HTML reports, Synchro offline HTML help, or URLs),
ALWAYS launch a brand-new browser window (`--new-window` / `-new-window`), NEVER hijack or reuse
the user's existing browser window (forbids `os.startfile` / default `webbrowser.open`).
"""
import os
import shutil
import subprocess
from typing import Any, Dict, List, Optional
from urllib.parse import quote

BROWSER_CANDIDATES = [
    ("msedge", "--new-window", [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]),
    ("chrome", "--new-window", [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]),
    ("firefox", "-new-window", [
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
        r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
    ]),
]


def normalize_target_uri(url_or_path: str) -> str:
    s = str(url_or_path).strip()
    if s.startswith(("http://", "https://", "file://")):
        return s
    abs_p = os.path.abspath(s).replace("\\", "/")
    if not abs_p.startswith("/"):
        abs_p = "/" + abs_p
    return "file://" + quote(abs_p, safe="/:")


def resolve_browser_binary(preferred: Optional[List[str]] = None) -> Optional[Dict[str, str]]:
    order = preferred or ["msedge", "chrome", "firefox"]
    by_name = {name: (flag, paths) for name, flag, paths in BROWSER_CANDIDATES}
    for name in order:
        if name not in by_name:
            continue
        flag, paths = by_name[name]
        which_hit = shutil.which(name)
        if which_hit:
            return {"name": name, "exe": which_hit, "flag": flag}
        for p in paths:
            if os.path.isfile(p):
                return {"name": name, "exe": p, "flag": flag}
    return None


def build_new_window_command(url_or_path: str, browser_info: Dict[str, str]) -> List[str]:
    uri = normalize_target_uri(url_or_path)
    return [browser_info["exe"], browser_info["flag"], uri]


def open_in_new_browser_window(
    url_or_path: str,
    preferred: Optional[List[str]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Always open url_or_path in a BRAND-NEW browser window without touching existing browser windows."""
    uri = normalize_target_uri(url_or_path)
    if dry_run:
        fake = {"name": "msedge", "exe": "msedge.exe", "flag": "--new-window"}
        cmd = build_new_window_command(uri, fake)
        return {"ok": True, "dry_run": True, "uri": uri, "cmd": cmd, "new_window": True}

    info = resolve_browser_binary(preferred=preferred)
    if not info:
        return {"ok": False, "error": "No supported browser (Edge/Chrome/Firefox) found for --new-window launch."}
    cmd = build_new_window_command(uri, info)
    subprocess.Popen(cmd)
    return {"ok": True, "browser": info["name"], "uri": uri, "cmd": cmd, "new_window": True}
