# -*- coding: utf-8 -*-
"""
window_docker.py — Universal Left-Half / Adaptive Window-Family Docker for Synchro 11, SimTraffic 11 & 3D Viewer (v3.3).

Filters out 0x0 TApplication wrapper windows and modal dialogs (#32770, TfrmReportSetup, TRecordMult, etc.),
picks real top-level application frames (TfrmSynchroMain, TST7FrameWnd, 3D Viewer), and docks them adaptively
to the current monitor's usable work area (e.g. (0,0,1280,1392) on 2560x1440).

CLI:
  python -m src.core.window_docker --watch 3
  python -m src.core.window_docker --dock-mode left_half --watch 1.5
"""
import argparse
import json
import time
from typing import Any, Dict, List, Optional, Tuple

from src.core import win32_core

DEFAULT_EXCLUDE_CLASSES = {
    "#32770",
    "TApplication",
    "TfrmSplash",
    "TfrmReportSetup",
    "TfrmSimReportSetup",
    "TRecordMult",
    "TMessageForm",
}
DEFAULT_TARGET_CLASSES = ("TfrmSynchroMain", "TST7FrameWnd", "Tfrm3DViewer")
DEFAULT_TARGET_KEYWORDS = ("Synchro", "SimTraffic", "3D Viewer")


DEFAULT_ALLOWED_PROCESSES = {
    "synchro11.exe",
    "simtraffic11.exe",
    "3dviewer11.exe",
    "synchro.exe",
    "simtraffic.exe",
}


def is_dockable_candidate(
    win_info: Dict[str, Any],
    target_classes: Tuple[str, ...] = DEFAULT_TARGET_CLASSES,
    target_keywords: Tuple[str, ...] = DEFAULT_TARGET_KEYWORDS,
    exclude_classes: Optional[set] = None,
    min_area_px: int = 40000,
    allowed_processes: Optional[set] = None,
) -> bool:
    """
    STRICT process-whitelisted filter: NEVER moves TRAE, Chrome, Edge, Explorer, Word, or any non-Synchro app,
    even if their window title contains 'Synchro' or 'SimTraffic'.
    """
    excl = exclude_classes if exclude_classes is not None else DEFAULT_EXCLUDE_CLASSES
    allowed = allowed_processes if allowed_processes is not None else DEFAULT_ALLOWED_PROCESSES
    cls = str(win_info.get("class", ""))
    title = str(win_info.get("title", ""))
    proc = str(win_info.get("process_name", "")).strip().lower()
    if cls in excl:
        return False
    # Strict process whitelist: if process_name is present, it MUST be in allowed_processes;
    # if omitted (legacy caller), only exact Synchro/SimTraffic Win32 class names are allowed (never title-only!).
    if proc:
        if proc not in allowed:
            return False
    else:
        if not any(tc.lower() in cls.lower() for tc in target_classes):
            return False
    l, t, r, b = win_info.get("rect", (0, 0, 0, 0))
    w = max(0, int(r) - int(l))
    h = max(0, int(b) - int(t))
    if w * h < int(min_area_px):
        return False
    cls_match = any(tc.lower() in cls.lower() for tc in target_classes)
    title_match = any(kw.lower() in title.lower() for kw in target_keywords)
    return cls_match or title_match


def dock_window(
    hwnd: int,
    dock_mode: str = "left_half",
    custom_ratio: Optional[List[float]] = None,
) -> Dict[str, Any]:
    """Dock a single real window handle adaptively to the current monitor work area."""
    win32_core.enable_dpi_awareness()
    client_rect = win32_core.focus_window(hwnd, dock_mode=dock_mode, custom_ratio=custom_ratio)
    outer_rect = win32_core.get_window_rect(hwnd)
    return {
        "hwnd": int(hwnd),
        "dock_mode": dock_mode,
        "rect": outer_rect,
        "client_rect": client_rect,
    }


def dock_window_family(
    dock_mode: str = "left_half",
    watch_seconds: float = 1.5,
    config_path: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Scan and dock all matching Synchro / SimTraffic / 3D Viewer frames over watch_seconds.
    Safely ignores 0x0 TApplication wrappers and #32770 / TRecordMult modal dialogs.
    """
    win32_core.enable_dpi_awareness()
    target_classes = DEFAULT_TARGET_CLASSES
    target_keywords = DEFAULT_TARGET_KEYWORDS
    exclude_classes = set(DEFAULT_EXCLUDE_CLASSES)
    min_area = 40000
    custom_ratio = None

    if config_path:
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            aux = cfg.get("aux_window_policy", {})
            if aux.get("target_classes"):
                target_classes = tuple(aux["target_classes"])
            if aux.get("target_title_keywords"):
                target_keywords = tuple(aux["target_title_keywords"])
            if aux.get("exclude_classes"):
                exclude_classes = set(aux["exclude_classes"])
            min_area = int(aux.get("min_area_px", 40000))
            custom_ratio = cfg.get("window_policy", {}).get("custom_ratio")
        except Exception:
            pass

    if dry_run or not win32_core.IS_WINDOWS:
        wa = win32_core.get_work_area()
        rect = win32_core.compute_dock_rect(wa, dock_mode=dock_mode, custom_ratio=custom_ratio)
        return {
            "ok": True,
            "dry_run": True,
            "dock_mode": dock_mode,
            "count": 1,
            "docked": [{"hwnd": 9001, "class": "TST7FrameWnd", "rect": rect, "client_rect": rect}],
        }

    docked_map = {}  # type: Dict[int, Dict[str, Any]]
    deadline = time.time() + max(0.2, float(watch_seconds))
    while True:
        all_wins = win32_core.find_windows(visible_only=True)
        cands = [
            w for w in all_wins
            if is_dockable_candidate(w, target_classes, target_keywords, exclude_classes, min_area)
        ]
        # Prefer largest area first
        cands.sort(key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]), reverse=True)
        for w in cands:
            hwnd = int(w["hwnd"])
            res = dock_window(hwnd, dock_mode=dock_mode, custom_ratio=custom_ratio)
            res["class"] = w["class"]
            res["title"] = w["title"]
            docked_map[hwnd] = res
        if time.time() >= deadline:
            break
        time.sleep(0.35)

    return {
        "ok": len(docked_map) >= 1,
        "dock_mode": dock_mode,
        "count": len(docked_map),
        "docked": list(docked_map.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Dock Synchro 11 / SimTraffic 11 / 3D Viewer window family")
    parser.add_argument("--dock-mode", default="left_half", choices=["left_half", "right_half", "maximized", "preserve", "custom_ratio"])
    parser.add_argument("--watch", type=float, default=3.0, help="Watch duration in seconds")
    parser.add_argument("--config", default="config/default_platform_config.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    out = dock_window_family(
        dock_mode=args.dock_mode,
        watch_seconds=args.watch,
        config_path=args.config,
        dry_run=args.dry_run,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
