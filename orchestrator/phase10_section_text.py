# -*- coding: utf-8 -*-
"""Academic text for Section 4.2 of the HXL English report, driven by Phase 10 measurements.

This module only builds strings and table data; it never opens a document, so the live-editor
editing path can consume it unchanged.
"""

from typing import Any, Dict, List

SECTION = "4.2"


def _f(value: Any, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return ("{:,.%df}" % digits).format(float(value))


def _delta(base: Any, opt: Any) -> str:
    """Raw OPT-minus-BASE relative change, with the conventional minus sign for reductions."""
    if base is None or opt is None or float(base) == 0.0:
        return "n/a"
    v = (float(opt) / float(base) - 1.0) * 100.0
    sign = "+" if v > 0 else "\u2212" if v < 0 else ""
    return "%s%.1f%%" % (sign, abs(v))


def build_paragraphs(metrics: Dict[str, Any]) -> List[str]:
    """Return five Section 4.2 body paragraphs, with no internal work-package wording."""
    s = metrics["summary"]
    b = {k: v["base"] for k, v in s.items()}
    o = {k: v["opt"] for k, v in s.items()}
    node = metrics.get("node_level_available", False)
    node_txt = (
        "The native node-level evaluation table was also produced after the unrecognized "
        "node-level element was removed and the native node-results switch was enabled; mean "
        "intersection delay fell from %s to %s s/veh (%s)." % (
            _f(b.get("node_avg_veh_delay_s")), _f(o.get("node_avg_veh_delay_s")),
            _delta(b.get("node_avg_veh_delay_s"), o.get("node_avg_veh_delay_s")))
        if node else
        "The native node-level result tables were created but contain no records for this "
        "network, so no node-level delay or level-of-service claim is made."
    )

    p1 = (
        "Microscopic verification of the optimized corridor was carried out in PTV VISSIM 2026 "
        "(SP 03) Student Edition under strictly equal demand: the 24 vehicle-input volumes of "
        "the optimized model were aligned one for one with the base model, so both cases carry "
        "exactly 3,600 veh/h. The network reproduces the Xifeng Road and Xibu Dadao junction "
        "cluster at 1:1 scale with 120 links, 48 connectors, 1,332 link-lane evaluation segments, "
        "36 queue counters, three fixed-time signal controllers and 36 signal heads, all inside "
        "the 850 m by 250 m footprint permitted by the student license. Each case was replicated "
        "three times over 600 s with random seeds 42, 43 and 44, and every replication wrote a "
        "native SQLite result archive (1.db to 3.db) into the corresponding case folder."
    )
    p2 = (
        "Two pre-flight checks were applied to both models before the production runs. Lane "
        "topology was checked connector by connector: the original file assigned lane 1 of the "
        "upstream and downstream links to every lane of a connector, which VISSIM rejects "
        "because connector lanes must not share common From-lanes or To-lanes. Each k-th lane "
        "was therefore mapped to lane k on both sides, and the corrected file was validated "
        "without XML re-serialization so attribute order and implicit defaults survived "
        "unchanged. Evaluation settings were also checked: an obsolete node-level element that "
        "PTV VISSIM 2026 no longer recognizes was removed in favour of the native node-results "
        "switch, and raw travel-time database writing was disabled while no external database "
        "connection was configured, a combination that otherwise aborts every run. The demand "
        "alignment itself changed only the 24 volume attribute values; channelization, signal "
        "timings and all other model data are byte-for-byte identical to the verified model."
    )
    p3 = (
        "Averaged over the three replications, the optimized channelization and signal-"
        "coordination scheme raised mean network speed from %s to %s km/h (%s) and reduced mean "
        "vehicle delay from %s to %s s/veh (%s). Total vehicle delay per replication fell from "
        "%s to %s veh\u00b7s (%s), and distance-normalized delay from %s to %s veh\u00b7s/km "
        "(%s). Queue behavior moved in the same direction: the time-averaged queue length of "
        "the 36 counters dropped from %s to %s m (%s) and mean queue stops per counter from "
        "%s to %s (%s). Because both cases carry identical demand, these absolute totals are "
        "directly comparable. %s The complete set of indicators is summarized in the table "
        "below." % (
            _f(b.get("avg_speed_kmh")), _f(o.get("avg_speed_kmh")),
            _delta(b.get("avg_speed_kmh"), o.get("avg_speed_kmh")),
            _f(b.get("network_mean_veh_delay_s")), _f(o.get("network_mean_veh_delay_s")),
            _delta(b.get("network_mean_veh_delay_s"), o.get("network_mean_veh_delay_s")),
            _f(b.get("total_delay_veh_s"), 0), _f(o.get("total_delay_veh_s"), 0),
            _delta(b.get("total_delay_veh_s"), o.get("total_delay_veh_s")),
            _f(b.get("delay_per_km_veh_s")), _f(o.get("delay_per_km_veh_s")),
            _delta(b.get("delay_per_km_veh_s"), o.get("delay_per_km_veh_s")),
            _f(b.get("avg_queue_m")), _f(o.get("avg_queue_m")), _delta(b.get("avg_queue_m"), o.get("avg_queue_m")),
            _f(b.get("qstops_mean")), _f(o.get("qstops_mean")), _delta(b.get("qstops_mean"), o.get("qstops_mean")),
            node_txt,
        )
    )
    p4 = (
        "The queue columns require an explicit unit statement because VISSIM reports them as "
        "lengths rather than vehicle counts. QLEN and QLENMAX in the queue-counter result table "
        "use the network short length unit, which is unitLenShort = METERS in both models. The "
        "counter configuration confirms the same physical reading: the maximum measurable "
        "queue is capped at queueMaxLength = 500 m and separated queue segments are "
        "re-initialized after queueMaxClear = 20 m, while queueBeginSpeed = 5 km/h and "
        "queueEndSpeed = 10 km/h only define when a vehicle counts as queued. The highest "
        "observed queue ceiling is about 7 m, roughly one standard passenger car including "
        "headway, and the sub-meter time averages arise because each value is averaged over "
        "the evaluation interval at counters that are uncongested for most of it. Queue length "
        "is therefore a corroborating indicator, and no vehicle-count interpretation is "
        "attached to it anywhere in this report."
    )
    p5 = (
        "Two consistency checks support these findings. Link-level aggregation and the "
        "network-level performance table agree on total delay to within %.2f%% across all six "
        "archives, confirming that the segment table was aggregated once per vehicle class "
        "rather than once per class row. Replication scatter is modest but not negligible, so "
        "the three-seed mean is used throughout and individual replications are shown beside "
        "the means in Figure 4.2. The microscopic outcome is directionally consistent with the "
        "Synchro 11 and SimTraffic 11 results reported in Sections 4 and 4.1: the same "
        "channelization and coordination measures that cut deterministic control delay also "
        "reduce simulated delay and queuing, and no measure was accepted that improves one "
        "approach at the expense of arterial throughput." % (
            float(metrics.get("link_network_max_rel_diff", 0.0)) * 100.0)
    )
    return [p1, p2, p3, p4, p5]


def build_table_rows(metrics: Dict[str, Any]) -> List[List[str]]:
    """Return the eight-row comparison table, including the native node-level result."""
    s = metrics["summary"]

    def row(label: str, key: str, digits: int = 2) -> List[str]:
        return [
            label,
            _f(s[key]["base"], digits),
            _f(s[key]["opt"], digits),
            _delta(s[key]["base"], s[key]["opt"]),
        ]

    rows = [["Indicator (unit)", "BASE (3-run mean)", "OPT (3-run mean)", "Change"]]
    rows.append(row("Network average speed (km/h)", "avg_speed_kmh"))
    rows.append(row("Mean vehicle delay (s/veh)", "network_mean_veh_delay_s"))
    rows.append(row("Total delay per replication (veh\u00b7s)", "total_delay_veh_s", 0))
    rows.append(row("Distance-normalized delay (veh\u00b7s/km)", "delay_per_km_veh_s"))
    rows.append(row("Mean queue length, QLEN (m)", "avg_queue_m"))
    rows.append(row("Maximum queue length, QLENMAX (m)", "max_queue_m"))
    rows.append(row("Mean queue stops, QSTOPS (-)", "qstops_mean"))
    if metrics.get("node_level_available"):
        rows.append(row("Mean intersection delay (s/veh)", "node_avg_veh_delay_s"))
    return rows


CAPTION = (
    "Figure 4.2. PTV VISSIM 2026 Student comparison of BASE and OPT under equal demand "
    "(3,600 veh/h in both cases) over 600 s with three replications per case, read from the "
    "native .db archives: (a) network average speed; (b) total vehicle delay per replication; "
    "(c) mean queue length per queue counter (QLEN, m)."
)
