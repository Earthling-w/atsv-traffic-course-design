# 通用桌面自动化套件（Universal Desktop Automation Kit）

面向 Windows 商业桌面软件的**无人值守 UI 自动化底座**：把“已验证跑通的 Synchro 11 / SimTraffic 11 实现”抽象成
**通用底座 `core/` + 软件适配层 `adapters/`** 两层架构，迁移到 VISSIM、TransCAD、ArcMap 或任意新项目时，
只需改 4 个位置，底座零改动。

- 纯标准库 `ctypes` 键鼠与窗口控制，**零第三方全局键鼠钩子依赖**
- Per-Monitor DPI v2 适配，任意分辨率 / 100%~200% 缩放自适应
- 进程名白名单窗口停靠器，**绝不误操作 TRAE / 浏览器 / 资源管理器 / Word**
- 浏览器强制 `--new-window` 独立新窗口
- 3 层自适应定位：Win32 子控件树 → 动态窗口相对区域 3× OCR → 归一化比例缓存
- 异步 `PostMessageW(BM_CLICK)` 防模态死锁、`#32770` 文件弹窗 `WM_SETTEXT` 路径直写
- 后台模态弹窗看门狗、进程套件清理、断点续跑状态机
- 内置 stdio JSON-RPC 2.0 MCP 服务器（8 个工具，零第三方 MCP SDK）

完整设计、配置字段、排障与验收清单见 [docs/AUTOMATION_MIGRATION_GUIDE.md](docs/AUTOMATION_MIGRATION_GUIDE.md)。

---

## 目录结构

```
universal_desktop_automation_kit/
├── README.md
├── requirements.txt
├── config/
│   ├── default_platform_config.json   # 平台配置（窗口策略/白名单/超时/浏览器隔离）
│   ├── ui_atlas_normalized.json       # 已验证 UI 图谱（参考样例）
│   └── ui_calibration_cache.json      # 归一化比例缓存（运行时生成）
├── core/                              # 通用底座：与具体软件无关
│   ├── win32_core.py                  # DPI v2 / 键鼠 / 控件 / BM_CLICK / WM_SETTEXT
│   ├── window_docker.py               # 进程白名单窗口停靠器
│   ├── browser_helper.py              # --new-window 独立浏览器启动器
│   ├── adaptive_locator.py            # 3 层自适应定位引擎
│   ├── auto_calibrator.py             # 零人工自校准器
│   ├── modal_watchdog.py              # 后台模态弹窗看门狗
│   ├── process_cleanup.py             # 进程套件清理器
│   ├── state_machine.py               # 断点续跑状态机
│   └── reporting/                     # 通用图表 + Word 报告构建
├── adapters/
│   ├── registry.py                    # 适配器注册表（编排器唯一依赖）
│   ├── synchro_reference/             # 已实机验证的 Synchro 11 / SimTraffic 11 参考实现
│   └── new_project_template/          # 新项目空白模板（4 处修改点）
├── orchestrator/
│   ├── new_project.py                 # 项目脚手架
│   ├── project_runner.py              # 端到端流水线（断点续跑）
│   └── templates/                     # 单点 / 干线 / 路网 清单模板
├── mcp/synchro_mcp_server.py          # stdio JSON-RPC MCP 服务器
└── tests/test_platform_suite.py       # 20 项全量离线自检
```

## 开箱三步

```bat
:: 1. 安装依赖（可离线 wheel）
python -m pip install -r requirements.txt

:: 2. 按本机路径自动校准（无需人工输入间隔）；tesseract 可选
python -m core.auto_calibrator --config config/default_platform_config.json ^
    --atlas config/ui_atlas_normalized.json

:: 3. 运行全量离线自检（不启动任何真实软件）
python tests/test_platform_suite.py
```

自定义软件环境后，用 `python -m core.window_docker --config config/default_platform_config.json --watch 3`
验证窗口白名单与停靠是否正确。

## 迁移到新项目 / 新软件（约 15 分钟）

| # | 修改位置 | 内容 |
|---|---|---|
| 1 | `config` → `aux_window_policy` / `main_window_class` | 目标 exe 白名单、Win32 窗口类名 |
| 2 | `config/ui_atlas_*.json` | 控件文本提示、OCR 关键词 + ROI、归一化比例兜底 |
| 3 | `adapters/<你的适配器>/adapter.py` | launch / import_input / run / export_output / cleanup |
| 4 | 同上 `parse_result` + orchestrator 报告章节 | 结果解析正则与报告模板 |

在 `adapters/registry.py` 注册后，编排器与 MCP 无需改动即可运行。
详见 `adapters/new_project_template/README.md`。

## 安全边界

- 窗口操作**只认进程白名单 + 精确窗口类名**，标题关键词仅作辅助，永不单独放行；
- `Ctrl+A` 全局拦截（避免触发另存为模态阻塞后续点击）；
- 所有真实操作均需显式 `dry_run=False`，自检与演练默认 dry-run；
- 文件对话框（`#32770`）路径通过 `WM_SETTEXT` 直写，绕开输入法/键盘布局差异。
