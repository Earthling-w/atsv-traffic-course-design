# -*- coding: utf-8 -*-
"""二分定位 rsccw 语法错误：逐构造编译最小宏并记录 rc。"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

RSCCW = r"C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe"
SEED = Path(r"C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE")
BASE = Path(__file__).resolve().parent.parent / "sandbox_tests" / "rsc_probe"

CASES = {
    "baseline": """
Macro "T_BASE" (a)
    Return(True)
EndMacro
""",
    "env": """
Macro "T_ENV" (a)
    v = GetEnvironmentVariable("ATSV_JOB_INI")
    Return(True)
EndMacro
""",
    "exit": """
Macro "T_EXIT" (a)
    Exit()
EndMacro
""",
    "arraylen": """
Macro "T_ARR" (a)
    layers = GetDBLayers("x")
    n = ArrayLength(layers)
    Return(True)
EndMacro
""",
    "lower": """
Macro "T_LOW" (a)
    v = Lower("ABC")
    Return(True)
EndMacro
""",
    "callmacro": """
Macro "T_LOG" (p, m)
    Return(True)
EndMacro

Macro "T_CALL" (a)
    T_LOG("x", "y")
EndMacro
""",
    "append": """
Macro "T_APP" (a)
    f = OpenFile("x.log", "a")
    WriteLine(f, "hi")
    CloseFile(f)
    Return(True)
EndMacro
""",
    "while": """
Macro "T_WHILE" (a)
    i = 1
    while i <= 3 do
        i = i + 1
    end
    Return(True)
EndMacro
""",
}

out = {}
for name, body in CASES.items():
    work = BASE / name
    if work.exists():
        shutil.rmtree(str(work))
    work.mkdir(parents=True)
    for f in SEED.glob("BMP_SVR.*"):
        shutil.copy2(str(f), str(work / f.name))
    rsc = work / "probe.rsc"
    rsc.write_text(body, encoding="utf-8")
    p = subprocess.run([RSCCW, "-c", "-u", str(work / "BMP_SVR.DBD"), str(rsc)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, encoding="utf-8", errors="replace", timeout=30)
    out[name] = {"rc": p.returncode, "stdout": p.stdout.strip()[:500],
                 "stderr": p.stderr.strip()[:500]}
    print(name, out[name]["rc"])

BASE.joinpath("result.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
