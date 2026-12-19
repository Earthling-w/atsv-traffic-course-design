# -*- coding: utf-8 -*-
"""Alternative independent VISSIM 2026 launcher & multi-seed batch runner.

Runs Before and After .inpx in an ISOLATED output folder with a NEW random seed
(default randSeed=77, distinct from v1.50 baseline seed) using Windows
Start-Process / fresh subprocess + .fzp freshness & size verification.

Python 3.8.10 compatible.
"""
from __future__ import print_function

import json
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List


def set_inpx_seed(inpx_path, seed):
    # type: (Path, int) -> None
    inpx_path = Path(inpx_path)
    raw = inpx_path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    sim = root.find(".//simulation")
    if sim is not None:
        sim.attrib["randSeed"] = str(int(seed))
    else:
        raise ValueError("No <simulation> node found in {}".format(inpx_path))
    ET.ElementTree(root).write(str(inpx_path), encoding="utf-8", xml_declaration=True)


def prepare_isolated_vissim_pair(src_zip, dest_dir, seed=77):
    # type: (Path, Path, int) -> Dict[str, str]
    import zipfile
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    before_p = dest_dir / "0662-DemoStudent-Before.inpx"
    after_p = dest_dir / "0662-DemoStudent-After.inpx"
    with zipfile.ZipFile(str(src_zip), "r") as zf:
        before_p.write_bytes(zf.read("0662-DemoStudent-Before.inpx"))
        after_p.write_bytes(zf.read("0662-DemoStudent-After.inpx"))
    set_inpx_seed(before_p, seed)
    set_inpx_seed(after_p, seed)
    return {
        "before_inpx": str(before_p),
        "after_inpx": str(after_p),
        "seed": str(seed),
    }


def detect_vissim_exe():
    candidates = [
        r"C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe",  # verified real install (v1.41-v1.51)
        r"C:\Program Files\PTV Vision\PTV Vissim 2026\Exe\Vissim260.exe",
        r"C:\Program Files\PTV Vision\PTV Vissim 2025\Exe\Vissim250.exe",
        r"D:\Program Files\PTV Vision\PTV Vissim 2026\Exe\Vissim260.exe",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return ""


def run_vissim_cli_independent(vissim_exe, inpx_path, timeout_s=420):
    # type: (str, Path, int) -> Dict[str, object]
    """Launch VISSIM independently with -q (quick/batch) or fallback flag."""
    inpx_path = Path(inpx_path).resolve()
    t0 = time.time()
    cmd = [vissim_exe, "-q", str(inpx_path)]
    proc = subprocess.Popen(cmd, cwd=str(inpx_path.parent))
    try:
        rc = proc.wait(timeout=timeout_s)
        status = "EXITED"
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = -9
        status = "TIMEOUT"
    fzps = sorted(inpx_path.parent.glob(inpx_path.stem + "*.fzp"))
    fresh_fzps = [
        {"file": p.name, "bytes": p.stat().st_size, "mtime": p.stat().st_mtime}
        for p in fzps if p.stat().st_mtime >= t0 - 2.0
    ]
    return {
        "inpx": str(inpx_path),
        "exit_code": rc,
        "status": status,
        "elapsed_s": round(time.time() - t0, 2),
        "fresh_fzps": fresh_fzps,
    }
