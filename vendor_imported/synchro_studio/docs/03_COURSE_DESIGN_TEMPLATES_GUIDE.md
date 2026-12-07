# 交通工程课程设计通用建模与评价指南 (`manifest.json` 规范)

无论是单交叉口渠化配时优化、干线绿波协调设计，还是区域路网分区控制课程设计，你都无需重写自动化代码——只需通过 `new_project.py` 生成项目骨架，然后按本指南配置 `manifest.json` 即可。

---

## 1. 三大内置课程设计模板

| 模板名 (`--template`) | 对应文件 | 典型适用场景 |
|---|---|---|
| `intersection` | `projects/templates/single_intersection_manifest.json` | 单交叉口配时优化、控制方式对比、饱流率/绿信比敏感性、左转展宽溢流（SimTraffic） |
| `arterial` | `projects/templates/arterial_corridor_manifest.json` | 4–8 路口城市主干道绿波协调、周期/绿信比/相位差优化、Leading/Lagging 带宽、分区策略对比 |
| `grid` | `projects/templates/grid_network_manifest.json` | M×N 区域路网多方案信号协调、全网延误/停车次数优化、Partition Network 阈值对比 |

一键创建新项目：
```bash
python -m src.orchestrator.new_project --name my_course_design --template arterial
```

---

## 2. `manifest.json` 核心字段速查

```json
{
  "project_id": "my_course_design",
  "project_title": "某城市主干道信号协调控制课程设计",
  "topology": {
    "type": "arterial_corridor",
    "spacings_m": [350.0, 450.0, 400.0]
  },
  "scenarios": [
    {
      "id": "A0_Base",
      "label": "现状方案",
      "optimize_mode": "network",
      "partition_threshold": 0,
      "export_arterial": true,
      "run_simtraffic": true,
      "simtraffic_seeds": 3,
      "overrides": {
        "cycle": 100,
        "sat_flow": 1900,
        "speed_kph": 50,
        "lead_lag": "lead_lag",
        "bay_length_m": {"EBL": 60, "WBL": 60},
        "volumes": {"EBL": 180, "EBT": 900, "WBL": 160, "WBT": 860}
      }
    }
  ]
}
```

- `optimize_mode`：可选 `"splits"`、`"cycle"`、`"offsets"`、`"network"`（依次优化绿信比+周期+相位差），省略则保持导入配时直接评估。
- `partition_threshold`：对应 Synchro Partition Network 的 Coordinatability Factor (CF) 阈值（参考 [MDPI Sustainability 2023 分区研究](https://www.mdpi.com/2071-1050/15/20/14874)）：`0` (`One System`)、`30` (`Divide Rarely`)、`50` (`Divide Sometimes`)、`70` (`Divide Often`)。
- `ref_point`：参考点设置（参考 [City of Vancouver Synchro Modelling Guidelines](https://vancouver.ca/files/cov/synchro-modelling-guidelines.pdf)）：`0` (`Begin of Green`)、`1` (`Begin of Yellow`)。
- `split_shift_from` + `delta_sec`：基于已有方案自动执行双环屏障保序绿信比迁移（主路 `D2/D6 +delta_sec`，次路 `D4/D8 -delta_sec`）。
- `run_simtraffic` + `simtraffic_seeds`：开启后自动执行 `Transfer -> SimTraffic` 并无人值守跑完指定种子数的微观仿真与排队溢流报告导出。

---

## 3. 内置权威交通工程评价指标 (`src/analytics/metrics_evaluator.py`)

1. **OCTA CSPI 干线协调绩效指数**（参考 [OCTA CSPI Western ITE 报告](https://westernite.org/annualmeetings/22_Palm_Springs/Presentations/5c/1_Kulkarni.pdf)）：
   - 由三项加和构成：**平均行程车速**（15–34 mph → 8–36 分）+ **绿红比 Greens per Red**（注意是每次红灯通过绿灯次数，1.0–5.0 → 8–40 分）+ **每英里停车次数 Stops/Mile**（2.3–0.7 → 17–33 分）。
   - 分级标准：`Tier 1 (>80)`、`Tier 2 (70–80)`、`Tier 3 (60–70)`、`Tier 4 (50–60)`、`Tier 5 (<50)`。
2. **Synchro Performance Index (PI)**（参考 [Synchro User Guide](https://pdfcoffee.com/synchro-101-user-guide-pdf-free.html) 与 [MDPI Future Transportation 2023](https://www.mdpi.com/2673-7590/3/2/39)）：
   - `PI = (D × 1 + St × 10 + Q × 100) / 3600`，综合衡量总延误 `D`（秒）、总停车次数 `St` 与排队溢流惩罚 `Q`。
3. **Purdue Coordination Diagram (PCD) 与车队到达类型**：
   - 计算绿灯到达率 `POG`、车队比率 `Rp = POG / (g/C)` 及 HCM 到达类型（Arrival Type 1–6）。
4. **Webster 最优周期参考**：
   - `C0 = (1.5 × L + 5) / (1 - Y)`，用于课程设计中校验 Synchro 优化周期的理论合理性。
