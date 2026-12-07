# -*- coding: utf-8 -*-
"""Phase 8 v2 runner: click '&显示' on '初始化过滤器', then read the in-frame '消息'
SysListView32 rows verbatim via LVM_GETITEMTEXTW, close the panel, then Ctrl+Q -> F5.

Pure ctypes. Zero UIA, zero COM, zero ElementTree re-serialisation.
"""

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

VISSIM_EXE = r"C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe"
WORK_DIR = Path(os.environ.get(
    "PHASE8_WORK",
    str(Path(__file__).resolve().parent.parent / "projects/hxl_course_design_v1_00/vissim_models_phase8")))
ART = Path(__file__).resolve().parent.parent / "reports_v1_00_sim_real" / "artifacts"

U32 = ctypes.windll.user32
K32 = ctypes.windll.kernel32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_SETTEXT = 0x000C
BM_CLICK = 0x00F5
IDOK = 1
VK_CONTROL = 0x11
VK_Q = 0x51
VK_F5 = 0x74
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

LVM_GETITEMCOUNT = 0x1004
LVM_GETITEMTEXTW = 0x1073
HDR_GETITEMCOUNT = 0x1200
LVIF_TEXT = 0x0001
PROCESS_ALL = 0x001F0FFF
MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
PAGE_RW = 0x04

OUT_EXTS = ("db", "att", "rsr", "kna", "npe", "fzp", "err")

# --- 64-bit safe prototypes (ctypes defaults to 32-bit int and truncates pointers) ---
K32.OpenProcess.restype = ctypes.c_void_p
K32.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
K32.VirtualAllocEx.restype = ctypes.c_void_p
K32.VirtualAllocEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                               ctypes.c_uint, ctypes.c_uint]
K32.WriteProcessMemory.restype = ctypes.c_int
K32.WriteProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
K32.ReadProcessMemory.restype = ctypes.c_int
K32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
K32.CloseHandle.argtypes = [ctypes.c_void_p]
U32.SendMessageW.restype = ctypes.c_ssize_t
U32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
U32.FindWindowExW.restype = ctypes.c_void_p
U32.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
U32.GetParent.restype = ctypes.c_void_p
U32.GetParent.argtypes = [ctypes.c_void_p]


def _t(h):
    n = U32.GetWindowTextLengthW(h)
    if n <= 0:
        return ""
    b = ctypes.create_unicode_buffer(n + 2)
    U32.GetWindowTextW(h, b, n + 2)
    return b.value.strip()


def _c(h):
    b = ctypes.create_unicode_buffer(256)
    U32.GetClassNameW(h, b, 256)
    return b.value


def _kids(h):
    out = []

    def cb(c, _l):
        out.append(int(c))
        return True

    U32.EnumChildWindows(h, WNDENUMPROC(cb), 0)
    return out


def _tops(pid=None, visible=True):
    out = []

    def cb(h, _l):
        if pid is not None:
            p = ctypes.c_ulong(0)
            U32.GetWindowThreadProcessId(h, ctypes.byref(p))
            if int(p.value) != int(pid):
                return True
        if visible and not U32.IsWindowVisible(h):
            return True
        out.append(int(h))
        return True

    U32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def _click(h, wants):
    for k in _kids(h):
        t = _t(k)
        if any(w in t for w in wants):
            U32.PostMessageW(k, BM_CLICK, 0, 0)
            return t
    return None


def _key(vk, down=True):
    U32.keybd_event(vk, 0, 0 if down else KEYEVENTF_KEYUP, 0)


class LVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", ctypes.c_uint), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
        ("state", ctypes.c_uint), ("stateMask", ctypes.c_uint), ("pszText", ctypes.c_void_p),
        ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("lParam", ctypes.c_ssize_t),
        ("iIndent", ctypes.c_int), ("iGroupId", ctypes.c_int), ("cColumns", ctypes.c_uint),
        ("puColumns", ctypes.c_void_p), ("piColFmt", ctypes.c_void_p), ("iGroup", ctypes.c_int),
    ]


def read_listview(hlist, pid):
    n_items = int(U32.SendMessageW(hlist, LVM_GETITEMCOUNT, 0, 0))
    if n_items <= 0:
        return []
    n_cols = 5
    hdr = U32.FindWindowExW(hlist, 0, "SysHeader32", None)
    if hdr:
        n_cols = max(1, int(U32.SendMessageW(hdr, HDR_GETITEMCOUNT, 0, 0)))
    hproc = K32.OpenProcess(PROCESS_ALL, False, pid)
    if not hproc:
        return []
    buf_sz = 4096
    rlv = K32.VirtualAllocEx(hproc, None, ctypes.sizeof(LVITEMW), MEM_COMMIT | MEM_RESERVE, PAGE_RW)
    rtx = K32.VirtualAllocEx(hproc, None, buf_sz * 2, MEM_COMMIT | MEM_RESERVE, PAGE_RW)
    if not rlv or not rtx:
        K32.CloseHandle(hproc)
        return []
    rows = []
    try:
        for i in range(n_items):
            row = []
            for c in range(n_cols):
                lv = LVITEMW()
                lv.mask = LVIF_TEXT
                lv.iItem = i
                lv.iSubItem = c
                lv.pszText = rtx
                lv.cchTextMax = buf_sz - 1
                K32.WriteProcessMemory(hproc, ctypes.c_void_p(rlv), ctypes.byref(lv),
                                       ctypes.sizeof(LVITEMW), None)
                U32.SendMessageW(hlist, LVM_GETITEMTEXTW, i, ctypes.c_ssize_t(rlv))
                buf = ctypes.create_unicode_buffer(buf_sz)
                K32.ReadProcessMemory(hproc, ctypes.c_void_p(rtx), buf, buf_sz * 2, None)
                row.append(buf.value.strip())
            rows.append(row)
    finally:
        K32.CloseHandle(hproc)
    return rows


def scan(watch, ts):
    out = {e: [] for e in OUT_EXTS}
    for ext in OUT_EXTS:
        for fp in sorted(Path(watch).rglob("*." + ext)):
            st = fp.stat()
            if st.st_mtime >= ts and st.st_size > 0:
                rec = {"path": str(fp), "size_bytes": st.st_size}
                if ext == "err":
                    rec["preview"] = fp.read_text(encoding="utf-8-sig", errors="replace")[:2000]
                out[ext].append(rec)
    return out


def shot(p):
    try:
        from PIL import ImageGrab
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        ImageGrab.grab().save(str(p))
        return True
    except Exception:
        return False


def run(name, budget=260.0):
    inpx = WORK_DIR / name
    stem = inpx.stem
    tag = WORK_DIR.name.replace("vissim_models_", "") or "work"
    diag = ART / "phase8_diag"
    diag.mkdir(parents=True, exist_ok=True)
    subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"], capture_output=True, text=True)
    time.sleep(2.5)

    ts = time.time()
    proc = subprocess.Popen([VISSIM_EXE, str(inpx)], cwd=str(WORK_DIR))
    saved_target = WORK_DIR / (stem + "_saved.inpx")

    events = []
    shown = False
    main = 0
    rows = []
    panel_hwnd = 0
    listview_reads = []
    panel_closed = False
    f5_sent = False
    f5_ts = 0.0
    saved_once = False
    deadline = ts + budget

    while time.time() < deadline:
        if proc.poll() is not None:
            events.append({"action": "process_exited", "code": proc.returncode})
            break

        for h in _tops(proc.pid):
            r = (ctypes.c_long * 4)()
            U32.GetWindowRect(h, ctypes.byref(r))
            if (r[2] - r[0]) >= 1200 and (r[3] - r[1]) >= 700:
                main = h
            if "初始化过滤器" in _t(h) and not shown:
                hit = _click(h, ["显示"])
                if hit:
                    shown = True
                    events.append({"action": "clicked_show", "button": hit})
                    time.sleep(2.0)
                    shot(diag / (tag + "_" + stem + "_init_filter_revealed.png"))

        if main and not rows:
            for top in _tops(proc.pid):
                found = []
                for k in [top] + _kids(top):
                    if "SysListView32" in _c(k):
                        found.append(k)
                for k in found:
                    kc = _c(k)
                    cnt = int(U32.SendMessageW(k, LVM_GETITEMCOUNT, 0, 0))
                    listview_reads.append({"top": top, "top_title": _t(top), "hwnd": k,
                                           "cls": kc, "count": cnt})
                    got = read_listview(k, proc.pid)
                    if got:
                        rows = got
                        listview_reads[-1]["rows"] = len(got)
                        listview_reads[-1]["cols"] = len(got[0])
                        events.append({"action": "listview_rows_read", "rows": len(got)})
                        shot(diag / (tag + "_" + stem + "_msg_window.png"))
                        panel_hwnd = k
                        break
                if rows:
                    break

        if rows and main and not panel_closed:
            p = panel_hwnd
            guard = 0
            while p and U32.GetParent(p) and U32.GetParent(p) != main and guard < 6:
                p = U32.GetParent(p)
                guard += 1
            if p:
                rect_p = (ctypes.c_long * 4)()
                U32.GetWindowRect(p, ctypes.byref(rect_p))
                events.append({"action": "msg_panel_candidate", "hwnd": p, "cls": _c(p),
                               "title": _t(p), "rect": list(rect_p)})
                U32.PostMessageW(p, WM_CLOSE, 0, 0)
                time.sleep(1.0)
                # fallback: click the panel close X at its top-right corner
                x = rect_p[2] - 12
                y = rect_p[1] + 12
                U32.SetForegroundWindow(p)
                U32.SetCursorPos(x, y)
                U32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                U32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                panel_closed = True
                events.append({"action": "closed_msg_panel", "hwnd": p})
                time.sleep(1.2)

        for h in _tops(proc.pid):
            if "另存为" in _t(h) and not saved_once:
                cb_ex = U32.FindWindowExW(h, 0, "ComboBoxEx32", None)
                cb = U32.FindWindowExW(cb_ex, 0, "ComboBox", None) if cb_ex else 0
                ed = U32.FindWindowExW(cb, 0, "Edit", None) if cb else U32.FindWindowExW(h, 0, "Edit", None)
                if ed:
                    U32.SendMessageW(ed, WM_SETTEXT, 0, ctypes.c_wchar_p(str(saved_target)))
                    time.sleep(0.4)
                    U32.SendMessageW(h, WM_COMMAND, IDOK, 0)
                    saved_once = True
                    events.append({"action": "saved_valid_inpx_once", "path": str(saved_target)})

        if main and not f5_sent and ts and (time.time() - ts) >= 24.0 and (rows or (time.time() - ts) > 90.0):
            r = (ctypes.c_long * 4)()
            U32.GetWindowRect(main, ctypes.byref(r))
            cx = int(r[0] + (r[2] - r[0]) * 0.55)
            cy = int(r[1] + (r[3] - r[1]) * 0.55)
            U32.SetForegroundWindow(main)
            time.sleep(0.5)
            U32.SetCursorPos(cx, cy)
            U32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            U32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.4)
            _key(VK_CONTROL, True)
            _key(VK_Q, True)
            _key(VK_Q, False)
            _key(VK_CONTROL, False)
            time.sleep(0.5)
            _key(VK_F5, True)
            _key(VK_F5, False)
            f5_sent = True
            f5_ts = time.time()
            events.append({"action": "sent_ctrl_q_and_f5"})
            time.sleep(14.0)
            shot(diag / (tag + "_" + stem + "_post_f5_screen.png"))

        outs = scan(WORK_DIR, ts)
        if any(outs[e] for e in ("db", "att", "rsr", "kna", "npe")):
            time.sleep(4.0)
            break
        if f5_sent and (time.time() - f5_ts) > 120.0:
            break
        time.sleep(1.2)

    if main:
        U32.PostMessageW(main, WM_CLOSE, 0, 0)
        time.sleep(3.5)
    subprocess.run(["taskkill", "/F", "/PID", str(proc.pid), "/T"], capture_output=True, text=True)
    time.sleep(2.5)

    outs = scan(WORK_DIR, ts)
    return {
        "model": name,
        "ok": any(outs[e] for e in ("db", "att", "rsr", "kna", "npe")),
        "filter_revealed": shown,
        "msg_panel_closed": panel_closed,
        "saved_inpx_once": saved_once,
        "f5_sent": f5_sent,
        "msg_rows": rows,
        "listview_reads": listview_reads,
        "events": events,
        "outputs": outs,
        "work_files": sorted(p.name for p in WORK_DIR.iterdir()),
    }


def main():
    names = sys.argv[1:] or ["HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"]
    out_rows = []
    for n in names:
        res = run(n)
        out_rows.append(res)
        p = ART / ("phase8_%s_%s_diag_result.json" % (WORK_DIR.name.replace("vissim_models_", ""), Path(n).stem))
        p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[PHASE8v2] %s ok=%s show=%s rows=%d closed=%s saved=%s f5=%s" % (
            n, res["ok"], res["filter_revealed"], len(res["msg_rows"]),
            res["msg_panel_closed"], res["saved_inpx_once"], res["f5_sent"]), flush=True)
        print("[PHASE8v2] outs=%s" % {k: len(v) for k, v in res["outputs"].items()}, flush=True)
    s = ART / "phase8_diag_summary.json"
    s.write_text(json.dumps({"models": out_rows, "ok_count": sum(1 for r in out_rows if r["ok"]),
                             "total": len(out_rows)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[PHASE8v2] summary -> %s" % s, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
