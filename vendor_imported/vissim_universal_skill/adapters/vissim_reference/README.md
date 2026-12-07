# VISSIM 适配器（迁移部署骨架）

- 状态：**数据交换层与进程白名单已就绪；UI 图谱等待首次实机探测**。
- 迁移自：`<legacy-root>\Synchro`（Synchro 11 课程设计，已实机验证）。

## 复用能力（无需修改）

`core/` 提供 DPI v2、纯 ctypes 键鼠、进程白名单停靠、3 层定位、后台模态看门狗、进程套件清理、断点续跑、图表与 Word 报告。

## 仍需按 4 处迁移点补齐

| # | 位置 | 当前状态 |
|---|---|---|
| 1 | `config/vissim_platform_config.json` → `main_window_class` / `aux_window_policy` | 白名单 `vissim.exe` 已配置；窗口类名待探测 |
| 2 | `config/vissim_ui_atlas.json` | 占位文件，待标定 |
| 3 | `adapter.py` 的 `launch / import_network / run_simulation / export_output / cleanup` | 骨架已实现，COM 逻辑待按 VISSIM 版本确认 |
| 4 | `adapter.py` 的 `parse_result` + 报告模板 | 占位，待接入 `.rsr/.fzp` 解析 |

## 首次实机标定步骤

```bat
:: 1) 启动 VISSIM 后探测真实窗口类名/进程名（只读，不点击）
python ..\..\scripts\probe_vissim_windows.py

:: 2) 将输出的 class 填入 config/vissim_platform_config.json 的 main_window_class
::    并同步填写 aux_window_policy.target_classes

:: 3) 校验停靠白名单（dry-run 不操作窗口）
python -m core.window_docker --config config/vissim_platform_config.json --watch 2 --dry-run

:: 4) 跑套件基线自检（20 项）
python tests\test_platform_suite.py
```
