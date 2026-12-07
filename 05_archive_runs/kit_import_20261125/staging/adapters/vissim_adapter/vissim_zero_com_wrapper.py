# -*- coding: utf-8 -*-
from __future__ import annotations

import ctypes
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths
from core.desktop_guard import BaseDesktopDriver, IS_WINDOWS, ModalDialogWatchdog, terminate_whitelisted_process


def validate_inpx_student_limits(inpx_path: Path, max_sim_sec: int = 600) -> Dict[str, Any]:
    """Fail-Closed XML validator ensuring VISSIM 2026 Student Edition constraints."""
    target = Path(inpx_path)
    if not target.exists():
        raise FileNotFoundError("Missing .inpx file: %s" % target)
    tree = ET.parse(str(target))
    root = tree.getroot()
    sim_el = root.find(".//simulation")
    sim_period = float(sim_el.attrib.get("simPeriod", "600")) if sim_el is not None else 600.0
    rand_seed = int(sim_el.attrib.get("randSeed", "42")) if sim_el is not None else 42
    if sim_period > float(max_sim_sec):
        raise ValueError(
            "VISSIM Student Edition limit exceeded: simPeriod=%.1fs > %ds in %s"
            % (sim_period, max_sim_sec, target.name)
        )
    return {
        "valid": True,
        "inpx": str(target),
        "sim_period": sim_period,
        "rand_seed": rand_seed,
        "zero_com_enforced": True,
    }


def patch_inpx_seed_and_period(src_inpx: Path, dst_inpx: Path, rand_seed: int, sim_period: int = 600) -> Path:
    if sim_period > 600:
        raise ValueError("Cannot set simPeriod=%d > 600s for VISSIM Student Edition" % sim_period)
    tree = ET.parse(str(src_inpx))
    root = tree.getroot()
    sim_el = root.find(".//simulation")
    if sim_el is None:
        sim_el = ET.SubElement(root, "simulation")
    sim_el.set("randSeed", str(rand_seed))
    sim_el.set("simPeriod", str(sim_period))
    dst_inpx.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(dst_inpx), encoding="utf-8", xml_declaration=True)
    return dst_inpx


def parse_vissim_sqlite_results(db_path: Path) -> Dict[str, Any]:
    """Reflective SQLite parser for VISSIM .results/*.db outputs."""
    target = Path(db_path)
    if not target.exists():
        raise FileNotFoundError("VISSIM SQLite result DB not found: %s" % target)
    conn = sqlite3.connect(str(target))
    try:
        cur = conn.cursor()
        tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        summary: Dict[str, Any] = {"db_path": str(target), "tables": tables, "row_counts": {}}
        for t in tables:
            cnt = cur.execute('SELECT COUNT(*) FROM "%s"' % t.replace('"', '""')).fetchone()[0]
            summary["row_counts"][t] = int(cnt)
        return summary
    finally:
        conn.close()


class VissimZeroComRunner:
    """Zero-COM GUI auto-dispatcher replacing manual QuickMode + Play clicks."""

    VK_CONTROL = 0x11
    VK_Q = 0x51
    VK_F5 = 0x74
    KEYEVENTF_KEYUP = 0x0002

    def __init__(self, env_paths: Optional[Dict[str, Any]] = None) -> None:
        self.env_paths = env_paths or load_env_paths()
        self.vissim_exe = self.env_paths["vissim2026_exe"]
        self.limits = self.env_paths.get("vissim_student_limits", {"max_sim_sec": 600, "max_runtime_min": 45})
        self.desktop = BaseDesktopDriver("Vissim260.exe")

    def _send_hotkey_quickmode_and_play(self) -> None:
        if not IS_WINDOWS:
            return
        u32 = ctypes.windll.user32
        if self.desktop.hwnd:
            u32.SetForegroundWindow(self.desktop.hwnd)
            time.sleep(0.5)
        # Ctrl+Q (Quick Mode) -> F5 (Continuous Simulation Start)
        u32.keybd_event(self.VK_CONTROL, 0, 0, 0)
        u32.keybd_event(self.VK_Q, 0, 0, 0)
        u32.keybd_event(self.VK_Q, 0, self.KEYEVENTF_KEYUP, 0)
        u32.keybd_event(self.VK_CONTROL, 0, self.KEYEVENTF_KEYUP, 0)
        time.sleep(0.5)
        u32.keybd_event(self.VK_F5, 0, 0, 0)
        u32.keybd_event(self.VK_F5, 0, self.KEYEVENTF_KEYUP, 0)

    def run_single_inpx_unattended(self, inpx_path: Path, poll_timeout_sec: int = 900) -> Dict[str, Any]:
        validation = validate_inpx_student_limits(inpx_path, max_sim_sec=int(self.limits["max_sim_sec"]))
        if not IS_WINDOWS:
            return {"status": "mock_ok", "validation": validation}

        results_dir = inpx_path.parent / (inpx_path.stem + ".results")
        before_dbs = set(results_dir.glob("*.db")) if results_dir.exists() else set()
        watchdog = ModalDialogWatchdog(("Vissim260.exe",))
        watchdog.start()
        proc = subprocess.Popen([self.vissim_exe, str(inpx_path)])
        try:
            self.desktop.dock_left_mandatory()
            time.sleep(3.0)
            self._send_hotkey_quickmode_and_play()

            deadline = time.time() + min(poll_timeout_sec, int(self.limits["max_runtime_min"]) * 60)
            newest_db: Optional[Path] = None
            while time.time() < deadline:
                if results_dir.exists():
                    current = set(results_dir.glob("*.db"))
                    created = current - before_dbs
                    if created:
                        cand = max(created, key=lambda p: p.stat().st_mtime)
                        # Wait until size stabilizes (simulation write finished)
                        sz1 = cand.stat().st_size
                        time.sleep(2.0)
                        if cand.exists() and cand.stat().st_size == sz1 and sz1 > 0:
                            newest_db = cand
                            break
                time.sleep(2.0)

            if newest_db is None:
                raise TimeoutError("VISSIM simulation did not emit .results/*.db within timeout.")
            return {
                "status": "ok",
                "validation": validation,
                "result_db": str(newest_db),
                "sqlite_summary": parse_vissim_sqlite_results(newest_db),
                "watchdog_events": watchdog.stop(),
            }
        finally:
            watchdog.stop()
            try:
                proc.terminate()
            except Exception:
                pass
            terminate_whitelisted_process("Vissim260.exe")
