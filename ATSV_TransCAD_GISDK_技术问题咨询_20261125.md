# TransCAD 6.0 GISDK `rsccw.exe` 无人值守编译失败技术咨询

## 1. 问题基本信息

| 项 | 内容 |
| --- | --- |
| 问题标题 | TransCAD 6.0 `rsccw.exe` 在无人值守环境下编译 `atsv_four_step.rsc` 失败（rc=1），并弹出 “Unable to compile resources. Please delete your UI database and try again. (4)” |
| 发生时间 | 2026-11-25 15:13–15:20（Asia/Shanghai） |
| 影响范围 | ATSV 五位一体套件的 TransCAD GISDK CLI 通道（S2_TRANSCAD_4STEP）；COM 通道不受影响 |
| 当前状态 | 已定位到“UI 数据库种子缺失/输出库不存在”方向；用现成 `BMP_SVR.DBD` 作为种子后 `rsccw` 返回 rc=0，但尚未集成到正式驱动并验证 `tcw.exe` 执行宏 |
| 紧急程度 | 中高：阻断 TransCAD 宏方式的全自动四阶段分配；用户即将重启电脑，需要给出可落地的根因判断与修复顺序 |

---

## 2. 完整上下文环境说明

### 2.1 操作系统与运行时

| 项 | 值 |
| --- | --- |
| OS | Microsoft Windows 11 专业版，Version 10.0.26200，Build 26200，64 位 |
| 主控 Python | 3.8.10（64 位，MSC v.1928 64 bit AMD64） |
| 主控解释器 | `C:\path\to\software\pycharm\python\3.8.10\python.exe` |
| 项目虚拟环境 | `<repo-root>\.venv\Scripts\python.exe`（基于上述 3.8.10，`--system-site-packages`） |
| 关键依赖 | pywin32 311、pandas 2.0.3、matplotlib 3.7.5、python-docx 1.1.2、Pillow 10.4.0、opencv-python 4.13.0.92、numpy 1.24.4、uiautomation 2.0.29、pytesseract 0.3.13、openpyxl 3.1.5、comtypes 1.4.12 |

### 2.2 TransCAD 环境

| 项 | 值 |
| --- | --- |
| 产品 | TransCAD 6.0 Demo（`DisplayVersion=6.0.6030`） |
| 主程序 | `C:\path\to\software\traffic\TransCAD6.0\tcw.exe`（32 位） |
| GISDK 编译器 | `C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe` |
| GISDK Samples | `C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES`（33 个文件） |
| 可用 UI 数据库样本 | `C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE\BMP_SVR.DBD`（2034 字节）及其 `BMP_SVR.1`–`.6`、`.MAP`、`.RSC` |
| COM ProgID | `TransCAD.AutomationServer`，CLSID `{AD38C0E0-40E9-11D1-9288-00609753E196}`（WOW6432Node），LocalServer32 → `tcw.exe` |
| 安装目录现状 | `GISDK\Toolbox` 内未发现任何 `.dbd` UI 数据库；`TransCAD6.0` 根目录亦未发现默认 UI 数据库 |
| 进程白名单 | 仅允许操作 `ArcMap.exe`、`tcw.exe`、`Synchro11.exe`、`Vissim260.exe`；`rsccw.exe` 不在白名单内，因此不能对 rsccw 弹窗做自动点击 |

### 2.3 项目与文件

| 项 | 值 |
| --- | --- |
| 套件根目录 | `<repo-root>` |
| 驱动文件 | `<repo-root>\adapters\transcad_adapter\tcad_driver.py` |
| 待编译宏 | `<repo-root>\adapters\transcad_adapter\macros\atsv_four_step.rsc` |
| 输出 UI 库（当前代码写死） | `<repo-root>\sandbox_tests\compiled_atsv_macro.dbd`（不存在） |
| 配置 | `<repo-root>\config\env_paths.json`，当前 `transcad_preferred_channel = "com"` |
| 实测夹具 | `C:\path\to\software\traffic\transCAD\file\SiouxFalls.dbd`、`C:\path\to\software\traffic\transCAD\file\SiouxFalls_Shapefiles` |

---

## 3. 问题现象描述

1. 执行 `tcad_driver.py --probe` 时，`rsccw.exe` 不能正常返回，初次测试在 60 秒超时；进程被终止后，曾观察到 rsccw 弹出 Windows 错误对话框：
   ```text
   Unable to compile resources. Please delete your UI database and try again. (4)
   ```
2. 给 `subprocess.run` 增加 20 秒超时兜底后，`rsccw` 通常返回 `returncode=1`，`stdout` 与 `stderr` 均为空，不产生目标 `.dbd`。
3. 由于 `compile_gisdk_macro` 先执行、COM 探测后执行，rsccw 的阻塞会直接阻断整个 TransCAD 探测流程。
4. COM 通道本身已可用：修复方法名后，`srv.Function("GetProgram")` 返回：
   ```text
   ('C:\path\to\software\\Traffic\\TransCAD6.0\\tcw.exe', 'TransCAD', 'Full', 6030, 6.0, 1, 32)
   ```
5. 使用 `BMP_SVR.DBD` 复制为种子库后，`rsccw` 编译同一 `.rsc` 返回 `rc=0`，说明问题不在宏语法，而在 UI 数据库的“存在性/种子状态”。

---

## 4. 可复现的详细操作路径

### 4.1 环境准备

```powershell
cd <repo-root>
& .\.venv\Scripts\python.exe -c "import sys;print(sys.version)"
```

### 4.2 复现 GISDK 编译失败（当前驱动逻辑）

```powershell
& .\.venv\Scripts\python.exe .\adapters\transcad_adapter\tcad_driver.py --probe --update-config
```

等价的最小复现命令（不启动 TransCAD GUI）：

```powershell
cd <repo-root>\sandbox_tests
& 'C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe' `
  -c -u '<repo-root>\sandbox_tests\compiled_atsv_macro.dbd' `
  '<repo-root>\adapters\transcad_adapter\macros\atsv_four_step.rsc'
```

**实际结果**：返回码 1，stdout/stderr 为空；目标 `compiled_atsv_macro.dbd` 未生成；无人工关闭时可能弹出上述错误框并阻塞。

### 4.3 复现成功路径（种子 UI 数据库）

```powershell
cd <repo-root>\sandbox_tests
Copy-Item 'C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE\BMP_SVR.DBD' .\ui_seed.dbd -Force
Copy-Item 'C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE\BMP_SVR.1'   .\bmp_svr.1 -Force
Copy-Item 'C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE\BMP_SVR.2'   .\bmp_svr.2 -Force
# 其余 BMP_SVR.3–.6、.MAP 也需一并复制（rsccw 会读取同族辅助文件）

& 'C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe' `
  -c -u '<repo-root>\sandbox_tests\ui_seed.dbd' `
  '<repo-root>\adapters\transcad_adapter\macros\atsv_four_step.rsc'
```

**实际结果**：`rc=0`，stdout/stderr 为空；`ui_seed.dbd` 被原地更新（2034 → 待确认大小）。

### 4.4 四种 `-u` 变体实测结果

| 变体 | 命令要点 | 结果 |
| --- | --- | --- |
| A_abs_path | 复制 `BMP_SVR.DBD` 为 `ui_seed.dbd`，`-c -u <绝对路径>\ui_seed.dbd` | **rc=0** |
| B_name_only | 复制种子后，`-c -u ui_seed`（当前目录） | **rc=0** |
| C_default_rsccw_db | 复制种子为 `rsccw.dbd`，`-c`（不带 `-u`） | rc=1 |
| D_no_c | 错误参数组合 `macro_ui <rsc>` | rc=1 |

> 说明：A/B 成功时，rsccw 把编译结果写入了“已存在的种子库”；C 失败说明默认 UI 库名并非当前目录的 `rsccw.dbd`，或默认路径不在当前目录。

---

## 5. 预期结果与实际结果对比

| 项 | 预期 | 实际 |
| --- | --- | --- |
| `rsccw -c -u <new.dbd> atsv_four_step.rsc` | 自动创建新 UI 数据库并编译宏，`rc=0`，生成 `.dbd` | `rc=1`，无输出，无 `.dbd`，弹出 “Unable to compile resources…(4)” |
| 不中断整体探测 | GISDK 失败不应阻断 COM 探测 | 初次实现被 rsccw 阻塞，COM 探测未执行 |
| COM 连通性 | 64 位 Python 调用 32 位 LocalServer 成功 | 修复方法名后成功，返回 TransCAD Full 6.0.6030 |
| 种子库编译 | 复制现成 `BMP_SVR.DBD` 后可编译 | `rc=0`，编译通过 |
| 编译产物可执行 | `tcw.exe -q -a <ui_db> -ai ATSV_RunFourStep <job_ini>` 完成四阶段 | **尚未验证**（用户要求先咨询，未继续执行 GUI 宏） |

---

## 6. 已执行的排查操作及结果

| # | 操作 | 结果 |
| --- | --- | --- |
| 1 | 直接运行 rsccw，观察进程与窗口 | 进程停留，出现模态错误框；“Unable to compile resources. Please delete your UI database and try again. (4)” |
| 2 | 为 `subprocess.run` 增加 20 秒超时与非致命返回 | 不再无限阻塞，但 `compiled=false, returncode=1` |
| 3 | 检查 `GISDK\Toolbox`、`TransCAD6.0` 根目录 | 未发现默认 UI 数据库 `.dbd` |
| 4 | 全盘检索 `*.dbd` | 仅发现 `SAMPLES\DDE\BMP_SVR.DBD` 与少量课程数据；无正式 UI 库 |
| 5 | 用 `BMP_SVR.DBD` 作为种子复制到 sandbox | A/B 变体 `rc=0`，问题可绕过 |
| 6 | 解析 COM 类型库 | COM 对象真实方法为 `Function` / `Macro` / `RunMacro`，`RunGisdkFunction` 不存在 |
| 7 | 将 `RunGisdkFunction("GetProgram")` 改为 `Function("GetProgram")` | COM 连通成功，返回程序路径/版本/位宽 |
| 8 | 检查 `transcad_preferred_channel` | 已自动写为 `"com"` |
| 9 | 清理 tcw 进程与弹窗 | 通过 `ModalDialogWatchdog(("tcw.exe",))` 和 `terminate_whitelisted_process` 完成，`watchdog_events=[]` |
| 10 | 复查副作用 | 仅修改 `ATSV` 内驱动与配置；历史目录 `Synchro`、`VISSIM`、`file` 未被写入 |

---

## 7. 相关代码片段与日志

### 7.1 当前 `compile_gisdk_macro`（问题核心）

```python
def compile_gisdk_macro(self, out_ui_db: Path) -> Dict[str, Any]:
    out_ui_db = Path(out_ui_db)
    out_ui_db.parent.mkdir(parents=True, exist_ok=True)
    if not Path(self.rsccw_exe).exists():
        return {"compiled": False, "error": "rsccw.exe not found: %s" % self.rsccw_exe}
    try:
        proc = subprocess.run(
            [self.rsccw_exe, "-c", "-u", str(out_ui_db), str(self.macro_src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except subprocess.TimeoutExpired:
        return {
            "compiled": False,
            "returncode": None,
            "timed_out": True,
            "ui_db": str(out_ui_db),
            "error": "rsccw.exe timed out (modal UI database error dialog)",
            "stdout": "",
            "stderr": "",
        }
    return {
        "compiled": proc.returncode == 0,
        "returncode": proc.returncode,
        "ui_db": str(out_ui_db),
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }
```

### 7.2 当前 `probe_channels` 关键段

```python
tmp_ui = KIT_ROOT / "sandbox_tests" / "compiled_atsv_macro.dbd"
if result["rsccw_exists"] and result["macro_src_exists"]:
    result["gisdk_compile"] = self.compile_gisdk_macro(tmp_ui)

if IS_WINDOWS and result["tcw_exists"]:
    watchdog = ModalDialogWatchdog(("tcw.exe",))
    watchdog.start()
    try:
        import win32com.client
        srv = win32com.client.Dispatch("TransCAD.AutomationServer")
        ver = srv.Function("GetProgram")   # 修复点：原 RunGisdkFunction 不存在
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
```

### 7.3 后续宏执行入口（待验证）

```python
proc = subprocess.run(
    [self.tcw_exe, "-q", "-a", str(ui_db), "-ai", "ATSV_RunFourStep", str(job_ini)],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    universal_newlines=True,
    encoding="utf-8",
    errors="replace",
    timeout=timeout_sec,
)
```

### 7.4 当前探针 JSON（问题态）

```json
{
  "tcw_exists": true,
  "rsccw_exists": true,
  "macro_src_exists": true,
  "com_available": true,
  "com_error": null,
  "gisdk_compile": {
    "compiled": false,
    "returncode": 1,
    "ui_db": "<repo-root>\\sandbox_tests\\compiled_atsv_macro.dbd",
    "stdout": "",
    "stderr": ""
  },
  "recommended_channel": "com",
  "com_program_info": "('C:\path\to\software\\\\Traffic\\\\TransCAD6.0\\\\tcw.exe', 'TransCAD', 'Full', 6030, 6.0, 1, 32)",
  "watchdog_events": []
}
```

### 7.5 种子变体脚本输出

```json
[
  {"variant": "A_abs_path", "rc": 0, "stdout": "", "stderr": ""},
  {"variant": "B_name_only", "rc": 0, "stdout": "", "stderr": ""},
  {"variant": "C_default_rsccw_db", "rc": 1, "stdout": "", "stderr": ""},
  {"variant": "D_no_c", "rc": 1, "stdout": "", "stderr": ""}
]
```

### 7.6 其他验证结果（旁证环境正常）

- 离线测试：10/10 PASS（含 MCP 12 工具、Py2.7/Py3.8 语法、白底三线表 DOCX 0.209 MB）。
- ArcMap 冒烟：`arcpy 10.8`，2 个图层（Links 76 要素、Nodes 24 要素），DBF 字段均 ≤10 字符，`U+FFFD` 损坏文件 0/8。
- COM 探测：`TransCAD Full 6.0.6030, 32-bit`，`com_available=true`。

---

## 8. 根因假设与拟采用的修复

### 8.1 根因假设

`rsccw.exe` 的 `-u <ui_db>` 参数并非“创建一个全新的空 UI 数据库”，而是要求该 UI 数据库**已经存在且结构有效**；`-c` 更像是“清除/重建资源索引”而不是“从零初始化文件”。当传入不存在的 `compiled_atsv_macro.dbd` 时，rsccw 无法打开目标库，弹出错误 4。使用同目录的合法种子库 `BMP_SVR.DBD` 后编译成功，支持该假设。

### 8.2 拟采用的修复（待 Gemini 确认后落地）

1. 在 `sandbox_tests\gisdk_ui_seed\` 下以**只读复制**方式准备种子库及其同族文件（`BMP_SVR.DBD`、`.1`–`.6`、`.MAP`）。
2. `compile_gisdk_macro` 先复制种子为 `compiled_atsv_macro.dbd`，再执行 `rsccw -c -u <seed_copy> <rsc>`。
3. 编译成功后校验 `.dbd` 的签名/大小变化，再进入 `tcw.exe -q -a <dbd> -ai ATSV_RunFourStep <job_ini>`。
4. 若 `tcw` 执行失败，回退到 COM `Function/RunMacro` 通道，并记录 `heal_log`。
5. 清理 `C:\Users\<user>\AppData\Local\Temp\TransCAD\~*` 与 sandbox 临时文件，避免锁库。

### 8.3 需要特别确认的风险

- 用 `BMP_SVR.DBD`（DDE 示例库）作为 UI 种子，是否会导致 TransCAD 运行时缺少系统 UI 资源或产生不可预期行为？
- `-c` 的真实语义是否为“清空目标 UI 数据库后重编译”？是否有官方推荐的“新建 UI 数据库”命令或模板库？
- 编译产物被 `tcw.exe -a` 加载后，`-ai ATSV_RunFourStep` 的参数传递方式是否正确？
- 32 位 `tcw.exe` 与 64 位 Python COM 的调用在 Demo 许可下是否稳定？是否有更推荐的 `gisdk_cli` 优先策略？

---

## 9. 向 Gemini 的具体咨询问题

1. 请确认 TransCAD 6.0 `rsccw.exe` 的 `-u` 参数语义：它要求目标 UI 数据库必须已存在吗？`-c` 是否表示“清空并重建”？
2. 在无人值守/无 GUI 场景下，创建或准备一个可供 `rsccw` 编译的 UI 数据库的正确步骤是什么？是否存在官方空模板或 `-n`/`-new` 类参数？
3. 使用 `GISDK\SAMPLES\DDE\BMP_SVR.DBD` 作为种子库是否安全？它是否包含完整的系统 UI 资源？若不安全，推荐用哪个官方库作为种子？
4. 编译 `atsv_four_step.rsc` 后，如何用 `tcw.exe` 命令行正确执行宏 `ATSV_RunFourStep` 并传入 `job_ini` 参数？`-q -a <dbd> -ai <macro> <arg>` 的参数顺序与引号规则是否正确？
5. TransCAD 6.0 Automation Server 的 COM 方法中，`Function("GetProgram")` 是否为推荐的只读健康检查？执行自定义宏应使用 `RunMacro`、`Macro` 还是 `Function`？参数如何传递？
6. 64 位 Python 3.8 通过 LocalServer32 调用 32 位 `tcw.exe` 时，如何可靠地释放 COM 对象并避免残留 `tcw.exe` 与 `~*.dbd` 锁文件？
7. 对于“无 GUI 交互”的批量四阶段交通分配，COM 与 `rsccw + tcw` 两条通道哪条更稳定？是否建议将 `gisdk_cli` 作为首选、COM 作为健康检查？
8. 若必须在 CI/无人值守环境中运行，是否有推荐的错误码映射、超时阈值与重试策略（尤其针对 rsccw 的模态错误框）？

---

## 10. 附录：关键路径与文件清单

| 类型 | 路径 |
| --- | --- |
| 驱动源码 | `<repo-root>\adapters\transcad_adapter\tcad_driver.py` |
| 宏源码 | `<repo-root>\adapters\transcad_adapter\macros\atsv_four_step.rsc` |
| 输出库（当前） | `<repo-root>\sandbox_tests\compiled_atsv_macro.dbd`（不存在） |
| 种子库 | `C:\path\to\software\traffic\TransCAD6.0\GISDK\SAMPLES\DDE\BMP_SVR.DBD`（2034 B） |
| 种子副本 | `<repo-root>\sandbox_tests\ui_seed.dbd`（2034 B） |
| rsccw | `C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe` |
| tcw | `C:\path\to\software\traffic\TransCAD6.0\tcw.exe` |
| 配置 | `<repo-root>\config\env_paths.json` |
| 探针输出 | `<repo-root>\transcad_smoke.json` |
| 离线测试日志 | `<repo-root>\offline_test_rerun.log` |
| 冒烟运行状态 | `<repo-root>\05_archive_runs\deploy_smoke_20261125\run_state.json` |
| 冒烟报告 | `<repo-root>\06_reports_output\deploy_smoke_20261125\demo_corridor_2026_Report.docx` |

---

> 备注：用户即将重启电脑。重启后建议优先验证“种子库 + rsccw 编译 → tcw 宏执行”的完整链路；若仍失败，再按第 8.2 节回退到 COM 通道并保留日志。

---

## 11. Gemini 咨询答复（原文归档，2026-11-25）

你的根因判断核心方向是对的，但有几个关键细节需要修正：

`rsccw.exe` 并不是“不能新建 UI 库”，而是 `-u` 参数语义与资源编译机制特殊：当目标 UI 库不存在或状态异常时，`rsccw.exe` 在交互模式下会弹出 “Unable to compile resources. Please delete your UI database and try again. (4)” 并阻塞等待确认；而在无人值守/重定向或特定参数下直接失败返回 rc=1。

用 `BMP_SVR.DBD`（DDE 示例库）作为生产/四阶段分配的 UI 种子存在潜在风险：DDE 示例库面向演示与 DDE 通信，不一定包含完整的 TransCAD 标准界面/对话框资源，若宏或后续交互/绘图依赖标准 UI 资源，可能出现资源缺失或上下文异常；更稳妥的做法是检查安装目录/样本中是否有更完整的 UI 资源库，或在隔离副本上做宏执行冒烟验证（见下文修复顺序）。

对无人值守批量四阶段分配，建议将 `com` 通道作为首选执行通道、`gisdk_cli` 仅作为备选/按需编译通道（而非反过来把 `rsccw` 放在探测必经路径上阻塞整体探测）。

### 11.1 重启前建议采用的修复与验证顺序

**1）隔离并锁定种子副本**

- 将 `GISDK\SAMPLES\DDE\BMP_SVR.DBD` 及同族文件（`.1`–`.6`、`.MAP` 等）复制到独立隔离目录（如 `sandbox_tests\gisdk_ui_seed\`），原样本目录保持只读不被污染。
- 每次编译前，先从种子目录复制一份干净副本到目标输出路径（如 `compiled_atsv_macro.dbd`），避免上一次编译残留状态污染下一次编译。

**2）解耦探测与编译，并收紧 rsccw 超时与进程清理**

- `probe_channels` 中，COM 探测与 GISDK 编译必须相互独立，编译失败或超时绝不能阻断 COM 探测与 `recommended_channel` 判定。
- 对 `rsccw.exe` 设置短超时（例如 10–15 s），超时时确保清理可能残留的 `rsccw.exe` 子进程及临时锁文件（`~*.dbd` / Temp 目录下的 TransCAD 临时文件）。

**3）重启后第一时间做端到端宏执行冒烟**

- 用种子副本编译出 `compiled_atsv_macro.dbd`（rc=0）后，直接用 `tcw.exe` 运行一次最小化/测试版 `ATSV_RunFourStep`，验证宏能否被正确加载并实际执行（不仅看 rc=0，还要看是否产出了预期结果文件/日志），确认 `BMP_SVR` 种子在你的宏里没有缺资源问题。

**4）明确通道策略与回退机制**

- 当前环境下 64 位 Python 调用 32 位 `TransCAD.AutomationServer`（`tcw.exe` LocalServer32）已验证连通（Full 6.0.6030, 32-bit），且已有 `ModalDialogWatchdog` 与白名单进程清理机制。
- 建议将 `com` 设为默认首选通道；若某任务明确需要 CLI/UI 数据库方式或 COM 异常，再走隔离种子编译 + `tcw.exe` 通道，并完整记录 `stdout`、`stderr`、`returncode` 与 `watchdog_events`。

### 11.2 逐题解答（对应本文第 9 节 1–8 题）

**1）`rsccw.exe` 的 `-u` 与 `-c` 参数语义**

- `-u <ui_db>`：指定要更新/写入资源的目标 UI 数据库（`.dbd`）。在 TransCAD GISDK 工具链中，当目标 `.dbd` 尚不存在或无法按预期初始化/打开时，触发资源编译失败（错误 4），交互态会提示删除 UI 数据库后重试；预先放置合法的种子 `.dbd` 后，编译器可正常向目标库写入/更新编译后的资源段（因此 A/B 变体返回 rc=0）。
- `-c`：表示编译/重建资源（compile/rebuild）。在已有目标 UI 库上执行 `-c -u <ui_db> <rsc>` 时，会将 `<rsc>` 中的资源编译写入 `<ui_db>`；若缺少 `-c`（如变体 D），参数解析不完整导致返回 rc=1。

**2）无人值守/无 GUI 下准备 UI 数据库的正确步骤与 CLI 参数**

- TransCAD 6.0 的 `rsccw.exe` 并非通用建库工具，没有通用的“一键从零生成空白标准 UI 库”的公开命令行开关（如 `-new`）；变体 C（不带 `-u`）失败也说明不能依赖隐式当前目录 `rsccw.dbd`。
- 无人值守标准做法：
  1. 维护一份受控的种子 UI 数据库（置于隔离目录，每次编译前复制出工作副本，编译后校验文件存在、非空且修改时间/大小发生变化）。
  2. 以显式绝对路径调用 `rsccw.exe -c -u "<work_ui_db>" "<macro.rsc>"`，且工作目录与路径避免空格/特殊字符导致的解析歧义（尽量使用短路径或规范引号）。
  3. 仅在 TransCAD 安装目录/样本中确认存在更贴近标准界面或 GISDK 应用的 `.dbd` 时，再对比替换为更完整的种子。

**3）使用 `BMP_SVR.DBD` 作为种子的安全性与替代思路**

- 安全性评估：`BMP_SVR.DBD` 位于 `GISDK\SAMPLES\DDE\`，属于示例库，体积很小（约 2034 字节），适合作为最小可编译种子验证 `rsccw.exe` 能否把宏编译进 `.dbd`；但不建议直接默认认定它包含完整系统 UI 资源。如果 `.rsc` 宏调用了标准 TransCAD 界面元素、内置对话框或特定资源 ID，精简示例库可能缺少对应资源。
- 替代与验证建议：
  - 优先检查本机 TransCAD 安装目录及 GISDK 子目录中是否还有其他 `.dbd` 文件（注意排除纯地理数据 `.dbd`，UI 库通常与界面/宏/示例工程配套）。
  - 最可靠的判断方式不是猜，而是用 `BMP_SVR` 种子编译后，立刻跑一次真实 `ATSV_RunFourStep` 冒烟：如果宏顺利执行并输出预期结果，说明当前宏不依赖缺失的 UI 资源；如果报错缺资源/找不到界面项，则需换用包含对应资源的库或调整宏实现（例如改用纯 GISDK 函数/宏逻辑而非依赖 UI 窗体资源）。

**4）`tcw.exe` 执行宏的参数顺序与引号规则**

- 当前调用形式：`tcw.exe -q -a <ui_db> -ai ATSV_RunFourStep <job_ini>`，其思路是静默/自动化启动（`-q`）、加载 UI 库（`-a <ui_db>`）、指定启动/执行宏与参数（`-ai`）。
- 关键注意事项：
  - 参数顺序与绑定：`-a` 后紧跟 UI 数据库路径；`-ai` 用于在启动时调用指定的宏/接口并向其传递后续参数。务必确认 `ATSV_RunFourStep` 宏签名是否接受命令行传入的 `<job_ini>` 字符串参数（GISDK 宏参数个数与类型不匹配时会在运行时报错）。
  - 引号与路径：Windows 下含空格路径必须整体用双引号包裹；在 Python `subprocess.run([...])` 传列表时，不要在元素外层多套一层字面量引号，否则参数会带进引号字符导致宏内 `GetFileInfo` / `OpenTable` / 文件读取失败。
  - 不要只看退出码：TransCAD GUI/自动化进程在某些宏内部出错时，进程退出码未必总是直观反映业务失败，建议在 `ATSV_RunFourStep` 内部显式写状态文件/日志文件（如 `status=OK/FAIL` 与错误信息），Python 侧以结果文件 + 退出码双重判定。

**5）COM 自动化接口：健康检查与宏执行方法**

- `Function("GetProgram")`：非常适合作为只读健康检查，返回程序路径、版本、构建号与位宽（已验证返回 `('C:\path\to\software\\Traffic\\TransCAD6.0\\tcw.exe', 'TransCAD', 'Full', 6030, 6.0, 1, 32)`），副作用极小。
- 执行自定义宏/函数：TransCAD Automation Server 暴露了 `Function`、`Macro`、`RunMacro` 等方法（已通过类型库确认）。通常：
  - 调用有返回值的 GISDK 函数/宏常用 `Function(...)`；
  - 调用过程/宏常用 `Macro(...)` 或 `RunMacro(...)`（具体传参方式需与类型库/实测验证的签名一致，多参数通常按位置参数传入，复杂配置建议通过 `<job_ini>` 或 JSON 文件路径传单个字符串路径，避免 COM 跨进程传复杂结构踩坑）。

**6）64 位 Python 调用 32 位 `tcw.exe` COM 的释放与防残留**

- 64 位进程通过 COM LocalServer32 拉起 32 位 `tcw.exe` 是跨位宽 out-of-process 调用，COM 引用计数释放稍有延迟或异常就容易导致 `tcw.exe` 驻留或锁住 `.dbd` / `~*` 临时文件。
- 可靠清理做法：
  - 显式将 COM 代理变量置 `None`（如 `ver = None; srv = None`），并在 `finally` 中调用 `gc.collect()`。
  - 若使用 `comtypes` 或 `pythoncom`，注意线程初始化/反初始化配对（`CoInitialize` / `CoUninitialize`），避免在后台线程随意跨线程复用 COM 对象。
  - 结合现有 `ModalDialogWatchdog(("tcw.exe",))` 与 `terminate_whitelisted_process("tcw.exe")`，在每次任务结束的 `finally` 块中执行清理，并清理本次任务对应的临时目录与 `~*` 锁文件（注意只清理本任务/已知临时目录中的 `~*`，不要误删其他正在运行的会话文件）。

**7）无 GUI 交互批量四阶段分配：COM vs `rsccw + tcw` 通道选择**

- 推荐策略：`com` 首选，`gisdk_cli`（`rsccw + tcw`）作为备选/补充。
- 原因：
  - 当前环境 `com` 探测已稳定可用，且避免了 `rsccw.exe` 在无种子库时的失败与弹窗阻塞风险；通过 COM 驱动已加载/可调用的 GISDK 函数或宏，流程更可控，也便于在 Python 中捕获异常。
  - `rsccw.exe` 属于编译步骤，只要 `.rsc` 未修改，不必每次探测或每次跑分配都重新编译；可改为“按需编译（仅当 `.rsc` 或种子更新、或目标 `.dbd` 不存在时才编译）”，把编译与探测、执行解耦。

**8）CI / 无人值守环境的错误码、超时与重试策略**

- `rsccw.exe` 阶段：
  - 超时：建议 10–15 s（编译单个 `.rsc` 正常极快，若超过 15 s 极大概率卡在弹窗或锁竞争）。超时后立即终止该次 `rsccw.exe` 进程，清理临时副本与锁文件。
  - 返回码：`rc == 0` 且输出 `.dbd` 存在才算成功；`rc != 0`（如 `rc == 1`）时记录 `returncode`、种子路径、输出路径，最多重试 1 次（先清理临时锁文件并重新从种子复制一份干净副本），仍失败则标记该通道不可用并降级/回退，不再盲目多次重试。
- `tcw.exe` / COM 执行阶段：
  - 超时：四阶段分配按路网规模设置合理业务超时（如数分钟级，按路网节点/OD 规模配置，不与 `rsccw` 共用 20 秒短超时）。
  - 弹窗与残留：全程开启 `ModalDialogWatchdog`，任务结束或超时后执行白名单进程清理与临时锁文件清理，并将完整诊断信息写入 `heal_log` 供重启后排查。

### 11.3 后续推进方向

1. 整理 `tcad_driver.py` 种子编译与解耦逻辑；
2. 设计 `tcw` 宏执行与结果回写校验方案；
3. 梳理 COM 通道调用与进程清理规范。
