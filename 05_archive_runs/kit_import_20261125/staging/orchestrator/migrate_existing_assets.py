# -*- coding: utf-8 -*-
"""Read-only safe migrator copying mature Synchro/VISSIM assets into ATSV/vendor_imported/."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths


def migrate_readonly_assets(env_paths: Dict[str, Any] = None) -> Dict[str, Any]:
    env = env_paths or load_env_paths()
    sources = env.get("legacy_readonly_sources", {})
    vendor_root = KIT_ROOT / "vendor_imported"
    vendor_root.mkdir(parents=True, exist_ok=True)

    report: Dict[str, Any] = {"vendor_root": str(vendor_root), "copied": {}, "skipped_missing": []}
    for key, src_str in sources.items():
        src = Path(src_str)
        dst = vendor_root / key
        if not src.exists():
            report["skipped_missing"].append({"key": key, "src": str(src)})
            continue
        if dst.exists():
            shutil.rmtree(str(dst))
        shutil.copytree(
            str(src),
            str(dst),
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv", "_archive_legacy", "archive"),
        )
        file_cnt = sum(1 for _ in dst.rglob("*") if _.is_file())
        report["copied"][key] = {"src": str(src), "dst": str(dst), "files": file_cnt}
    return report


if __name__ == "__main__":
    print(json.dumps(migrate_readonly_assets(), indent=2, ensure_ascii=False))
