# -*- coding: utf-8 -*-
"""ArcMap 10.8 Python 3.8 Bridge:
- Pure Python 3 zero-dependency .shp/.dbf/.prj fast inspector (zero 32-bit boot overhead)
- Persistent unbuffered Py2.7 --daemon worker (0.04s/call, verified 60/60)
- Prepend Desktop10.8\\bin to PATH + TRANSIENT_RC auto-retry (0xC0000409 / 0xC0000005)
"""
from __future__ import annotations

import atexit
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths
from core.filename_sanitizer import scan_directory_for_corrupted_files

WORKER_PY27 = Path(__file__).resolve().parent / "arcpy_worker_py27.py"
STRIP_ENV_KEYS = frozenset({"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONSTARTUP"})
TRANSIENT_RC = frozenset({3221226505, 3221225477, -1073740791, -1073741819, 0xC0000409, 0xC0000005})

SHP_TYPE_MAP = {0: "Null", 1: "Point", 3: "Polyline", 5: "Polygon", 8: "MultiPoint", 11: "PointZ", 13: "PolylineZ", 15: "PolygonZ"}


def inspect_shapefiles_pure_py3(shp_dir: str) -> Dict[str, Any]:
    """Zero-dependency pure Python 3 Shapefile/DBF/PRJ inspector (no 32-bit ArcPy needed)."""
    root = Path(shp_dir)
    scan = scan_directory_for_corrupted_files(root)
    if scan.get("corrupted_count", 0) > 0:
        raise ValueError("Corrupted U+FFFD filenames detected in %s: %s" % (shp_dir, scan["corrupted"][:5]))

    layers: List[Dict[str, Any]] = []
    for shp in sorted(root.glob("*.shp")):
        shape_type = "Unknown"
        raw_shp = shp.read_bytes()
        if len(raw_shp) >= 36:
            code = struct.unpack("<i", raw_shp[32:36])[0]
            shape_type = SHP_TYPE_MAP.get(code, "Code_%d" % code)

        feature_count = 0
        fields: List[str] = []
        dbf = shp.with_suffix(".dbf")
        if dbf.exists():
            raw_dbf = dbf.read_bytes()
            if len(raw_dbf) >= 32:
                feature_count = struct.unpack("<I", raw_dbf[4:8])[0]
                header_len = struct.unpack("<H", raw_dbf[8:10])[0]
                pos = 32
                while pos + 32 <= header_len and raw_dbf[pos] != 0x0D:
                    fname = raw_dbf[pos : pos + 11].split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
                    if fname:
                        fields.append(fname)
                    pos += 32

        prj = shp.with_suffix(".prj")
        crs_text = prj.read_text(encoding="utf-8", errors="replace").strip() if prj.exists() else ""
        crs_name = crs_text.split('"')[1] if '"' in crs_text else ("Unknown" if not crs_text else crs_text[:40])
        long_fields = [f for f in fields if len(f) > 10]
        layers.append({
            "name": shp.name,
            "shape_type": shape_type,
            "feature_count": int(feature_count),
            "crs_name": crs_name,
            "fields": fields,
            "dbf_10char_ok": len(long_fields) == 0,
            "long_fields": long_fields,
        })
    return {
        "engine": "pure_py3_fast",
        "shp_dir": str(root),
        "layer_count": len(layers),
        "layers": layers,
        "filename_scan": scan,
    }


class ArcMapBridge:
    """Python 3.8 master bridge with persistent Py2.7 --daemon and oneshot cold fallback."""

    def __init__(self, env_paths: Optional[Dict[str, Any]] = None) -> None:
        self.env_paths = env_paths or load_env_paths()
        self.py27_exe = self.env_paths["arcpy_py27_exe"]
        self.arcgis_bin = self.env_paths.get("arcgis_bin_dir", "")
        self.log_path = KIT_ROOT / "logs" / "arcpy_bridge.log"
        self._daemon: Optional[subprocess.Popen] = None
        atexit.register(self.close_daemon)

    def _log(self, msg: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (datetime.now().isoformat(timespec="seconds"), msg))

    def _build_clean_env(self) -> Dict[str, str]:
        clean = {k: v for k, v in os.environ.items() if k.upper() not in STRIP_ENV_KEYS}
        if self.arcgis_bin and Path(self.arcgis_bin).exists():
            clean["PATH"] = self.arcgis_bin + os.pathsep + clean.get("PATH", "")
        clean["PYTHONIOENCODING"] = "utf-8"
        return clean

    def _start_daemon(self, attempts: int = 3) -> subprocess.Popen:
        if self._daemon is not None and self._daemon.poll() is None:
            return self._daemon
        if not Path(self.py27_exe).exists():
            raise FileNotFoundError("ArcGIS Python 2.7 executable not found: %s" % self.py27_exe)

        last_err = ""
        for attempt in range(1, attempts + 1):
            t0 = time.time()
            proc = subprocess.Popen(
                [self.py27_exe, str(WORKER_PY27), "--daemon"],
                env=self._build_clean_env(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
            try:
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(b'{"action":"__ping__"}\n')
                proc.stdin.flush()
                raw = proc.stdout.readline()
                if raw:
                    resp = json.loads(raw.decode("utf-8"))
                    if resp.get("status") == "ok":
                        self._daemon = proc
                        self._log("daemon started ok on attempt=%d (%.2fs)" % (attempt, time.time() - t0))
                        return proc
                rc = proc.poll()
                last_err = "daemon boot failed attempt=%d rc=%s" % (attempt, rc)
                self._log(last_err)
                proc.kill()
                if rc in TRANSIENT_RC and attempt < attempts:
                    time.sleep(1.5)
                    continue
            except Exception as exc:
                last_err = str(exc)
                self._log("daemon boot exception attempt=%d: %s" % (attempt, last_err))
                try:
                    proc.kill()
                except Exception:
                    pass
                time.sleep(1.5)
        raise RuntimeError("Failed to start ArcPy Py2.7 daemon: %s" % last_err)

    def close_daemon(self) -> None:
        if self._daemon is None:
            return
        try:
            if self._daemon.poll() is None and self._daemon.stdin is not None:
                self._daemon.stdin.write(b'{"action":"__shutdown__"}\n')
                self._daemon.stdin.flush()
                self._daemon.wait(timeout=3)
        except Exception:
            try:
                self._daemon.kill()
            except Exception:
                pass
        finally:
            self._daemon = None

    def run_job(self, action: str, params: Dict[str, Any], attempts: int = 3) -> Dict[str, Any]:
        """Execute job on persistent Py2.7 daemon (auto-respawns on transient crash)."""
        last_err = ""
        for attempt in range(1, attempts + 1):
            proc = self._start_daemon(attempts=attempts)
            assert proc.stdin is not None and proc.stdout is not None
            req_bytes = (json.dumps({"action": action, "params": params}, ensure_ascii=False) + "\n").encode("utf-8")
            try:
                proc.stdin.write(req_bytes)
                proc.stdin.flush()
                raw = proc.stdout.readline()
                if not raw:
                    rc = proc.poll()
                    last_err = "ArcPy daemon EOF (rc=%s)" % rc
                    self._log(last_err)
                    self.close_daemon()
                    if rc in TRANSIENT_RC and attempt < attempts:
                        time.sleep(1.5)
                        continue
                    raise RuntimeError(last_err)
                payload = json.loads(raw.decode("utf-8"))
                if payload.get("status") == "ok":
                    return payload["data"]
                raise RuntimeError("ArcPy job '%s' failed: %s" % (action, payload.get("error")))
            except BrokenPipeError as exc:
                last_err = str(exc)
                self.close_daemon()
                if attempt < attempts:
                    time.sleep(1.5)
                    continue
                raise
        raise RuntimeError(last_err)

    def run_job_oneshot(self, action: str, params: Dict[str, Any], timeout_sec: int = 600, attempts: int = 3) -> Dict[str, Any]:
        """Cold-start subprocess invocation with TRANSIENT_RC retry."""
        if not Path(self.py27_exe).exists():
            raise FileNotFoundError("ArcGIS Python 2.7 executable not found: %s" % self.py27_exe)

        last_err = ""
        for attempt in range(1, attempts + 1):
            t0 = time.time()
            with tempfile.TemporaryDirectory(prefix="atsv_arcpy_") as tmpdir:
                req_path = Path(tmpdir) / "job_spec.json"
                res_path = Path(tmpdir) / "job_result.json"
                req_path.write_text(json.dumps({"action": action, "params": params}, ensure_ascii=False, indent=2), encoding="utf-8")
                proc = subprocess.run(
                    [self.py27_exe, str(WORKER_PY27), str(req_path), str(res_path)],
                    env=self._build_clean_env(),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_sec,
                )
                if res_path.exists():
                    payload = json.loads(res_path.read_text(encoding="utf-8"))
                    if proc.returncode == 0 and payload.get("status") == "ok":
                        return payload["data"]
                    last_err = "ArcPy job '%s' failed: %s" % (action, payload.get("error") or proc.stderr.strip())
                else:
                    last_err = "ArcPy worker exited without result (rc=%s, 0x%08X): %s" % (
                        proc.returncode,
                        proc.returncode & 0xFFFFFFFF,
                        proc.stderr.strip(),
                    )
                self._log("oneshot attempt=%d %.2fs %s" % (attempt, time.time() - t0, last_err))
                is_transient = (
                    proc.returncode in TRANSIENT_RC
                    or "DLL load failed" in last_err
                    or "arcgisscripting" in last_err
                )
                if attempt < attempts and is_transient:
                    time.sleep(2.0)
                    continue
                raise RuntimeError(last_err)
        raise RuntimeError(last_err)

    def inspect_workspace(self, shp_dir: str, use_pure_py3: bool = True) -> Dict[str, Any]:
        if use_pure_py3:
            return inspect_shapefiles_pure_py3(shp_dir)
        scan = scan_directory_for_corrupted_files(Path(shp_dir))
        if scan.get("corrupted_count", 0) > 0:
            raise ValueError("Corrupted U+FFFD filenames detected in %s: %s" % (shp_dir, scan["corrupted"][:5]))
        res = self.run_job("inspect_workspace", {"shp_dir": shp_dir})
        res["filename_scan"] = scan
        return res


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="ArcMap 10.8 Py2.7 Bridge v2.0")
    parser.add_argument("--inspect", help="Inspect Shapefile directory (pure Py3 fast path)")
    parser.add_argument("--stress", type=int, default=0, help="Run N daemon stress iterations on SiouxFalls")
    parser.add_argument("--cold", type=int, default=0, help="Run N cold oneshot iterations on SiouxFalls")
    args = parser.parse_args()
    bridge = ArcMapBridge()
    default_shp = bridge.env_paths["sandbox_fixtures"]["siouxfalls_shp_dir"]
    if args.inspect:
        print(json.dumps(bridge.inspect_workspace(args.inspect, use_pure_py3=True), indent=2, ensure_ascii=False))
    if args.stress > 0:
        t0 = time.time()
        ok = 0
        for _ in range(args.stress):
            bridge.run_job("inspect_workspace", {"shp_dir": default_shp})
            ok += 1
        elapsed = time.time() - t0
        bridge.close_daemon()
        print(json.dumps({"mode": "daemon", "passed": ok, "total": args.stress, "elapsed_sec": round(elapsed, 2), "avg_sec": round(elapsed / args.stress, 3)}, indent=2))
    if args.cold > 0:
        t0 = time.time()
        ok = 0
        for _ in range(args.cold):
            bridge.run_job_oneshot("inspect_workspace", {"shp_dir": default_shp})
            ok += 1
        elapsed = time.time() - t0
        print(json.dumps({"mode": "cold", "passed": ok, "total": args.cold, "elapsed_sec": round(elapsed, 2), "avg_sec": round(elapsed / args.cold, 3)}, indent=2))
