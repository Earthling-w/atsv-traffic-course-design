# TransCAD 6.0 `tcw.exe -ai` 执行已编译 GISDK 宏时永久挂起且不产出结果（技术咨询）

> 咨询目的：请给出根因定位，以及可直接落地执行的修复方案（命令行参数、宏实现、进程/对话框治理三个层面）。

---

## 1. 问题基本信息

| 项 | 内容 |
| --- | --- |
| 问题标题 | TransCAD 6.0 Demo 在无人值守模式下用 `tcw.exe -q -a <ui_db> -ai ATSV_RunFourStep <job.ini>` 执行已成功编译的 GISDK 宏，进程不退出、不产出 CSV、stdout/stderr 均为空 |
| 首次发生时间 | 2026-11-25 15:36:27（Asia/Shanghai），`tcw.exe` 进程启动时间；15:41:27 触发 300 s 超时 |
| 二次复现时间 | 2026-11-25 16:13:05 启动，16:14:35 触发 90 s 超时 |
| 影响范围 | ATSV 五位一体套件 S2_TRANSCAD_4STEP 的 GISDK CLI 通道；COM 通道（`TransCAD.AutomationServer`）不受影响，已验证可用 |
| 用户范围 | 仅本机（单机课程设计交付环境），无网络多用户 |
| 当前状态 | 已排除“宏未编译进 UI 库”这一前置原因（已能证明资源确实写入），问题收敛为 `tcw.exe` 启动后的执行/退出行为异常 |
| 紧急程度 | 中：COM 通道可兜底，但四阶段分配的 CLI 批处理路径不可用 |

---

## 2. 完整上下文环境说明

### 2.1 操作系统与硬件

| 项 | 值 |
| --- | --- |
| OS | Microsoft Windows 11 专业版 10.0.26200（Build 26200），64 位 |
| 语言/时区 | 简体中文 / Asia/Shanghai |
| Shell | Windows PowerShell 5.1 |

### 2.2 Python 运行时与依赖（精确版本）

| 组件 | 版本 / 路径 |
| --- | --- |
| 主控 Python | 3.8.10（64 位，MSC v.1928 64 bit AMD64） |
| 主控解释器 | `C:\path\to\software\pycharm\python\3.8.10\python.exe` |
| 项目虚拟环境 | `<repo-root>\.venv\Scripts\python.exe`（基于上述 3.8.10，`--system-site-packages`） |
| pywin32 | 311 |
| pandas | 2.0.3 |
| matplotlib | 3.7.5 |
| python-docx | 1.1.2 |
| Pillow | 10.4.0 |
| opencv-python | 4.13.0.92 |
| numpy | 1.24.4 |
| uiautomation | 2.0.29 |
| pytesseract | 0.3.13 |
| openpyxl | 3.1.5 |
| comtypes | 1.4.12 |
| ArcGIS Python 2.7（旁路） | `C:\path\to\software\pycharm\python\ArcGISpython27\ArcGIS10.8\python.exe`，Python 2.7.16 32 位，arcpy 10.8 |

### 2.3 TransCAD 环境

| 项 | 值 |
| --- | --- |
| 产品 | TransCAD 6.0 Demo（`DisplayVersion=6.0.6030`） |
| 主程序 | `C:\path\to\software\traffic\TransCAD6.0\tcw.exe`（32 位 PE） |
| GISDK 编译器 | `C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe` |
| GISDK Samples | `C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES`（33 个文件，其中 `DDE\` 子目录含唯一可用 UI 库种子） |
| 全盘 `.dbd` 扫描结果 | 整个 `C:\path\to\software\traffic\TransCAD6.0` 递归仅 1 个 `.dbd`：`GISDK\SAMPLES\DDE\BMP_SVR.DBD`（2034 B，mtime 1995-07-27） |
| 种子同族文件 | `BMP_SVR.1`(2048) `.2`(1024) `.3`(1024) `.4`(4096) `.5`(4096) `.6`(2048) `.MAP`(36511) `.RSC`(3619) |
| COM ProgID | `TransCAD.AutomationServer`，CLSID `{AD38C0E0-40E9-11D1-9288-00609753E196}`（WOW6432Node，LocalServer32 → `tcw.exe`） |
| COM 实测返回 | `('C:\path\to\software\\Traffic\\TransCAD6.0\\tcw.exe','TransCAD','Full',6030,6.0,1,32)` |
| 进程白名单 | 仅允许 `ArcMap.exe`、`tcw.exe`、`Synchro11.exe`、`Vissim260.exe`；`rsccw.exe` 不在白名单内 |
| 数据样本 | `C:\path\to\software\traffic\transCAD\file\SiouxFalls.dbd`（标准地理文件）、`SiouxFalls_Shapefiles\`（Links 76 要素 / Nodes 24 要素） |

### 2.4 项目部署架构（相关部分）

- 编排入口：`orchestrator\run_atsv_pipeline.py`（S0→S6 状态机）
- TransCAD 驱动：`adapters\transcad_adapter\tcad_driver.py`（双通道：COM + GISDK CLI）
- 宏源码：`adapters\transcad_adapter\macros\atsv_four_step.rsc`
- 窗口治理：`core\desktop_guard.py` → `ModalDialogWatchdog(("tcw.exe",))` + `terminate_whitelisted_process("tcw.exe")`
- 配置：`config\env_paths.json`，其中 `transcad_preferred_channel = "com"`

---

## 3. 问题现象描述（客观事实）

1. `rsccw.exe -c -u <work>/BMP_SVR.DBD <macro.rsc>` 返回码 **0**，且仅当目标目录存在**完整 BMP_SVR 家族**时，`.1`–`.6` 段文件 mtime 全部变化、`.3` 由 1024 B 增长到 2048 B、`.5` 由 4096 B 缩减为 2048 B；用二进制扫描可在 `BMP_SVR.1` 与 `BMP_SVR.5` 中检索到 ASCII 字符串 `ATSV_RunFourStep`。
2. 若目标目录**只放 `BMP_SVR.DBD` 单文件**（无 `.1`–`.6`），`rsccw` 同样返回 0，但输出库与种子逐字节完全相同（`SEED_SAME=True`），且不含 `ATSV_RunFourStep`。
3. 用完整家族编译成功后执行：
   ```
   tcw.exe -q -a <repo-root>\sandbox_tests\gisdk_work\BMP_SVR.DBD -ai ATSV_RunFourStep <repo-root>\sandbox_tests\atsv_job_smoke.ini
   ```
   - 进程持续存活 90 s（首次 300 s）不退出；
   - `stdout` 空、`stderr` 空、退出码无法获得（超时后被强制终止）；
   - 目标 CSV `<repo-root>\sandbox_tests\atsv_links_smoke.csv` 未生成；
   - `ModalDialogWatchdog` 记录 `watchdog_events: []`，即未检测到 `#32770` 模态对话框；
   - 超时终止后 `Get-Process tcw` 计数为 0，无残留进程。
4. 相同环境下 COM 通道调用 `srv.Function("GetProgram")` 立即返回并与上表一致。
5. `rsccw.exe` 不带参数直接启动时，8 s 内不返回任何 stdout/stderr，同样被超时终止（疑似弹出窗口或等待交互）。

---

## 4. 可复现的详细操作路径（按执行顺序）

预先条件：Windows 11 中文版；TransCAD 6.0 Demo 已安装于 `C:\path\to\software\traffic\TransCAD6.0`；Python 3.8.10 控制台；当前工作目录 `<repo-root>`。

**步骤 1：准备隔离种子（完整家族）**

```powershell
$WORK = "<repo-root>\sandbox_tests\gisdk_work"
New-Item -ItemType Directory -Force -Path $WORK | Out-Null
Copy-Item "C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE\BMP_SVR.*" $WORK -Force
```

**步骤 2：编译宏**

```powershell
& "C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe" -c -u "$WORK\BMP_SVR.DBD" `
  "<repo-root>\adapters\transcad_adapter\macros\atsv_four_step.rsc"
echo $LASTEXITCODE   # 实测 0
```

**步骤 3：验证资源是否真的写入**

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; d=Path(r'<repo-root>\sandbox_tests\gisdk_work'); [print(f.name, f.stat().st_size, b'ATSV_RunFourStep' in f.read_bytes()) for f in sorted(d.glob('BMP_SVR.*'))]"
```

**步骤 4：准备作业参数文件** `sandbox_tests\atsv_job_smoke.ini`

```
input_dbd=C:\path\to\software\traffic\transCAD\file\SiouxFalls.dbd
out_csv=<repo-root>\sandbox_tests\atsv_links_smoke.csv
```

**步骤 5：无人值守执行宏**

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from adapters.transcad_adapter.tcad_driver import TransCAD6Driver; import json; d=TransCAD6Driver(); print(json.dumps(d.run_four_step_cli(Path(r'<repo-root>\sandbox_tests\atsv_job_smoke.ini'), Path(r'<repo-root>\sandbox_tests\gisdk_work\BMP_SVR.DBD'), timeout_sec=90), indent=2, ensure_ascii=False))"
```

**步骤 6：检查结果**

```powershell
Test-Path "<repo-root>\sandbox_tests\atsv_links_smoke.csv"
Get-Process tcw -ErrorAction SilentlyContinue
```

---

## 5. 预期结果与实际结果对比

| 环节 | 预期结果 | 实际结果 |
| --- | --- | --- |
| 步骤 2 编译 | rc=0，资源写入 `.1`–`.6` | ✅ 符合预期（mtime 变化、`.3`/`.5` 尺寸变化） |
| 步骤 3 校验 | 段文件中可检索到宏名 | ✅ 符合预期（`.1`、`.5` 命中） |
| 步骤 5 执行 | `tcw.exe` 启动 → 加载 UI 库 → 调 `ATSV_RunFourStep` → 导出 CSV → 进程退出（rc=0） | ❌ 进程 90 s 不退出，stdout/stderr 空，CSV 未生成 |
| 步骤 6 检查 | CSV 存在且含 Links 表头 | ❌ `NOT_CREATED` |
| 进程治理 | 无 `tcw.exe` 残留 | ✅ 符合预期（强制清理生效） |
| 对话框治理 | 若有模态框应被记录并关闭 | ⚠️ `watchdog_events: []`，未检测到 `#32770` |

---

## 6. 已执行的排查操作及结果（按时间顺序）

| # | 操作 | 结果 |
| --- | --- | --- |
| 1 | 首次直接 `rsccw -c -u compiled_atsv_macro.dbd macro.rsc`（目标库不存在） | 60 s 不返回，弹出 “Unable to compile resources. Please delete your UI database and try again. (4)”，被迫超时终止 |
| 2 | 改为目标库不存在时直接超时 20 s 返回，不阻塞 COM 探测 | COM 探测恢复；`gisdk_compile.compiled=false, rc=1` |
| 3 | 将单个 `BMP_SVR.DBD` 复制为目标库后再编译 | rc=0，但 `resources_written=false`（输出与种子逐字节相同，无宏名） |
| 4 | 仅复制 `.DBD` 到正式输出路径 `sandbox_tests\compiled_atsv_macro.dbd` 后编译 | 同上，rc=0 且 `SEED_SAME=True` |
| 5 | 复制**完整 BMP 家族**（`.DBD`+`.1`–`.6`+`.MAP`+`.RSC`）到 `sandbox_tests\gisdk_work\` 后编译 | ✅ 真正写入：`.1`–`.6` mtime 全变，`.3` 1024→2048，`.5` 4096→2048，`.1`/`.5` 含 `ATSV_RunFourStep` |
| 6 | 用上述已写入的库执行 `tcw.exe -q -a ... -ai ATSV_RunFourStep <相对路径 ini>`，300 s 超时 | 超时；无 CSV；`watchdog_events=[]`；`tcw.exe` 由 finally 清理 |
| 7 | 改用**绝对路径** ini 与绝对路径 UI 库，90 s 超时 | 仍然超时；无 CSV；无 stdout/stderr |
| 8 | `rsccw.exe` 不带参数直接启动（8 s） | 无任何标准输出，超时（疑似 GUI/交互等待） |
| 9 | COM 通道健康检查 `srv.Function("GetProgram")` | ✅ 立即返回 Program 元组；`recommended_channel="com"` |
| 10 | 全盘搜索其他 `.dbd`（期望找到更完整的 UI 库） | 仅 `BMP_SVR.DBD` 一个，无替代种子 |
| 11 | 超时后检查临时文件与进程 | `%LOCALAPPDATA%\Temp\TransCAD\~*` 有 6 个残留（已清理）；无残留 `tcw.exe`/`rsccw.exe` |

---

## 7. 相关代码片段与日志内容

### 7.1 宏源码 `adapters\transcad_adapter\macros\atsv_four_step.rsc`（完整）

```text
// ATSV TransCAD 6.0 Parameterized GISDK Macro (atsv_four_step.rsc)
// Compile with: C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe -c -u compiled.dbd atsv_four_step.rsc

Macro "ATSV_RunFourStep" (job_ini_path)
    on error do
        ShowMessage("ATSV GISDK Error: " + GetLastError())
        Return(False)
    end

    // Read simple key=value job_ini_path (input_dbd, out_csv)
    if job_ini_path = null then Return(False)
    fptr = OpenFile(job_ini_path, "r")
    input_dbd = null
    out_csv = null
    while not FileAtEOF(fptr) do
        line = Trim(ReadLine(fptr))
        if Position(line, "input_dbd=") = 1 then input_dbd = Substring(line, 11, StringLength(line))
        if Position(line, "out_csv=") = 1 then out_csv = Substring(line, 9, StringLength(line))
    end
    CloseFile(fptr)

    if input_dbd = null or out_csv = null then Return(False)

    // Open standard geographic file (.dbd) and export link table to CSV for Python 3 bridge
    layers = GetDBLayers(input_dbd)
    link_layer = layers[2]
    view_name = OpenTable("ATSV_Links", "FFB", {input_dbd, link_layer})
    ExportView(view_name + "|", "CSV", out_csv, null, {{"CSV Header", "True"}})
    CloseView(view_name)
    Return(True)
EndMacro
```

### 7.2 驱动关键实现 `adapters\transcad_adapter\tcad_driver.py`（完整，188 行）

```python
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from core.config_loader import load_env_paths, save_env_paths
from core.desktop_guard import IS_WINDOWS, ModalDialogWatchdog, terminate_whitelisted_process


class TransCAD6Driver:
    """Dual-channel TransCAD 6.0 Demo driver: LocalServer32 COM + GISDK rsccw CLI."""

    def __init__(self, env_paths: Optional[Dict[str, Any]] = None) -> None:
        self.env_paths = env_paths or load_env_paths()
        self.tcw_exe = self.env_paths["transcad6_exe"]
        self.rsccw_exe = self.env_paths["transcad6_rsccw"]
        self.macro_src = Path(__file__).resolve().parent / "macros" / "atsv_four_step.rsc"
        self.seed_source = (
            Path(self.env_paths.get("transcad6_samples_dir", "")) / "DDE" / "BMP_SVR.DBD"
        )
        self.seed_dir = KIT_ROOT / "sandbox_tests" / "gisdk_ui_seed"

    def _ensure_seed(self) -> Optional[Path]:
        """将 BMP_SVR.DBD 及其同族文件复制到隔离种子目录（仅首次）。"""
        if not self.seed_source.exists():
            return None
        self.seed_dir.mkdir(parents=True, exist_ok=True)
        seed_db = self.seed_dir / self.seed_source.name
        if not seed_db.exists():
            for sibling in self.seed_source.parent.glob(self.seed_source.stem + ".*"):
                shutil.copy2(str(sibling), str(self.seed_dir / sibling.name))
        return seed_db

    def compile_gisdk_macro(self, out_ui_db: Path) -> Dict[str, Any]:
        out_ui_db = Path(out_ui_db)
        out_ui_db.parent.mkdir(parents=True, exist_ok=True)
        if not Path(self.rsccw_exe).exists():
            return {"compiled": False, "error": "rsccw.exe not found: %s" % self.rsccw_exe}
        seed_db = self._ensure_seed()
        if seed_db is None:
            return {
                "compiled": False,
                "error": "GISDK UI seed not found: %s" % self.seed_source,
                "ui_db": str(out_ui_db),
            }
        shutil.copy2(str(seed_db), str(out_ui_db))
        before = out_ui_db.stat()
        try:
            proc = subprocess.run(
                [self.rsccw_exe, "-c", "-u", str(out_ui_db), str(self.macro_src)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
        except subprocess.TimeoutExpired:
            return {
                "compiled": False,
                "returncode": None,
                "timed_out": True,
                "ui_db": str(out_ui_db),
                "seed": str(seed_db),
                "error": "rsccw.exe timed out (modal UI database error dialog)",
                "stdout": "",
                "stderr": "",
            }
        compiled = proc.returncode == 0 and out_ui_db.exists() and out_ui_db.stat().st_size > 0
        after = out_ui_db.stat() if out_ui_db.exists() else None
        resources_written = bool(
            after is not None
            and (after.st_size != before.st_size or after.st_mtime != before.st_mtime)
        )
        return {
            "compiled": compiled,
            "resources_written": resources_written,
            "returncode": proc.returncode,
            "ui_db": str(out_ui_db),
            "ui_db_size": after.st_size if after is not None else 0,
            "seed": str(seed_db),
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }

    def probe_channels(self, auto_update_config: bool = False) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "tcw_exists": Path(self.tcw_exe).exists(),
            "rsccw_exists": Path(self.rsccw_exe).exists(),
            "macro_src_exists": self.macro_src.exists(),
            "com_available": False,
            "com_error": None,
            "gisdk_compile": None,
            "recommended_channel": "gisdk_cli",
        }
        tmp_ui = KIT_ROOT / "sandbox_tests" / "compiled_atsv_macro.dbd"
        if result["rsccw_exists"] and result["macro_src_exists"]:
            result["gisdk_compile"] = self.compile_gisdk_macro(tmp_ui)

        if IS_WINDOWS and result["tcw_exists"]:
            watchdog = ModalDialogWatchdog(("tcw.exe",))
            watchdog.start()
            try:
                import win32com.client  # type: ignore

                srv = win32com.client.Dispatch("TransCAD.AutomationServer")
                ver = srv.Function("GetProgram")
                result["com_available"] = True
                result["com_program_info"] = str(ver)
                result["recommended_channel"] = "com"
            except Exception as exc:
                result["com_available"] = False
                result["com_error"] = str(exc)
                result["recommended_channel"] = "gisdk_cli"
            finally:
                result["watchdog_events"] = watchdog.stop()
                terminate_whitelisted_process("tcw.exe")

        if auto_update_config:
            self.env_paths["transcad_preferred_channel"] = result["recommended_channel"]
            save_env_paths(self.env_paths)
        return result

    def run_four_step_cli(self, job_ini: Path, ui_db: Path, timeout_sec: int = 300) -> Dict[str, Any]:
        """Unattended CLI execution of compiled GISDK macro with modal watchdog."""
        watchdog = ModalDialogWatchdog(("tcw.exe",))
        watchdog.start()
        try:
            proc = subprocess.run(
                [self.tcw_exe, "-q", "-a", str(ui_db), "-ai", "ATSV_RunFourStep", str(job_ini)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            return {
                "returncode": proc.returncode,
                "watchdog_events": watchdog.stop(),
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
            }
        except subprocess.TimeoutExpired:
            return {
                "returncode": None,
                "timed_out": True,
                "timeout_sec": timeout_sec,
                "watchdog_events": watchdog.stop(),
                "stdout": "",
                "stderr": "tcw.exe macro execution timed out",
            }
        finally:
            watchdog.stop()
            terminate_whitelisted_process("tcw.exe")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="TransCAD 6.0 Dual-Channel Driver")
    parser.add_argument("--probe", action="store_true", help="Probe COM & GISDK rsccw availability")
    parser.add_argument("--update-config", action="store_true", help="Persist recommended channel to env_paths.json")
    parser.add_argument("--run-macro", default=None, help="Run ATSV_RunFourStep with the given job .ini")
    parser.add_argument("--ui-db", default=None, help="Compiled UI database for --run-macro")
    args = parser.parse_args()
    drv = TransCAD6Driver()
    if args.probe:
        print(json.dumps(drv.probe_channels(auto_update_config=args.update_config), indent=2, ensure_ascii=False))
    if args.run_macro:
        ui_db = Path(args.ui_db) if args.ui_db else KIT_ROOT / "sandbox_tests" / "compiled_atsv_macro.dbd"
        print(json.dumps(drv.run_four_step_cli(Path(args.run_macro), ui_db), indent=2, ensure_ascii=False))
```

### 7.3 首次执行日志（300 s 超时，`transcad_macro_smoke.log`，写入时间 2026-11-25 15:41:27）

```text
.\.venv\Scripts\python.exe : Traceback (most recent call last):
At line:15 char:2486
+ ... Falls.dbd'; .\.venv\Scripts\python.exe adapters\transcad_adapter\tcad ...
+                 ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : NotSpecified: (Traceback (most recent call last)::String) [], RemoteException
    + FullyQualifiedErrorId : NativeCommandError

  File "adapters\transcad_adapter\tcad_driver.py", line 171, in <module>
    print(json.dumps(drv.run_four_step_cli(Path(args.run_macro), ui_db), indent=2, ensure_ascii=False))
  File "adapters\transcad_adapter\tcad_driver.py", line 137, in run_four_step_cli
    proc = subprocess.run(
  File "C:\path\to\software\pycharm\python\3.8.10\lib\subprocess.py", line 495, in run
    stdout, stderr = process.communicate(input, timeout=timeout)
  File "C:\path\to\software\pycharm\python\3.8.10\lib\subprocess.py", line 1028, in communicate
    stdout, stderr = self._communicate(input, endtime, timeout)
  File "C:\path\to\software\pycharm\python\3.8.10\lib\subprocess.py", line 1401, in _communicate
    raise TimeoutExpired(self.args, orig_timeout)
subprocess.TimeoutExpired: Command '['C:\path\to\software\\traffic\\TransCAD6.0\\tcw.exe', '-q', '-a', '<repo-root>\\
sandbox_tests\\compiled_atsv_macro.dbd', '-ai', 'ATSV_RunFourStep', 'sandbox_tests\\atsv_job_smoke.ini']' timed out aft
er 300 seconds
```

### 7.4 二次执行结果（90 s 超时，`transcad_macro_smoke2.log`，写入时间 2026-11-25 16:14:35）

```json
{
  "returncode": null,
  "timed_out": true,
  "timeout_sec": 90,
  "watchdog_events": [],
  "stdout": "",
  "stderr": "tcw.exe macro execution timed out"
}
```

同时检查：

```text
CSV:
NOT_CREATED
```

### 7.5 编译真实性诊断输出（`sandbox_tests\diag_rsccw_family.log`，写入时间 2026-11-25 16:12:53）

```json
{
  "no_args": {
    "timeout": true
  },
  "compile_full_family": {
    "rc": 0,
    "stdout": "",
    "stderr": ""
  },
  "changed_files": {
    "BMP_SVR.1": {"before": [2048, 884229348], "after": [2048, 1795594371]},
    "BMP_SVR.2": {"before": [1024, 884229346], "after": [1024, 1795594371]},
    "BMP_SVR.3": {"before": [1024, 884229346], "after": [2048, 1795594371]},
    "BMP_SVR.4": {"before": [4096, 884229348], "after": [4096, 1795594371]},
    "BMP_SVR.5": {"before": [4096, 884229348], "after": [2048, 1795594371]},
    "BMP_SVR.6": {"before": [2048, 884229348], "after": [2048, 1795594371]}
  },
  "work_files": [
    "BMP_CLNT.FRM", "BMP_SVR.1", "BMP_SVR.2", "BMP_SVR.3", "BMP_SVR.4",
    "BMP_SVR.5", "BMP_SVR.6", "BMP_SVR.DBD", "BMP_SVR.MAP", "BMP_SVR.RSC",
    "DDE_CLNT.EXE", "DDE_CLNT.VBP", "DDE_CLNT.VBW"
  ]
}
```

### 7.6 宏名落盘验证

```text
BMP_SVR.1 2048 True
BMP_SVR.2 1024 False
BMP_SVR.3 2048 False
BMP_SVR.4 4096 False
BMP_SVR.5 2048 True
BMP_SVR.6 2048 False
BMP_SVR.DBD 2034 False
BMP_SVR.MAP 36511 False
BMP_SVR.RSC 3619 False
```

### 7.7 通道探测结果 `transcad_smoke.json`（写入时间 2026-11-25 15:44:37）

```json
{
  "tcw_exists": true,
  "rsccw_exists": true,
  "macro_src_exists": true,
  "com_available": true,
  "com_error": null,
  "gisdk_compile": {
    "compiled": true,
    "resources_written": false,
    "returncode": 0,
    "ui_db": "<repo-root>\\sandbox_tests\\compiled_atsv_macro.dbd",
    "ui_db_size": 2034,
    "seed": "<repo-root>\\sandbox_tests\\gisdk_ui_seed\\BMP_SVR.DBD",
    "stdout": "",
    "stderr": ""
  },
  "recommended_channel": "com",
  "com_program_info": "('C:\path\to\software\\\\Traffic\\\\TransCAD6.0\\\\tcw.exe', 'TransCAD', 'Full', 6030, 6.0, 1, 32)",
  "watchdog_events": []
}
```

> 说明：该 JSON 是修复“完整家族”之前生成的，因此 `resources_written=false`；改用 `sandbox_tests\gisdk_work\` 完整家族后，编译已能真正写入（见 7.5/7.6）。

### 7.8 种子库 `BMP_SVR.RSC` 开头片段（示例库自带 INTERFACE 宏，可能被自动执行）

```text
//--------------------------------------------------------------------
// The INTERFACE macro is run automatically when Maptitude is
// launched.

Macro "INTERFACE"

    MinimizeWindow("Frame|")
    SetMapUnits("Miles")
    SetSearchPath("tutorial\\")
    SetDefaults({{"Close", "Close Frame"}})
    OpenMap("gisdk\\samples\\dde\\bmp_svr.map",)
    SetWindowSizePixels(, 340, 270)
    SetLayer("Cities & Towns")
    ...
```

### 7.9 窗口治理实现 `core\desktop_guard.py` 相关行为

- `ModalDialogWatchdog` 只识别 `#32770` 类窗口，且只对白名单进程生效；
- 本次运行 `watchdog_events` 为空，说明未出现标准 Windows 对话框（或窗口不是 `#32770`）；
- `terminate_whitelisted_process("tcw.exe")` 在 `finally` 中执行，超时后进程被终止，无残留。

---

## 8. 已定位与尚未解释的部分

**已证明**

1. `rsccw` 的 `-u` 目标库必须是“完整家族”（`.DBD` + `.1`–`.6`），只复制 `.DBD` 会得到“rc=0 假成功”。
2. 资源确实写入后，宏名 `ATSV_RunFourStep` 存在于段文件中，因此 `-ai` 失败不是“宏缺失”导致。
3. `tcw.exe` 在 `-q -a ... -ai ...` 下不会自行退出，也不会写 stdout/stderr，且未触发 `#32770` 看门狗。

**尚待确认**

1. `tcw.exe` 的 `-q` 是否真的表示“静默批处理”，还是“最小化/取消启动画面”；Demo 版是否支持 `-ai` 无人值守执行。
2. 宏退出后 TransCAD 是否需要显式 `Quit`/`Exit` 才能结束进程；仅 `Return(True)` 不会终止主程序。
3. 该 UI 库缺少 `INTERFACE` 之外的运行期依赖时，`OpenTable("ATSV_Links","FFB", ...)` 与 `ExportView` 是否会在 GUI 线程上等待用户确认（例如“字段过长/覆盖文件”提示）。
4. `GetDBLayers` 返回 1-based 还是 0-based，`layers[2]` 是否可靠；该错误会进入 `ShowMessage` 分支，而 `ShowMessage` 在无人值守时就是一个永久阻塞窗口。
5. `ExportView` 的 `view_name + "|"` 写法是否为当前版本正确语法。

---

## 9. 需要对方给出的结论（请逐条回答）

1. TransCAD 6.0（含 Demo）中 `tcw.exe` 的正确无人值守批处理参数组合是什么？`-q`、`-a`、`-ai`、`-s`、`-r` 等开关的准确语义与推荐顺序。
2. 通过 `-ai <macro> <arg>` 调用的 GISDK 宏，执行完成后如何让 `tcw.exe` **自动退出**（宏内 API 或命令行开关）？是否需要 `Quit`/`Exit` 之类的 GISDK 调用？
3. `Macro` 内的 `ShowMessage` / `on error` 在无人值守下必然阻塞，是否有官方推荐的“无 UI 错误处理”替代（写日志文件 / `Return(False)` / `SetErrorMode`）？
4. `OpenTable("ATSV_Links","FFB",{dbd, layer})` 与 `ExportView` 在无界面批处理下的正确用法；`GetDBLayers` 返回值索引基准与更稳健的表选取方式。
5. 是否必须使用 TransCAD 安装目录下的“标准 UI 资源库”（而不是 `SAMPLES\DDE\BMP_SVR`）才能稳定支持 `-ai`？若本机全盘只有 `BMP_SVR.DBD`，推荐如何构造可用的 UI 库。
6. 是否存在比 `rsccw + tcw` 更可靠的官方自动化方式（如 `TransCAD` 的 batch 模式、`gisdk` 运行时、或 COM 的 `Macro/RunMacro` 直接执行四阶段分配）？
7. 若只能用 COM：请给出用 `TransCAD.AutomationServer` 依次执行“网络准备 → 四阶段分配 → 转向流量导出”的推荐调用序列与常见坑（跨位宽、代理释放、超时）。
8. 无人值守 CI 下的进程/窗口治理建议：如何区分“正常计算中”“等待模态确认”“进程已死锁”，以及推荐的超时分级与清理顺序。

---

## 10. 附录：路径与产物清单

| 类型 | 路径 |
| --- | --- |
| 驱动源码 | `<repo-root>\adapters\transcad_adapter\tcad_driver.py` |
| 宏源码 | `<repo-root>\adapters\transcad_adapter\macros\atsv_four_step.rsc` |
| 作业参数 | `<repo-root>\sandbox_tests\atsv_job_smoke.ini` |
| 完整家族工作库 | `<repo-root>\sandbox_tests\gisdk_work\BMP_SVR.DBD`（及 `.1`–`.6`） |
| 单文件失败样本 | `<repo-root>\sandbox_tests\compiled_atsv_macro.dbd`（与种子逐字节相同） |
| 种子来源 | `C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE\BMP_SVR.*` |
| 编译器 | `C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe` |
| 主程序 | `C:\path\to\software\traffic\TransCAD6.0\tcw.exe` |
| 探测结果 | `<repo-root>\transcad_smoke.json` |
| 首次超时日志 | `<repo-root>\transcad_macro_smoke.log` |
| 二次超时日志 | `<repo-root>\transcad_macro_smoke2.log` |
| 编译诊断日志 | `<repo-root>\sandbox_tests\diag_rsccw_family.log` |
| 诊断脚本 | `<repo-root>\sandbox_tests\diag_rsccw_family.py` |
| 配置 | `<repo-root>\config\env_paths.json` |

---

> 备注：本机为 TransCAD 6.0 **Demo** 版，`C:\path\to\software\traffic\TransCAD6.0` 全盘不存在除 `BMP_SVR.DBD` 之外的 UI 数据库。咨询回复将直接用于修改 `tcad_driver.py` 与宏实现，并在重启后验证。

---

## 11. Gemini 咨询答复（原文归档，2026-11-25 16:2x）

### 11.1 根因定位

- `tcw.exe -q -a <ui_db> -ai ATSV_RunFourStep <job.ini>` 挂起且无输出的核心原因，在于 Caliper/TransCAD 桌面引擎（`tcw.exe`）的 GUI 事件循环与无人值守交互模型。
- `-q` 与 `-ai` 并非“无头批处理（Headless）”：`tcw.exe` 是 Win32 消息循环驱动的 GUI 主程序，`-q` 仅抑制/简化启动画面，`-ai <macro> <arg>` 在加载 UI 库（及自动执行的 `INTERFACE` 宏）后触发宏。**宏执行完不会自动退出**，进程停留在主窗口消息循环等待用户操作。
- 种子库 `BMP_SVR` 自带 `INTERFACE` 启动宏与相对路径依赖：`OpenMap("gisdk\\samples\\dde\\bmp_svr.map",)` 等调用在路径不匹配时可能在初始化阶段卡住或弹出**非 `#32770`** 的 GISDK 提示框，因此 `ModalDialogWatchdog` 抓不到，控制台也无 stdout/stderr。
- 宏内 `ShowMessage` 是无人值守死锁源：`on error` 分支一旦调用即阻塞等待“确定”。
- COM 通道天然规避 CLI 生命周期问题：由 Python 主控显式调用 GISDK 函数/宏并在 `finally` 中统一释放。

### 11.2 逐题结论

1. **开关语义**：`-q` 静默/减少启动提示（不等于无窗口后台服务）；`-a <ui_file>` 加载编译后 UI 资源库（`.dbd` 及关联段）；`-ai <macro> [arg]` UI 初始化后自动调用宏，可传 1 个字符串参数。`-s`/`-r` 等对参数顺序与路径引号敏感，含空格路径必须整体加引号，优先绝对路径。**Demo 桌面版不建议把 CLI 作为主批处理通道。**
2. **自动退出**：`Return(True/False)` 只从宏返回，不终止进程；GISDK 需显式退出/关闭应用级函数（`Exit()` / `Quit()`，需先用最小测试宏验证函数名可编译）。工程上更稳妥的是由 COM 控制生命周期。
3. **无 UI 错误处理**：**必须删除 `ShowMessage`**，改为“日志文件 + 状态码/状态文件”；Python 侧以“预期 CSV 存在且非空 + 读取状态/日志”判定成功，不依赖 stdout/stderr。
4. **GISDK API 用法**：数组 1-based（`layers[1]` 为第一个）；`layers[2]` 硬编码不可靠，应遍历 `GetDBLayers` 并按字段/图层类型定位路段层，找不到则写日志安全退出；`OpenTable` 在表被锁定/路径无效时会进入 `on error`；`ExportView(view_name + "|")` 表示导出全部字段，若 `out_csv` 已存在可能触发覆盖确认，应每次运行前清理旧文件。
5. **UI 库构造**：不强制某个特定示例库，但必须满足两条 —— 完整段文件家族（`.DBD` + `.1`–`.6`），以及**干净的 `INTERFACE` 宏**。推荐：复制完整 BMP_SVR 家族 → 把 `.RSC` 的 `INTERFACE` 精简为空壳（去掉 `OpenMap`、`SetSearchPath` 等示例依赖）→ 再用 `rsccw -c -u` 编译业务宏；种子目录与编译输出目录隔离，每次复制完整家族。
6. **更可靠的官方方式**：TransCAD 桌面版（尤其 Demo）首选 **COM 自动化**（`TransCAD.AutomationServer`），可直接调用 GISDK 宏/函数，无需每次拉起新 `tcw.exe`。当前 `transcad_preferred_channel="com"` 正确，GISDK CLI 仅作可选/兜底。
7. **COM 调用序列**：连接（WOW6432Node LocalServer32 自动拉起 32 位 `tcw.exe`）→ 网络准备（校验节点/路段图层与字段）→ 四阶段（生成→分布→方式划分→分配）→ 导出 CSV → 关闭视图/工作区。坑：跨位宽 COM 生命周期要短、受控；即便走 COM 仍需看门狗；按网络规模设超时，超时后白名单终止并清理 `%LOCALAPPDATA%\Temp\TransCAD\~*`。
8. **CI 治理**：正常计算 = CPU 时间/工作集/输出文件时间戳持续变化且未超阈值；等待模态确认 = 出现弹窗（不限于 `#32770`）且 CPU 归零、进度停滞；死锁 = CPU 长期 0% 且无任何新文件/日志。超时分级：编译/探测 15–30 s < 轻量导出/烟雾 60–90 s < 四阶段分配 300–900 s。清理顺序：优雅释放 COM → 等 2–3 s → 白名单终止 `tcw.exe` → 清理临时文件 → 校验 CSV 完整性。

### 11.3 可直接落地的修改建议

- **驱动层** `tcad_driver.py`：主流程优先 `com`；`compile_gisdk_macro` 复制**完整同族文件**，避免“单文件假成功”；`run_four_step_cli` 仅作显式调用的备用方法，传绝对路径，并同时检查 `out_csv.exists()` 与日志状态。
- **宏层** `atsv_four_step.rsc`：删除 `ShowMessage(...)` 改为写日志；遍历 `GetDBLayers` 定位路段图层，避免硬编码 `layers[2]`；CLI 模式下清理资源后执行退出宏/函数。
- **治理层** `desktop_guard.py`：保留白名单与 `finally` 强制清理；在 `ModalDialogWatchdog` 中补充对 `tcw.exe` 所属窗口/子对话框的检测，并增加超时后的临时文件清理。
