# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths
from core.filename_sanitizer import scan_directory_for_corrupted_files

WORKER_PY27 = Path(__file__).resolve().parent / "arcpy_worker_py27.py"
STRIP_ENV_KEYS = frozenset({"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONSTARTUP"})


class ArcMapBridge:
    """Python 3.8 master bridge invoking ArcMap 10.8 32-bit Python 2.7.16 arcpy worker."""

    def __init__(self, env_paths: Optional[Dict[str, Any]] = None) -> None:
        self.env_paths = env_paths or load_env_paths()
        self.py27_exe = self.env_paths["arcpy_py27_exe"]

    def _build_clean_env(self) -> Dict[str, str]:
        clean = {k: v for k, v in os.environ.items() if k.upper() not in STRIP_ENV_KEYS}
        clean["PYTHONIOENCODING"] = "utf-8"
        return clean

    def run_job(self, action: str, params: Dict[str, Any], timeout_sec: int = 600) -> Dict[str, Any]:
        if not Path(self.py27_exe).exists():
            raise FileNotFoundError("ArcGIS Python 2.7 executable not found: %s" % self.py27_exe)

        with tempfile.TemporaryDirectory(prefix="atsv_arcpy_") as tmpdir:
            req_path = Path(tmpdir) / "job_spec.json"
            res_path = Path(tmpdir) / "job_result.json"
            req_path.write_text(
                json.dumps({"action": action, "params": params}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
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
            if not res_path.exists():
                raise RuntimeError(
                    "ArcPy worker exited without result (rc=%s): %s" % (proc.returncode, proc.stderr.strip())
                )
            payload = json.loads(res_path.read_text(encoding="utf-8"))
            if proc.returncode != 0 or payload.get("status") != "ok":
                raise RuntimeError(
                    "ArcPy job '%s' failed: %s" % (action, payload.get("error") or proc.stderr.strip())
                )
            return payload["data"]

    def inspect_workspace(self, shp_dir: str) -> Dict[str, Any]:
        scan = scan_directory_for_corrupted_files(Path(shp_dir))
        if scan.get("corrupted_count", 0) > 0:
            raise ValueError(
                "Corrupted U+FFFD filenames detected in %s: %s" % (shp_dir, scan["corrupted"][:5])
            )
        result = self.run_job("inspect_workspace", {"shp_dir": shp_dir})
        result["filename_scan"] = scan
        return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="ArcMap 10.8 Py2.7 Bridge CLI")
    parser.add_argument("--inspect", help="Inspect a Shapefile directory via arcpy Py2.7")
    args = parser.parse_args()
    bridge = ArcMapBridge()
    if args.inspect:
        print(json.dumps(bridge.inspect_workspace(args.inspect), indent=2, ensure_ascii=False))
