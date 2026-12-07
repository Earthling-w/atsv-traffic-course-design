# -*- coding: utf-8 -*-
"""A2 验收：GISDK CLI 备选通道连跑 3 次。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_ROOT))

from adapters.transcad_adapter.tcad_driver import TransCAD6Driver  # noqa: E402

JOB = KIT_ROOT / "sandbox_tests" / "atsv_job_smoke.ini"
UI_DB = KIT_ROOT / "sandbox_tests" / "gisdk_compile" / "BMP_SVR.DBD"


def main() -> None:
    drv = TransCAD6Driver()
    reports = []
    for i in range(1, 4):
        r = drv.run_four_step_cli(JOB, UI_DB, timeout_sec=60)
        reports.append(r)
        print(json.dumps(r, indent=2, ensure_ascii=False))
    summary = {
        "passed": sum(1 for r in reports if r["ok"]),
        "total": len(reports),
        "timed_out": [r["timed_out"] for r in reports],
        "returncodes": [r["returncode"] for r in reports],
        "csv_sizes": [r["out_csv_size"] for r in reports],
        "status_lines": [r["status_line"] for r in reports],
        "elapsed": [r["elapsed_sec"] for r in reports],
    }
    out = KIT_ROOT / "sandbox_tests" / "cli_stress3.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
