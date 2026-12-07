# -*- coding: utf-8 -*-
"""Prepare Phase 10 run copies from the canonical Phase 9 clean models.

Two text-level, auditable changes are applied to the RUN COPIES only:

1. Restore the benign `<nodeEval .../>` element that VISSIM 2026 reports as an unknown element.
   On this installation the "initialize filter" prompt created by that warning is the step the
   proven pure-ctypes runner acknowledges before starting F5; without it the GUI loads the
   network but silently ignores F5 (verified by A/B runs). The canonical
   `vissim_models_phase9_clean/*.inpx` files remain untouched and still have no nodeEval.
2. Give the native node/movement evaluation switches a valid 120-480-600 s window and enable
   `<delays>` so the node-level result tables are genuinely requested from VISSIM.

The OPT copy keeps all 24 volumes aligned to BASE at 3,600 veh/h.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vissim_qa import vissim2026_inpx_permanent_sanitizer as san  # noqa: E402
from vissim_eq_demand import vissim_equal_demand_aligner as demand  # noqa: E402

CLEAN = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase9_clean"
WORK = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase10_eq3600"
ART = ROOT / "reports_v1_00_sim_real" / "artifacts"

NODE_EVAL = '<nodeEval collectData="true" fromTime="120" interval="480" toTime="600" />'


def prepare(text: str) -> str:
    text = re.sub(
        r'(<nodeResults\b[^>]*?fromTime=")[^"]*("[^>]*?interval=")[^"]*("[^>]*?toTime=")[^"]*(")',
        lambda m: m.group(1) + "120" + m.group(2) + "480" + m.group(3) + "600" + m.group(4),
        text, count=1)
    text = re.sub(
        r'(<delays\b[^>]*?collectData=")[^"]*("[^>]*?fromTime=")[^"]*("[^>]*?interval=")[^"]*("[^>]*?toTime=")[^"]*(")',
        lambda m: (m.group(1) + "true" + m.group(2) + "120" + m.group(3)
                   + "480" + m.group(4) + "600" + m.group(5)), text, count=1)
    if "<nodeEval" not in text:
        text = text.replace("</evaluation>", NODE_EVAL + "\n\t</evaluation>", 1)
    return text


def main() -> int:
    report = {}
    for stem, src_name in (("HXL_Xifeng_BASE", "HXL_Xifeng_BASE.inpx"),
                           ("HXL_Xifeng_OPT_eq3600", "HXL_Xifeng_OPT_eq3600.inpx")):
        src = WORK / src_name if stem.endswith("eq3600") else CLEAN / src_name
        text, enc = demand.read_inpx_bytes(src)
        updated = prepare(text)
        demand.write_inpx_bytes(WORK / src_name, updated, enc)
        out = WORK / src_name
        vols = demand.extract_vehicle_input_volumes(updated)
        report[stem] = {
            "source": str(src),
            "output": str(out),
            "encoding": enc,
            "nodeEval_restored_for_runner": "<nodeEval" in updated and "<nodeEval" not in text,
            "nodeResults_window": re.search(r"<nodeResults\b[^>]*>", updated).group(0),
            "delays_window": re.search(r"<delays\b[^>]*>", updated).group(0),
            "vehicle_inputs": len(vols),
            "total_veh_h": round(sum(sum(v) for v in vols.values()), 6),
            "sha256": san.sha256_of(out),
            "wellformed": san.validate_inpx_wellformed(out),
        }
    report["equal_demand"] = (report["HXL_Xifeng_BASE"]["total_veh_h"]
                              == report["HXL_Xifeng_OPT_eq3600"]["total_veh_h"] == 3600.0)
    ART.mkdir(parents=True, exist_ok=True)
    out = ART / "phase10_run_model_prep.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["equal_demand"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
