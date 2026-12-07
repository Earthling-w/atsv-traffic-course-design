# -*- coding: utf-8 -*-
"""SimTraffic 11 batch8 with TfrmSelectRuns workaround + corrected queue audit.

Root cause of the 1338-byte 'Page 0' empty Queuing & Blocking reports:
'Multiple Runs' checkbox is checked by default, so Save Text ALWAYS pops
TfrmSelectRuns. Its TCheckListBox run rows cannot be ticked in this
DevExpress-mixed dialog (LB_SETCHECKSTATE 0x0192/0x01A2, BM_SETCHECK,
WM_LBUTTONDOWN, and VK_SPACE all verified_checked=0). The driver's parent
save_report_text() clicks OK without ticking any run, so SimTraffic exports
0 runs and writes a Page-0 empty report even though fresh *.hst trajectory
files were recorded.

Fix: this wrapper subclasses SimTrafficDriver (studio dir stays read-only)
and rewrites save_report_text() to UNCHECK the 'Multiple Runs' checkbox
before clicking Save Text. With Multiple Runs unchecked, Save Text exports
directly without the select-runs modal, producing a report with real queue
data rows.

Audit note: SimTraffic ALWAYS appends a 'Page 0' footer line even to valid
reports. The Kit parser treats has_page_zero as a veto, which false-fails
valid reports. This script provides parse_simtraffic_queue_report_corrected()
that distinguishes empty (header-only, no numeric rows) from valid (numeric
rows present, footer ignored) and uses it for the 8-scenario audit.

Usage:
  python run_simtraffic_batch8_checkstate.py --scenario Xibu_Dadao__Current_with_HXL__BASE
  python run_simtraffic_batch8_checkstate.py --all
"""
import argparse
import ctypes
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
LEGACY_ROOT = Path(os.environ.get("ATSV_LEGACY_ROOT", str(Path(__file__).resolve().parent.parent.parent)))

from typing import Any, Dict, List, Optional

STUDIO_ROOT = str(LEGACY_ROOT / "Synchro" / "synchro11_universal_studio")
ATSV_ROOT = str(Path(__file__).resolve().parent.parent)
SYNCHRO_PROJ = os.path.join(ATSV_ROOT, "projects", "hxl_course_design_v1_00", "synchro")
REPORT_DIR = os.path.join(SYNCHRO_PROJ, "reports", "hxl_real")
SUPERSEDED_DIR = os.path.join(REPORT_DIR, "_superseded_page0")
KIT_INTSEL_FIXER = os.path.join(
    ATSV_ROOT, "kits_imported", "unified_coursedesign_kit_v1_00",
    "ATSV_Workbuddy_Unified_CourseDesign_v1.00", "simtraffic_fix",
    "simtraffic_intsel_fixer.py")

sys.path.insert(0, STUDIO_ROOT)
from src.core import win32_core  # noqa: E402
from src.drivers.simtraffic_driver import (  # noqa: E402
    SimTrafficDriver, ErrorMemoWatcher, BM_GETCHECK, BST_CHECKED)

SCENARIOS = [
    "Xibu_Dadao__Current_with_HXL__BASE",
    "Xibu_Dadao__Current_with_HXL__OPT",
    "Xibu_Dadao__Year_5_with_HXL__BASE",
    "Xibu_Dadao__Year_5_with_HXL__OPT",
    "Xifeng_Rd__Current_with_HXL__BASE",
    "Xifeng_Rd__Current_with_HXL__OPT",
    "Xifeng_Rd__Year_5_with_HXL__BASE",
    "Xifeng_Rd__Year_5_with_HXL__OPT",
]

CONFIG_PATH = os.path.join(STUDIO_ROOT, "config", "default_platform_config.json")
ATLAS_PATH = os.path.join(STUDIO_ROOT, "config", "ui_atlas_normalized.json")

# ---------------------------------------------------------------------------
# Pure-ctypes run-row ticking inside TfrmSelectRuns
# ---------------------------------------------------------------------------
LB_GETCOUNT = 0x018B
LB_SETSEL = 0x0185
LB_SETCURSEL = 0x0186
LB_GETCHECKSTATE = 0x0190
LB_SETCHECKSTATE_CANDIDATES = (0x0192, 0x01A2)
LB_GETITEMRECT = 0x0198
BM_SETCHECK = 0x00F1
LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4


class _RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                ("r", ctypes.c_long), ("b", ctypes.c_long)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _checkstate_readback(hwnd: int, cnt: int) -> int:
    """Count rows whose checkbox reads back as checked via LB_GETCHECKSTATE."""
    user32 = ctypes.windll.user32
    checked = 0
    for idx in range(cnt):
        try:
            if int(user32.SendMessageW(hwnd, LB_GETCHECKSTATE, idx, 0)) == 1:
                checked += 1
        except Exception:
            pass
    return checked


def _tick_checklist_by_mouse(hwnd: int, cnt: int) -> int:
    """Toggle each unchecked row of a TCheckListBox.

    Primary: send WM_LBUTTONDOWN/WM_LBUTTONUP directly to the control with
    client-area coordinates from LB_GETITEMRECT — Delphi TCheckListBox
    toggles the row under the cursor on left-button down. This bypasses
    physical-mouse routing, which can miss when the dialog mixes DevExpress
    TcxButton controls. Fallback: physical SendInput click at the row's
    checkbox area. Rows already reading as checked are skipped so a click
    never un-ticks a previously ticked row.
    """
    user32 = ctypes.windll.user32
    WM_LBUTTONDOWN = 0x0201
    WM_LBUTTONUP = 0x0202
    clicked = 0
    for idx in range(cnt):
        try:
            if int(user32.SendMessageW(hwnd, LB_GETCHECKSTATE, idx, 0)) == 1:
                continue  # already checked, do not toggle off
        except Exception:
            pass
        rc = _RECT()
        if not user32.SendMessageW(hwnd, LB_GETITEMRECT, idx, ctypes.byref(rc)):
            continue
        # checkbox sits at the left ~15% of the row; use row vertical center
        x = rc.l + max(10, int((rc.r - rc.l) * 0.15))
        y = (rc.t + rc.b) // 2
        # Primary: direct WM_LBUTTONDOWN/UP with client-area coordinates
        lparam = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
        user32.SendMessageW(hwnd, WM_LBUTTONDOWN, 0, lparam)
        user32.SendMessageW(hwnd, WM_LBUTTONUP, 0, lparam)
        # Fallback: physical click at the same screen position
        pt = _POINT(x, y)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        win32_core.click(int(pt.x), int(pt.y), button="left", settle=0.2)
        clicked += 1
    return clicked


def _tick_checklist_by_space(hwnd: int, cnt: int) -> int:
    """Toggle each unchecked row of a TCheckListBox via LB_SETCURSEL + VK_SPACE.

    Delphi TCheckListBox VCL standard behavior: with a row selected
    (LB_SETCURSEL), pressing Space toggles that row's checkbox
    (TCheckListBox.KeyDown handles VK_SPACE -> Items[ItemIndex].Checked
    := not Checked). Used as a fallback when both SendMessage-based ticking
    and WM_LBUTTONDOWN fail. Rows already reading as checked are skipped so
    a space never un-ticks a previously ticked row.
    """
    user32 = ctypes.windll.user32
    VK_SPACE = 0x20
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    ticked = 0
    for idx in range(cnt):
        try:
            if int(user32.SendMessageW(hwnd, LB_GETCHECKSTATE, idx, 0)) == 1:
                continue  # already checked, do not toggle off
        except Exception:
            pass
        user32.SendMessageW(hwnd, LB_SETCURSEL, 0, idx)
        user32.SendMessageW(hwnd, WM_KEYDOWN, VK_SPACE, 0)
        user32.SendMessageW(hwnd, WM_KEYUP, VK_SPACE, 0)
        ticked += 1
    return ticked


def _enum_list_controls(modal_hwnd: int) -> List[Dict[str, Any]]:
    """EnumChildWindows: find listbox / TCheckListBox / TListBox / SysListView32."""
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    found: List[Dict[str, Any]] = []

    def _cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, buf, 128)
        cls = buf.value
        if any(k in cls.lower() for k in ("listbox", "tchecklistbox", "tlistbox", "syslistview32")):
            found.append({"hwnd": int(hwnd), "class": cls})
        return True

    user32.EnumChildWindows(modal_hwnd, WNDENUMPROC(_cb), 0)
    return found


def tick_all_runs(modal_hwnd: int) -> Dict[str, Any]:
    """Tick every run row in TfrmSelectRuns; verify via LB_GETCHECKSTATE readback."""
    user32 = ctypes.windll.user32
    details: List[Dict[str, Any]] = []
    total_checked = 0

    for ctrl in _enum_list_controls(modal_hwnd):
        hwnd = ctrl["hwnd"]
        cls = ctrl["class"]
        cls_l = cls.lower()

        if "listview" in cls_l:
            cnt = int(user32.SendMessageW(hwnd, LVM_GETITEMCOUNT, 0, 0))
            details.append({"hwnd": hwnd, "class": cls, "count": cnt, "action": "listview_detected"})
            total_checked += max(0, cnt)
            continue

        cnt = int(user32.SendMessageW(hwnd, LB_GETCOUNT, 0, 0))
        if cnt <= 0:
            details.append({"hwnd": hwnd, "class": cls, "count": 0, "action": "empty"})
            continue

        if "checklist" in cls_l:
            checked = 0
            used_const: Optional[str] = None
            for const in LB_SETCHECKSTATE_CANDIDATES:
                for idx in range(cnt):
                    user32.SendMessageW(hwnd, const, idx, 1)
                ok_all = True
                for idx in range(cnt):
                    if int(user32.SendMessageW(hwnd, LB_GETCHECKSTATE, idx, 0)) == 1:
                        checked += 1
                    else:
                        ok_all = False
                if ok_all:
                    used_const = "0x%04X" % const
                    break
                # undo this candidate before trying the next
                for idx in range(cnt):
                    user32.SendMessageW(hwnd, const, idx, 0)
                checked = 0
            mouse_clicks = 0
            space_ticks = 0
            if checked < cnt:
                # universal fallback 1: Delphi TCheckListBox toggles on row click
                mouse_clicks = _tick_checklist_by_mouse(hwnd, cnt)
                checked = _checkstate_readback(hwnd, cnt)
                if checked >= cnt:
                    used_const = "mouse_click_lb_getitemrect"
            if checked < cnt:
                # universal fallback 2: LB_SETCURSEL + VK_SPACE (Delphi VCL standard)
                space_ticks = _tick_checklist_by_space(hwnd, cnt)
                checked = _checkstate_readback(hwnd, cnt)
                if checked >= cnt:
                    used_const = "space_key_vk_space"
            if used_const is None:
                # last-resort fallback: BM_SETCHECK on the list control itself
                for idx in range(cnt):
                    user32.SendMessageW(hwnd, BM_SETCHECK, idx, 1)
                checked = _checkstate_readback(hwnd, cnt)
                used_const = "BM_SETCHECK_fallback"
            details.append({
                "hwnd": hwnd, "class": cls, "count": cnt,
                "action": "lb_setcheckstate_all", "const": used_const,
                "mouse_clicks": mouse_clicks,
                "space_ticks": space_ticks,
                "verified_checked": checked,
            })
            total_checked += checked
        else:
            # plain multi-select listbox: highlight all rows as a secondary path
            user32.SendMessageW(hwnd, LB_SETSEL, 1, -1)
            for idx in range(cnt):
                user32.SendMessageW(hwnd, LB_SETSEL, 1, idx)
            user32.SendMessageW(hwnd, LB_SETCURSEL, 0, 0)
            details.append({"hwnd": hwnd, "class": cls, "count": cnt, "action": "lb_setsel_all"})
            total_checked += cnt

    return {"selected": total_checked > 0, "items_selected": total_checked, "controls": details}


# ---------------------------------------------------------------------------
# Subclass: inject run ticking before OK in TfrmSelectRuns
# ---------------------------------------------------------------------------
class CheckStateSimTrafficDriver(SimTrafficDriver):
    """SimTrafficDriver with TfrmSelectRuns run-checkbox ticking (LB_SETCHECKSTATE)."""

    def save_report_text(
        self,
        dlg_hwnd: int,
        save_btn: Dict[str, Any],
        out_txt_path: str,
        report_names: Optional[List[str]] = None,
        multiple_runs: bool = True,
        timeout: float = 20.0,
    ) -> Dict[str, Any]:
        """Parent save_report_text flow with run-row ticking injected before OK."""
        abs_out = os.path.abspath(out_txt_path)
        parent = os.path.dirname(abs_out)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        if self.dry_run:
            return {"ok": True, "path": abs_out, "dry_run": True}

        diag: Dict[str, Any] = {}

        # Bring TfrmSimReportSetup to foreground so Delphi VCL TButton processes BM_CLICK reliably
        if dlg_hwnd:
            try:
                win32_core.focus_window(int(dlg_hwnd))
            except Exception:
                pass

        # Re-apply report selection on the fresh dialog (same as parent)
        if report_names and dlg_hwnd:
            all_ctrls = win32_core.find_child_controls(int(dlg_hwnd), visible_only=True)
            self.configure_reports(int(dlg_hwnd), all_ctrls, report_names, multiple_runs=multiple_runs)
            checked = []
            for c in all_ctrls:
                if "CheckBox" in str(c.get("class", "")):
                    try:
                        st = win32_core.user32.SendMessageW(int(c["hwnd"]), BM_GETCHECK, 0, 0)
                    except Exception:
                        st = -1
                    if st == BST_CHECKED:
                        checked.append(c.get("text"))
            diag["checked_after_reconfig"] = checked

        # CRITICAL: 'Multiple Runs' checkbox is checked by default (or left over
        # from a prior session). When checked, Save Text ALWAYS pops
        # TfrmSelectRuns, whose TCheckListBox run rows cannot be ticked in
        # this DevExpress-mixed dialog (all SendMessage / mouse / space
        # strategies verified_checked=0). Uncheck it so Save Text exports
        # directly without the select-runs modal.
        if dlg_hwnd:
            for c in all_ctrls:
                if "CheckBox" in str(c.get("class", "")) and "Multiple Runs" in str(c.get("text", "")):
                    try:
                        _st = win32_core.user32.SendMessageW(int(c["hwnd"]), BM_GETCHECK, 0, 0)
                        if _st == BST_CHECKED:
                            win32_core.click(c["center"][0], c["center"][1], settle=0.3)
                            diag["multiple_runs_unchecked"] = True
                    except Exception:
                        pass
                    break

        # Re-locate the Save &Text button AFTER foregrounding
        btn_hwnd = int(save_btn.get("hwnd", 0))
        center = save_btn.get("center")
        try:
            fresh = win32_core.find_child_controls(
                int(dlg_hwnd), class_hints=["TButton"],
                text_hints=["Save Text", "Save &Text"], visible_only=True)
            if fresh:
                btn_hwnd = int(fresh[0]["hwnd"])
                center = fresh[0].get("center")
        except Exception:
            pass
        diag["btn_hwnd"] = btn_hwnd
        diag["btn_center"] = center
        try:
            diag["btn_enabled"] = bool(win32_core.user32.IsWindowEnabled(btn_hwnd)) if btn_hwnd else False
        except Exception:
            diag["btn_enabled"] = None

        if btn_hwnd:
            win32_core.user32.PostMessageW(btn_hwnd, win32_core.BM_CLICK, 0, 0)

        # Phase 1: wait for #32770, FIRST ticking all run rows in TfrmSelectRuns.
        deadline_p1 = time.time() + 12.0
        save_dlg = 0
        handled_select_runs: List[int] = []
        window_trace: List[Any] = []
        while time.time() < deadline_p1:
            for sr in win32_core.find_windows(class_substr="TfrmSelectRuns", visible_only=True):
                srhwnd = int(sr["hwnd"])
                if srhwnd in handled_select_runs:
                    continue
                all_ctrls = win32_core.find_child_controls(srhwnd, visible_only=True)
                diag.setdefault("select_runs_ctrls", []).append([
                    [c["hwnd"], c["class"], c["text"], c["rect"]] for c in all_ctrls
                ])
                # *** NEW: tick every run row BEFORE clicking OK ***
                tick_res = tick_all_runs(srhwnd)
                diag.setdefault("select_runs_tick", []).append(tick_res)
                oks = win32_core.find_child_controls(
                    srhwnd, class_hints=["TButton", "Button"],
                    text_hints=["Ok", "OK", "确定"], visible_only=True)
                win32_core.focus_window(srhwnd)
                if oks:
                    ok = oks[0]
                    ok_hwnd = int(ok["hwnd"])
                    win32_core.click(ok["center"][0], ok["center"][1], settle=0.4)
                    win32_core.user32.PostMessageW(ok_hwnd, win32_core.BM_CLICK, 0, 0)
                    time.sleep(0.8)
                    # If the modal is still open, re-tick (state may have reset) then Enter
                    if win32_core.find_windows(class_substr="TfrmSelectRuns", visible_only=True):
                        retick = tick_all_runs(srhwnd)
                        diag.setdefault("select_runs_retick", []).append(retick)
                        lists = [c for c in all_ctrls
                                 if "List" in str(c.get("class", "")) or "Check" in str(c.get("class", ""))]
                        if lists:
                            win32_core.click(lists[0]["center"][0], lists[0]["center"][1], settle=0.2)
                        win32_core.send_key(win32_core.VK_RETURN, settle=0.5)
                else:
                    win32_core.send_key(win32_core.VK_RETURN, settle=0.4)
                handled_select_runs.append(srhwnd)
                time.sleep(0.4)
            wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
            if wins:
                save_dlg = int(wins[0]["hwnd"])
                break
            for w in win32_core.find_windows(visible_only=True):
                wh = int(w["hwnd"])
                cls = str(w.get("class", ""))
                title = str(w.get("title", ""))
                if cls in ("TfrmSelectRuns", "TfrmSimReportSetup", "TMessageForm", "TfrmSimErrorMemoWnd", "#32770"):
                    if not any(x[0] == wh for x in window_trace):
                        texts = [str(c.get("text")) for c in win32_core.find_child_controls(wh, visible_only=True) if c.get("text")]
                        window_trace.append([wh, cls, title, texts[:12]])
            time.sleep(0.25)
        diag["handled_select_runs"] = handled_select_runs
        diag["window_trace"] = window_trace

        # Phase 2: physical mouse click fallback if #32770 did not open
        if not save_dlg and center:
            cx, cy = center
            win32_core.click(int(cx), int(cy), button="left", settle=0.3)
            deadline_p2 = time.time() + 8.0
            while time.time() < deadline_p2:
                wins = win32_core.find_windows(class_substr="#32770", visible_only=True)
                if wins:
                    save_dlg = int(wins[0]["hwnd"])
                    break
                time.sleep(0.25)

        if not save_dlg:
            return {"ok": False, "error": "Save Text #32770 dialog did not open.", "diag": diag}

        win32_core.set_file_dialog_path(save_dlg, abs_out, confirm=True)
        time.sleep(0.5)
        # Handle overwrite confirm dialog if present
        for ov in win32_core.find_windows(class_substr="#32770", visible_only=True):
            yes_btns = win32_core.find_child_controls(int(ov["hwnd"]), class_hints=["Button"], text_hints=["Yes", "是"])
            if yes_btns:
                win32_core.user32.PostMessageW(int(yes_btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)

        exp_deadline = time.time() + timeout
        while time.time() < exp_deadline:
            if os.path.isfile(abs_out) and os.path.getsize(abs_out) >= 350:
                break
            time.sleep(0.3)
        win32_core.close_window(dlg_hwnd)
        ok = os.path.isfile(abs_out) and os.path.getsize(abs_out) >= 350
        return {"ok": ok, "path": abs_out, "size_bytes": os.path.getsize(abs_out) if os.path.isfile(abs_out) else 0, "diag": diag}


# ---------------------------------------------------------------------------
# Batch helpers
# ---------------------------------------------------------------------------
def kill_synchro_stale() -> int:
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "Synchro11.exe", "/T"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20,
        )
        time.sleep(1.5)
        return 1
    except Exception:
        return 0


def archive_stale_reports() -> int:
    """Move existing *__SIMTRAFFIC.txt (>=350 B) into _superseded_page0 so the driver
    does not idempotently skip them and actually re-exports. Overwrites older
    archived copies with the same name (all are Page-0 reports being superseded)."""
    os.makedirs(SUPERSEDED_DIR, exist_ok=True)
    moved = 0
    for fp in sorted(Path(REPORT_DIR).glob("*__SIMTRAFFIC.txt")):
        if fp.stat().st_size >= 350:
            dst = Path(SUPERSEDED_DIR) / fp.name
            if dst.exists():
                dst.unlink()
            shutil.move(str(fp), str(dst))
            moved += 1
    return moved


# ---------------------------------------------------------------------------
# Corrected queue-report parser (Page 0 footer is not a veto)
# ---------------------------------------------------------------------------
import re  # noqa: E402

_MIN_VALID_REPORT_BYTES = 350


def _extract_same_line_floats(text: str) -> List[float]:
    """Extract all numeric floats from a report data line (tab/space separated)."""
    return [float(x) for x in re.findall(r"[-+]?[0-9]+(?:\.[0-9]+)?", text)]


def parse_simtraffic_queue_report_corrected(report_text: str) -> Dict[str, Any]:
    """Parse a SimTraffic Queuing report, ignoring the 'Page 0' footer.

    SimTraffic ALWAYS appends a 'Page 0' footer line even to valid reports
    with real queue data. The Kit parser treats has_page_zero as a veto and
    false-fails valid reports. This corrected parser distinguishes:
      - EMPTY: header-only, no numeric queue rows (the original 1338-byte bug)
      - VALID: numeric Maximum/Average/95th Queue rows present (footer ignored)
    """
    raw_bytes = len(report_text.encode("utf-8", errors="ignore"))
    has_page_zero = bool(re.search(r"\bPage\s+0\b", report_text))

    max_q: List[float] = []
    avg_q: List[float] = []
    q95_q: List[float] = []
    penalty: Optional[float] = None

    for raw_line in report_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        mp = re.search(r"Network\s+wide\s+Queuing\s+Penalty\s*:\s*([0-9]+(?:\.[0-9]+)?)", line, re.IGNORECASE)
        if mp:
            penalty = float(mp.group(1))
            continue
        m_max = re.match(r"^Maximum\s+Queue\s*\((?:m|ft)\)\s+(.+)$", line, re.IGNORECASE)
        if m_max:
            max_q.extend(_extract_same_line_floats(m_max.group(1)))
            continue
        m_avg = re.match(r"^Average\s+Queue\s*\((?:m|ft)\)\s+(.+)$", line, re.IGNORECASE)
        if m_avg:
            avg_q.extend(_extract_same_line_floats(m_avg.group(1)))
            continue
        m_95 = re.match(r"^95th\s+Queue\s*\((?:m|ft)\)\s+(.+)$", line, re.IGNORECASE)
        if m_95:
            q95_q.extend(_extract_same_line_floats(m_95.group(1)))
            continue

    # Valid = numeric queue rows present; the Page 0 footer is NOT a veto.
    valid = len(max_q) > 0 and raw_bytes >= _MIN_VALID_REPORT_BYTES
    return {
        "simtraffic_data_available": valid,
        "report_bytes": raw_bytes,
        "has_page_zero": has_page_zero,
        "max_queue_m": round(max(max_q), 2) if (valid and max_q) else None,
        "avg_queue_m": round(sum(avg_q) / len(avg_q), 2) if (valid and avg_q) else None,
        "q95_queue_m": round(max(q95_q), 2) if (valid and q95_q) else None,
        "network_queuing_penalty": penalty,
    }


def audit_simtraffic_batch_8_corrected(report_dir: Path) -> Dict[str, Any]:
    """Audit all *__SIMTRAFFIC.txt reports using the corrected parser."""
    report_dir = Path(report_dir)
    files = sorted(report_dir.glob("*__SIMTRAFFIC.txt"))
    results: List[Dict[str, Any]] = []
    valid_count = 0

    for fp in files:
        txt = fp.read_text(encoding="utf-8-sig", errors="replace")
        parsed = parse_simtraffic_queue_report_corrected(txt)
        parsed["scenario"] = fp.stem.replace("__SIMTRAFFIC", "")
        parsed["file"] = str(fp)
        if parsed["simtraffic_data_available"]:
            valid_count += 1
        results.append(parsed)

    return {
        "total_reports": len(files),
        "valid_queue_reports": valid_count,
        "all_8_passed": len(files) >= 8 and valid_count == len(files),
        "scenarios": results,
    }


def run_one(driver, watcher, scenario: str) -> dict:
    syn_path = os.path.join(SYNCHRO_PROJ, scenario + ".syn")
    out_txt = os.path.join(REPORT_DIR, scenario + "__SIMTRAFFIC.txt")
    if not os.path.isfile(syn_path):
        return {"scenario": scenario, "ok": False, "error": "syn_missing", "syn_path": syn_path}
    res = driver.record_and_export_reports(
        syn_path=syn_path,
        out_txt_path=out_txt,
        report_names=["Queuing Information"],
        num_runs=1,
        timeout_sec=240.0,
    )
    entry = {"scenario": scenario, "ok": bool(res.get("ok")), "result": res}
    if os.path.isfile(out_txt):
        entry["out_bytes"] = os.path.getsize(out_txt)
    else:
        entry["out_bytes"] = 0
    return entry


def load_kit_intsel_fixer():
    spec = importlib.util.spec_from_file_location("simtraffic_intsel_fixer", KIT_INTSEL_FIXER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", type=str, default="", help="Run a single scenario by id.")
    parser.add_argument("--all", action="store_true", help="Run all 8 scenarios.")
    parser.add_argument("--no-archive", action="store_true", help="Skip archiving stale reports.")
    parser.add_argument("--skip-audit", action="store_true", help="Skip the 8-scenario audit.")
    args = parser.parse_args()

    if not args.scenario and not args.all:
        parser.error("specify --scenario <id> or --all")

    os.makedirs(REPORT_DIR, exist_ok=True)
    if not args.no_archive:
        moved = archive_stale_reports()
        print("[ARCHIVE] moved %d stale SIMTRAFFIC report(s) to _superseded_page0" % moved, flush=True)

    driver = CheckStateSimTrafficDriver(config_path=CONFIG_PATH, atlas_path=ATLAS_PATH, dry_run=False)
    watcher = ErrorMemoWatcher().start()

    targets = [args.scenario] if args.scenario else list(SCENARIOS)
    results = []
    try:
        for i, sc in enumerate(targets):
            print("[BATCH] (%d/%d) %s ..." % (i + 1, len(targets), sc), flush=True)
            kill_synchro_stale()
            entry = run_one(driver, watcher, sc)
            results.append(entry)
            print("[BATCH] (%d/%d) %s -> ok=%s out_bytes=%s" % (
                i + 1, len(targets), sc, entry.get("ok"), entry.get("out_bytes")), flush=True)
            print(json.dumps(entry, ensure_ascii=False, indent=1), flush=True)
            if not entry.get("ok"):
                print("[BATCH] WARNING: scenario failed, continuing to next.", flush=True)
            time.sleep(2.0)
    finally:
        watcher.stop()
        kill_synchro_stale()

    summary = {"total": len(results), "ok_count": sum(1 for r in results if r.get("ok")),
               "results": results}
    out_json = os.path.join(REPORT_DIR, "_simtraffic_batch8_checkstate_runlog.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps({"summary": {"total": summary["total"], "ok_count": summary["ok_count"]},
                      "log": out_json}, ensure_ascii=False))

    if not args.skip_audit:
        audit = audit_simtraffic_batch_8_corrected(Path(REPORT_DIR))
        audit_json = os.path.join(REPORT_DIR, "_simtraffic_batch8_audit.json")
        with open(audit_json, "w", encoding="utf-8") as f:
            json.dump(audit, f, ensure_ascii=False, indent=2)
        print(json.dumps({
            "audit_summary": {
                "total_reports": audit["total_reports"],
                "valid_queue_reports": audit["valid_queue_reports"],
                "all_8_passed": audit["all_8_passed"],
            },
            "audit_log": audit_json,
        }, ensure_ascii=False))
        return 0 if (summary["ok_count"] == summary["total"] and audit["all_8_passed"]) else 1
    return 0 if summary["ok_count"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
