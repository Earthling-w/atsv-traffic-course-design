# -*- coding: utf-8 -*-
"""
window_docker.py — 通用进程白名单窗口停靠器（与具体软件无关）。

职责：
  1. 只对“进程名白名单 + 目标窗口类名”同时命中的真实顶层窗口执行停靠；
  2. 严格排除 #32770 文件对话框、TApplication 0x0 包装窗、Splash 与消息框等模态窗口；
  3. 按当前显示器工作区自适应计算停靠矩形（left_half / right_half / maximized / preserve / custom_ratio）。

适配层通过 config 的 aux_window_policy 提供 target_classes / target_title_keywords /
exclude_classes / allowed_process_names，即可在 VISSIM、TransCAD、ArcMap 等任意软件上复用。

CLI:
  python -m core.window_docker --config config/default_platform_config.json --watch 3
"""
import argparse
import json
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from core import win32_core

# 通用默认值：不绑定任何具体软件。具体目标窗口由适配层 config 注入。
DEFAULT_EXCLUDE_CLASSES = {
    "#32770",
    "TApplication",
    "TfrmSplash",
    "TMessageForm",
}
DEFAULT_TARGET_CLASSES = ()  # type: Tuple[str, ...]
DEFAULT_TARGET_KEYWORDS = ()  # type: Tuple[str, ...]
DEFAULT_ALLOWED_PROCESSES = set()  # type: Set[str]


def is_dockable_candidate(
    win_info: Dict[str, Any],
    target_classes: Sequence[str] = DEFAULT_TARGET_CLASSES,
    target_keywords: Sequence[str] = DEFAULT_TARGET_KEYWORDS,
    exclude_classes: Optional[Set[str]] = None,
    min_area_px: int = 40000,
    allowed_processes: Optional[Set[str]] = None,
) -> bool:
    """严格白名单判定：绝不因窗口标题含关键词而误操作 TRAE / 浏览器 / 资源管理器 / Word。

    判定顺序：
      1) 窗口类名命中 exclude_classes → 拒绝；
      2) 提供 allowed_processes 且非空时，进程名（小写）必须命中白名单，否则拒绝；
         进程名缺失时拒绝（无法证白即拒绝）；
      3) 窗口面积小于 min_area_px → 拒绝（过滤 0x0 包装窗与隐藏残留）；
      4) 窗口类名或标题关键词命中目标 → 接受。
    """
    excl = exclude_classes if exclude_classes is not None else DEFAULT_EXCLUDE_CLASSES
    allowed = set(allowed_processes or ())
    cls = str(win_info.get("class", ""))
    title = str(win_info.get("title", ""))
    proc = str(win_info.get("process_name", "")).strip().lower()

    if cls in excl:
        return False

    if allowed:
        if not proc or proc not in allowed:
            return False
    else:
        # 未配置进程白名单时，退化为“仅按精确窗口类名”匹配，绝不按标题单独放行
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
    """把单个真实窗口句柄按当前显示器工作区自适应停靠。"""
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
    """在 watch_seconds 内扫描并停靠所有命中白名单的目标窗口族。"""
    win32_core.enable_dpi_awareness()
    target_classes = DEFAULT_TARGET_CLASSES
    target_keywords = DEFAULT_TARGET_KEYWORDS
    exclude_classes = set(DEFAULT_EXCLUDE_CLASSES)
    allowed_processes = set(DEFAULT_ALLOWED_PROCESSES)
    min_area = 40000
    custom_ratio = None

    if config_path:
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            aux = cfg.get("aux_window_policy", {})
            target_classes = tuple(aux.get("target_classes") or ())
            target_keywords = tuple(aux.get("target_title_keywords") or ())
            exclude_classes = set(aux.get("exclude_classes") or DEFAULT_EXCLUDE_CLASSES)
            allowed_processes = set(aux.get("allowed_process_names") or ())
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
            "docked": [{"hwnd": 9001, "class": (target_classes[0] if target_classes else "TARGET_FRAME"), "rect": rect, "client_rect": rect}],
        }

    docked_map = {}  # type: Dict[int, Dict[str, Any]]
    deadline = time.time() + max(0.2, float(watch_seconds))
    while True:
        all_wins = win32_core.find_windows(visible_only=True)
        cands = [
            w for w in all_wins
            if is_dockable_candidate(w, target_classes, target_keywords, exclude_classes, min_area, allowed_processes)
        ]
        cands.sort(key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]), reverse=True)
        for w in cands:
            hwnd = int(w["hwnd"])
            res = dock_window(hwnd, dock_mode=dock_mode, custom_ratio=custom_ratio)
            res["class"] = w["class"]
            res["title"] = w["title"]
            res["process_name"] = w.get("process_name", "")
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
    parser = argparse.ArgumentParser(description="按进程白名单自适应停靠目标软件窗口族")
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
