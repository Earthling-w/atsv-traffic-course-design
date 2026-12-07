# -*- coding: utf-8 -*-
"""
auto_calibrator.py — Zero-Human Self-Calibrator for ANY Monitor, DPI, and Window Size (v3.1).

Supports optional `--dock-mode` CLI override (preserve | left_half | right_half | maximized | custom_ratio)
so TRAE can calibrate any target window geometry in one command.
"""
import argparse
import json
import os
import subprocess
import time
from typing import Any, Dict, Optional

from src.core import win32_core
from src.core.adaptive_locator import AdaptiveLocator, make_window_signature


def calibrate_synchro_ui(
    config_path: str,
    atlas_path: str,
    dock_mode_override: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    dpi_mode = win32_core.enable_dpi_awareness()
    work_area = win32_core.get_work_area()
    cache_path = cfg["locator_policy"]["cache_file"]
    dock_mode = dock_mode_override or cfg["window_policy"].get("dock_mode", "preserve")
    custom_ratio = cfg["window_policy"].get("custom_ratio")

    locator = AdaptiveLocator(
        atlas_path=atlas_path,
        cache_path=cache_path,
        tesseract_exe=cfg.get("tesseract_exe", ""),
        upscale=cfg["locator_policy"].get("ocr_upscale_factor", 3),
        psm=cfg["locator_policy"].get("ocr_psm", 6),
    )

    if dry_run or not win32_core.IS_WINDOWS:
        target = win32_core.compute_dock_rect(work_area, dock_mode=dock_mode, custom_ratio=custom_ratio)
        if target is not None:
            sim_rect = (target[0], target[1], target[0] + target[2], target[1] + target[3])
        else:
            sim_rect = (0, 0, work_area[2] - work_area[0], work_area[3] - work_area[1])
        sig = make_window_signature(sim_rect, 1.0)
        return {
            "status": "dry_run_ok",
            "dpi_mode": dpi_mode,
            "dock_mode": dock_mode,
            "work_area": work_area,
            "window_signature": sig,
            "tesseract_available": bool(locator.tesseract_exe),
            "calibrated_targets": 0,
        }

    wins = win32_core.find_windows(class_substr="TfrmSynchroMain")
    if not wins:
        exe = cfg.get("synchro_exe", "")
        if exe and os.path.isfile(exe):
            subprocess.Popen([exe])
            deadline = time.time() + 25.0
            while time.time() < deadline:
                wins = win32_core.find_windows(class_substr="TfrmSynchroMain")
                if wins:
                    break
                time.sleep(0.8)
    if not wins:
        return {"status": "error", "message": "Synchro 11 window (TfrmSynchroMain) not found."}

    hwnd = int(wins[0]["hwnd"])
    client_rect = win32_core.focus_window(hwnd, dock_mode=dock_mode, custom_ratio=custom_ratio)
    dpi_scale = win32_core.get_dpi_scale(hwnd)
    sig = make_window_signature(client_rect, dpi_scale)

    results = {}  # type: Dict[str, Any]
    for tab_name in locator.atlas.get("synchro_ribbon_tabs", {}):
        loc = locator.locate(hwnd, "synchro_ribbon_tabs", tab_name, allow_ocr=True, force_refresh=True)
        results["tab:" + tab_name] = loc

    visited_tabs = set()
    for act_name, act_spec in locator.atlas.get("synchro_ribbon_actions", {}).items():
        tab = act_spec.get("tab")
        if tab and tab not in visited_tabs:
            locator.click_target(hwnd, "synchro_ribbon_tabs", tab, settle=0.4)
            visited_tabs.add(tab)
        loc = locator.locate(hwnd, "synchro_ribbon_actions", act_name, allow_ocr=True, force_refresh=True)
        results["action:" + act_name] = loc

    locator.save_cache()
    ocr_hits = sum(1 for v in results.values() if v.get("tier") == "ocr_dynamic")
    return {
        "status": "calibrated",
        "dpi_mode": dpi_mode,
        "dock_mode": dock_mode,
        "dpi_scale": dpi_scale,
        "client_rect": client_rect,
        "window_signature": sig,
        "total_targets": len(results),
        "ocr_hits": ocr_hits,
        "cache_file": cache_path,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-human Synchro 11 UI self-calibrator (v3.1)")
    parser.add_argument("--config", default="config/default_platform_config.json")
    parser.add_argument("--atlas", default="config/ui_atlas_normalized.json")
    parser.add_argument(
        "--dock-mode",
        default=None,
        choices=["preserve", "left_half", "right_half", "maximized", "custom_ratio"],
        help="Optional window dock mode override during calibration",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    report = calibrate_synchro_ui(
        args.config,
        args.atlas,
        dock_mode_override=args.dock_mode,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
