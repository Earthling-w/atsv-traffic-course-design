# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATHS = KIT_ROOT / "config" / "env_paths.json"


def load_env_paths(path: Optional[Path] = None) -> Dict[str, Any]:
    target = Path(path) if path else DEFAULT_ENV_PATHS
    if not target.exists():
        raise FileNotFoundError("Missing env_paths.json at: %s" % target)
    return json.loads(target.read_text(encoding="utf-8"))


def save_env_paths(data: Dict[str, Any], path: Optional[Path] = None) -> Path:
    target = Path(path) if path else DEFAULT_ENV_PATHS
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def load_manifest(path: Path) -> Dict[str, Any]:
    target = Path(path)
    if not target.exists():
        raise FileNotFoundError("Missing project manifest at: %s" % target)
    return json.loads(target.read_text(encoding="utf-8"))
