# -*- coding: utf-8 -*-
"""
probe_vissim_windows.py — 只读探测 VISSIM 相关顶层窗口的进程名与 Win32 类名。

用于首次实机标定 adapters/vissim_reference/config/vissim_platform_config.json：
  - main_window_class
  - aux_window_policy.target_classes

用法：
  python scripts/probe_vissim_windows.py
  python scripts/probe_vissim_windows.py --json data/from_synchro/window_probe.json
"""
import argparse
import json
import os
import sys

KIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "universal-desktop-automation")
if KIT not in sys.path:
    sys.path.insert(0, KIT)

from core import win32_core  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default="")
    args = parser.parse_args()

    wins = win32_core.find_windows(visible_only=True)
    cands = [w for w in wins
             if "vissim" in str(w.get("process_name", "")).lower()
             or "vissim" in str(w.get("title", "")).lower()
             or "viswalk" in str(w.get("process_name", "")).lower()]
    rows = []
    for w in sorted(cands, key=lambda x: (x["rect"][2] - x["rect"][0]) * (x["rect"][3] - x["rect"][1]), reverse=True):
        rows.append({
            "hwnd": w["hwnd"],
            "process_name": w.get("process_name", ""),
            "class": w.get("class", ""),
            "title": w.get("title", ""),
            "rect": list(w.get("rect", (0, 0, 0, 0))),
        })
    print(json.dumps({"is_windows": win32_core.IS_WINDOWS, "candidate_count": len(rows), "candidates": rows},
                     indent=2, ensure_ascii=False))
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"candidate_count": len(rows), "candidates": rows}, f, indent=2, ensure_ascii=False)
    if not rows:
        print("\n未发现 VISSIM 窗口：请先启动 VISSIM 并保持主窗口可见，再重新运行本脚本。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
