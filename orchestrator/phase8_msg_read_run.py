# -*- coding: utf-8 -*-
"""Phase 8 diagnostic runner: reveal VISSIM '初始化过滤器' via '&显示', read the modal
'消息' list verbatim (pure ctypes: clipboard copy first, LVM_GETITEMTEXTW fallback),
then focus canvas -> Ctrl+Q -> F5, saving a valid *.inpx once if '另存为' appears.

Zero UIA, zero COM, zero ElementTree XML re-serialisation.
"""

import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

VISSIM_EXE = r"C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe"
WORK_DIR = Path(__file__).resolve().parent.parent / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase8"
ART = Path(__file__).resolve().parent.parent / "reports_v1_00_sim_real" / "artifacts"

U32 = ctypes.windll.user32
K32 = ctypes.windll.kernel32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

WM_SETTEXT = 0x000C
WM_COMMAND = 0x0111
WM_CLOSE = 0x0010
BM_CLICK = 0x00F5
IDOK = 1
VK_CONTROL = 0x11
VK_Q = 0x51
VK_F5 = 0x74
VK_A = 0x41
VK_C = 0x43
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
CF_UNICODETEXT = 13

OUT_EXTS = ("db", "att", "rsr", "kna", "npe", "fzp", "err")


def _title(hwnd: int) -> str:
    n = U32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 2)
    U32.GetWindowTextW(hwnd, buf, n + 2)
    return buf.value.strip()


def _cls(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    U32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _children(hwnd: int) -> List[int]:
    out: List[int] = []

    def cb(h, _lp):
        out.append(int(h))
        return True

    U32.EnumChildWindows(hwnd, WNDENUMPROC(cb), 0)
    return out


def _windows_of_pid(pid: int, visible_only: bool = True) -> List[int]:
    out: List[int] = []

    def cb(h, _lp):
        p = ctypes.c_ulong(0)
        U32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if int(p.value) == int(pid):
            if not visible_only or U32.IsWindowVisible(h):
                out.append(int(h))
        return True

    U32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def _click_text(hwnd: int, wanted: List[str]) -> Optional[str]:
    for ch in _children(hwnd):
        t = _title(ch)
        if any(w in t for w in wanted):
            U32.PostMessageW(ch, BM_CLICK, 0, 0)
            return t
    return None


def _key(vk: int, down: bool = True) -> None:
    U32.keybd_event(vk, 0, 0 if down else KEYEVENTF_KEYUP, 0)


def _clear_clipboard() -> None:
    if U32.OpenClipboard(None):
        U32.EmptyClipboard()
        U32.CloseClipboard()


def _grab_clipboard_text() -> str:
    if not U32.OpenClipboard(None):
        return ""
    try:
        h = U32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = K32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            K32.GlobalUnlock(h)
    finally:
        U32.CloseClipboard()


class LVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", ctypes.c_uint),
        ("iItem", ctypes.c_int),
        ("iSubItem", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("stateMask", ctypes.c_uint),
        ("pszText", ctypes.c_void_p),
        ("cchTextMax", ctypes.c_int),
        ("iImage", ctypes.c_int),
        ("lParam", ctypes.c_ssize_t),
        ("iIndent", ctypes.c_int),
        ("iGroupId", ctypes.c_int),
        ("cColumns", ctypes.c_uint),
        ("puColumns", ctypes.c_void_p),
        ("piColFmt", ctypes.c_void_p),
        ("iGroup", ctypes.c_int),
    ]


def _read_listview_remote(hlist: int, pid: int) -> List[List[str]]:
    LVM_GETITEMCOUNT = 0x1004
    LVM_GETITEMTEXTW = 0x1073
    HDR_GETITEMCOUNT = 0x1200
    LVIF_TEXT = 0x0001
    PROCESS_ALL = 0x001F0FFF
    MEM_COMMIT = 0x1000
    MEM_RESERVE = 0x2000
    PAGE_RW = 0x04

    n_items = int(U32.SendMessageW(hlist, LVM_GETITEMCOUNT, 0, 0))
    n_cols = 5
    hdr = U32.FindWindowExW(hlist, 0, "SysHeader32", None)
    if hdr:
        n_cols = max(1, int(U32.SendMessageW(hdr, HDR_GETITEMCOUNT, 0, 0)))

    hproc = K32.OpenProcess(PROCESS_ALL, False, pid)
    if not hproc:
        return []
    buf_sz = 2048
    remote_lv = K32.VirtualAllocEx(hproc, None, ctypes.sizeof(LVITEMW),
                                   MEM_COMMIT | MEM_RESERVE, PAGE_RW)
    remote_txt = K32.VirtualAllocEx(hproc, None, buf_sz * 2,
                                    MEM_COMMIT | MEM_RESERVE, PAGE_RW)
    rows: List[List[str]] = []
    try:
        for i in range(n_items):
            row: List[str] = []
            for c in range(n_cols):
                lv = LVITEMW()
                lv.mask = LVIF_TEXT
                lv.iItem = i
                lv.iSubItem = c
                lv.pszText = remote_txt
                lv.cchTextMax = buf_sz - 1
                K32.WriteProcessMemory(hproc, remote_lv, ctypes.byref(lv),
                                       ctypes.sizeof(LVITEMW), None)
                U32.SendMessageW(hlist, LVM_GETITEMTEXTW, i, remote_lv)
                buf = ctypes.create_unicode_buffer(buf_sz)
                K32.ReadProcessMemory(hproc, remote_txt, buf, buf_sz * 2, None)
                row.append(buf.value.strip())
            rows.append(row)
    finally:
        K32.CloseHandle(hproc)
    return rows


def scan_outputs(watch: Path, ts: float) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {e: [] for e in OUT_EXTS}
    for ext in OUT_EXTS:
        for fp in sorted(watch.rglob("*." + ext)):
            st = fp.stat()
            if st.st_mtime >= ts and st.st_size > 0:
                rec: Dict[str, Any] = {"path": str(fp), "size_bytes": st.st_size}
                if ext == "err":
                    rec["preview"] = fp.read_text(encoding="utf-8-sig", errors="replace")[:2000]
                out[ext].append(rec)
    return out


def _shot(path: Path) -> bool:
    try:
        from PIL import ImageGrab
        path.parent.mkdir(parents=True, exist_ok=True)
        ImageGrab.grab().save(str(path))
        return True
    except Exception:
        return False


def _read_message_window(h: int, pid: int, events: List[Dict[str, Any]]) -> Dict[str, Any]:
    kids = _children(h)
    texts = [_title(k) for k in kids if _title(k)]
    lv = next((k for k in kids if _cls(k) == "SysListView32"), 0)
    raw = ""
    rows: List[List[str]] = []
    if lv:
        U32.SetForegroundWindow(h)
        time.sleep(0.4)
        rect = (ctypes.c_long * 4)()
        U32.GetWindowRect(lv, ctypes.byref(rect))
        cx = (rect[0] + rect[2]) // 2
        cy = (rect[1] + rect[3]) // 2
        U32.SetCursorPos(cx, cy)
        U32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        U32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.3)
        _clear_clipboard()
        _key(VK_CONTROL, True)
        _key(VK_A, True)
        _key(VK_A, False)
        _key(VK_C, True)
        _key(VK_C, False)
        _key(VK_CONTROL, False)
        time.sleep(1.0)
        raw = _grab_clipboard_text()
        events.append({"action": "clipboard_copy", "chars": len(raw)})
        if not raw:
            rows = _read_listview_remote(lv, pid)
            events.append({"action": "lvm_fallback", "rows": len(rows)})
    return {"child_texts": texts, "raw_text": raw, "rows": rows}


def run_model(name: str, budget_sec: float = 260.0) -> Dict[str, Any]:
    inpx = WORK_DIR / name
    stem = inpx.stem
    diag = ART / "phase8_diag"
    diag.mkdir(parents=True, exist_ok=True)

    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"], capture_output=True, text=True)
    time.sleep(2.5)

    launch_ts = time.time()
    proc = subprocess.Popen([VISSIM_EXE, str(inpx)], cwd=str(WORK_DIR))
    saved_target = WORK_DIR / (stem + "_saved.inpx")

    events: List[Dict[str, Any]] = []
    msg_info: Dict[str, Any] = {}
    shown = False
    saved_once = False
    msg_seen = False
    msg_closed = False
    f5_sent = False
    f5_ts = 0.0
    main_hwnd = 0
    deadline = launch_ts + budget_sec

    while time.time() < deadline:
        if proc.poll() is not None:
            events.append({"action": "process_exited", "code": proc.returncode})
            break

        for h in _windows_of_pid(proc.pid):
            t = _title(h)
            rect = (ctypes.c_long * 4)()
            U32.GetWindowRect(h, ctypes.byref(rect))
            if (rect[2] - rect[0]) >= 1200 and (rect[3] - rect[1]) >= 700:
                main_hwnd = h

            if "初始化过滤器" in t:
                if not shown:
                    hit = _click_text(h, ["显示"])
                    if hit:
                        shown = True
                        events.append({"title": t, "action": "clicked_show", "button": hit})
                        time.sleep(1.8)
                        _shot(diag / (stem + "_init_filter_revealed.png"))

            if ("消息" in t) and not msg_seen:
                msg_seen = True
                _shot(diag / (stem + "_msg_window.png"))
                msg_info = _read_message_window(h, proc.pid, events)
                events.append({"title": t, "action": "msg_window_read",
                               "rows": len(msg_info.get("rows", []))})

            if ("消息" in t) and msg_seen and not msg_closed:
                U32.PostMessageW(h, WM_CLOSE, 0, 0)
                msg_closed = True
                events.append({"action": "closed_msg_window"})
                time.sleep(1.5)

            if "初始化过滤器" in t and shown:
                hit = _click_text(h, ["忽略", "Ignore"])
                if hit:
                    events.append({"title": t, "action": "clicked_ignore", "button": hit})

            if "另存为" in t and not saved_once:
                cb_ex = U32.FindWindowExW(h, 0, "ComboBoxEx32", None)
                cb = U32.FindWindowExW(cb_ex, 0, "ComboBox", None) if cb_ex else 0
                edit = U32.FindWindowExW(cb, 0, "Edit", None) if cb else U32.FindWindowExW(h, 0, "Edit", None)
                if edit:
                    U32.SendMessageW(edit, WM_SETTEXT, 0, ctypes.c_wchar_p(str(saved_target)))
                    time.sleep(0.4)
                    U32.SendMessageW(h, WM_COMMAND, IDOK, 0)
                    saved_once = True
                    events.append({"title": t, "action": "saved_valid_inpx_once",
                                   "path": str(saved_target)})

        if main_hwnd and not f5_sent and (time.time() - launch_ts) >= 24.0:
            rect = (ctypes.c_long * 4)()
            U32.GetWindowRect(main_hwnd, ctypes.byref(rect))
            cx = int(rect[0] + (rect[2] - rect[0]) * 0.55)
            cy = int(rect[1] + (rect[3] - rect[1]) * 0.55)
            U32.SetForegroundWindow(main_hwnd)
            time.sleep(0.5)
            U32.SetCursorPos(cx, cy)
            U32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            U32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.4)
            _key(VK_CONTROL, True)
            _key(VK_Q, True)
            _key(VK_Q, False)
            _key(VK_CONTROL, False)
            time.sleep(0.4)
            _key(VK_F5, True)
            _key(VK_F5, False)
            f5_sent = True
            f5_ts = time.time()
            events.append({"action": "sent_ctrl_q_and_f5"})
            time.sleep(13.0)
            _shot(diag / (stem + "_post_f5_screen.png"))

        outs = scan_outputs(WORK_DIR, launch_ts)
        if any(outs[e] for e in ("db", "att", "rsr", "kna", "npe")):
            time.sleep(4.0)
            break
        if f5_sent and (time.time() - f5_ts) > 120.0:
            break
        time.sleep(1.5)

    if main_hwnd:
        U32.PostMessageW(main_hwnd, WM_CLOSE, 0, 0)
        time.sleep(3.5)
    subprocess.run(["taskkill", "/F", "/PID", str(proc.pid), "/T"], capture_output=True, text=True)
    time.sleep(2.5)

    outs = scan_outputs(WORK_DIR, launch_ts)
    return {
        "model": name,
        "ok": any(outs[e] for e in ("db", "att", "rsr", "kna", "npe")),
        "filter_revealed": shown,
        "msg_window_seen": msg_seen,
        "msg_window_closed": msg_closed,
        "saved_inpx_once": saved_once,
        "msg": msg_info,
        "f5_sent": f5_sent,
        "events": events,
        "outputs": outs,
        "work_files": sorted(p.name for p in WORK_DIR.iterdir()),
    }


def main() -> int:
    names = sys.argv[1:] or ["HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"]
    rows = []
    for n in names:
        res = run_model(n)
        rows.append(res)
        out = ART / ("phase8_%s_diag_result.json" % Path(n).stem)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[PHASE8] %s ok=%s reveal=%s saved=%s rows=%s raw=%s cb=%s" % (
            n, res["ok"], res["filter_revealed"], res["saved_inpx_once"],
            len(res["msg"].get("rows", [])), len(res["msg"].get("raw_text", "")),
            res["msg_window_closed"]), flush=True)
        print("[PHASE8] outs=%s" % {k: len(v) for k, v in res["outputs"].items()}, flush=True)
    summary = ART / "phase8_diag_summary.json"
    summary.write_text(json.dumps({"models": rows,
                                   "ok_count": sum(1 for r in rows if r["ok"]),
                                   "total": len(rows)}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    print("[PHASE8] summary -> %s" % summary, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
