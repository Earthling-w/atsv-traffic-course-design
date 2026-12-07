# ATSV × Gemini 双通道交互链路成品套件 (v1.0 Turnkey Kit)

本套件专为 `<repo-root>\` 打造，完整落地 **P0 官方 Gemini REST API 主通道** 与 **P1 修正版 D1/D5/F4/E7 网页兜底通道**，统一双通道退出码与结构化日志，并严格兼容本机 **Python 3.8.10**（零新增第三方依赖）。

## 30 秒一键落地步骤

1. 将本压缩包解压覆盖至 `<repo-root>\`（仅新增/更新 `bridge/`、`sandbox_tests/gemini_submit_doc.py`、`orchestrator/`、`tests/` 及根目录文档，不触碰历史 `Synchro`/`VISSIM`/`file` 目录）。
2. 在 Trae 中打开 `<repo-root>\`，全文复制 `01_TRAE_ONE_SHOT_GEMINI_PROMPT.md` 发送给 Trae。
3. Trae 将一次性自动完成环境检查、离线单测（12/12 + 既有 ATSV 套件合并回归）、可选 REST 通道连通验证与验收汇报。

## 套件文件清单

| 文件路径 | 作用 |
| :--- | :--- |
| `01_TRAE_ONE_SHOT_GEMINI_PROMPT.md` | 发给 Trae 的一镜到底无人值守总提示词（自动排错不停机） |
| `02_GEMINI_BRIDGE_ARCHITECTURE_AND_SOP.md` | 双通道架构、统一退出码表（0/10/11/12/13/14/15/20）、D1/D5/F4/E7 修正说明 |
| `apply_gemini_kit.ps1` | Windows PowerShell 一键校验与测试脚本 |
| `bridge/gemini_exit_codes.py` | 统一退出码常量 + D5 回复裁决器（含 `<400` 报错门禁与三信号截断检测） |
| `bridge/gemini_api_client.py` | P0 零依赖 Python 3.8 官方 Gemini REST 客户端（支持 `finishReason` 映射与指数退避） |
| `sandbox_tests/gemini_submit_doc.py` | 双通道统一入口（优先 REST，无 Key 自动回退修正版 D1/D5/F4/E7 网页兜底） |
| `orchestrator/patch_mcp_add_gemini.py` | 幂等核验与生成 Gemini 咨询 MCP 工具接入报告 |
| `tests/test_gemini_bridge_suite.py` | 12 个全量离线回归单元测试（零网络、零浏览器启动） |
