# -*- coding: utf-8 -*-
"""Audit & report Gemini Bridge readiness for ATSV MCP Server."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from bridge.gemini_exit_codes import EXIT_CODE_NAMES


def audit_gemini_bridge_readiness() -> Dict[str, Any]:
    files = {
        "exit_codes": KIT_ROOT / "bridge" / "gemini_exit_codes.py",
        "rest_client": KIT_ROOT / "bridge" / "gemini_api_client.py",
        "submitter": KIT_ROOT / "sandbox_tests" / "gemini_submit_doc.py",
        "tests": KIT_ROOT / "tests" / "test_gemini_bridge_suite.py",
    }
    return {
        "status": "ready" if all(p.exists() for p in files.values()) else "incomplete",
        "files": {k: {"path": str(v), "exists": v.exists()} for k, v in files.items()},
        "unified_exit_codes": EXIT_CODE_NAMES,
        "recommended_mcp_tool_name": "gemini_ask_doc",
    }


if __name__ == "__main__":
    print(json.dumps(audit_gemini_bridge_readiness(), indent=2, ensure_ascii=False))
