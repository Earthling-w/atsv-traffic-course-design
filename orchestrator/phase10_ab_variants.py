# -*- coding: utf-8 -*-
"""A/B diagnostic: which Phase 9 repair stops F5 from starting the simulation?"""

import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "projects" / "hxl_course_design_v1_00" / "vissim_models_phase9_clean" / "HXL_Xifeng_BASE.inpx"
sys.path.insert(0, str(ROOT))


def main() -> int:
    text = SRC.read_text(encoding="utf-8", errors="replace")
    variants = {
        "nodeResults_off": re.sub(
            r'(<nodeResults\b[^>]*collectData=")true(")', r'\1false\2', text, count=1),
        "nodeEval_restored": text.replace(
            "</evaluation>",
            '<nodeEval collectData="true" fromTime="120" interval="480" toTime="600" />\n'
            "\t</evaluation>", 1),
    }
    out = {}
    for name, content in variants.items():
        work = ROOT / "tmp_phase10_ab" / name
        if work.exists():
            shutil.rmtree(str(work))
        work.mkdir(parents=True)
        (work / SRC.name).write_text(content, encoding="utf-8")
        os.environ["PHASE8_WORK"] = str(work)
        for mod in list(sys.modules):
            if mod.startswith("orchestrator.phase8_msg_read_v2"):
                del sys.modules[mod]
        import orchestrator.phase8_msg_read_v2 as runner
        res = runner.run(SRC.name, budget=125.0)
        out[name] = {
            "ok": res["ok"],
            "show": res["filter_revealed"],
            "rows": len(res["msg_rows"]),
            "events": res["events"],
            "dbs": [Path(x["path"]).name for x in res["outputs"]["db"]],
        }
        print(json.dumps({name: out[name]}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
