# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def export_neutral_network_json(
    scenario_id: str,
    signal_plans: List[Dict[str, Any]],
    turning_rows: List[Dict[str, Any]],
    out_json: Path,
) -> Path:
    """Emit vissim-neutral-network/1.0 JSON compatible with existing neutral_json_to_inpx.py."""
    payload = {
        "schema": "vissim-neutral-network/1.0",
        "scenario_id": scenario_id,
        "student_edition_safe": True,
        "sim_period_sec": 600,
        "signal_plans": signal_plans,
        "turning_volumes": turning_rows,
    }
    out_json = Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_json
