#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.30 Strict Desktop Window Isolation, Per-Monitor DPI v2 & 3-Tier Locator Contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


PROCESS_WHITELIST = ("ArcMap.exe", "tcw.exe", "Synchro11.exe", "Vissim260.exe")


class WindowIsolationError(PermissionError):
    """Raised whenever an automation call attempts to touch a non-whitelisted desktop window."""


@dataclass
class WindowIdentity:
    hwnd: int
    pid: int
    process_name: str
    title: str
    dpi: int = 96


def assert_whitelisted_window(win: WindowIdentity) -> None:
    """Hard gate: never move, resize, or send input to non-whitelisted processes (no title-only match)."""
    if win.process_name not in PROCESS_WHITELIST:
        raise WindowIsolationError(
            "Blocked UI action on non-whitelisted process '{}' (allowed: {})".format(
                win.process_name, ", ".join(PROCESS_WHITELIST)
            )
        )


def scale_logical_to_physical(x: int, y: int, dpi: int) -> Tuple[int, int]:
    """Per-Monitor DPI v2 logical-to-physical coordinate scaling."""
    factor = float(dpi) / 96.0
    return (int(round(x * factor)), int(round(y * factor)))


def resolve_locator_3tier(
    uia_match: Optional[Tuple[int, int]],
    hwnd_match: Optional[Tuple[int, int]],
    ocr_match: Optional[Tuple[int, int]],
    dpi: int = 96,
) -> Dict[str, Any]:
    """3-tier adaptive locator: L1 UIA -> L2 HWND -> L3 OCR with DPI normalization."""
    if uia_match is not None:
        px, py = scale_logical_to_physical(uia_match[0], uia_match[1], dpi)
        return {"ok": True, "tier": "L1_UIA", "physical_xy": (px, py)}
    if hwnd_match is not None:
        px, py = scale_logical_to_physical(hwnd_match[0], hwnd_match[1], dpi)
        return {"ok": True, "tier": "L2_HWND", "physical_xy": (px, py)}
    if ocr_match is not None:
        px, py = scale_logical_to_physical(ocr_match[0], ocr_match[1], dpi)
        return {"ok": True, "tier": "L3_OCR", "physical_xy": (px, py)}
    return {"ok": False, "tier": "NONE", "physical_xy": None}


def build_isolated_browser_args(browser_exe: str, url: str) -> List[str]:
    """Enforce brand-new isolated browser window (--new-window); never reuse user's existing window."""
    return [browser_exe, "--new-window", url]
