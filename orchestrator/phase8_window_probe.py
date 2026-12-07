# -*- coding: utf-8 -*-
"""One-off probe: locate the VISSIM '消息' window in the window tree (pure ctypes)."""

import ctypes
import json
import subprocess
import time
from pathlib import Path

VISSIM_EXE = r"C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe"
WORK = Path(__file__).resolve().parent.parent / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase8"
OUT = Path(__file__).resolve().parent.parent / "reports_v1_00_sim_real" / "artifacts" / "phase8_window_probe.json"

U32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def title(h):
    n = U32.GetWindowTextLengthW(h)
    if n <= 0:
        return ""
    b = ctypes.create_unicode_buffer(n + 2)
    U32.GetWindowTextW(h, b, n + 2)
    return b.value.strip()


def cls(h):
    b = ctypes.create_unicode_buffer(256)
    U32.GetClassNameW(h, b, 256)
    return b.value


def rect(h):
    r = (ctypes.c_long * 4)()
    U32.GetWindowRect(h, ctypes.byref(r))
    return [r[0], r[1], r[2], r[3]]


def children(h):
    out = []

    def cb(c, _l):
        out.append(int(c))
        return True

    U32.EnumChildWindows(h, WNDENUMPROC(cb), 0)
    return out


def top_level():
    out = []

    def cb(h, _l):
        out.append(int(h))
        return True

    U32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"], capture_output=True, text=True)
time.sleep(2.0)
proc = subprocess.Popen([VISSIM_EXE, str(WORK / "HXL_Xifeng_BASE.inpx")], cwd=str(WORK))

shown = False
filter_hwnd = 0
deadline = time.time() + 120
while time.time() < deadline:
    for h in top_level():
        t = title(h)
        if "初始化过滤器" in t:
            filter_hwnd = h
            if not shown:
                for c in children(h):
                    if "显示" in title(c):
                        U32.PostMessageW(c, 0x00F5, 0, 0)
                        shown = True
                        break
    if shown:
        break
    time.sleep(1.0)

time.sleep(2.5)

report = {"filter_hwnd": filter_hwnd, "filter_title": title(filter_hwnd),
          "filter_children": [], "msg_candidates": []}

for c in children(filter_hwnd):
    report["filter_children"].append({"hwnd": c, "cls": cls(c), "title": title(c), "rect": rect(c)})

report["filter_children_of_top"] = []
for h in top_level():
    if filter_hwnd and (U32.GetParent(h) == filter_hwnd):
        report["filter_children_of_top"].append({"hwnd": h, "cls": cls(h), "title": title(h)})

for h in top_level():
    t = title(h)
    if "消息" in t:
        p = ctypes.c_ulong(0)
        U32.GetWindowThreadProcessId(h, ctypes.byref(p))
        report["msg_candidates"].append({
            "hwnd": h, "cls": cls(h), "title": t, "pid": int(p.value),
            "rect": rect(h), "is_visible": bool(U32.IsWindowVisible(h)),
            "parent": int(U32.GetParent(h) or 0),
            "owner": int(U32.GetWindow(h, 4) or 0),
            "children": [{"hwnd": c, "cls": cls(c), "title": title(c)} for c in children(h)][:12],
        })

# deep search inside main window for a listview titled 消息
main_candidates = []
for h in top_level():
    r = rect(h)
    if (r[2] - r[0]) >= 1200 and (r[3] - r[1]) >= 700:
        p = ctypes.c_ulong(0)
        U32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if int(p.value) == proc.pid:
            main_candidates.append({"hwnd": h, "cls": cls(h), "title": title(h), "rect": r,
                                    "child_count": len(children(h))})
report["main_candidates"] = main_candidates

OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: (v if k != "filter_children" else len(v)) for k, v in report.items()
                  if k in ("filter_title", "filter_children", "msg_candidates", "main_candidates")},
                 ensure_ascii=False)[:2000])

subprocess.run(["taskkill", "/F", "/IM", "Vissim260.exe", "/T"], capture_output=True, text=True)
