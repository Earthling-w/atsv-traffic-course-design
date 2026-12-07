# new_project_template — 新项目适配器模板

这是迁移到任意新软件时的唯一起点。**只改本目录与 `orchestrator/templates/`，不要改 `core/`。**

## 迁移仅需修改的 4 个位置

| 序号 | 修改位置 | 文件 | 说明 |
|---|---|---|---|
| 1 | 目标进程白名单与窗口类名 | `config/default_platform_config.json` → `aux_window_policy` / `main_window_class` | 换成新软件的 exe 名与 Win32 窗口类名，严禁只靠窗口标题 |
| 2 | UI 定位配置 | `config/ui_atlas_blank.json` | 按真实控件填写 `win32_text` / `ocr` + `roi` / `fallback_rx,ry` |
| 3 | 输入/导出脚本 | `adapter.py` 的 `launch` / `import_input` / `run` / `export_output` / `cleanup` | 换成新软件的操作序列（复用 core 的键鼠、`#32770` 注入、看门狗） |
| 4 | 结果解析与报告模板 | `adapter.py` 的 `parse_result` + `orchestrator` 报告章节 | 换成新软件文本报告的正则与章节 |

## 接入注册表

在 `adapters/registry.py` 增加一行：

```python
"my_new_project": {
    "adapter": "adapters.new_project_template.adapter",
},
```

随后 `manifest.json` 中设置 `"adapter": "my_new_project"`，编排器即可零改动运行。
