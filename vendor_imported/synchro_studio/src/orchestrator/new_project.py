# -*- coding: utf-8 -*-
"""
new_project.py — One-Command Course Design Project Scaffolder.

Usage:
  python -m src.orchestrator.new_project --name chd_arterial_design --template arterial
  python -m src.orchestrator.new_project --name chd_grid_design --template grid
  python -m src.orchestrator.new_project --name chd_single_int --template intersection
"""
import argparse
import json
import os
import shutil
from typing import Dict

TEMPLATE_MAP = {
    "intersection": "single_intersection_manifest.json",
    "arterial": "arterial_corridor_manifest.json",
    "grid": "grid_network_manifest.json",
}


def scaffold_project(
    project_name: str,
    template: str = "arterial",
    projects_root: str = "projects",
    templates_dir: str = "projects/templates",
) -> Dict[str, str]:
    if template not in TEMPLATE_MAP:
        raise ValueError("Unsupported template '{}'. Choose from: {}".format(template, list(TEMPLATE_MAP.keys())))
    tpl_file = os.path.join(templates_dir, TEMPLATE_MAP[template])
    if not os.path.isfile(tpl_file):
        raise FileNotFoundError("Template manifest not found: {}".format(tpl_file))

    proj_dir = os.path.join(projects_root, project_name)
    for sub in ("utdf", "reports", "simtraffic", "charts", "output", "state"):
        os.makedirs(os.path.join(proj_dir, sub), exist_ok=True)

    dst_manifest = os.path.join(proj_dir, "manifest.json")
    with open(tpl_file, "r", encoding="utf-8") as f:
        data = json.load(f)
    data["project_id"] = project_name
    data["project_title"] = "{} ({} Course Design)".format(project_name, template.title())
    with open(dst_manifest, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    return {
        "project_dir": os.path.abspath(proj_dir),
        "manifest_path": os.path.abspath(dst_manifest),
        "template": template,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Scaffold a new Synchro 11 course design project")
    parser.add_argument("--name", required=True, help="Project folder name (e.g. arterial_course_design)")
    parser.add_argument("--template", default="arterial", choices=list(TEMPLATE_MAP.keys()))
    parser.add_argument("--projects-root", default="projects")
    parser.add_argument("--templates-dir", default="projects/templates")
    args = parser.parse_args()
    res = scaffold_project(args.name, args.template, args.projects_root, args.templates_dir)
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
