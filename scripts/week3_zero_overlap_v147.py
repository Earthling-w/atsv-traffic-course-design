# -*- coding: utf-8 -*-
"""ATSV v1.47 Week-3 driver: zero-overlap VISSIM 2026 build -> overlap gate -> real GUI F5 run -> per-facility KPIs.

Pipeline
  1. build_zero_overlap_inpx_from_template()  (v1.47 kit, native VISSIM 2026 template)
  2. normalize_inpx_to_native_schema()        (re-serialise links/connectors in native dialect,
                                               clip outer ends to the 1000 m Student-licence extent)
  3. check_vissim_link_overlap() == OVERLAP_PASS_ZERO + render_vissim_geometry_proof()
  4. launch Vissim260.exe maximized -> Ctrl+Q QuickMode -> F5 600 s -> Ctrl+S -> screenshot
  5. verify_fresh_vissim_output() (fresh .fzp / .results/*.db only)
  6. extract_per_facility_fzp_kpis() (F01..F05) + parse_vissim_fzp_kpis() (network)
"""
from __future__ import print_function

import ctypes
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.per_facility_kpi_and_report_v147 import FACILITY_LINK_GROUPS, extract_per_facility_fzp_kpis
from scripts.vissim_native_schema_v147 import normalize_inpx_to_native_schema, render_native_geometry_proof
from scripts.vissim_xml_and_kpi_v146 import parse_vissim_fzp_kpis, verify_fresh_vissim_output
from scripts.vissim_zero_overlap_builder_v147 import (
    TOTAL_COUPLED_DEMAND,
    build_zero_overlap_inpx_from_template,
    check_vissim_link_overlap,
    render_vissim_geometry_proof,
)

OUT = REPO_ROOT / "output" / "week3_vissim_v147"
RAW = OUT / "_kitraw"
TEMPLATE = REPO_ROOT / "output" / "week3_vissim_v146" / "Before.inpx"
WEEK2 = REPO_ROOT / "output" / "week2_rework_v147"
VISSIM_EXE = r"C:\path\to\software\traffic\VISSIM\Exe\Vissim260.exe"
RUN_WAIT_S = 240.0


def _handoff_sha():
    p = WEEK2 / "week2_handoff_v147.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8")).get("winner_network_sha256_16", "v147")
        except Exception:
            pass
    return "v147-pending-week2"


def build_models():
    OUT.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    sha = _handoff_sha()
    res = {"version": "v1.47", "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "template_inpx": str(TEMPLATE), "handoff_sha": sha, "scenarios": {}}
    for scen in ("Before", "After"):
        kitraw = RAW / ("kitraw_%s.inpx" % scen)
        binfo = build_zero_overlap_inpx_from_template(TEMPLATE, kitraw, scen, sha)
        dst = OUT / ("0662-DemoStudent-%s.inpx" % scen)
        ninfo = normalize_inpx_to_native_schema(kitraw, TEMPLATE, dst)
        gate = check_vissim_link_overlap(dst)
        proof = OUT / ("ATSV_v147_ZeroOverlap_Proof_%s.png" % scen)
        render_native_geometry_proof(
            dst, proof,
            "VISSIM 2026 Native Zero-Overlap Link Geometry - %s (3,880.80 veh/h coupled demand)" % scen)
        res["scenarios"][scen] = {
            "kit_build": binfo, "native_normalize": ninfo,
            "overlap_gate": gate, "proof_png": str(proof),
        }
    ok = all(v["overlap_gate"]["gate_status"] == "OVERLAP_PASS_ZERO" for v in res["scenarios"].values())
    res["overlap_gate_all"] = "OVERLAP_PASS_ZERO" if ok else "OVERLAP_FAIL"
    (OUT / "ATSV_v147_ZeroOverlap_BuildManifest.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "overlap_gate_all": res["overlap_gate_all"],
        "scenarios": {k: {"overlap": v["overlap_gate"]["gate_status"],
                          "overlap_count": v["overlap_gate"]["overlap_count"],
                          "checked_links": v["overlap_gate"]["checked_normal_links"],
                          "normal_links": v["kit_build"]["normal_links"],
                          "connectors": v["kit_build"]["connectors"],
                          "demand": v["kit_build"]["total_demand_veh_h"]}
                      for k, v in res["scenarios"].items()},
    }, indent=2, ensure_ascii=False))
    return res


def launch_real_vissim_f5_v147(vissim_exe, inpx_path, screenshot_path, run_wait_s=RUN_WAIT_S):
    """Launch Vissim260 maximized, QuickMode(Ctrl+Q) + F5, wait for fresh .fzp, Ctrl+S, screenshot, close."""
    from ctypes import wintypes
    from PIL import ImageGrab

    inpx_path = Path(inpx_path)
    t_epoch = time.time()
    t_mono = time.monotonic()
    res = {
        "mode": "REAL_GUI_F5_FZP",
        "inpx": str(inpx_path),
        "launch_epoch": t_epoch,
        "pid": None,
        "quickmode_sent": False,
        "f5_sent": False,
        "ctrl_s_sent": False,
        "screenshot_captured": False,
        "fzp_paths": [],
        "error": None,
    }
    if not os.path.isfile(vissim_exe):
        res["error"] = "VISSIM_EXE_MISSING"
        return res

    model_dir = inpx_path.parent
    results_dir = model_dir / (inpx_path.stem + ".results")
    results_dir.mkdir(parents=True, exist_ok=True)
    res["results_dir"] = str(results_dir)

    proc = subprocess.Popen([vissim_exe, str(inpx_path)], cwd=str(results_dir))
    res["pid"] = int(proc.pid)
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    CHILDPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _find_hwnd(pid, require_title=None):
        found = []

        def _cb(h, _lp):
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
            if int(pv.value) == int(pid) and user32.IsWindowVisible(h):
                tb = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(h, tb, 512)
                low = tb.value.lower()
                if "vissim" in low and (not require_title or require_title.lower() in low):
                    found.append((int(h), tb.value))
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return found[0] if found else (None, "")

    def _click_ignore(pid):
        clicked = [0]

        def _top(h, _lp):
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
            if int(pv.value) != int(pid) or not user32.IsWindowVisible(h):
                return True

            def _child(ch, _lp2):
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(ch, buf, 256)
                txt = buf.value.strip()
                if txt in ("忽略", "Ignore", "&Ignore") or "忽略" in txt:
                    user32.SendMessageW(ch, 0x00F5, 0, 0)
                    clicked[0] += 1
                return True

            user32.EnumChildWindows(h, CHILDPROC(_child), 0)
            return True

        user32.EnumWindows(WNDENUMPROC(_top), 0)
        return clicked[0]

    def _dismiss_32770(pid):
        closed = [0]

        def _cb(h, _lp):
            pv = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(h, ctypes.byref(pv))
            if int(pv.value) != int(pid) or not user32.IsWindowVisible(h):
                return True
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(h, cls, 128)
            if cls.value == "#32770":
                for ctrl in (2, 1):
                    btn = user32.GetDlgItem(h, ctrl)
                    if btn:
                        user32.SendMessageW(btn, 0x00F5, 0, 0)
                        closed[0] += 1
                        return True
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return closed[0]

    hwnd = None
    try:
        # VISSIM first shows a splash screen ("PTV Vissim 2026 (SP 03)") and then loads the network.
        # Only once the main window title carries the model file name is the canvas ready.
        deadline = time.monotonic() + 180.0
        while time.monotonic() < deadline and proc.poll() is None:
            hwnd, title = _find_hwnd(proc.pid, require_title=inpx_path.name)
            if hwnd:
                res["window_title"] = title
                break
            time.sleep(0.5)
        if hwnd:
            res["load_wait_s"] = round(time.monotonic() - t_mono, 1)
            time.sleep(6.0)  # let the network canvas finish drawing
            user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
            user32.SetForegroundWindow(hwnd)
            time.sleep(2.5)
            res["dialogs_dismissed"] = _dismiss_32770(proc.pid)
            res["ignored_dialogs"] = _click_ignore(proc.pid)
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.8)
            # close any open menu (e.g. recent-files popup) before sending shortcuts
            for _ in range(3):
                user32.keybd_event(0x1B, 0, 0, 0)
                user32.keybd_event(0x1B, 0, 2, 0)
                time.sleep(0.15)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            cx = int((rect.left + rect.right) / 2)
            cy = int((rect.top + rect.bottom) / 2)
            user32.SetCursorPos(cx, cy)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.6)
            # Ctrl+Q -> QuickMode
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x51, 0, 0, 0)
            user32.keybd_event(0x51, 0, 2, 0)
            user32.keybd_event(0x11, 0, 2, 0)
            time.sleep(1.2)
            res["quickmode_sent"] = True
            # F5 -> start simulation (real keyboard event with scan code)
            user32.keybd_event(0x74, 0x3F, 0, 0)
            time.sleep(0.15)
            user32.keybd_event(0x74, 0x3F, 2, 0)
            res["f5_sent"] = True

            wait_deadline = time.monotonic() + max(20.0, float(run_wait_s))
            last_size = -1
            stable_count = 0
            fzps = []
            f5_retries = 0
            t_f5 = time.monotonic()
            while time.monotonic() < wait_deadline:
                res["ignored_dialogs"] = res.get("ignored_dialogs", 0) + _click_ignore(proc.pid)
                fzps = []
                for search_root in (model_dir, results_dir):
                    if search_root.exists():
                        for p in search_root.glob("*.fzp"):
                            if p.stat().st_mtime > float(t_epoch) and p.stat().st_size > 100:
                                fzps.append(p)
                if fzps:
                    newest = max(fzps, key=lambda x: x.stat().st_mtime)
                    size = newest.stat().st_size
                    if size == last_size and size > 1000:
                        stable_count += 1
                        if stable_count >= 3:
                            break
                    else:
                        stable_count = 0
                    last_size = size
                elif time.monotonic() - t_f5 > 25.0 and f5_retries < 3:
                    # F5 may have been swallowed by a startup popup: refocus and retry
                    f5_retries += 1
                    t_f5 = time.monotonic()
                    user32.SetForegroundWindow(hwnd)
                    user32.keybd_event(0x1B, 0, 0, 0)
                    user32.keybd_event(0x1B, 0, 2, 0)
                    time.sleep(0.3)
                    user32.keybd_event(0x74, 0x3F, 0, 0)
                    time.sleep(0.15)
                    user32.keybd_event(0x74, 0x3F, 2, 0)
                time.sleep(2.0)
            res["f5_retries"] = f5_retries
            res["fzp_paths"] = [str(p) for p in fzps]
            res["fzp_sizes"] = {str(p.name): p.stat().st_size for p in fzps}

            # Ctrl+S to persist the model/results, then wait 5 seconds before closing
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.4)
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x53, 0, 0, 0)
            user32.keybd_event(0x53, 0, 2, 0)
            user32.keybd_event(0x11, 0, 2, 0)
            res["ctrl_s_sent"] = True
            time.sleep(5.0)
            try:
                screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                ImageGrab.grab().save(str(screenshot_path), format="PNG")
                res["screenshot_captured"] = True
            except Exception as exc:
                res["error"] = "SCREENSHOT_ERR:%s" % exc
        else:
            res["error"] = "VISSIM_WINDOW_NOT_FOUND"
    finally:
        if proc.poll() is None:
            if hwnd:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            time.sleep(4.0)
            if proc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(proc.pid))],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8.0)
    return res


def run_scenarios(only=None):
    build = json.loads((OUT / "ATSV_v147_ZeroOverlap_BuildManifest.json").read_text(encoding="utf-8"))
    manifest_path = OUT / "ATSV_v147_Week3_RealVissim_Manifest.json"
    manifest = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    manifest.setdefault("runs", {})
    manifest.setdefault("gates", {})
    manifest["version"] = "v1.47"
    manifest["build"] = build
    manifest["demand_veh_h"] = TOTAL_COUPLED_DEMAND

    for scen in ("Before", "After"):
        if only and scen not in only:
            continue
        inpx = OUT / ("0662-DemoStudent-%s.inpx" % scen)
        shot = OUT / ("real_f5_%s.png" % scen)
        # clean only this scenario's stale run artefacts so the fresh-output gate is unambiguous
        stem = "0662-DemoStudent-%s" % scen
        for old in list(OUT.glob(stem + "_*.fzp")) + list(OUT.glob(stem + "_*.err")) + \
                list(OUT.glob(stem + "*.inp0")) + list(OUT.glob(stem + "*.layx")):
            try:
                old.unlink()
            except OSError:
                pass
        rdir = OUT / (stem + ".results")
        if rdir.exists():
            import shutil
            shutil.rmtree(str(rdir), ignore_errors=True)
        res = launch_real_vissim_f5_v147(VISSIM_EXE, inpx, shot)
        # VISSIM Ctrl+S re-saves the model in place; prove the saved file is still zero-overlap
        res["post_run_overlap_gate"] = check_vissim_link_overlap(inpx)
        manifest["runs"][scen] = res
        for fp in res.get("fzp_paths", []):
            p = Path(fp)
            if p.parent != OUT and p.exists():
                target = OUT / p.name
                if not target.exists() or target.stat().st_mtime < p.stat().st_mtime:
                    target.write_bytes(p.read_bytes())
        gate = verify_fresh_vissim_output(OUT, "0662-DemoStudent-%s" % scen, float(res["launch_epoch"]),
                                          TOTAL_COUPLED_DEMAND)
        manifest["gates"][scen] = gate

    gates = manifest["gates"]
    all_ok = all(gates.get(s, {}).get("gate_status") == "FRESH_SIM_VERIFIED" for s in ("Before", "After"))
    manifest["fresh_sim_gate"] = {
        "gate_status": "FRESH_SIM_VERIFIED" if all_ok else "STALE_OR_UNRUN_FAIL",
        "scenarios": {k: v.get("gate_status") for k, v in gates.items()},
    }
    # per-facility KPI extraction from each scenario's newest fresh fzp
    per_fac = {}
    for scen in ("Before", "After"):
        g = gates.get(scen) or {}
        kpis = g.get("kpis") or {}
        fzp = kpis.get("source_file")
        if g.get("gate_status") == "FRESH_SIM_VERIFIED" and fzp and Path(fzp).exists():
            per_fac[scen] = extract_per_facility_fzp_kpis(Path(fzp))
        else:
            per_fac[scen] = None
    manifest["per_facility_kpis"] = per_fac
    manifest["generated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "gate": manifest["fresh_sim_gate"]["gate_status"],
        "runs": {k: {"pid": v.get("pid"), "load_wait_s": v.get("load_wait_s"), "quick": v.get("quickmode_sent"),
                     "f5": v.get("f5_sent"), "ctrl_s": v.get("ctrl_s_sent"),
                     "shot": v.get("screenshot_captured"), "fzp": v.get("fzp_sizes"),
                     "error": v.get("error")} for k, v in manifest["runs"].items()},
        "gates": {k: {"status": v.get("gate_status"), "db": v.get("fresh_db_count"),
                      "fzp": v.get("fresh_fzp_count"),
                      "kpi": {kk: vv for kk, vv in (v.get("kpis") or {}).items()
                              if kk in ("throughput_veh", "avg_delay_s", "avg_queue_m", "avg_travel_time_s",
                                        "avg_speed_kmh", "los")}}
                 for k, v in gates.items()},
        "per_facility": per_fac,
    }, indent=2, ensure_ascii=False))
    if not all_ok:
        raise SystemExit(2)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "build":
        build_models()
    elif cmd == "run":
        run_scenarios(only=sys.argv[2:] or None)
    else:
        build_models()
        run_scenarios()
