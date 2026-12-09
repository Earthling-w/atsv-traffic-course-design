# -*- coding: utf-8 -*-
"""
ATSV v1.37 six-persona independent manual UAT with a new destructive attack wave.

Each of 6 personas independently runs all 4 software tools (ArcGIS / TransCAD /
VISSIM / Synchro) inside its own isolated sandbox on LEGACY_HW01..03 fixtures,
then executes one signature destructive attack:
  P1 multi-process UTDF lock contention (4 concurrent OS processes)
  P2 write-protected destination (read-only file target + file-as-directory)
  P3 extreme negative floats (-1e308 / -1e-320 / -inf / -0.0)
  P4 20-level nested parentheses corridor keys
  P5 oversized single-paragraph DOCX (200k chars, one paragraph)
  P6 two corrupted manifests present at the same time

Findings are numbered R-01.., recorded only, never mutating kit files.
Output: output/v137_6user_manual_findings.json
Python 3.8.10 compatible, non-interactive.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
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
    verify_vissim_seeds_v137,
)
from chaos.overnight_soak_6user_v137 import (
    LEGACY_ASSIGNMENT_PROFILES,
    _make_inpx,
    _make_png,
    _make_seed_db,
    _make_utdf,
    _make_valid_docx,
)
from core.coursework_isolation_guard_v137 import assert_sandbox_writable_v137
from core.hygiene_gates_v137 import gate_docx_v137

FINDINGS = []
PY = sys.executable


def finding(code, persona, severity, detail, evidence=None):
    FINDINGS.append(
        {
            "id": code,
            "persona": persona,
            "severity": severity,
            "detail": detail,
            "evidence": evidence or {},
        }
    )


def run_4sw(work: Path, profile) -> dict:
    """Full ArcGIS -> TransCAD -> VISSIM -> Synchro -> DOCX gate chain."""
    src, pub, ev = work / "arc_src", work / "arc_pub", work / "arc_ev"
    _make_png(src / "fig_map.png", 2400, 1800, 300)
    _make_png(src / "preview.png", 800, 600, 96)
    arc = split_arcgis_exports_v137(str(src), str(pub), str(ev), enforce_coursework_guard=True)

    tc = match_corridors_v137(
        profile["corridors_tc"], profile["corridors_fw"], aliases=profile["aliases"]
    )

    b_inpx, o_inpx = work / "base.inpx", work / "opt.inpx"
    _make_inpx(b_inpx, "1 0", profile["base_vol"])
    _make_inpx(o_inpx, "1.0 0.0", profile["base_vol"])
    eq = verify_equal_demand_v137(str(b_inpx), str(o_inpx))
    sdir = work / "seeds"
    for i in (1, 2, 3):
        _make_seed_db(sdir / ("%d.db" % i))
    wd = verify_vissim_seeds_v137(str(sdir), expected_seeds=3)

    utdf = write_utdf_atomic_v137(
        _make_utdf("1", profile["intersection_label"]), str(work / "utdf"), enforce_coursework_guard=True
    )
    docp = work / "legacy_report.docx"
    _make_valid_docx(docp, page_in_header=True)
    dg = gate_docx_v137(str(docp))

    return {
        "arcgis": bool(arc.get("ok")),
        "transcad": bool(tc.get("ok")),
        "vissim": bool(eq.get("ok") and wd.get("ok")),
        "synchro": bool(utdf.get("ok") and utdf.get("has_bom")),
        "docx_gate": bool(dg.get("ok")),
        "_raw": {"arc": arc.get("error_code"), "tc": tc.get("error_code"), "utdf": utdf.get("error_code")},
    }


# ---------------- signature attacks ----------------


def attack_p1_multiprocess(work: Path):
    """4 concurrent OS processes hammering the same UTDF target directory."""
    target = work / "utdf_mp"
    target.mkdir(parents=True, exist_ok=True)
    snippet = (
        "import sys; sys.path.insert(0, r'{repo}');"
        "from adapters.synchro_adapter.synchro_v137_soak_safe import write_utdf_atomic_v137;"
        "from chaos.overnight_soak_6user_v137 import _make_utdf;"
        "ok=0\n"
        "for i in range(6):\n"
        "    r=write_utdf_atomic_v137(_make_utdf(str(i), 'mp_proc_{pid}'), r'{target}')\n"
        "    ok = ok + 1 if r.get('ok') else ok\n"
        "print('PROC_OK', ok)"
    ).format(repo=str(REPO), target=str(target), pid="{pid}")
    procs = []
    for i in range(4):
        code = snippet.replace("{pid}", str(i))
        procs.append(
            subprocess.Popen(
                [PY, "-c", code],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(REPO),
                env=dict(os.environ, PYTHONIOENCODING="utf-8"),
            )
        )
    outs, errs = [], []
    for p in procs:
        so, se = p.communicate(timeout=180)
        outs.append(so.decode("utf-8", "replace").strip())
        if p.returncode != 0:
            errs.append(se.decode("utf-8", "replace").strip()[:300])
    good = [o for o in outs if "PROC_OK 6" in o]
    # Coherence: every table must be a single complete header+row set.
    layout = target / "LAYOUT.csv"
    coherent = False
    if layout.exists():
        txt = layout.read_text(encoding="utf-8-sig")
        rows = [ln for ln in txt.splitlines() if ln.strip()]
        coherent = len(rows) >= 2 and len(set(rows)) == len(rows)
    ok = len(good) == 4 and not errs and coherent
    if not ok:
        finding(
            "R-01",
            "P1_MultiProcess_Overwriter",
            "high",
            "multi-process UTDF contention not fully clean",
            {"proc_ok": len(good), "errs": errs, "coherent_layout": coherent},
        )
    return {
        "attack": "P1 multiprocess UTDF contention",
        "ok": ok,
        "processes_clean": len(good),
        "stderr_count": len(errs),
        "layout_coherent": coherent,
    }


def attack_p2_readonly_dest(work: Path):
    """Write-protected destination: read-only file target + file-instead-of-dir."""
    results = {}
    src, pub, ev = work / "arc_src2", work / "arc_pub2", work / "arc_ev2"
    _make_png(src / "fig.png", 2400, 1800, 300)
    split_arcgis_exports_v137(str(src), str(pub), str(ev))
    ro = pub / "fig.png"
    os.chmod(str(ro), stat.S_IREAD)
    try:
        r = split_arcgis_exports_v137(str(src), str(pub), str(ev))
    except PermissionError as exc:
        r = {"error_code": "BARE-PERMISSIONERROR", "detail": str(exc)}
    finally:
        os.chmod(str(ro), stat.S_IREAD | stat.S_IWRITE)
    results["readonly_file"] = {"error_code": r.get("error_code"), "rolled_back": r.get("rolled_back")}

    blocker = work / "blocker_dir"
    blocker.write_text("i am a file, not a dir", encoding="utf-8")
    try:
        r2 = write_utdf_atomic_v137(_make_utdf("1", "ro_probe"), str(blocker))
        results["file_as_dir"] = {"ok": r2.get("ok"), "error_code": str(r2.get("error_code"))}
    except Exception as exc:  # noqa: BLE001
        results["file_as_dir"] = {"ok": False, "error_code": "BARE-%s" % type(exc).__name__}

    ok = (
        results["readonly_file"]["error_code"] == "ATSV-ARC-TARGET-READONLY"
        and results["readonly_file"]["rolled_back"] is True
        and results["file_as_dir"]["ok"] is False
        and not str(results["file_as_dir"]["error_code"]).startswith("BARE-")
    )
    if not ok:
        finding("R-02", "P2_Readonly_Dest", "high", "read-only/file-as-dir destination not cleanly rejected",
                results)
    return {"attack": "P2 write-protected destination", "ok": ok, "detail": results}


def attack_p3_extreme_negative(work: Path):
    """Extreme / denormal / signed-zero negatives must be structured, never crash."""
    probes = {
        "-1e308": match_corridors_v137({"A": -1e308}, {"a": 1e308}),
        "-1e-320": match_corridors_v137({"A": -1e-320}, {"a": 0.5}),
        "-0.0": match_corridors_v137({"A": -0.0}, {"a": 0.5}),
        "-inf": match_corridors_v137({"A": float("-inf")}, {"a": 0.5}),
    }
    codes = {k: v.get("error_code") for k, v in probes.items()}
    reject_codes = {
        "ATSV-TC-NONFINITE",
        "ATSV-TC-BAD-VALUE",
        "ATSV-TC-MAE-EXCEEDED",
        "ATSV-TC-NO-MATCH",
        None,
    }
    bad = {k: c for k, c in codes.items() if c not in reject_codes}
    vis_codes = []
    for name, val in (("neg_big.inpx", "-1e308"), ("neg_inf.inpx", "-inf")):
        p = work / name
        _make_inpx(p, "1 0", val)
        vis_codes.append(inspect_inpx_v137(str(p)).get("error_code"))
    vis_bad = [c for c in vis_codes if c != "ATSV-VIS-NONFINITE-VOLUME"]
    ok = not bad and not vis_bad
    if not ok:
        finding("R-03", "P3_Negative_Extreme", "medium", "extreme negative floats mishandled",
                {"transcad": codes, "vissim": vis_codes})
    return {
        "attack": "P3 extreme negative floats",
        "ok": ok,
        "transcad_codes": codes,
        "vissim_codes": vis_codes,
    }


def attack_p4_nested_parens(work: Path):
    """20-level nested parentheses in corridor keys."""
    deep = "A" + "(" * 20 + "core" + ")" * 20
    r = match_corridors_v137({deep: 0.5}, {"a": 0.5})
    deep2 = "(" * 20 + ")" * 20
    r2 = match_corridors_v137({deep2: 0.5}, {"a": 0.5})
    ok = (
        isinstance(r.get("ok"), bool)
        and r.get("error_code") in (None, "ATSV-TC-NO-MATCH")
        and isinstance(r2.get("ok"), bool)
    )
    if not ok:
        finding("R-04", "P4_Nested_Parens", "low", "20-level nested parentheses not handled",
                {"r": r.get("error_code"), "r2": r2.get("error_code")})
    return {
        "attack": "P4 20-level nested parentheses",
        "ok": ok,
        "probe1_ok": r.get("ok"),
        "probe1_code": r.get("error_code"),
        "probe2_code": r2.get("error_code"),
    }


def attack_p5_long_paragraph_docx(work: Path):
    """Single paragraph with 200k characters must not crash or hang the DOCX gate."""
    path = work / "long_paragraph.docx"
    try:
        from docx import Document

        doc = Document()
        doc.add_paragraph("x" * 200000)
        doc.save(str(path))
    except Exception as exc:  # noqa: BLE001
        finding("R-05", "P5_Long_DOCX", "low", "oversized paragraph generation failed", {"err": str(exc)})
        return {"attack": "P5 oversized single paragraph DOCX", "ok": False, "detail": str(exc)}

    t0 = time.time()
    try:
        res = gate_docx_v137(str(path))
        elapsed = time.time() - t0
        ok = isinstance(res, dict) and "ok" in res and elapsed < 60
        detail = {"gate_ok": res.get("ok"), "elapsed_s": round(elapsed, 2), "error_code": res.get("error_code")}
    except Exception as exc:  # noqa: BLE001
        ok = False
        detail = {"bare_exception": "%s: %s" % (type(exc).__name__, exc)}
    if not ok:
        finding("R-05", "P5_Long_DOCX", "medium", "oversized single paragraph DOCX mishandled", detail)
    return {"attack": "P5 oversized single paragraph DOCX", "ok": ok, "detail": detail}


def attack_p6_dual_corrupt_manifests(work: Path):
    """Two corrupted manifests present simultaneously; ArcGIS sync must degrade gracefully."""
    src, pub, ev = work / "arc_src6", work / "arc_pub6", work / "arc_ev6"
    _make_png(src / "a.png", 2400, 1800, 300)
    first = split_arcgis_exports_v137(str(src), str(pub), str(ev))
    # Corrupt every manifest-ish json/ledger file found in the publication dir.
    corrupted = []
    for p in list(pub.glob("*.json")) + list(pub.glob("*.ledger")) + list(pub.glob(".*")):

        try:
            if p.is_file():
                p.write_bytes(b"\x00\x01CORRUPT{{{")
                corrupted.append(p.name)
        except OSError:
            pass
    try:
        r2 = split_arcgis_exports_v137(str(src), str(pub), str(ev))
        ok = isinstance(r2.get("ok"), bool)
        detail = {"second_run_ok": r2.get("ok"), "error_code": r2.get("error_code"), "corrupted": corrupted}
    except Exception as exc:  # noqa: BLE001
        ok = False
        detail = {"bare_exception": "%s: %s" % (type(exc).__name__, exc), "corrupted": corrupted}
    if not ok:
        finding("R-06", "P6_Dual_Corrupt_Manifest", "high", "dual corrupted manifests crashed ArcGIS sync", detail)
    return {"attack": "P6 two corrupted manifests", "ok": ok, "detail": detail}


ATTACKS = {
    "P1_MultiProcess_Overwriter": attack_p1_multiprocess,
    "P2_Readonly_Dest": attack_p2_readonly_dest,
    "P3_Negative_Extreme": attack_p3_extreme_negative,
    "P4_Nested_Parens": attack_p4_nested_parens,
    "P5_Long_DOCX": attack_p5_long_paragraph_docx,
    "P6_Dual_Corrupt_Manifest": attack_p6_dual_corrupt_manifests,
}

PERSONAS = [
    ("P1_MultiProcess_Overwriter", "LEGACY_HW01_SmallGrid_2025"),
    ("P2_Readonly_Dest", "LEGACY_HW02_ArterialCoord_2025"),
    ("P3_Negative_Extreme", "LEGACY_HW03_BusPriority_2025"),
    ("P4_Nested_Parens", "LEGACY_HW01_SmallGrid_2025"),
    ("P5_Long_DOCX", "LEGACY_HW02_ArterialCoord_2025"),
    ("P6_Dual_Corrupt_Manifest", "LEGACY_HW03_BusPriority_2025"),
]


def main():
    stamp = time.strftime("%Y%m%d_%H%M%S")
    sandbox = REPO / "output" / "_v137_six_persona_uat" / stamp
    sandbox.mkdir(parents=True, exist_ok=True)

    profiles = {p["assignment_id"]: p for p in LEGACY_ASSIGNMENT_PROFILES}
    results = []
    t_start = time.time()

    for idx, (persona, aid) in enumerate(PERSONAS, start=1):
        work = sandbox / ("%s_%02d" % (persona, idx))
        work.mkdir(parents=True, exist_ok=True)
        iso = assert_sandbox_writable_v137(str(work), str(sandbox))
        if not iso["ok"]:
            results.append({"persona": persona, "ok": False, "error_code": iso["error_code"]})
            continue
        profile = profiles[aid]
        sw = run_4sw(work, profile)
        atk = ATTACKS[persona](work)
        sw_ok = sw["arcgis"] and sw["transcad"] and sw["vissim"] and sw["synchro"]
        results.append(
            {
                "persona": persona,
                "assignment_id": aid,
                "software": {k: v for k, v in sw.items() if k != "_raw"},
                "software_runs_passed": sum(1 for k in ("arcgis", "transcad", "vissim", "synchro") if sw[k]),
                "docx_gate": sw["docx_gate"],
                "attack": atk,
                "ok": bool(sw_ok and atk["ok"]),
            }
        )
        print(
            "[%s] %-28s sw=%d/4 docx=%s attack=%s"
            % (
                "PASS" if results[-1]["ok"] else "FAIL",
                persona,
                results[-1]["software_runs_passed"],
                sw["docx_gate"],
                "OK" if atk["ok"] else "FAIL",
            )
        )
        # Bounded disk: per-persona cleanup only (small batch, well under bulk threshold).
        shutil.rmtree(str(work), ignore_errors=True)

    passed = sum(1 for r in results if r.get("ok"))
    payload = {
        "suite": "v137_six_persona_manual_uat",
        "python": sys.version.split()[0],
        "personas_total": len(PERSONAS),
        "personas_passed": passed,
        "software_runs_total": 6 * 4,
        "software_runs_passed": sum(r.get("software_runs_passed", 0) for r in results),
        "elapsed_s": round(time.time() - t_start, 2),
        "ok": passed == len(PERSONAS),
        "findings_count": len(FINDINGS),
        "findings": FINDINGS,
        "results": results,
    }
    out = REPO / "output" / "v137_6user_manual_findings.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("-" * 70)
    print(
        "RESULT personas=%d/%d software_runs=%d/%d findings=%d -> %s"
        % (passed, len(PERSONAS), payload["software_runs_passed"], 24, len(FINDINGS), out)
    )
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
