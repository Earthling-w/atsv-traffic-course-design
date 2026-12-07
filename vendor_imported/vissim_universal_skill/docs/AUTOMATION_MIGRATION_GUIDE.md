# 通用桌面自动化套件 · 迁移与运维完整手册

> 版本：v4.0.0（由 Synchro 11 课程设计 v3.5 已验证实现抽象而来）
> 适用平台：Windows 10 / 11（x64）
> 文档定位：把一套“只在 Synchro 上跑通”的脚本，升级为可迁移到 VISSIM、TransCAD、ArcMap 或任意商业桌面软件的标准化自动化底座。

---

## 1. 功能概述

### 1.1 平台定位

本套件是一层**与具体软件无关的 Windows 桌面自动化运行时**。它负责所有“脏活”：DPI 缩放、键鼠注入、窗口识别、模态弹窗、文件对话框、进程残留、断点续跑；
业务侧只通过薄薄一层 **适配器（adapter）** 描述“要对哪个进程、点哪些控件、导入导出什么、怎么解析结果”。

套件已在 **Synchro 11 + SimTraffic 11 + 3D Viewer 11** 上完成课程设计级实机验证（含 20+ 工况批量跑批、报告导出、Word 成稿），
并将该实现作为 `adapters/synchro_reference/` 完整保留，作为迁移参考样例。

### 1.2 核心能力清单

| 能力 | 实现位置 | 解决的问题 |
|---|---|---|
| Per-Monitor DPI v2 适配 | `core/win32_core.py::enable_dpi_awareness` | 125%/150%/200% 缩放下坐标整体偏移 |
| 纯 `ctypes` 键鼠注入 | `core/win32_core.py::click/send_key/send_unicode_text` | 摆脱 pyautogui 的依赖、权限与后台失效问题 |
| 进程名白名单窗口停靠 | `core/window_docker.py` | 误点 TRAE / 浏览器 / 资源管理器 / Word |
| 浏览器独立新窗口 | `core/browser_helper.py` | 复用旧标签导致打开的是缓存页/错误页 |
| 3 层自适应定位 | `core/adaptive_locator.py` | 控件树变化、界面改版、OnGuard 自绘控件 |
| 零人工自校准 | `core/auto_calibrator.py` | 换机器/换分辨率后需要人工重新点一遍 |
| 异步 `BM_CLICK` | `core/win32_core.py::find_child_controls` + `PostMessageW` | 同步点击被模态窗吞掉后死锁 |
| `#32770` 路径直写 | `core/win32_core.py::set_file_dialog_path` | 输入法/键盘布局导致路径输错 |
| 后台模态看门狗 | `core/modal_watchdog.py` | SimTraffic “Errors and Warnings” 遮挡 Ribbon |
| 进程套件清理 | `core/process_cleanup.py` | `SynchroHelper.exe` 残留阻塞下一次报告导出 |
| 断点续跑状态机 | `core/state_machine.py` + `orchestrator/project_runner.py` | 批量跑到一半崩溃需要全部重来 |
| 通用报告构建 | `core/reporting/chart_factory.py`、`docx_builder.py` | 每次换项目都重写画图/Word 代码 |
| stdio JSON-RPC MCP | `mcp/synchro_mcp_server.py` | 让 AI/上游系统以标准协议调用自动化能力 |

### 1.3 已验证场景

- **单点信号交叉口**：UTDF 建模 → 导入 Synchro → F5 定时 → 优化 → 导出 LVT/HCM 6th 报告 → 解析 → 图表 → Word。
- **干线协调走廊**：多交叉口 UTDF → 双环绿信比平移（`shift_major_green_split`）→ 9 组工况（周期/相位/偏移组合）→ 批量跑批。
- **2×2 路网**：网格 UTDF → Entire Network 报告 → 解析聚合。
- **SimTraffic 排队与回溢**：多情景 `.syn` → 多轮仿真（`TRecordMult`）→ 排队报告导出 → 回溢判定。
- **解析法兜底**：当 GUI 重算周期导致原生结果不可比时，用 `compute_analytical_corridor_metrics` 聚合出可复现口径。

### 1.4 适用边界（务必先读）

1. 本套件面向 **Win32 桌面程序**。UWP / Electron 纯自绘（无 Win32 子控件）仍可用，但只能走 OCR + 归一化比例两层，命中率依赖截图质量。
2. 需要 **交互式桌面会话**（不能是 Session 0 服务、锁屏、最小化的远程桌面断开状态）。
3. 需要 **非提权/同权限** 运行：若目标软件以管理员启动，本套件也必须以管理员启动，否则 `SendInput`/`PostMessage` 会被 UIPI 丢弃。
4. 无法保证在“软件版本大改（控件树与文字全部变化）”后零维护；此时需要重建 `ui_atlas`（约 15 分钟）。
5. 不适合做像素级视觉回归测试；它验证的是“流程可完成 + 结果可解析”，不是 UI 像素一致性。

---

## 2. 核心逻辑拆解

### 2.1 两层解耦架构

```mermaid
flowchart TD
    subgraph L3["编排层（项目无关）"]
        ORCH["orchestrator/project_runner.py<br/>脚手架 / 流水线 / 断点续跑"]
        MCP["mcp/synchro_mcp_server.py<br/>JSON-RPC 2.0"]
    end
    subgraph L2["适配层（软件相关，唯一需要改的地方）"]
        REG["adapters/registry.py"]
        SYN["adapters/synchro_reference/<br/>Synchro / SimTraffic 驱动 + 解析 + 指标"]
        TPL["adapters/new_project_template/<br/>4 处迁移点"]
    end
    subgraph L1["通用底座（软件无关）"]
        CORE["core/<br/>DPI · 键鼠 · 停靠 · 定位 · 看门狗 · 清理 · 状态机 · 报告"]
    end
    ORCH --> REG
    MCP --> REG
    REG --> SYN
    REG --> TPL
    SYN --> CORE
    TPL --> CORE
```

**硬约束**：`core/` 内不得出现任何具体软件的 exe 名、窗口类名或业务字段；所有软件差异必须收敛在 `adapters/`。
自检项 T01 会静态扫描 `core/`、`adapters/`、`orchestrator/`、`mcp/`，一旦发现 pyautogui 或个人绝对路径立即失败。

### 2.2 端到端执行流程

```mermaid
flowchart LR
    A["manifest.json<br/>项目+场景"] --> B["scaffold / load"]
    B --> C{"断点检查<br/>state.json"}
    C -- 已完成 --> Z["跳过，累计结果"]
    C -- 未完成 --> D["UTDF 生成+校验<br/>(BOM/CRLF)"]
    D --> E["启动 & 白名单停靠"]
    E --> F["导入 UTDF / 另存 .syn"]
    F --> G["F5 定时 + 周期回读校验"]
    G --> H["导出 Synchro 报告"]
    H --> I["SimTraffic 多轮仿真<br/>TRecordMult → SaveText"]
    I --> J["解析文本报告"]
    J --> K["指标计算 + 图表"]
    K --> L["Word 报告"]
    L --> M["标记 state: done"]
    M --> C
```

### 2.3 状态机与异常拦截

| 阶段 | 状态 | 异常拦截策略 |
|---|---|---|
| 启动 | `Splash` 仍存在 | 轮询 `TfrmSplash` 消失后才允许点击地图 |
| 导入 | UTDF 含 `\r\r\n` | 导入前强制 CRLF 规范化；校验失败直接报错，不进入下一步 |
| 定时 | 焦点在周期输入框 | **全局拦截 `Ctrl+A`**；改用 `Backspace×N + 数字` 逐字覆盖 |
| 弹窗 | `#32770` 另存为 | 若出现“另存为”异常模态，`close_stray_save_dialogs()` 主动关闭并重试 |
| 导出 | 报告文件 < 350 B | 判定为“空工程/未真正运行”，重新拉起并重试最多 3 次 |
| 仿真 | `TRecordMult` 未确认 | 状态机识别弹窗→填写轮次→点击 OK，否则仿真根本未启动 |
| 收尾 | `SynchroHelper.exe` 残留 | 每批结束调用 `kill_synchro_suite()`，再进入下一批 |
| 批量 | 中途异常 | `CheckpointState` 记录已完成场景；重跑自动跳过 |

### 2.4 各项防坑设计原理

1. **异步 `PostMessageW(BM_CLICK)` 而非 `SendMessageW`**：同步消息会等待目标线程处理，而目标线程正被模态对话框阻塞，形成互等死锁；`PostMessageW` 只入队立即返回。
2. **`WM_SETTEXT` 直写文件路径**：文件对话框的编辑框是标准 `Edit` 控件，直接发 `WM_SETTEXT` 可绕过输入法、键盘布局与中文路径问题。
3. **进程名白名单 + 窗口类名双重判定**：只匹配标题会被浏览器里打开的“Synchro 操作手册”骗到；只匹配类名会被同名的其它实例骗到；两者同时命中才操作，且**无进程名时拒绝**。
4. **归一化比例缓存**：`rx = (x - left) / width`、`ry = (y - top) / height`，缓存按“窗口签名（宽×高@DPI）”索引；换分辨率时按比例投影，仍不准则回退 OCR。
5. **OCR 3× 上采样 + PSM 6**：商业软件 Ribbon 小字在 150% 缩放下常只有 8~10 px，直接识别率低；3 倍最近邻放大后再识别显著提升，同时 ROI 裁剪把识别范围限制在单行按钮区域。
6. **看门狗线程独立**：主流程被模态窗阻塞时，主线程无法自救；必须有一个独立守护线程轮询并关闭。
7. **`--new-window` 浏览器隔离**：避免复用用户已登录的浏览器窗口导致 cookie/会话污染与误关用户标签。

---

## 3. 依赖环境说明

### 3.1 软件环境

| 项 | 要求 |
|---|---|
| 操作系统 | Windows 10 21H2+ / Windows 11（x64） |
| Python | **3.8 及以上**（推荐 3.10 / 3.11；自检在 3.8 与 3.11 均通过） |
| 权限 | 与目标软件同级；目标软件以管理员运行时本套件也需管理员 |
| 显示 | 建议主显示器 ≥ 1366×768；支持多显示器，停靠按“窗口所在显示器工作区”计算 |
| 缩放 | 支持 100% / 125% / 150% / 175% / 200% |
| 编码 | 控制台建议 `chcp 65001`；所有文本读写显式 `encoding="utf-8"` |

### 3.2 Python 依赖（`requirements.txt`）

```
python-docx>=0.8.11
matplotlib>=3.5.0
Pillow>=9.0.0
```

- **标准库**：`ctypes`、`threading`、`subprocess`、`json`、`csv`、`re`、`hashlib`、`tempfile`、`argparse`、`logging`。
- **禁止**：`pyautogui`（引入全局钩子、坐标缩放不可控、后台失效）。自检 T01 静态拦截。

### 3.3 外部组件（可选）

| 组件 | 用途 | 未安装时的行为 |
|---|---|---|
| Tesseract OCR 5.x | 第 2 层 OCR 定位 | 自动降级为“Win32 控件树 + 归一化比例”两层，流程仍可跑通 |
| Edge / Chrome / Firefox | 打开 HTML 报告 | 依次探测，均无则返回错误，不静默失败 |

Tesseract 探测顺序：`config.tesseract_exe` → `PATH` → `%ProgramFiles%\Tesseract-OCR\tesseract.exe` → `%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe`。

### 3.4 离线安装

```bat
python -m pip download -r requirements.txt -d wheels
python -m pip install --no-index --find-links wheels -r requirements.txt
```

---

## 4. 配置说明与操作指南

### 4.1 配置文件逐字段说明（`config/default_platform_config.json`）

| 字段 | 类型 | 说明 |
|---|---|---|
| `platform_version` | str | 套件版本，便于报告标注 |
| `adapter` | str | 使用的适配器名，必须存在于 `adapters/registry.py` |
| `main_window_class` | str | 主窗口 Win32 类名（如 `TfrmSynchroMain`） |
| `app_exe` / `synchro_exe` / `simtraffic_exe` | str | 可执行文件路径；**留空表示自动探测**，禁止写个人绝对路径 |
| `tesseract_exe` | str | 留空自动探测 |
| `window_policy.dock_mode` | str | `left_half`/`right_half`/`maximized`/`preserve`/`custom_ratio` |
| `window_policy.custom_ratio` | [l,t,r,b] | 占工作区的比例，仅在 `custom_ratio` 模式生效 |
| `window_policy.min_width_px/min_height_px` | int | 停靠后最小可读尺寸，防止过窄导致 Ribbon 折叠 |
| `aux_window_policy.target_classes` | list | 允许停靠的窗口类名 |
| `aux_window_policy.target_title_keywords` | list | 辅助关键词（**不单独放行**） |
| `aux_window_policy.exclude_classes` | list | 强制排除：`#32770`、`TApplication`、Splash、报告设置框等 |
| `aux_window_policy.allowed_process_names` | list | **进程白名单**，小写 exe 名；为空则仅按精确类名匹配 |
| `aux_window_policy.min_area_px` | int | 过滤 0×0 包装窗与隐藏残留，默认 40000 |
| `aux_window_policy.watch_seconds` | float | 窗口族轮询时长（SimTraffic 子窗延迟出现） |
| `locator_policy.tier_order` | list | 三层定位顺序，可裁剪（如无 OCR 可只留两端） |
| `locator_policy.ocr_upscale_factor` | int | OCR 前放大倍数，默认 3 |
| `locator_policy.ocr_psm` | int | Tesseract 页面分割模式，单行按钮用 6 |
| `locator_policy.enable_cache` | bool | 是否启用归一化比例缓存 |
| `locator_policy.cache_file` | str | 缓存文件相对路径（勿写绝对路径） |
| `safety_policy.forbid_ctrl_a` | bool | 全局拦截 Ctrl+A（防止触发另存为模态死锁） |
| `safety_policy.numeric_clear_backspaces` | int | 数字框清空退格数，默认 8 |
| `safety_policy.auto_close_stray_save_dialog` | bool | 自动关闭异常另存为弹窗 |
| `safety_policy.max_step_retries` | int | 单步重试上限 |
| `safety_policy.ui_settle_sec` | float | 每次点击后等待界面稳定 |
| `safety_policy.report_export_timeout_sec` | float | 报告导出等待上限 |
| `safety_policy.simtraffic_run_timeout_sec` | float | 仿真跑批等待上限 |
| `safety_policy.simtraffic_min_report_bytes` | int | 报告最小字节阈值（默认 350），低于此值判失败 |
| `report_policy.max_docx_mb` | float | Word 报告体积上限（默认 4.4 < 4.5 MB 硬要求） |
| `report_policy.chart_dpi` | int | 图表输出 DPI |
| `report_policy.split_phasing_hcm_override` | str | `_Split` 工况的 HCM 口径（默认 HCM 2000） |
| `browser_policy.always_new_window` | bool | 强制 `--new-window` |
| `browser_policy.forbid_reuse_existing_window` | bool | 禁止复用现有窗口 |
| `browser_policy.preferred_browsers` | list | 浏览器探测顺序 |

### 4.2 新环境 3 步开箱部署

```bat
:: Step 1 依赖
python -m pip install -r requirements.txt

:: Step 2 自校准（会在 config/ui_calibration_cache.json 写入归一化坐标）
python -m core.auto_calibrator --config config/default_platform_config.json ^
    --atlas config/ui_atlas_normalized.json

:: Step 3 全量离线自检（不启动真实软件，必须 20/20 PASS）
python tests/test_platform_suite.py
```

### 4.3 15 分钟迁移到新项目 / 新软件

| 分钟 | 动作 | 产出 |
|---|---|---|
| 0–3 | 复制 `adapters/new_project_template` → `adapters/<your_app>`；改 `config` 中 `main_window_class`、`aux_window_policy.allowed_process_names`、`target_classes` | 白名单可识别目标窗口 |
| 3–7 | 用 `python -m core.window_docker --config ... --watch 3` 验证停靠；用 Win32 查看器记录按钮文本/坐标，填写 `ui_atlas`（`win32_text`、`ocr`+`roi`、`fallback_rx/ry`） | 三层定位有据可依 |
| 7–12 | 填 `adapter.py` 的 `launch / import_input / run / export_output / cleanup`；用 `dry_run=True` 跑通骨架 | 流程可执行（假数据） |
| 12–14 | 填 `parse_result` 正则；在 `orchestrator` 报告章节挂接 | 结果可解析、可成文 |
| 14–15 | 在 `adapters/registry.py` 注册；`manifest.json` 写 `"adapter": "<your_app>"`；跑 `tests/test_platform_suite.py` | 端到端可无人值守 |

> 迁移期间**不要修改 `core/`**。若确实发现底座缺陷，应先在参考适配器上复现、修复并补自检项，再整体升级。

### 4.4 常用命令

```bat
:: 窗口白名单停靠演练
python -m core.window_docker --config config/default_platform_config.json --watch 3 --dry-run

:: 新建项目（3 种拓扑模板）
python -m orchestrator.new_project --name my_project --template intersection --projects-root projects

:: 端到端跑批（dry-run 演练 / 真实执行去掉 --dry-run）
python -m orchestrator.project_runner --manifest projects/my_project/manifest.json ^
    --config config/default_platform_config.json --atlas config/ui_atlas_normalized.json --dry-run

:: 启动 MCP 服务器（stdio）
python -m mcp.synchro_mcp_server
```

### 4.5 在 MCP 客户端中注册（示例）

```json
{
  "mcpServers": {
    "universal-desktop-automation": {
      "command": "python",
      "args": ["-m", "mcp.synchro_mcp_server"],
      "cwd": "<kit_root>"
    }
  }
}
```

---

## 5. 常见问题排查（Troubleshooting）

### 5.1 实机踩坑对照表

| # | 现象 | 根因 | 一键修复 / 规避 |
|---|---|---|---|
| 1 | 点击位置整体偏移（右下角越偏越大） | 进程未声明 Per-Monitor DPI v2，Windows 做了位图拉伸 | 启动即调用 `win32_core.enable_dpi_awareness()`；坐标一律用 `win32_core.get_client_screen_rect(hwnd)` 计算 |
| 2 | 换 2560×1392 屏后按钮点不中 | 硬编码绝对坐标 | 重建 `ui_atlas` 的 `fallback_rx/ry` 或跑 `core.auto_calibrator` |
| 3 | 点击后整个流程“卡住”，后续全部无效 | 同步 `SendMessage` 等待被模态窗阻塞的线程 → 死锁 | 统一改 `PostMessageW(BM_CLICK)`；见 `core/win32_core.py` |
| 4 | 按 `Ctrl+A` 后弹出“另存为”，然后什么都点不动 | Synchro 把 Ctrl+A 绑定为 Save As | `safety_policy.forbid_ctrl_a=true`；数字框改用 `Backspace×8` |
| 5 | 报告导出 0 字节 / 0.3 KB | 导入的 UTDF 含 `\r\r\n`，Synchro 静默载入空工程 | 导入前强制 CRLF；低于 `simtraffic_min_report_bytes` 判失败并重试 |
| 6 | 第二批报告始终导不出 | `SynchroHelper.exe` 残留占用 | 每批结束 `kill_synchro_suite()`（含 SynchroHelper） |
| 7 | 仿真“开始了但没结果” | `TRecordMult` 弹窗未点 OK，仿真根本没启动 | `handle_record_multiple_runs_dialog()` 状态机自动确认 |
| 8 | SimTraffic 报错框遮挡 Ribbon，点击全部落到弹窗上 | `TfrmSimErrorMemoWnd` 全屏模态 | `ErrorMemoWatcher` 守护线程自动关闭 |
| 9 | 误操作了 TRAE / Chrome / Word | 仅按标题关键词匹配窗口 | 启用 `allowed_process_names` 白名单 + 精确类名；自检 T05 回归 |
| 10 | 浏览器打开的是旧页面 | 复用了已有窗口/标签 | `browser_policy.always_new_window=true`，命令追加 `--new-window` |
| 11 | OCR 识别率低，经常点偏 | 小字未放大；ROI 过大混入其它文字 | `ocr_upscale_factor=3`、`ocr_psm=6`、缩小 ROI 到单按钮；实在不行用控件树层 |
| 12 | Word 报告超过 4.5 MB 被拒 | 图片 DPI 过高、重复嵌入 | `report_policy.max_docx_mb` 守住 4.4；图表落盘后按需降 DPI |
| 13 | 9 组工况结果“完全一样” | UTDF 导入被 Synchro 重算周期/相位，仅 Offset 保留 | 使用 `compute_analytical_corridor_metrics` 解析法口径；或 `set_cycle_and_verify` 回读校验后重设 |
| 14 | `_Split` 工况 HCM 6th 无结果 | Synchro 的 HCM 2010/6th 仅支持严格 NEMA 相位 | `report_policy.split_phasing_hcm_override=HCM 2000` |
| 15 | 多显示器下窗口跑到屏幕外 | 停靠用了主屏工作区 | 使用窗口所在显示器工作区；`ensure_visible_on_workarea=true` |
| 16 | 远程桌面断开后批量全部失败 | 断开后无交互桌面，输入注入失效 | 保持会话连接（`tscon` 保持解锁），或改用本地计划任务在登录会话运行 |
| 17 | 以管理员运行的目标软件收不到点击 | UIPI 权限隔离 | 本套件与目标软件以**相同权限级别**运行 |
| 18 | `ModuleNotFoundError: core` | 未在套件根目录运行 / 未设置 PYTHONPATH | `cd` 到套件根目录，或 `set PYTHONPATH=<kit_root>` |

### 5.2 诊断命令速查

```bat
:: 1) 环境与依赖
python -c "import sys,docx,matplotlib,PIL; print(sys.version); print('deps ok')"

:: 2) 全量自检（最先执行）
python tests/test_platform_suite.py

:: 3) 窗口白名单核对（真实枚举，只读不停靠）
python -m core.window_docker --config config/default_platform_config.json --watch 1 --dry-run

:: 4) 清理残留进程
python -c "from adapters.synchro_reference.process_suite import kill_synchro_suite; print(kill_synchro_suite())"

:: 5) 重建归一化缓存
del config\ui_calibration_cache.json
python -m core.auto_calibrator --config config/default_platform_config.json --atlas config/ui_atlas_normalized.json
```

> 崩溃后先看 `projects/<name>/state/run_state.json`：其中 `completed_scenarios` 决定重跑时跳过哪些场景，`failed_steps` 记录了失败原因。

---

## 6. 目录结构与验证清单

### 6.1 文件职责

| 路径 | 职责 | 迁移时是否修改 |
|---|---|---|
| `README.md` | 开箱说明与结构总览 | 否 |
| `docs/AUTOMATION_MIGRATION_GUIDE.md` | 本手册 | 否 |
| `requirements.txt` | 依赖清单 | 视环境 |
| `config/default_platform_config.json` | 平台 + 部署配置 | **是（位置 1）** |
| `config/ui_atlas_normalized.json` | 已验证 UI 图谱（样例） | 参考 |
| `config/ui_calibration_cache.json` | 归一化比例缓存（运行时） | 否 |
| `core/win32_core.py` | DPI v2、键鼠、控件枚举、BM_CLICK、WM_SETTEXT、停靠矩形 | 否 |
| `core/window_docker.py` | 进程白名单 + 类名窗口停靠器（CLI） | 否 |
| `core/browser_helper.py` | `--new-window` 独立浏览器启动 | 否 |
| `core/adaptive_locator.py` | 3 层定位引擎 + 归一化投影 | 否 |
| `core/auto_calibrator.py` | 零人工自校准 | 否 |
| `core/modal_watchdog.py` | 后台模态弹窗看门狗 | 否 |
| `core/process_cleanup.py` | 进程套件清理 | 否 |
| `core/state_machine.py` | 断点续跑检查点 | 否 |
| `core/reporting/chart_factory.py` | 通用图表 | 否 |
| `core/reporting/docx_builder.py` | 通用 Word 报告 | 报告章节可扩展 |
| `adapters/registry.py` | 适配器注册表 | **是（新增一行）** |
| `adapters/synchro_reference/*` | 已验证 Synchro/SimTraffic 实现、报告解析、指标、UTDF | 参考样例 |
| `adapters/new_project_template/*` | 空白模板（4 处迁移点） | **是（位置 2/3/4）** |
| `orchestrator/new_project.py` | 项目脚手架 | 否 |
| `orchestrator/project_runner.py` | 端到端流水线 + 断点续跑 | 报告章节可扩展 |
| `orchestrator/templates/*.json` | 单点 / 干线 / 路网清单模板 | 视项目 |
| `mcp/synchro_mcp_server.py` | stdio JSON-RPC MCP（8 工具） | 否（工具可扩展） |
| `tests/test_platform_suite.py` | 20 项全量离线自检 | **是（新增适配器需补充用例）** |

### 6.2 自检验收标准（20/20 PASS）

| 编号 | 验收项 | 通过标准 |
|---|---|---|
| T01 | 静态纯度 | 零 `pyautogui`、零个人私有绝对路径（扫描 ≥15 模块） |
| T02 | Ctrl+A 护栏 | `send_hotkey(VK_CONTROL, 'A')` 抛 `RuntimeError` |
| T03 | DPI / 停靠数学 | 4 种分辨率 × 5 种停靠模式矩形合法 |
| T04 | 三层定位投影 | 任意窗口几何 + 100%~200% DPI 投影点落在窗口内 |
| T05 | 白名单停靠 | 拒绝 TRAE/浏览器/资源管理器/Word/无进程名伪造窗口 |
| T06 | 浏览器隔离 | 命令含 `--new-window`，`new_window=True` |
| T07 | UTDF 建模 | 单点/干线/2×2 合法，双环切分改 4 行，9 组 SHA-256 互异 |
| T08 | 报告解析 | LVT/HCM6、干线/路网、SimTraffic 排队、BackOfQ 降级链 |
| T09 | 指标计算 | CSPI/PI/PCD/Webster/解析法聚合均可复现 |
| T10 | 看门狗 + 清理 | 守护线程启停正常；套件含 `SynchroHelper.exe` |
| T11 | 断点续跑 | 落盘→恢复→失败记录正确 |
| T12 | 注册表 + 模板 | 6 个适配模块可加载；4 个迁移点可运行 |
| T13 | Synchro 驱动 dry-run | 导入、另存、网络导出、周期回读全部 ok |
| T14 | SimTraffic dry-run | `TRecordMult`/`SaveText` 状态正确；`.hst/.s3d` 清理 |
| T15 | 防坑静态校验 | `PostMessageW BM_CLICK`、`WM_SETTEXT`、350B 阈值存在 |
| T16 | 端到端 dry-run | 3 拓扑均产出 CSV + PNG + DOCX < 4.4 MB |
| T17 | MCP | `initialize` 握手、8 工具、`tools/call` 分发 |
| T18 | 结构 / 配置纯度 | 必需文件齐全，配置无私有绝对路径 |
| T19 | UI 图谱 | 已标定图谱与空白模板结构完整 |
| T20 | 自校准 | dry-run 返回 `dry_run_ok`，兼容别名可用 |

### 6.3 每次改动后的最小回归

```bat
python tests/test_platform_suite.py
```

必须 **20/20 全 PASS** 才允许打包或迁移；任何 FAIL 都视为阻断项，不得跳过。
