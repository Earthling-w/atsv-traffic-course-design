# -*- coding: utf-8 -*-
"""v1.00-sim-fix: administrator-session re-run entry point for genuine HXL software evidence."""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
VENDOR_VIS = KIT_ROOT / "vendor_imported" / "vissim_universal_skill"
if str(VENDOR_VIS) not in sys.path:
    sys.path.insert(0, str(VENDOR_VIS))

from adapters.vissim_reference.adapter import VissimAdapter  # noqa: E402

PY = KIT_ROOT / ".venv" / "Scripts" / "python.exe"
VIS_DIR = KIT_ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models"
OUT = KIT_ROOT / "reports_v1_00_sim_fix" / "artifacts" / "admin_session_run.json"


def main() -> int:
    result = {"phase": "v1.00-sim-fix-admin", "synchro": {}, "vissim": []}
    # 1. Mature Synchro driver attempts + native report pipeline (genuine HXL files only).
    for script in ("v100_sim_fix_mature_driver_attempt.py", "v100_sim_fix_hxl_real_single.py"):
        r = subprocess.run([str(PY), str(KIT_ROOT / "orchestrator" / script)],
                           cwd=str(KIT_ROOT), capture_output=True, text=True, timeout=900)
        result["synchro"][script] = {"returncode": r.returncode,
                                     "stdout": r.stdout[-2000:], "stderr": r.stderr[-2000:]}
    # 2. Vissim mature adapter: BASE then OPT, seeds 42/43/44 from the patched models.
    adapter = VissimAdapter(
        config_root=str(VENDOR_VIS / "config"),
        runs_root=str(VIS_DIR / "runs"),
    )
    for name in ("HXL_Xifeng_BASE.inpx", "HXL_Xifeng_OPT.inpx"):
        try:
            result["vissim"].append({"model": name, "result": adapter.run_simulation(VIS_DIR / name)})
        except Exception as exc:
            result["vissim"].append({"model": name, "error": str(exc)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
