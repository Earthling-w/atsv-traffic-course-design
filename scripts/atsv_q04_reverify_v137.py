# -*- coding: utf-8 -*-
"""
ATSV v1.37 Q-01..Q-04 + current-coursework isolation gate reverification.

Runs 6 independent live probes, prints a per-check verdict table and dumps
output/v137_q04_reverify.json. Python 3.8.10 compatible, no GUI, no prompts.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import threading
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from adapters.arcmap_adapter.arcgis_v137_soak_safe import split_arcgis_exports_v137
from adapters.synchro_adapter.synchro_v137_soak_safe import write_utdf_atomic_v137
from adapters.transcad_adapter.transcad_v137_soak_safe import match_corridors_v137
from adapters.vissim_adapter.vissim_v137_soak_safe import (
    inspect_inpx_v137,
    verify_equal_demand_v137,
)
from chaos.overnight_soak_6user_v137 import (
    _make_inpx,
    _make_png,
    _make_utdf,
    run_concurrency_torture_v137,
)
from mcp.atsv_mcp_server_v137 import ATSVMCPServerV137

CN_LABEL = "\u5386\u53f2\u4f5c\u4e1a\u4e2d\u6587\u8def\u53e3"

RESULTS = []


def _record(check, ok, detail, evidence=None):
    RESULTS.append({"check": check, "ok": bool(ok), "detail": detail, "evidence": evidence or {}})
    print("[%s] %-46s %s" % ("PASS" if ok else "FAIL", check, detail))


def check_q01_readonly_rollback():
    """Q-01: readonly sync target -> structured error + rollback, zero bare PermissionError."""
    name = "Q-01 readonly target structured error + rollback"
    bare_perm = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, pub, ev = root / "src", root / "pub", root / "ev"
        _make_png(src / "a_map.png", 2400, 1800, 300)
        _make_png(src / "b_map.png", 2400, 1800, 300)
        try:
            r1 = split_arcgis_exports_v137(str(src), str(pub), str(ev))
            ro = pub / "b_map.png"
            before = len(list(pub.iterdir()))
            os.chmod(str(ro), stat.S_IREAD)
            try:
                r2 = split_arcgis_exports_v137(str(src), str(pub), str(ev))
            except PermissionError:
                bare_perm.append("split_arcgis_exports_v137 raised bare PermissionError")
                r2 = {}
            finally:
                os.chmod(str(ro), stat.S_IREAD | stat.S_IWRITE)
        except PermissionError:
            bare_perm.append("setup raised bare PermissionError")
            r1, r2, before = {}, {}, 0
    ok = (
        r1.get("ok") is True
        and r2.get("ok") is False
        and r2.get("error_code") == "ATSV-ARC-TARGET-READONLY"
        and bool(r2.get("rolled_back"))
        and not bare_perm
    )
    _record(
        name,
        ok,
        "error_code=%s rolled_back=%s bare_PermissionError=%d"
        % (r2.get("error_code"), r2.get("rolled_back"), len(bare_perm)),
        {"first_run_ok": r1.get("ok"), "readonly_result": r2, "bare_permission_errors": bare_perm},
    )


def check_q02_nonfinite():
    """Q-02: NaN/Inf/1e308 rejected in TransCAD + VISSIM, MCP JSON strictly legal."""
    name = "Q-02 NaN/Inf/1e308 rejection + strict JSON"
    tc_codes = [
        match_corridors_v137({"A": float("nan")}, {"a": 0.5}).get("error_code"),
        match_corridors_v137({"A": float("inf")}, {"a": 0.5}).get("error_code"),
        match_corridors_v137({"A": 1e308}, {"a": 1e308}).get("error_code"),
    ]
    tc_ok = all(c == "ATSV-TC-NONFINITE" for c in tc_codes)

    vis_codes = []
    with tempfile.TemporaryDirectory() as tmp:
        p1, p2 = Path(tmp) / "nan.inpx", Path(tmp) / "inf.inpx"
        _make_inpx(p1, "1 0", "nan")
        _make_inpx(p2, "1 0", "1e308")
        vis_codes.append(inspect_inpx_v137(str(p1)).get("error_code"))
        vis_codes.append(inspect_inpx_v137(str(p2)).get("error_code"))
        vis_codes.append(verify_equal_demand_v137(str(p1), str(p2)).get("error_code"))
    vis_ok = all(c == "ATSV-VIS-NONFINITE-VOLUME" for c in vis_codes)

    mcp = ATSVMCPServerV137()
    raw_nan = mcp.handle_json(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "transcad_match_corridors",
                    "arguments": {"transcad_links": {"A": float("nan")}, "fw_links": {"a": 0.5}},
                },
            }
        )
    )
    raw_inf = mcp.handle_json(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "transcad_match_corridors",
                    "arguments": {"transcad_links": {"A": float("inf")}, "fw_links": {"a": 0.5}},
                },
            }
        )
    )
    json_legal = True
    for raw in (raw_nan, raw_inf):
        try:
            json.loads(raw)
        except ValueError:
            json_legal = False
        if "NaN" in raw or "Infinity" in raw or "-Infinity" in raw:
            json_legal = False

    ok = tc_ok and vis_ok and json_legal
    _record(
        name,
        ok,
        "transcad=%s vissim=%s mcp_strict_json=%s" % (tc_ok, vis_ok, json_legal),
        {"transcad_codes": tc_codes, "vissim_codes": vis_codes, "mcp_body_head": raw_nan[:160]},
    )


def check_q03_concurrency():
    """Q-03: 4 threads x 24 rounds concurrent UTDF writes -> 0 mixed rounds."""
    name = "Q-03 4-thread x 24-round UTDF concurrency (0 mixing)"
    with tempfile.TemporaryDirectory() as tmp:
        res = run_concurrency_torture_v137(Path(tmp), rounds=24, threads=4)
    mixed = res.get("mixed_rounds")
    errs = res.get("error_rounds")
    ok = res.get("ok") is True and mixed == 0 and errs == 0
    _record(
        name,
        ok,
        "mixed_rounds=%s/24 error_rounds=%s" % (mixed, errs),
        {k: v for k, v in res.items() if k != "per_round"},
    )


def check_q04_utf8_bom():
    """Q-04: default utf-8-sig with BOM, metadata declared, Chinese decodes clean."""
    name = "Q-04 utf-8-sig BOM + encoding metadata"
    with tempfile.TemporaryDirectory() as tmp:
        tdir = Path(tmp) / "utdf_bom"
        res = write_utdf_atomic_v137(_make_utdf("1", CN_LABEL), str(tdir))
        raw = (tdir / "LAYOUT.csv").read_bytes() if (tdir / "LAYOUT.csv").exists() else b""
    bom = raw.startswith(b"\xef\xbb\xbf")
    decoded_ok = False
    if raw:
        try:
            decoded_ok = CN_LABEL in raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            decoded_ok = False
    ok = (
        res.get("ok") is True
        and res.get("encoding") == "utf-8-sig"
        and res.get("has_bom") is True
        and bom
        and decoded_ok
    )
    _record(
        name,
        ok,
        "encoding=%s has_bom=%s raw_BOM=%s chinese_decoded=%s"
        % (res.get("encoding"), res.get("has_bom"), bom, decoded_ok),
        {"bytes_head": raw[:24].hex() if raw else None},
    )


def check_isolation_gates():
    """Isolation: ArcGIS + Synchro refuse protected current-coursework paths, 0 bytes written."""
    name = "ISO current-coursework path guard (ArcGIS + Synchro)"
    cases = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / "src"
        _make_png(src / "a_map.png", 2400, 1800, 300)
        protected_pub = root / "0662-DemoStudent-VISSIM-Report-v131.docx" / "pub"
        protected_ev = root / "verified_data" / "ev"
        r_arc = split_arcgis_exports_v137(
            str(src), str(protected_pub), str(protected_ev), enforce_coursework_guard=True
        )
        arc_bytes = 0
        for d in (protected_pub, protected_ev):
            if d.exists():
                arc_bytes += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        cases.append(
            {
                "probe": "arcgis_protected_out",
                "error_code": r_arc.get("error_code"),
                "bytes_written": arc_bytes,
            }
        )

        protected_utdf = root / "0662-DemoStudent-Synchro-Week4-Report-v131" / "utdf"
        r_syn = write_utdf_atomic_v137(
            _make_utdf("1", CN_LABEL), str(protected_utdf), enforce_coursework_guard=True
        )
        syn_bytes = 0
        if protected_utdf.exists():
            syn_bytes += sum(f.stat().st_size for f in protected_utdf.rglob("*") if f.is_file())
        cases.append(
            {
                "probe": "synchro_protected_out",
                "error_code": r_syn.get("error_code"),
                "bytes_written": syn_bytes,
            }
        )

        # Negative control: guard must NOT block a legal sandbox path.
        safe = root / "output_sandbox" / "utdf"
        r_safe = write_utdf_atomic_v137(
            _make_utdf("1", CN_LABEL), str(safe), enforce_coursework_guard=True
        )
        cases.append({"probe": "negative_control_sandbox", "ok": r_safe.get("ok")})

    ok = (
        cases[0]["error_code"] == "ATSV-ARC-PROTECTED-COURSEWORK-PATH"
        and cases[0]["bytes_written"] == 0
        and cases[1]["error_code"] == "ATSV-SYN-PROTECTED-COURSEWORK-PATH"
        and cases[1]["bytes_written"] == 0
        and cases[2]["ok"] is True
    )
    _record(
        name,
        ok,
        "arc=%s/%dB syn=%s/%dB sandbox_ok=%s"
        % (
            cases[0]["error_code"],
            cases[0]["bytes_written"],
            cases[1]["error_code"],
            cases[1]["bytes_written"],
            cases[2]["ok"],
        ),
        {"cases": cases},
    )


def check_concurrency_multithread_guard():
    """Extra: 4 threads racing the same target dir never raise bare exceptions."""
    name = "ISO concurrent guard no bare exception (4 threads)"
    errors = []
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "utdf_race"

        def worker(i):
            try:
                write_utdf_atomic_v137(_make_utdf(str(i), CN_LABEL), str(target))
            except Exception as exc:  # noqa: BLE001
                errors.append("%s: %s" % (type(exc).__name__, exc))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        final_ok = write_utdf_atomic_v137(_make_utdf("final", CN_LABEL), str(target)).get("ok")
    ok = not errors and final_ok is True
    _record(name, ok, "bare_exceptions=%d final_write_ok=%s" % (len(errors), final_ok), {"errors": errors})


def main():
    print("=" * 78)
    print("ATSV v1.37 Q-01..Q-04 REVERIFICATION")
    print("python=%s" % sys.version.split()[0])
    print("=" * 78)
    checks = [
        check_q01_readonly_rollback,
        check_q02_nonfinite,
        check_q03_concurrency,
        check_q04_utf8_bom,
        check_isolation_gates,
        check_concurrency_multithread_guard,
    ]
    for fn in checks:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            _record(fn.__name__, False, "EXCEPTION %s: %s" % (type(exc).__name__, exc),
                    {"trace": traceback.format_exc()})

    passed = sum(1 for r in RESULTS if r["ok"])
    total = len(RESULTS)
    payload = {
        "suite": "v137_q04_reverify",
        "python": sys.version.split()[0],
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "ok": passed == total,
        "results": RESULTS,
    }
    out = REPO / "output" / "v137_q04_reverify.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("-" * 78)
    print("RESULT %d/%d passed -> %s" % (passed, total, out))
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
