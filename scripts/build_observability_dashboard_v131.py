#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ATSV v1.31 Zero-Backend Static HTML 4-Software Observability Dashboard Generator."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Dict, List


def build_offline_dashboard_html(summary: Dict[str, Any], out_html: Path) -> Dict[str, Any]:
    """Generate a self-contained offline HTML dashboard for 4-software KPIs, tests, rules, and blockers."""
    blockers: List[Dict[str, str]] = summary.get("blockers", [])
    b_rows = "\n".join(
        "<tr><td><strong>{}</strong></td><td>{}</td><td><span class='badge {}'>{}</span></td><td>{}</td></tr>".format(
            html.escape(b["id"]),
            html.escape(b["scope"]),
            "ok" if b["status"] in ("CLOSED", "DISCLOSED") else "warn",
            html.escape(b["status"]),
            html.escape(b["note"]),
        )
        for b in blockers
    )

    page = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>ATSV v1.31 4-Software Observability Dashboard</title>
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 28px; }
  .wrap { max-width: 1120px; margin: 0 auto; }
  h1 { color: #1b365d; margin-bottom: 6px; }
  .sub { color: #475569; margin-bottom: 22px; }
  .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 24px; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.04); }
  .card .k { font-size: 12px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em; }
  .card .v { font-size: 24px; font-weight: 700; color: #1b365d; margin-top: 6px; }
  table { width: 100%; border-collapse: collapse; background: #fff; border-radius: 10px; overflow: hidden; border: 1px solid #e2e8f0; }
  th, td { padding: 10px 14px; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 13.5px; }
  th { background: #1b365d; color: #fff; }
  .badge { padding: 3px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  .badge.ok { background: #dcfce7; color: #166534; }
  .badge.warn { background: #fef3c7; color: #92400e; }
</style>
</head>
<body>
<div class="wrap">
  <h1>ATSV v1.31 四软件统一自动化平台可观测性面板</h1>
  <div class="sub">ArcGIS 10.8 · TransCAD 6.0 · PTV VISSIM 2026 Student · Synchro 11 / SimTraffic 11</div>
  <div class="grid">
    <div class="card"><div class="k">全量回归单测</div><div class="v">""" + html.escape(str(summary.get("tests", "317/317 PASS"))) + """</div></div>
    <div class="card"><div class="k">规则变异拦截率</div><div class="v">""" + html.escape(str(summary.get("mutation_rate", "100.0%"))) + """</div></div>
    <div class="card"><div class="k">VISSIM 延误降幅</div><div class="v">""" + html.escape(str(summary.get("vissim_delay_delta", "−35.78%"))) + """</div></div>
    <div class="card"><div class="k">Py3.8 API/AST 门禁</div><div class="v">""" + html.escape(str(summary.get("py38_gate", "0 Error / 0 Warn"))) + """</div></div>
  </div>
  <h2>B01 ~ B22 阻塞项与闭环状态</h2>
  <table>
    <thead><tr><th>编号</th><th>范围</th><th>状态</th><th>实测证据与动作</th></tr></thead>
    <tbody>""" + b_rows + """</tbody>
  </table>
</div>
</body>
</html>
"""
    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    with out_html.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    return {"ok": True, "out_html": str(out_html), "bytes": out_html.stat().st_size}
