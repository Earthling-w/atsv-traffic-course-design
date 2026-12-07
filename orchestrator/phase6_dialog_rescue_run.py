# -*- coding: utf-8 -*-
"""Phase 6 Tier-2 dialog-rescue layer (pure ctypes, no UIA/COM).

Handles the blocking dialogs observed in the first kit run:
  - '初始化过滤器 Vissim' -> click '&忽略'
  - '另存为' -> cancel once; never inject a .att path into VISSIM's .inpx Save As
  - 'VISSIM' -> click '是' / OK
Output scanning uses the Phase 7 all-extension scanner.
"""

from __future__ import annotations

import ctypes
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
PHASE6_KIT = KIT_ROOT / "kits_imported" / "phase6_vissim_breakthrough_kit_v1_00"
PHASE7_KIT = KIT_ROOT / "kits_imported" / "phase7_vissim_batch_unlock_kit_v1_00"
for _p in (str(PHASE6_KIT), str(PHASE7_KIT), str(KIT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from vissim_breakthrough.vissim2026_cli_and_quickmode_runner import run_vissim_tier2_cli_load_quickmode  # noqa: E402
from vissim_batch_unlock.vissim2026_batch_modal_runner import (  # noqa: E402
    has_eval_output,
    scan_fresh_vissim_all_outputs,
)
from orchestrator.phase6_run_tiers import ModalWatcher, kill_vissim  # noqa: E402

U32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
BM_CLICK = 0x00F5
WM_COMMAND = 0x0111
IDCANCEL = 2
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


def _children(hwnd: int) -> List[int]:
    out: List[int] = []

    def cb(h, _lp):
        out.append(int(h))
        return True

    U32.EnumChildWindows(hwnd, WNDENUMPROC(cb), 0)
    return out


def _click_text(hwnd: int, wanted: List[str]) -> bool:
    for h in _children(hwnd):
        t = _title(h)
        if any(w in t for w in wanted):
            U32.SendMessageW(h, BM_CLICK, 0, 0)
            return True
    return False


class DialogRescuer:
    def __init__(self, output_stem: str) -> None:
        self.stop = False
        self.output_stem = output_stem
        self.save_as_cancels = 0
        self.actions: List[Dict[str, Any]] = []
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
                title = _title(hwnd)
                if title == "初始化过滤器 Vissim":
                    if _click_text(hwnd, ["忽略", "&Ignore"]):
                        self.actions.append({"title": title, "action": "click_ignore"})
                elif title == "VISSIM":
                    if _click_text(hwnd, ["是", "OK", "确定"]):
                        self.actions.append({"title": title, "action": "click_yes"})
                elif title in ("另存为", "Save As"):
                    if self._cancel_save_as_once(hwnd):
                        self.actions.append({"title": title, "action": "cancelled_save_as_once"})
            time.sleep(0.4)

    def _cancel_save_as_once(self, hwnd: int) -> bool:
        if self.save_as_cancels >= 1:
            return False
        U32.PostMessageW(hwnd, WM_COMMAND, IDCANCEL, 0)
        self.save_as_cancels += 1
        return True

    def start(self) -> "DialogRescuer":
        self.thread.start()
        return self

    def finish(self) -> List[Dict[str, Any]]:
        self.stop = True
        self.thread.join(timeout=3.0)
        return self.actions


def run_one(name: str) -> Dict[str, Any]:
    kill_vissim()
    time.sleep(3.0)
    inpx = WORK_DIR / name
    stem = name.replace(".inpx", "")
    watcher = ModalWatcher().start()
    rescuer = DialogRescuer(stem).start()
    launch_ts = time.time()
    try:
        tier2 = run_vissim_tier2_cli_load_quickmode(
            VISSIM_EXE, inpx, [WORK_DIR], settle_sec=8.0, poll_timeout_sec=120.0)
    finally:
        actions = rescuer.finish()
        modals = watcher.finish()
        kill_vissim()
    all_outputs = scan_fresh_vissim_all_outputs([WORK_DIR], launch_ts)
    return {"model": name, "tier2": tier2, "rescue_actions": actions,
            "modals": modals, "all_outputs": all_outputs,
            "ok": has_eval_output(all_outputs)}


def main() -> int:
    rows = []
    for name in ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"):
        print("[PHASE6-RESCUE] running %s" % name, flush=True)
        row = run_one(name)
        rows.append(row)
        print("[PHASE6-RESCUE] %s ok=%s outputs=%s actions=%s" % (
            name, row["ok"], row.get("all_outputs"), len(row["rescue_actions"])), flush=True)
    summary = {"phase": "phase6-dialog-rescue", "models": rows,
               "ok_count": sum(1 for r in rows if r["ok"]), "total": len(rows)}
    ART.mkdir(parents=True, exist_ok=True)
    out = ART / "phase6_dialog_rescue_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok_count": summary["ok_count"], "total": summary["total"],
                      "log": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
