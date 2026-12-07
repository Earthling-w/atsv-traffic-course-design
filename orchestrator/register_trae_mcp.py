# -*- coding: utf-8 -*-
"""Idempotent Trae global mcp.json auto-registrar with timestamped .bak backup."""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths


def register_atsv_in_mcp_json(
    target_mcp_json: Optional[Path] = None,
    server_name: str = "atsv-5in1-suite",
) -> Dict[str, Any]:
    env = load_env_paths()
    target = Path(target_mcp_json) if target_mcp_json else Path(env["trae_global_mcp_json"])
    entry = {
        "command": env["venv_python_exe"],
        "args": [str(KIT_ROOT / "mcp" / "atsv_mcp_server.py")],
        "env": {"PYTHONIOENCODING": "utf-8"},
    }

    backup_path: Optional[Path] = None
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = target.with_name("%s.%s.bak" % (target.name, stamp))
        shutil.copy2(str(target), str(backup_path))
        data = json.loads(target.read_text(encoding="utf-8"))
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        data = {"mcpServers": {}}

    servers = data.setdefault("mcpServers", {})
    existed = server_name in servers
    servers[server_name] = entry
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "status": "updated" if existed else "added",
        "server_name": server_name,
        "target_mcp_json": str(target),
        "backup_path": str(backup_path) if backup_path else None,
        "total_servers_preserved": len(servers),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Auto-register ATSV MCP into Trae mcp.json safely")
    parser.add_argument("--target", default=None, help="Override target mcp.json path")
    args = parser.parse_args()
    print(json.dumps(register_atsv_in_mcp_json(Path(args.target) if args.target else None), indent=2, ensure_ascii=False))
