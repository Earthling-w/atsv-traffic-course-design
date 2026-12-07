#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线端到端自测脚本（无需 Vissim 环境）：
在临时目录中构造最小合法底模 .inpx 与模拟 SQLite .results/*.db，
全流程验证 fix_exp5_2_weaving / gen_exp5_3_merge / gen_exp6_1_routes /
gen_exp6_2_accident / gen_exp7_ped_clone / analyze_all_exp5_6_7 全部零报错！
（注：自测仅在临时目录执行，测试结束后自动清理，不污染工程数据。）
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

MOCK_VEH_INPX = """<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<network vissimVersion="2026.00-03">
  <simulation simPeriod="600" numRuns="1" randSeed="42" randSeedIncr="1"/>
  <drivingBehaviors>
    <drivingBehavior no="3" name="Freeway" carFollowModType="WIEDEMANN99" coopLnChg="false"/>
    <drivingBehavior no="9" name="Weaving_Coop" carFollowModType="WIEDEMANN99" coopLnChg="true"/>
  </drivingBehaviors>
  <desSpeedDistributions/>
  <vehicleCompositions/>
  <links>
    <link no="1" name="Main_Up" linkBehavType="9">
      <geometry><linkPolyPts><linkPolyPoint x="0" y="0"/><linkPolyPoint x="200" y="0"/></linkPolyPts></geometry>
      <lanes><lane width="3.5"/><lane width="3.5"/></lanes>
    </link>
  </links>
</network>
"""

MOCK_PED_INPX = """<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<network vissimVersion="2026.00-03">
  <simulation simPeriod="300" numRuns="1" randSeed="42" randSeedIncr="1"/>
  <pedestrianInputs>
    <pedestrianInput no="1" name="In">
      <timeIntPedVols><timeIntervalPedVolume timeInt="1 0" volume="1000"/></timeIntPedVols>
    </pedestrianInput>
    <pedestrianInput no="2" name="Out">
      <timeIntPedVols><timeIntervalPedVolume timeInt="1 0" volume="1000"/></timeIntPedVols>
    </pedestrianInput>
  </pedestrianInputs>
</network>
"""


def _create_mock_veh_db(db_path: Path, speed: float, delay: float, arrived: float, dc_flows: dict | None = None) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval "
            "(TIMEINT TEXT, SPEEDAVG REAL, DELAYAVG REAL, STOPSAVG REAL, VEHARR REAL)"
        )
        conn.execute(
            "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval VALUES (?,?,?,?,?)",
            ("0-120", speed * 1.05, delay * 0.5, 0.0, arrived * 0.2),
        )
        conn.execute(
            "INSERT INTO VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval VALUES (?,?,?,?,?)",
            ("120-600", speed, delay, 0.1, arrived),
        )
        if dc_flows:
            conn.execute(
                "CREATE TABLE DATACOLLECTIONMEASUREMENT_EvaluationTimeInterval "
                "(TIMEINT TEXT, DATACOLLECTIONMEASUREMENT INTEGER, VEHS REAL, SPEED REAL)"
            )
            for mid, vehs in dc_flows.items():
                conn.execute(
                    "INSERT INTO DATACOLLECTIONMEASUREMENT_EvaluationTimeInterval VALUES (?,?,?,?)",
                    ("120-600", mid, vehs, speed),
                )


def _create_mock_ped_db(db_path: Path, travt: float, delay: float, speed_ms: float, arrived: float) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE PEDESTRIANNETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval "
            "(TIMEINT TEXT, TRAVTM REAL, DELAYAVG REAL, SPEEDAVG REAL, PEDARR REAL)"
        )
        conn.execute(
            "INSERT INTO PEDESTRIANNETWORKPERFORMANCEMEASUREMENT_EvaluationTimeInterval VALUES (?,?,?,?,?)",
            ("120-600", travt, delay, speed_ms, arrived),
        )


def _run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        print("STDOUT:\n", res.stdout)
        print("STDERR:\n", res.stderr)
        raise AssertionError(f"命令执行失败: {' '.join(cmd)}")
    print(res.stdout.strip())


def main() -> None:
    scripts_dir = Path(__file__).resolve().parent
    project_root = scripts_dir.parent
    exp5 = project_root / "experiments" / "Exp5"
    exp6 = project_root / "experiments" / "Exp6"
    exp7 = project_root / "experiments" / "Exp7"
    py = sys.executable

    with tempfile.TemporaryDirectory(prefix="vissim_pack_selftest_") as tmp:
        root = Path(tmp)
        (root / "Exp5" / "models").mkdir(parents=True)
        (root / "Exp6" / "models").mkdir(parents=True)
        (root / "Exp7" / "models").mkdir(parents=True)

        # 准备模拟底模
        for pct in ("080", "100", "120", "150"):
            (root / "Exp5" / "models" / f"Exp5_WV_{pct}.inpx").write_text(MOCK_VEH_INPX, encoding="utf-8")
        base_inpx = root / "Exp5" / "models" / "Exp5_WV_100.inpx"
        (root / "Exp7" / "models" / "Exp7_PlanA.inpx").write_text(MOCK_PED_INPX, encoding="utf-8")
        (root / "Exp7" / "models" / "Exp7_PlanB.inpx").write_text(MOCK_PED_INPX, encoding="utf-8")

        # 1. 测试全部生成器与修复器
        _run([py, str(exp5 / "fix_exp5_2_weaving.py"), "--models-dir", str(root / "Exp5" / "models")])
        _run([py, str(exp5 / "gen_exp5_3_merge.py"), "--base", str(base_inpx), "--out-dir", str(root / "Exp5" / "models")])
        _run([py, str(exp6 / "gen_exp6_1_routes.py"), "--base", str(base_inpx), "--out-dir", str(root / "Exp6" / "models")])
        _run([py, str(exp6 / "gen_exp6_2_accident.py"), "--base", str(base_inpx), "--out-dir", str(root / "Exp6" / "models")])
        _run([
            py, str(exp7 / "gen_exp7_ped_clone.py"),
            "--plan-a", str(root / "Exp7" / "models" / "Exp7_PlanA.inpx"),
            "--plan-b", str(root / "Exp7" / "models" / "Exp7_PlanB.inpx"),
            "--out-dir", str(root / "Exp7" / "models"),
        ])

        # 2. 构造临时模拟 .db 验证后处理与出图（仅用于单元测试代码通路）
        for i in range(1, 6):
            for pct, sp, arr in [("080", 92.0, 560), ("100", 84.0, 700), ("120", 72.0, 830), ("150", 51.0, 990)]:
                _create_mock_veh_db(root / "Exp5" / "models" / f"Exp5_WV_{pct}.results" / f"run_{i:03d}.db", sp + i * 0.2, 5.0 + i, arr + i)
            for q, sp, arr in [(2000, 91.0, 335), (2500, 84.5, 400), (3000, 76.0, 465), (3500, 62.0, 515)]:
                _create_mock_veh_db(root / "Exp5" / "models" / f"Exp5_MG_{q}.results" / f"run_{i:03d}.db", sp + i * 0.2, 4.0 + i, arr + i)
            for stem, dl in [("Exp6_1_OD", 3.2), ("Exp6_1_Section", 4.1)]:
                _create_mock_veh_db(
                    root / "Exp6" / "models" / f"{stem}.results" / f"run_{i:03d}.db",
                    46.0, dl + i * 0.1, 165,
                    dc_flows={1: 10.6, 2: 9.4, 3: 146.5, 4: 13.3, 5: 120.0, 6: 13.2},
                )
            for lbl, sp_b, sp_a, dl_b, dl_a, arr in [
                ("Low", 59.0, 54.0, 0.5, 2.5, 200),
                ("Mid", 56.0, 41.0, 1.5, 14.0, 400),
                ("High", 51.0, 22.0, 4.0, 48.0, 490),
            ]:
                _create_mock_veh_db(root / "Exp6" / "models" / f"Exp6_2_{lbl}_Base.results" / f"run_{i:03d}.db", sp_b, dl_b, arr)
                _create_mock_veh_db(root / "Exp6" / "models" / f"Exp6_2_{lbl}_Acc.results" / f"run_{i:03d}.db", sp_a, dl_a, arr * 0.85)
            for plan, tt_f, dl_f in [("PlanA", 1.0, 1.0), ("PlanB", 1.4, 2.2)]:
                for lbl, base_tt, base_dl, arr in [("Low", 16.0, 1.5, 320), ("Mid", 19.0, 4.0, 640), ("High", 24.0, 10.0, 920)]:
                    _create_mock_ped_db(
                        root / "Exp7" / "models" / f"Exp7_{plan}_{lbl}.results" / f"run_{i:03d}.db",
                        base_tt * tt_f + i * 0.1, base_dl * dl_f + i * 0.1, 1.2, arr,
                    )

        # 3. 测试统一后处理与 5 张图输出
        _run([py, str(scripts_dir / "analyze_all_exp5_6_7.py"), "--root", str(root), "--only", "all"])

        # 校验全部产物存在且非空（每个试验自包含 results/figures）
        expected = {
            "Exp5": (
                ["summary_exp5_2.csv", "summary_exp5_3.csv"],
                ["fig5_2_hcm27_weaving.png", "fig5_3_hcm28_merge.png"],
            ),
            "Exp6": (
                ["summary_exp6_1.csv", "summary_exp6_2.csv"],
                ["fig6_1_route_decisions.png", "fig6_2_accident_impact.png"],
            ),
            "Exp7": (
                ["summary_exp7.csv"],
                ["fig7_1_subway_pedestrian.png"],
            ),
        }
        for exp_name, (csvs, pngs) in expected.items():
            for c in csvs:
                p = root / exp_name / "results" / c
                assert p.exists() and p.stat().st_size > 0, f"缺少或空 CSV: {exp_name}/{c}"
            for g in pngs:
                p = root / exp_name / "figures" / g
                assert p.exists() and p.stat().st_size > 5000, f"缺少或异常 PNG: {exp_name}/{g}"

    print("\n=== ALL SELF-TESTS PASSED (6/6 脚本 + 5 CSV + 5 PNG 全部校验通过) ===")


if __name__ == "__main__":
    main()
