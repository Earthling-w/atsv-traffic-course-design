# -*- coding: utf-8 -*-
"""Phase 6 tiered VISSIM executor with verbatim modal capture (pure ctypes)."""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
PHASE6_KIT = KIT_ROOT / "kits_imported" / "phase6_vissim_breakthrough_kit_v1_00"
for _p in (str(PHASE6_KIT), str(KIT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from vissim_breakthrough.vissim2026_cli_and_quickmode_runner import (  # noqa: E402
    find_fresh_vissim_outputs,
    run_vissim_tier1_batch_cli,
    run_vissim_tier2_cli_load_quickmode,
)

U32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
VISSIM_EXE = r"C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe"
WORK_DIR = KIT_ROOT / "projects/hxl_course_design_v1_00/vissim_models_phase6"
ART = KIT_ROOT / "reports_v1_00_sim_real/artifacts"


def _title(hwnd: int) -> str:
    n = U32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 2)
    U32.GetWindowTextW(hwnd, buf, n + 2)
    return buf.value.strip()


def _class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    U32.GetClassNameW(hwnd, buf, 256)
    return buf.value.strip()


def _children(hwnd: int) -> List[str]:
    texts: List[str] = []

    def cb(h, _lp):
        n = U32.GetWindowTextLengthW(h)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 2)
            U32.GetWindowTextW(h, buf, n + 2)
            if buf.value.strip():
                texts.append(buf.value.strip())
        return True

    U32.EnumChildWindows(hwnd, WNDENUMPROC(cb), 0)
    return texts


class ModalWatcher:
    def __init__(self) -> None:
        self.stop = False
        self.seen = set()
        self.modals: List[Dict[str, Any]] = []
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self.stop:
            found: List[int] = []

            def cb(hwnd, _lp):
                if U32.IsWindowVisible(hwnd):
                    found.append(int(hwnd))
                return True

            U32.EnumWindows(WNDENUMPROC(cb), 0)
            for hwnd in found:
                cls = _class(hwnd)
                if "WindowsForms10.Window" not in cls and cls != "#32770":
                    continue
                title = _title(hwnd)
                texts = _children(hwnd)
                key = (title, tuple(texts))
                if key in self.seen or (not title and not texts):
                    continue
                self.seen.add(key)
                self.modals.append({"hwnd": hwnd, "class": cls, "title": title,
                                    "child_texts": texts})
            time.sleep(0.5)

    def start(self) -> "ModalWatcher":
        self.thread.start()
        return self

    def finish(self) -> List[Dict[str, Any]]:
        self.stop = True
        self.thread.join(timeout=3.0)
        return self.modals


def kill_vissim() -> None:
    try:
        subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    except Exception:
        pass


def run_one(name: str) -> Dict[str, Any]:
    kill_vissim()
    time.sleep(3.0)
    inpx = WORK_DIR / name
    watch = [WORK_DIR]
    result: Dict[str, Any] = {"model": name, "inpx": str(inpx)}

    watcher = ModalWatcher().start()
    try:
        tier1 = run_vissim_tier1_batch_cli(VISSIM_EXE, inpx, watch, timeout_sec=120.0)
        result["tier1"] = tier1
        result["tier1_modals"] = watcher.finish()
        if not tier1.get("ok"):
            watcher2 = ModalWatcher().start()
            try:
                result["tier2"] = run_vissim_tier2_cli_load_quickmode(
                    VISSIM_EXE, inpx, watch, settle_sec=8.0, poll_timeout_sec=120.0)
            finally:
                result["tier2_modals"] = watcher2.finish()
    finally:
        kill_vissim()

    result["ok"] = bool(result.get("tier1", {}).get("ok") or result.get("tier2", {}).get("ok"))
    return result


def main() -> int:
    rows = []
    for name in ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"):
        print("[PHASE6] running %s" % name, flush=True)
        row = run_one(name)
        rows.append(row)
        print("[PHASE6] %s ok=%s tier1=%s tier2=%s" % (
            name, row["ok"], row.get("tier1", {}).get("ok"),
            row.get("tier2", {}).get("ok")), flush=True)
        ART.mkdir(parents=True, exist_ok=True)
        (ART / ("phase6_%s_result.json" % name.replace(".inpx", ""))).write_text(
            json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"phase": "phase6-tiered", "models": rows,
               "ok_count": sum(1 for r in rows if r["ok"]), "total": len(rows)}
    out = ART / "phase6_vissim_tiered_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok_count": summary["ok_count"], "total": summary["total"],
                      "log": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
