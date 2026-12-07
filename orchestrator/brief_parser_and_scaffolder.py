# -*- coding: utf-8 -*-
"""Zero-human course brief parser & project scaffolder (.md / .txt / .pdf -> project_manifest.json)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths


def _read_brief_text(brief_path: Path) -> str:
    p = Path(brief_path)
    if not p.exists():
        raise FileNotFoundError("Course brief not found: %s" % p)
    if p.suffix.lower() == ".pdf":
        import fitz  # type: ignore

        doc = fitz.open(str(p))
        return "\n".join(page.get_text("text") for page in doc)
    return p.read_text(encoding="utf-8", errors="replace")


def parse_brief_to_manifest(brief_path: Path, project_id: str) -> Dict[str, Any]:
    text = _read_brief_text(brief_path)
    env = load_env_paths()

    m_zh = re.search(r"项目名称[：:]\s*\*?\*?([^\n]+)", text)
    m_en = re.search(r"英文标题[：:]\s*\*?\*?([^\n]+)", text)
    m_epsg = re.search(r"EPSG[：:]\s*(\d{4,5})", text, re.IGNORECASE)
    m_sim = re.search(r"仿真时长\s*(\d{2,4})\s*s", text, re.IGNORECASE)
    m_mb = re.search(r"不超过\s*([0-9.]+)\s*MB", text, re.IGNORECASE)
    cycles = [int(x) for x in re.findall(r"周期\s*(\d{2,3})\s*s", text)]

    sim_sec = min(int(m_sim.group(1)), 600) if m_sim else 600
    max_mb = min(float(m_mb.group(1)), 4.4) if m_mb else 4.4

    scenarios: List[Dict[str, Any]] = [
        {"scenario_id": "BASE", "label_zh": "现状基准方案", "label_en": "Baseline Scenario", "cycle_sec": cycles[0] if len(cycles) >= 1 else 120},
        {"scenario_id": "OPT", "label_zh": "优化改造方案", "label_en": "Optimized Improvement Scenario", "cycle_sec": cycles[1] if len(cycles) >= 2 else 100},
    ]

    return {
        "project_id": project_id,
        "source_brief": str(Path(brief_path).resolve()),
        "title_zh": m_zh.group(1).strip() if m_zh else "交通工程课程设计综合仿真评价报告",
        "title_en": m_en.group(1).strip() if m_en else "Transportation Engineering Course Design Simulation Report",
        "crs_epsg": int(m_epsg.group(1)) if m_epsg else 4547,
        "scenarios": scenarios,
        "inputs": {
            "gis_shp_dir": env["sandbox_fixtures"]["siouxfalls_shp_dir"],
            "tcad_dbd": env["sandbox_fixtures"]["siouxfalls_dbd"],
            "synchro_base_utdf": env["sandbox_fixtures"]["synchro_exp1_utdf"],
            "vissim_base_inpx": env["sandbox_fixtures"]["vissim_exp1_inpx"],
        },
        "simulation": {
            "vissim_period_sec": sim_sec,
            "vissim_seeds": [42, 43, 44, 45, 46],
            "geh_pass_ratio_min": 0.85,
            "geh_threshold": 5.0,
        },
        "reporting": {
            "language": "bilingual",
            "table_style": "white_three_line",
            "export_docx": True,
            "export_latex": True,
            "max_docx_mb": max_mb,
        },
    }


def scaffold_project_from_brief(brief_path: Path, out_dir: Path) -> Dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for sub in ("01_inputs", "02_staging", "03_outputs"):
        (out / sub).mkdir(exist_ok=True)
    manifest = parse_brief_to_manifest(brief_path, project_id=out.name)
    m_path = out / "project_manifest.json"
    m_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"project_dir": str(out), "manifest_path": str(m_path), "manifest": manifest}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Auto-scaffold ATSV project from course brief")
    parser.add_argument("--brief", required=True, help="Path to .md / .txt / .pdf course brief")
    parser.add_argument("--out-dir", required=True, help="Target project directory under projects/")
    args = parser.parse_args()
    print(json.dumps(scaffold_project_from_brief(Path(args.brief), Path(args.out_dir)), indent=2, ensure_ascii=False))
