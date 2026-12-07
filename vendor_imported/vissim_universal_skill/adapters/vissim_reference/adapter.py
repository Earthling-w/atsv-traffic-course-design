"""Zero-COM, Fail-Closed PTV Vissim 2026 (SP 03) Student Edition Adapter (v2.0).

v2.0 Fixes (S17 P0-4 / ISSUE-05 / ISSUE-16):
- Eliminates cwd-dependent path drift via deterministic root resolution:
  explicit arg > VISSIM_CONFIG_ROOT env > kit_root/config > repo_root/config.
- register_vissim_adapter() accepts explicit runs_root & config_root so dry-run
  and production runs never pollute the kit directory.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

_HERE = Path(__file__).resolve()
_KIT_ROOT = _HERE.parents[2] if len(_HERE.parents) >= 3 else _HERE.parent
for _cand in (
    _KIT_ROOT.parent.parent / "scripts",
    _KIT_ROOT.parent / "scripts",
    _HERE.parents[4] / "scripts" if len(_HERE.parents) >= 5 else _KIT_ROOT / "scripts",
    Path.cwd() / "scripts",
):
    if _cand.exists() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from vissim_inpx_validator import validate_inpx
from vissim_runset_manager import RunsetManager
from vissim_sqlite_verifier import aggregate_runset_dbs


def resolve_config_file(
    explicit: Optional[Path | str],
    default_filename: str,
    config_root: Optional[Path | str] = None,
) -> Path:
    """Deterministic resolution: explicit > config_root > VISSIM_CONFIG_ROOT > kit/config > repo/config."""
    if explicit is not None:
        ep = Path(explicit)
        if ep.is_absolute() or ep.exists():
            return ep
    roots: List[Path] = []
    if config_root is not None:
        roots.append(Path(config_root))
    env_root = os.environ.get("VISSIM_CONFIG_ROOT", "").strip()
    if env_root:
        roots.append(Path(env_root))
    roots.extend([
        _KIT_ROOT / "config",
        _KIT_ROOT.parent.parent / "config",
        Path.cwd() / "config",
    ])
    for r in roots:
        cand = r / default_filename
        if cand.exists():
            return cand
    return (roots[0] / default_filename) if roots else Path("config") / default_filename


class VissimAdapter:
    """Zero-COM desktop automation adapter for PTV Vissim 2026 Student Edition."""

    adapter_name = "vissim_reference"

    def __init__(
        self,
        config_path: Optional[Path | str] = None,
        calibers_path: Optional[Path | str] = None,
        atlas_path: Optional[Path | str] = None,
        runs_root: Optional[Path | str] = None,
        config_root: Optional[Path | str] = None,
        dry_run: Optional[bool] = None,
    ) -> None:
        self.config_path = resolve_config_file(config_path, "vissim_platform_config.json", config_root)
        self.calibers_path = resolve_config_file(calibers_path, "calibers.json", config_root)
        self.atlas_path = resolve_config_file(atlas_path, "vissim_ui_atlas.json", config_root)
        self.runs_root = Path(runs_root).resolve() if runs_root else (_KIT_ROOT.parent.parent / "runs").resolve()

        self.config = self._load_json(self.config_path, required=True)
        self.calibers = self._load_json(self.calibers_path, required=False) or {}
        self.atlas = self._load_json(self.atlas_path, required=False) or {
            "calibrated": False,
            "allow_center_fallback": False,
            "controls": {},
        }

        if dry_run is None:
            self.dry_run = (platform.system() != "Windows") or (self.resolve_executable() is None)
        else:
            self.dry_run = bool(dry_run)

        self.runset_mgr = RunsetManager(self.runs_root, self.config)
        self._owned_pid: Optional[int] = None
        self._proc: Optional[subprocess.Popen[Any]] = None
        self._active_run_ctx: Optional[Dict[str, Any]] = None
        self._session_started_at: Optional[float] = None

    @staticmethod
    def _load_json(path: Path, required: bool = False) -> Optional[Dict[str, Any]]:
        if not path.exists():
            if required:
                raise FileNotFoundError(f"Required configuration file not found: {path}")
            return None
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def capabilities(self) -> Dict[str, Any]:
        return {
            "validate": self.validate_model,
            "import": self.import_network,
            "run": self.run_simulation,
            "export": self.export_output,
            "parse": self.parse_result,
            "cleanup": self.cleanup,
        }

    def resolve_executable(self) -> Optional[str]:
        env_var = self.config.get("executable_env_var", "VISSIM_EXE")
        env_val = os.environ.get(env_var, "").strip()
        if env_val and Path(env_val).exists():
            return env_val
        for cand in self.config.get("executable_candidates", []):
            if Path(cand).exists():
                return str(cand)
        return None

    def get_atlas_control(self, key: str) -> Dict[str, Any]:
        controls = self.atlas.get("controls", {})
        if key not in controls:
            raise LookupError(
                f"Missing UI atlas key '{key}' in {self.atlas_path} (allow_center_fallback is disabled)."
            )
        return controls[key]

    def validate_model(self, inpx_path: Path | str, experiment_key: str = "default") -> Dict[str, Any]:
        return validate_inpx(inpx_path, self.calibers_path, experiment_key=experiment_key)

    def attach(self) -> Dict[str, Any]:
        main_cls = (
            self.atlas.get("main_window_class")
            or self.config.get("main_window_class")
            or ""
        ).strip()
        if not main_cls:
            return {
                "ok": False,
                "error_code": "UNCALIBRATED_WINDOW_CLASS",
                "message": (
                    "main_window_class is empty. Run: "
                    "python scripts/probe_vissim_windows.py --json data/from_synchro/window_probe.json"
                ),
            }
        if self.dry_run:
            return {"ok": True, "dry_run": True, "main_window_class": main_cls}
        return {"ok": True, "pid": self._owned_pid, "main_window_class": main_cls}

    def _compute_adaptive_timeout(self, num_runs: int, sim_period: float) -> float:
        tcfg = self.config.get("timing", {})
        base_min = float(tcfg.get("base_min_wait_sec", 90))
        speedup = max(float(tcfg.get("expected_speedup_factor", 18.0)), 1.0)
        safety = float(tcfg.get("timeout_safety_factor", 2.5))
        cap = float(tcfg.get("max_wait_sec_cap", 600))
        est = (num_runs * sim_period / speedup) * safety
        return min(max(base_min, est), cap)

    def _prevent_windows_sleep(self) -> None:
        if platform.system() != "Windows" or not self.config.get("execution_policy", {}).get("prevent_sleep", True):
            return
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)
        except Exception:
            pass

    def import_network(self, inpx_path: Path | str, experiment_key: str = "default") -> Dict[str, Any]:
        val = self.validate_model(inpx_path, experiment_key=experiment_key)
        if not val["ok"]:
            return {"ok": False, "error_code": "INPX_VALIDATION_FAILED", "validation": val}

        isolate_layx = bool(self.config.get("execution_policy", {}).get("isolate_layx", True))
        ctx = self.runset_mgr.prepare_runset(inpx_path, isolate_layx=isolate_layx)
        self._active_run_ctx = ctx

        if self.dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "run_id": ctx["run_id"],
                "run_dir": ctx["run_dir"],
                "model_path": ctx["model_path"],
                "model_sha256": ctx["model_sha256"],
                "validation": val,
            }

        exe = self.resolve_executable()
        if not exe:
            return {
                "ok": False,
                "error_code": "VISSIM_NOT_FOUND",
                "message": "PTV Vissim executable not found in VISSIM_EXE or executable_candidates.",
            }

        max_sess_min = float(self.config.get("timing", {}).get("max_session_minutes", 35))
        if self._owned_pid is not None and (
            self.config.get("execution_policy", {}).get("process_per_model", True)
            or (self._session_started_at and (time.monotonic() - self._session_started_at) > max_sess_min * 60)
        ):
            self.cleanup()

        self._prevent_windows_sleep()
        self._proc = subprocess.Popen([exe, ctx["model_path"]])
        self._owned_pid = self._proc.pid
        self._session_started_at = time.monotonic()

        return {
            "ok": True,
            "pid": self._owned_pid,
            "run_id": ctx["run_id"],
            "run_dir": ctx["run_dir"],
            "model_path": ctx["model_path"],
            "model_sha256": ctx["model_sha256"],
        }

    # ------------------------------------------------------------------
    # Windows UI helpers (v2.1: ready-window wait / left-dock / focus retry)
    # ------------------------------------------------------------------
    def _ui_log(self, event: str, **data: Any) -> None:
        """Persist UI events next to the run artifacts (and echo to stdout)."""
        payload: Dict[str, Any] = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event}
        payload.update(data)
        try:
            if self._active_run_ctx:
                log_path = Path(self._active_run_ctx["run_dir"]) / "automation_log.jsonl"
                with log_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception:
            pass
        print("[vissim-ui]", json.dumps(payload, ensure_ascii=False), flush=True)

    def _enum_pid_windows(self, pid: int) -> List[Dict[str, Any]]:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        rows: List[Dict[str, Any]] = []
        proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd: Any, _lparam: Any) -> bool:
            wpid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value != pid or not user32.IsWindowVisible(hwnd):
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            tbuf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, tbuf, n + 1)
            cbuf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cbuf, 256)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            rows.append({
                "hwnd": int(hwnd),
                "title": tbuf.value,
                "class": cbuf.value,
                "rect": [rect.left, rect.top, rect.right, rect.bottom],
            })
            return True

        user32.EnumWindows(proto(_cb), 0)
        return rows

    def _wait_ready_window(self, model_stem: str, timeout: float) -> Dict[str, Any]:
        """Poll until our own PID exposes the calibrated top-level window for this model."""
        main_cls = (
            self.atlas.get("main_window_class")
            or self.config.get("main_window_class")
            or ""
        ).strip()
        if not main_cls:
            return {"ok": False, "error_code": "UNCALIBRATED_WINDOW_CLASS"}
        if self._owned_pid is None:
            return {"ok": False, "error_code": "NO_OWNED_PROCESS"}

        deadline = time.monotonic() + timeout
        last: List[Dict[str, Any]] = []
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                return {"ok": False, "error_code": "PROCESS_EXITED_EARLY", "returncode": self._proc.returncode}
            last = self._enum_pid_windows(self._owned_pid)
            for w in last:
                if w["class"] == main_cls and model_stem.lower() in w["title"].lower():
                    return {
                        "ok": True,
                        "hwnd": w["hwnd"],
                        "title": w["title"],
                        "class": w["class"],
                        "rect": w["rect"],
                    }
            time.sleep(0.5)
        return {"ok": False, "error_code": "WINDOW_NOT_READY", "waited_sec": round(timeout, 1), "windows": last}

    def _dock_left_half(self, hwnd: int) -> Dict[str, Any]:
        """Hard requirement: restore then MoveWindow to the left half of the work area, verify by read-back."""
        import ctypes

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", ctypes.c_long),
                ("top", ctypes.c_long),
                ("right", ctypes.c_long),
                ("bottom", ctypes.c_long),
            ]

        user32 = ctypes.windll.user32
        wa = RECT()
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0):
            self._ui_log("dock_failed", reason="SPI_GETWORKAREA_FAILED")
            return {"ok": False, "error_code": "SPI_GETWORKAREA_FAILED"}

        work_w = wa.right - wa.left
        work_h = wa.bottom - wa.top
        target_w = max(640, work_w // 2)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.8)
        user32.MoveWindow(hwnd, wa.left, wa.top, target_w, work_h, True)
        time.sleep(0.8)

        cur = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(cur))
        actual_w = cur.right - cur.left
        ok = bool(cur.left <= wa.left + 20 and abs(actual_w - target_w) <= 40)
        result = {
            "ok": ok,
            "target": [wa.left, wa.top, target_w, work_h],
            "actual": [cur.left, cur.top, actual_w, cur.bottom - cur.top],
        }
        self._ui_log("dock_left_half", **result)
        return result

    def _focus_window(self, hwnd: int) -> bool:
        import ctypes

        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)
        try:
            user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        time.sleep(0.4)
        if user32.GetForegroundWindow() == hwnd:
            self._ui_log("focus", hwnd=hwnd, ok=True, method="SetForegroundWindow")
            return True
        # Fallback: WScript.Shell AppActivate by PID
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"$ws=New-Object -ComObject WScript.Shell; $null=$ws.AppActivate({self._owned_pid})"],
            check=False,
            timeout=10,
        )
        time.sleep(0.6)
        ok = user32.GetForegroundWindow() == hwnd
        self._ui_log("focus", hwnd=hwnd, ok=ok, method="AppActivate")
        return ok

    def _send_hotkeys(self) -> None:
        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$null = $ws.AppActivate({self._owned_pid}); "
            "Start-Sleep -Milliseconds 700; "
            "$ws.SendKeys('{ESC}'); Start-Sleep -Milliseconds 300; "
            "$ws.SendKeys('^q'); Start-Sleep -Milliseconds 500; "
            "$ws.SendKeys('{F5}'); "
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=False, timeout=20)

    def _uia_try_click_start(self, hwnd: int, attempt: int) -> bool:
        """UIA fallback: click 'Quick Mode' (attempt 2) or 'Continuous' (attempt 3) by name."""
        names = (
            ["快速模式", "Quick Mode"]
            if attempt == 2
            else ["连续", "Continuous", "开始", "Start"]
        )
        try:
            import uiautomation as auto  # type: ignore
        except Exception as exc:
            self._ui_log("uia_unavailable", error=str(exc))
            return False

        try:
            root = auto.ControlFromHandle(hwnd)
            if root is None:
                return False

            def _walk(ctrl: Any, depth: int = 0):
                yield ctrl
                if depth < 4:
                    for child in ctrl.GetChildren():
                        yield from _walk(child, depth + 1)

            for ctrl in _walk(root):
                try:
                    name = (ctrl.Name or "").strip()
                except Exception:
                    continue
                if name in names and "Button" in (ctrl.ControlTypeName or ""):
                    ctrl.Click(simulateMove=False)
                    self._ui_log("uia_click", name=name, attempt=attempt)
                    return True
        except Exception as exc:
            self._ui_log("uia_click_failed", attempt=attempt, error=str(exc))
        return False

    def _process_cpu_seconds(self, pid: int) -> Optional[float]:
        try:
            import ctypes
            from ctypes import wintypes

            class FILETIME(ctypes.Structure):
                _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

            k32 = ctypes.windll.kernel32
            handle = k32.OpenProcess(0x0400, False, pid)
            if not handle:
                return None
            try:
                created, exited, kern, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
                if not k32.GetProcessTimes(
                    handle,
                    ctypes.byref(created),
                    ctypes.byref(exited),
                    ctypes.byref(kern),
                    ctypes.byref(user),
                ):
                    return None
                ticks = (
                    ((kern.dwHighDateTime << 32) | kern.dwLowDateTime)
                    + ((user.dwHighDateTime << 32) | user.dwLowDateTime)
                )
                return ticks / 1e7
            finally:
                k32.CloseHandle(handle)
        except Exception:
            return None

    def _wait_for_start(self, results_dir: Path, timeout: float = 15.0) -> Dict[str, Any]:
        """Detect a genuine start within timeout: new .db appears OR process CPU time rises."""
        t0 = time.monotonic()
        base_cpu = self._process_cpu_seconds(self._owned_pid) if self._owned_pid else None
        while time.monotonic() - t0 < timeout:
            if results_dir.exists() and any(results_dir.glob("*.db")):
                return {"ok": True, "signal": "db"}
            cpu = self._process_cpu_seconds(self._owned_pid) if self._owned_pid else None
            if base_cpu is not None and cpu is not None and (cpu - base_cpu) >= 0.5:
                return {"ok": True, "signal": "cpu", "cpu_delta": round(cpu - base_cpu, 3)}
            time.sleep(0.5)
        return {"ok": False, "error_code": "SIMULATION_NOT_STARTED"}

    def _send_windows_hotkeys_and_wait(
        self,
        results_dir: Path,
        expected_runs: int,
        min_db_bytes: int,
        max_wait_sec: float,
    ) -> Dict[str, Any]:
        if platform.system() != "Windows":
            return {"ok": False, "error_code": "UNSUPPORTED_OS", "message": "Live UI execution requires Windows."}

        tcfg = self.config.get("timing", {})
        load_wait = float(tcfg.get("load_wait_sec", 60))
        poll_sec = float(tcfg.get("poll_interval_sec", 2.0))
        stable_needed = int(tcfg.get("min_db_stable_checks", 2))
        retries = int(tcfg.get("max_step_retries", 3))

        model_stem = Path(self._active_run_ctx["model_path"]).stem if self._active_run_ctx else ""
        ready = self._wait_ready_window(model_stem, load_wait)
        self._ui_log(
            "window_ready",
            ok=ready.get("ok"),
            hwnd=ready.get("hwnd"),
            title=ready.get("title"),
            error_code=ready.get("error_code"),
        )
        if not ready.get("ok"):
            return ready
        hwnd = int(ready["hwnd"])

        dock = self._dock_left_half(hwnd)
        if not dock.get("ok"):
            return {"ok": False, "error_code": "DOCK_FAILED", "dock": dock}

        started = False
        for attempt in range(1, retries + 1):
            self._focus_window(hwnd)
            if attempt >= 2:
                self._uia_try_click_start(hwnd, attempt)
            self._send_hotkeys()
            probe = self._wait_for_start(results_dir, 15.0)
            self._ui_log("start_attempt", attempt=attempt, ok=probe.get("ok"), signal=probe.get("signal"))
            if probe.get("ok"):
                started = True
                break
        if not started:
            return {"ok": False, "error_code": "SIMULATION_NOT_STARTED", "attempts": retries}

        deadline_run = time.monotonic() + max_wait_sec
        prev_snapshot: Optional[Dict[str, Any]] = None
        stable_hits = 0

        while time.monotonic() < deadline_run:
            dbs = sorted(results_dir.glob("*.db")) if results_dir.exists() else []
            if len(dbs) == expected_runs:
                snap = {db.name: (db.stat().st_size, db.stat().st_mtime_ns) for db in dbs}
                all_large = all(sz >= min_db_bytes for sz, _ in snap.values())
                if all_large and snap == prev_snapshot:
                    stable_hits += 1
                    if stable_hits >= stable_needed:
                        return {"ok": True, "db_count": len(dbs)}
                else:
                    stable_hits = 0
                prev_snapshot = snap
            time.sleep(poll_sec)

        return {
            "ok": False,
            "error_code": "SIMULATION_TIMEOUT",
            "message": f"Timed out after {max_wait_sec:.0f}s waiting for {expected_runs} stable .db files.",
        }

    def run_simulation(self, inpx_path: Optional[Path | str] = None, **kwargs: Any) -> Dict[str, Any]:
        if self._active_run_ctx is None:
            if inpx_path is None:
                return {"ok": False, "error_code": "NO_ACTIVE_MODEL", "message": "Call import_network() first."}
            imp = self.import_network(inpx_path)
            if not imp["ok"]:
                return imp

        ctx = self._active_run_ctx
        assert ctx is not None
        sim_cfg = self.calibers.get("simulation", {})
        expected_runs = int(self.config.get("result_verification", {}).get("expected_runs", sim_cfg.get("default_num_runs", 5)))
        sim_period = float(sim_cfg.get("default_sim_period_sec", 600))
        min_db_bytes = int(self.config.get("result_verification", {}).get("min_db_bytes", 8192))

        if self.dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "run_id": ctx["run_id"],
                "run_dir": ctx["run_dir"],
                "adaptive_timeout_sec": self._compute_adaptive_timeout(expected_runs, sim_period),
                "expected_runs": expected_runs,
            }

        max_wait = self._compute_adaptive_timeout(expected_runs, sim_period)
        exec_res = self._send_windows_hotkeys_and_wait(
            Path(ctx["results_dir"]), expected_runs, min_db_bytes, max_wait
        )
        self.cleanup()
        self.runset_mgr.restore_layx(ctx)

        manifest = self.runset_mgr.verify_and_seal(ctx, expected_runs=expected_runs, min_db_bytes=min_db_bytes)
        if not exec_res["ok"]:
            manifest["ok"] = False
            manifest["status"] = "FAILED"
            manifest["errors"].append(exec_res.get("message", exec_res.get("error_code", "EXEC_FAILED")))
        return manifest

    def export_output(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {
            "ok": False,
            "error_code": "NOT_IMPLEMENTED",
            "message": "VissimAdapter reads SQLite .results/*.db directly via parse_result(); GUI export is not implemented.",
        }

    def parse_result(
        self,
        manifest_path: Optional[Path | str] = None,
        results_dir: Optional[Path | str] = None,
        mode: str = "vehicle",
        raw_csv_out: Optional[Path | str] = None,
    ) -> Dict[str, Any]:
        sim_cfg = self.calibers.get("simulation", {})
        eval_from = float(sim_cfg.get("eval_from_sec", 120.0))
        eval_to = float(sim_cfg.get("eval_to_sec", 600.0))

        db_paths: List[Path] = []
        if manifest_path:
            mp = Path(manifest_path)
            if not mp.exists():
                return {"ok": False, "error_code": "MANIFEST_NOT_FOUND", "message": f"Missing manifest: {mp}"}
            mdata = json.loads(mp.read_text(encoding="utf-8"))
            if not mdata.get("ok"):
                return {
                    "ok": False,
                    "error_code": "MANIFEST_NOT_COMPLETE",
                    "message": f"Refusing to parse failed manifest (status={mdata.get('status')}).",
                }
            db_paths = [Path(item["path"]) for item in mdata.get("db_files", [])]
        elif results_dir:
            rdir = Path(results_dir)
            if rdir.exists():
                db_paths = sorted(rdir.glob("*.db"))
        elif self._active_run_ctx:
            rdir = Path(self._active_run_ctx["results_dir"])
            if rdir.exists():
                db_paths = sorted(rdir.glob("*.db"))

        if not db_paths:
            return {
                "ok": False,
                "error_code": "NO_DB_FILES",
                "message": "No .db files available to parse (fail-closed).",
            }

        return aggregate_runset_dbs(
            db_paths,
            eval_from=eval_from,
            eval_to=eval_to,
            mode=mode,
            raw_csv_out=Path(raw_csv_out) if raw_csv_out else None,
        )

    def cleanup(self) -> Dict[str, Any]:
        pid = self._owned_pid
        if pid is None:
            return {"ok": True, "killed_pid": None}

        grace = float(self.config.get("timing", {}).get("graceful_close_sec", 12))
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=grace)
            except Exception:
                if platform.system() == "Windows":
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False)
                else:
                    self._proc.kill()
        self._owned_pid = None
        self._proc = None
        self._session_started_at = None
        return {"ok": True, "killed_pid": pid}

    def run_end_to_end(self, inpx_path: Path | str, experiment_key: str = "default") -> Dict[str, Any]:
        imp = self.import_network(inpx_path, experiment_key=experiment_key)
        if not imp.get("ok"):
            return {"ok": False, "stage": "import", "detail": imp}

        run_res = self.run_simulation()
        if not run_res.get("ok"):
            return {"ok": False, "stage": "run", "detail": run_res}

        if self.dry_run:
            return {"ok": True, "dry_run": True, "import": imp, "run": run_res}

        parse_res = self.parse_result(manifest_path=run_res.get("manifest_path"))
        return {"ok": bool(parse_res.get("ok")), "import": imp, "run": run_res, "parse": parse_res}


def register_vissim_adapter(
    config_path: Optional[Path | str] = None,
    calibers_path: Optional[Path | str] = None,
    atlas_path: Optional[Path | str] = None,
    runs_root: Optional[Path | str] = None,
    config_root: Optional[Path | str] = None,
    dry_run: Optional[bool] = None,
) -> Dict[str, Any]:
    """Factory returning a capability-contract registry entry with explicit anchored paths."""
    driver = VissimAdapter(
        config_path=config_path,
        calibers_path=calibers_path,
        atlas_path=atlas_path,
        runs_root=runs_root,
        config_root=config_root,
        dry_run=dry_run,
    )
    return {
        "_name": "vissim_reference",
        "adapter": driver,
        "driver": driver,
        "capabilities": driver.capabilities(),
    }
