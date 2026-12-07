# -*- coding: utf-8 -*-
"""
project_runner.py — Zero-Human End-to-End Master Project Orchestrator.

Reads any project's manifest.json and executes all stages continuously with checkpoint/resume:
  Stage 1: utdf_build       -> Generate & validate all scenario UTDFs (single, arterial, grid, split-shift)
  Stage 2: synchro_run      -> Unattended Synchro 11 import, optimize, and Dual Native / Arterial export
  Stage 3: simtraffic_run   -> Unattended SimTraffic 11 multi-seed runs & Queuing/Blocking export
  Stage 4: parse_evaluate   -> Parse all .txt reports into CSVs + ranking + Before/After deltas
  Stage 5: charts_and_docx  -> Generate crisp charts + compile < 4.4 MB Word course design report
"""
import argparse
import csv
import json
import os
from typing import Any, Dict, List, Optional

from adapters import registry
from core.reporting import chart_factory, docx_builder
from core.state_machine import load_state, save_state


def _load_state(state_path: str) -> Dict[str, Any]:
    return load_state(state_path)


def _save_state(state_path: str, state: Dict[str, Any]) -> None:
    save_state(state_path, state)


def run_vissim_project(
    manifest_path: str,
    manifest: Dict[str, Any],
    dry_run: bool = False,
) -> Dict[str, Any]:
    """VISSIM capability-contract branch (A-02): validate -> import -> run.

    Bound to the ``vissim_reference`` adapter capabilities instead of the
    hardcoded Synchro keys, so manifests can switch software without touching
    the orchestrator body. ``dry_run`` performs zero GUI interaction.
    """
    from orchestrator.capability_contract import run_capability_pipeline

    proj_dir = os.path.dirname(os.path.abspath(manifest_path))
    out_dir = os.path.join(proj_dir, "output")
    os.makedirs(out_dir, exist_ok=True)

    model_raw = manifest.get("model_path") or manifest.get("inpx") or manifest.get("model_inpx")
    if not model_raw:
        return {"ok": False, "error_code": "MISSING_MODEL_PATH", "adapter": "vissim_reference"}
    model_path = model_raw if os.path.isabs(str(model_raw)) else os.path.join(proj_dir, str(model_raw))

    entry = registry.get_adapter_entry(
        "vissim_reference", dry_run=True if dry_run else None, runs_root=os.path.join(proj_dir, "runs")
    )
    experiment_key = str(manifest.get("experiment_key", "default"))
    stages = ["validate", "import", "run"]
    pipe = run_capability_pipeline(
        entry,
        stages=stages,
        context={
            "validate": {"inpx_path": model_path, "experiment_key": experiment_key},
            "import": {"inpx_path": model_path, "experiment_key": experiment_key},
            "run": {},
        },
    )

    summary_path = os.path.join(out_dir, "vissim_run_summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(pipe, f, ensure_ascii=False, indent=2)

    return {
        "ok": bool(pipe.get("ok")),
        "adapter": "vissim_reference",
        "project_id": manifest.get("project_id"),
        "dry_run": dry_run,
        "stages_executed": pipe.get("stages_executed"),
        "summary_json": summary_path,
        "pipeline": pipe,
    }


def run_project(
    manifest_path: str,
    config_path: str = "config/default_platform_config.json",
    atlas_path: str = "config/ui_atlas_normalized.json",
    dry_run: bool = False,
    resume: bool = True,
) -> Dict[str, Any]:
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    # 能力契约分支：manifest 指定 vissim_reference 时走 VISSIM 能力阶段（支持 --dry-run）
    if str(manifest.get("adapter", "synchro_reference")) == "vissim_reference":
        return run_vissim_project(manifest_path, manifest, dry_run=dry_run)

    # 适配层解析：编排器只依赖注册表，不直接绑定任何被控软件
    adapter = registry.get_adapter(str(manifest.get("adapter", "synchro_reference")))
    SynchroDriver = adapter["synchro_driver"].SynchroDriver
    SimTrafficDriver = adapter["simtraffic_driver"].SimTrafficDriver
    utdf_studio = adapter["utdf_studio"]
    report_parser = adapter["report_parser"]
    metrics_evaluator = adapter["metrics_evaluator"]

    proj_dir = os.path.dirname(os.path.abspath(manifest_path))
    utdf_dir = os.path.join(proj_dir, "utdf")
    rep_dir = os.path.join(proj_dir, "reports")
    sim_dir = os.path.join(proj_dir, "simtraffic")
    chart_dir = os.path.join(proj_dir, "charts")
    out_dir = os.path.join(proj_dir, "output")
    state_path = os.path.join(proj_dir, "state", "run_state.json")
    for d in (utdf_dir, rep_dir, sim_dir, chart_dir, out_dir):
        os.makedirs(d, exist_ok=True)

    state = _load_state(state_path) if resume else {"completed_scenarios": {}}
    state.setdefault("completed_scenarios", {})
    topology = manifest.get("topology", {"type": "single_intersection"})
    scenarios = manifest.get("scenarios", [])

    synchro = SynchroDriver(config_path=config_path, atlas_path=atlas_path, dry_run=dry_run)
    simtraffic = SimTrafficDriver(config_path=config_path, atlas_path=atlas_path, dry_run=dry_run)

    summary_rows = []  # type: List[Dict[str, Any]]
    utdf_validations = []  # type: List[Dict[str, Any]]

    for idx, sc in enumerate(scenarios):
        sc_id = str(sc["id"])
        utdf_path = os.path.join(utdf_dir, "{}.csv".format(sc_id))
        rep_path = os.path.join(rep_dir, "{}_report.txt".format(sc_id))

        # Stage 1: Programmatic UTDF Build
        t_type = topology.get("type", "single_intersection")
        overrides = sc.get("overrides", {})
        if sc.get("split_shift_from"):
            base_utdf = os.path.join(utdf_dir, "{}.csv".format(sc["split_shift_from"]))
            utdf_studio.shift_major_green_split(base_utdf, utdf_path, float(sc.get("delta_sec", 0.0)))
        elif t_type == "single_intersection":
            utdf_studio.generate_single_intersection(utdf_path, overrides=overrides)
        elif t_type == "arterial_corridor":
            utdf_studio.generate_arterial_corridor(
                output_path=utdf_path,
                spacings_m=topology.get("spacings_m", [350.0, 450.0, 400.0]),
                base_overrides=overrides,
                per_node_overrides=sc.get("per_node_overrides"),
                partition_threshold=int(sc.get("partition_threshold", 0)),
                network_name=sc_id,
            )
        elif t_type == "grid_network":
            utdf_studio.generate_grid_network(
                output_path=utdf_path,
                rows=int(topology.get("rows", 2)),
                cols=int(topology.get("cols", 2)),
                dx_m=float(topology.get("dx_m", 400.0)),
                dy_m=float(topology.get("dy_m", 350.0)),
                base_overrides=overrides,
                partition_threshold=int(sc.get("partition_threshold", 0)),
                network_name=sc_id,
            )
        val = utdf_studio.validate_utdf_file(utdf_path)
        utdf_validations.append(val)
        if not val["ok"]:
            raise RuntimeError("UTDF validation failed for {}: {}".format(sc_id, val))

        # Stage 2: Unattended Synchro 11 Execution (skip if already completed in checkpoint)
        if not (resume and state.get("completed_scenarios", {}).get(sc_id) == "done" and os.path.isfile(rep_path)):
            synchro.import_utdf(utdf_path)
            if sc.get("force_pretimed_f5", False):
                synchro.set_pretimed_in_f5(cycle_sec=sc.get("overrides", {}).get("cycle"))
            if sc.get("optimize_mode"):
                synchro.optimize(mode=str(sc["optimize_mode"]))
            if t_type in ("arterial_corridor", "grid_network") and sc.get("export_arterial", True):
                synchro.export_single_report("Report_Arterial", rep_path)
            else:
                synchro.dual_native_export(
                    merged_txt_path=rep_path,
                    hcm_version=str(sc.get("hcm_version", "HCM 6th")),
                    is_split_phasing=bool(sc.get("is_split_phasing", False)),
                )

            # Stage 3: Optional SimTraffic 11 Multi-Seed Microsimulation
            if sc.get("run_simtraffic", False):
                synchro.launch_simtraffic()
                simtraffic.run_multi_seed_batch(
                    scenario_id=sc_id,
                    out_dir=sim_dir,
                    num_seeds=int(sc.get("simtraffic_seeds", 3)),
                    wait_sim_sec=float(sc.get("simtraffic_wait_sec", 12.0)),
                )
            state.setdefault("completed_scenarios", {})[sc_id] = "done"
            _save_state(state_path, state)

        # Stage 4: Parse Report (or synthesize dry-run placeholder row for offline pipeline verification)
        if os.path.isfile(rep_path):
            with open(rep_path, "r", encoding="utf-8", errors="replace") as rf:
                txt = rf.read()
            if t_type in ("arterial_corridor", "grid_network") and sc.get("export_arterial", True):
                parsed = report_parser.parse_network_arterial_report(txt, scenario_id=sc_id)
            else:
                parsed = report_parser.parse_intersection_report(txt, scenario_id=sc_id)
        else:
            # Dry-run deterministic synthetic preview row (strictly tagged dry_run=True)
            parsed = {
                "scenario_id": sc_id,
                "cycle_s": float(overrides.get("cycle", 100)),
                "control_delay_s": round(48.0 - idx * 3.5, 2),
                "los": "D" if (48.0 - idx * 3.5) >= 35.0 else "C",
                "vc_ratio": round(0.86 - idx * 0.04, 2),
                "dry_run_synthetic": True,
            }
        parsed["label"] = sc.get("label", sc_id)
        summary_rows.append(parsed)

    # Rank scenarios
    metric_key = "total_delay_hr" if (summary_rows and "total_delay_hr" in summary_rows[0] and summary_rows[0]["total_delay_hr"] is not None) else "control_delay_s"
    ranked = metrics_evaluator.rank_scenarios(summary_rows, primary_metric=metric_key, lower_is_better=True)

    # Save CSV
    csv_path = os.path.join(out_dir, "{}_summary.csv".format(manifest.get("project_id", "project")))
    if ranked:
        fieldnames = list(ranked[0].keys())
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as cf:
            writer = csv.DictWriter(cf, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(ranked)

    # Stage 5: Charts + Word Report
    chart_path = os.path.join(chart_dir, "scenario_comparison.png")
    cats = [str(r.get("label", r["scenario_id"])) for r in ranked]
    vals = [float(r[metric_key]) if r.get(metric_key) is not None else 0.0 for r in ranked]
    chart_factory.plot_grouped_bars(
        categories=cats,
        series_dict={metric_key: vals},
        title="{} - Scenario Comparison".format(manifest.get("project_title", "Synchro Project")),
        ylabel=metric_key,
        out_path=chart_path,
    )

    docx_path = os.path.join(out_dir, "{}_report.docx".format(manifest.get("project_id", "project")))
    table_headers = ["Rank", "Scenario", metric_key, "Delta vs Base (%)"]
    table_rows = [
        [r.get("rank"), r.get("label", r["scenario_id"]), r.get(metric_key), r.get("delta_vs_baseline_pct")]
        for r in ranked
    ]
    docx_res = docx_builder.build_course_design_docx(
        output_docx=docx_path,
        title=manifest.get("project_title", "Synchro 11 Course Design Report"),
        subtitle="Generated automatically by Synchro 11 Universal Zero-Human Automation Platform v3.0",
        metadata={
            "Project ID": str(manifest.get("project_id", "")),
            "Topology": str(topology.get("type", "")),
            "Total Scenarios": str(len(scenarios)),
            "Mode": "Dry-Run Verification" if dry_run else "Live Unattended Execution",
        },
        sections=[
            {
                "heading": "1. Experimental Design & Network Topology",
                "paragraphs": [
                    manifest.get("description", "Automated Synchro 11 / SimTraffic 11 simulation study."),
                    "All UTDF files passed UTF-8-BOM and pure CRLF structural verification prior to import.",
                ],
            },
            {
                "heading": "2. Quantitative Results & Scenario Ranking",
                "paragraphs": ["The table and chart below summarize the ranked performance across all configured scenarios."],
                "table": {"caption": "Table 1. Scenario Performance Summary", "headers": table_headers, "rows": table_rows},
                "figure": {"path": chart_path, "caption": "Figure 1. Quantitative Comparison Across Scenarios"},
            },
        ],
    )

    return {
        "ok": True,
        "project_id": manifest.get("project_id"),
        "scenarios_count": len(scenarios),
        "utdf_all_valid": all(v["ok"] for v in utdf_validations),
        "summary_csv": csv_path,
        "chart_png": chart_path,
        "report_docx": docx_res,
        "dry_run": dry_run,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Universal Zero-Human Synchro 11 Project Orchestrator")
    parser.add_argument("--manifest", required=True, help="Path to project manifest.json")
    parser.add_argument("--config", default="config/default_platform_config.json")
    parser.add_argument("--atlas", default="config/ui_atlas_normalized.json")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()
    res = run_project(
        manifest_path=args.manifest,
        config_path=args.config,
        atlas_path=args.atlas,
        dry_run=args.dry_run,
        resume=(not args.no_resume),
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
