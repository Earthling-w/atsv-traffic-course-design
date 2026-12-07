# -*- coding: utf-8 -*-
"""v1.00-sim-fix: UIPI integrity-level and UIA dialog/input root-cause probe."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
VENDOR_SYN = KIT_ROOT / "vendor_imported" / "synchro_studio"
VENDOR_VIS = KIT_ROOT / "vendor_imported" / "vissim_universal_skill"
for p in (str(VENDOR_SYN), str(VENDOR_VIS)):
    if p not in sys.path:
        sys.path.insert(0, p)

OUT = KIT_ROOT / "reports_v1_00_sim_fix" / "artifacts" / "uipi_diag.json"
UTDF = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro" / \
    "Xifeng_Rd__Year_5_with_HXL__OPT.utdf.csv"
PROBE_SYN = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "synchro" / "probe_uia_save.syn"
HXL_MODEL = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models" / "HXL_Xifeng_OPT.inpx"

IL_MAP = {
    0x0000: "Untrusted",
    0x0800: "Low",
    0x1000: "Medium",
    0x1100: "MediumPlus",
    0x2000: "High",
    0x3000: "System",
    0x4000: "Protected",
}


def _integrity_level(pid: int) -> Dict[str, Any]:
    try:
        import win32api
        import win32con
        import win32security

        h = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        tok = win32security.OpenProcessToken(h, win32con.TOKEN_QUERY)
        sid, _ = win32security.GetTokenInformation(tok, win32security.TokenIntegrityLevel)
        rid = int(sid.GetSubAuthority(sid.GetSubAuthorityCount() - 1))
        return {"pid": int(pid), "rid": hex(rid), "integrity_level": IL_MAP.get(rid, "Unknown(%s)" % hex(rid))}
    except Exception as exc:
        return {"pid": int(pid), "integrity_level": "unavailable", "error": str(exc)}


def _pids_by_name(names: List[str]) -> Dict[str, List[int]]:
    result: Dict[str, List[int]] = {n: [] for n in names}
    try:
        import win32api
        import win32con
        import win32process

        for pid in win32process.EnumProcesses():
            try:
                h = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
                path = win32process.GetModuleFileNameEx(h, 0)
                base = os.path.basename(path).lower()
                for n in names:
                    if base == n.lower():
                        result[n].append(int(pid))
            except Exception:
                continue
    except Exception as exc:
        result["_error"] = [str(exc)]
    return result


def _uia_controls(ctrl: Any, max_depth: int = 4) -> List[Dict[str, Any]]:
    import uiautomation as uia

    out: List[Dict[str, Any]] = []
    frontier = [ctrl]
    for _ in range(max_depth):
        nxt = []
        for parent in frontier:
            try:
                children = parent.GetChildren()
            except Exception:
                children = []
            for c in children:
                nxt.append(c)
                name = str(c.Name or "").strip()
                ctype = str(c.ControlType or "").strip()
                if name or "Edit" in ctype or "Button" in ctype:
                    out.append({"control_type": ctype, "name": name[:120],
                                "class": str(c.ClassName or ""),
                                "automation_id": str(c.AutomationId or "")})
        frontier = nxt
    return out


def _uia_set_edit_and_click(dialog: Any, value: str, button_names: List[str]) -> Dict[str, Any]:
    import uiautomation as uia

    rec: Dict[str, Any] = {"dialog": str(dialog.Name or ""), "edits": [], "set_ok": False, "clicked": None}
    try:
        controls = _uia_controls(dialog, max_depth=5)
        edits = [c for c in controls if "Edit" in c["control_type"]]
        rec["edits"] = edits[:8]
        for c in edits:
            # Re-find the concrete control by class+name near the bottom of the dialog.
            found = dialog.EditControl(Name=c["name"]) if c["name"] else None
            if found is None:
                continue
            pat = found.GetValuePattern()
            if pat is None:
                continue
            pat.SetValue(value)
            rec["set_ok"] = True
            rec["set_value"] = str(found.GetValuePattern().CurrentValue)[:300]
            break
        for name in button_names:
            btn = dialog.ButtonControl(Name=name)
            if btn.Exists(0, 1):
                btn.Invoke()
                rec["clicked"] = name
                break
    except Exception as exc:
        rec["error"] = str(exc)
    return rec


def _wait_dialog(title_hints: List[str], timeout: float = 12.0) -> Any:
    import uiautomation as uia

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            for w in uia.GetRootControl().GetChildren():
                title = str(w.Name or "")
                if w.ClassName == "#32770" and any(h.lower() in title.lower() for h in title_hints):
                    return w
        except Exception:
            pass
        time.sleep(0.4)
    return None


def probe_synchro_uia() -> Dict[str, Any]:
    rec: Dict[str, Any] = {"attempted": False}
    try:
        from src.drivers.synchro_driver import SynchroDriver
        from src.core import win32_core

        cfg = str(VENDOR_SYN / "config" / "default_platform_config.json")
        atlas = str(VENDOR_SYN / "config" / "ui_atlas_normalized.json")
        drv = SynchroDriver(cfg, atlas)
        drv.ensure_launched()
        rec["attempted"] = True
        win32_core.send_hotkey(win32_core.VK_CONTROL, ord("O"), settle=0.8)
        open_dlg = _wait_dialog(["open", "打开"], timeout=10) or _wait_dialog([""], timeout=3)
        rec["open_dialog"] = str(open_dlg.Name) if open_dlg else None
        if open_dlg:
            rec["open_set"] = _uia_set_edit_and_click(open_dlg, str(UTDF), ["Open", "打开", "&Open"])
        time.sleep(2.0)
        win32_core.send_hotkey(win32_core.VK_CONTROL, ord("S"), settle=0.8)
        save_dlg = _wait_dialog(["save", "另存为"], timeout=10) or _wait_dialog([""], timeout=3)
        rec["save_dialog"] = str(save_dlg.Name) if save_dlg else None
        if save_dlg:
            rec["save_set"] = _uia_set_edit_and_click(save_dlg, str(PROBE_SYN), ["Save", "保存", "保存(&S)"])
        time.sleep(2.0)
        rec["syn_exists"] = PROBE_SYN.exists()
        rec["syn_bytes"] = PROBE_SYN.stat().st_size if PROBE_SYN.exists() else 0
        win32_core.kill_synchro_suite()
    except Exception as exc:
        rec["error"] = str(exc)
        try:
            from src.core import win32_core
            win32_core.kill_synchro_suite()
        except Exception:
            pass
    return rec


def probe_vissim_uia() -> Dict[str, Any]:
    rec: Dict[str, Any] = {"attempted": True}
    proc = None
    try:
        exe = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"
        if not Path(exe).exists() or not HXL_MODEL.exists():
            rec["error"] = "VISSIM exe or HXL model missing"
            return rec
        import uiautomation as uia
        proc = subprocess.Popen([exe, str(HXL_MODEL)])
        time.sleep(8.0)
        root = uia.GetRootControl()
        wins = []
        for w in root.GetChildren():
            if "vissim" in str(w.Name or "").lower() or "vissim" in str(w.ClassName or "").lower():
                wins.append({"name": str(w.Name or ""), "class": str(w.ClassName or "")})
                rec["window_controls"] = _uia_controls(w, max_depth=4)[:60]
        rec["windows"] = wins
        # Dismiss a startup/notice dialog through UIA Invoke only.
        clicked: List[str] = []
        for w in root.GetChildren():
            for name in ("OK", "确定", "I Agree", "Accept", "继续", "Close"):
                try:
                    btn = w.ButtonControl(Name=name)
                    if btn.Exists(0, 1):
                        btn.Invoke()
                        clicked.append(name)
                        break
                except Exception:
                    continue
        rec["startup_buttons_invoked"] = clicked
        rec["note"] = ("Simulation -> Continuous triggering is delegated to the calibrated "
                       "vissim_universal_skill adapter after dialog dismissal.")
    except Exception as exc:
        rec["error"] = str(exc)
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
    return rec


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pids = _pids_by_name(["python.exe", "Synchro11.exe", "Vissim260.exe"])
    il: Dict[str, Any] = {"python_current": _integrity_level(os.getpid())}
    for name in ("Synchro11.exe", "Vissim260.exe"):
        il[name] = [_integrity_level(p) for p in pids.get(name, [])] if pids.get(name) else ["not_running"]

    levels = [il["python_current"]["integrity_level"]]
    for name in ("Synchro11.exe", "Vissim260.exe"):
        for item in il[name] if isinstance(il[name], list) else []:
            if isinstance(item, dict):
                levels.append(item.get("integrity_level", "unknown"))
    mismatch = len(set(levels)) > 1

    report: Dict[str, Any] = {
        "phase": "v1.00-sim-fix",
        "step": 1,
        "integrity_levels": il,
        "uipi_mismatch_detected": mismatch,
        "diagnosis": (
            "Integrity-level mismatch detected; UIPI blocks injected input to the higher-integrity GUI process."
            if mismatch else
            "No integrity-level mismatch observed; UIA ValuePattern probing was attempted."
        ),
    }
    if not mismatch:
        report["synchro_uia_probe"] = probe_synchro_uia()
        report["vissim_uia_probe"] = probe_vissim_uia()
    else:
        report["synchro_uia_probe"] = {"skipped": "UIPI mismatch"}
        report["vissim_uia_probe"] = {"skipped": "UIPI mismatch"}
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
