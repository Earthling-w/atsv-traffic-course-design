# ATSV × Gemini 双通道架构与 D1/D5/F4/E7 生产规范

## 1. 双通道优先策略

1. **P0 官方 Gemini REST API 主通道（`bridge/gemini_api_client.py`）**：
   - 当环境变量 `GEMINI_API_KEY` 存在且未传 `--force-web` 时自动启用；
   - 纯 Python 3.8 标准库 `urllib.request` 直调 `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`；
   - 原生读取 `candidates[0].finishReason`（`SAFETY` → `14`、`MAX_TOKENS` → `suspect_truncated=true`），原生返回完整 Markdown 表格与代码块，零桌面干扰、零 DOM 改版风险。
2. **P1 修正版 D1/D5/F4/E7 网页兜底通道（`sandbox_tests/gemini_submit_doc.py`）**：
   - 无 `GEMINI_API_KEY` 或显式 `--force-web` 时启用；
   - **D1 修正**：所有选择器排除含 `[contenteditable='true']` / `textarea` 的容器，并用“回复底部复制按钮祖先容器”替代易误取输入区的 `main > *:last-child`；
   - **D5 修正**：`REFUSAL_PATTERNS` 限制 `t[:400]` 且 `len(t) < 800`；`ERROR_PATTERNS` 补齐 `len(t) < 400` 门禁防止技术回答正文误判；`truncated` 采用三信号联合（超时仍 busy / 代码围栏未闭合 / 长文结尾断句标点）；**取消拒绝后自动加前缀重提**（仅报告快照与 `EXIT_REFUSED=14`）；
   - **F4**：同步写人类可读 `run_<id>.log` 与机器可读 `run_<id>.events.jsonl`；
   - **E7 修正**：访客无状态 `new_context()` 默认 `resume=False`（仅配合 `--storage-state` 启用 `--resume`）；`wait_existing_answer()` 补齐 **20 s 空页面快速失败**；生成期 partial 采样频率调优为 **12 s 且 delta >= 500 字符**。

## 2. REST 与 Web 统一退出码表

| 退出码 | 常量名 | 网页兜底含义 | REST API 含义 |
| :--- | :--- | :--- | :--- |
| `0` | `EXIT_OK` | 成功落盘回复与 `meta.json` | HTTP 200 且回复非空 |
| `10` | `EXIT_NET` | `goto` 超时 / 网络断开 / 致命异常 | 网络异常 / HTTP 5xx |
| `11` | `EXIT_INPUT` | 文件缺失 / 注入后回读截断 (`< 98%`) | 文件缺失 / HTTP 400 |
| `12` | `EXIT_SEND_OR_AUTH` | 发送按钮点击后 120 s 未确认清空 | HTTP 401 / 403 鉴权失败 |
| `13` | `EXIT_TIMEOUT_OR_EMPTY` | 生成超时或回复为空 | 请求超时或空候选回复 |
| `14` | `EXIT_REFUSED` | 命中拒答短语（`< 800` 字） | `finishReason == "SAFETY"` |
| `15` | `EXIT_ERROR_REPLY` | 命中系统错误横幅（`< 400` 字） | 响应结构异常 |
| `20` | `EXIT_QUOTA` | 页面命中配额/登录限制横幅 | HTTP 429 限流/配额耗尽 |

## 3. 一行调用命令

```powershell
# 自动路由（有 GEMINI_API_KEY 走 P0 REST，否则走 P1 修正版 Web）
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py "ATSV_咨询文档.md" "sandbox_tests\reply.md"

# 强制走 P0 REST 指定模型
$env:GEMINI_API_KEY="your_key_here"
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py "ATSV_咨询文档.md" "sandbox_tests\reply.md" --channel rest --model gemini-2.5-flash

# 仅在传入已登录 storage_state 时开启断点续跑
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py "ATSV_咨询文档.md" "sandbox_tests\reply.md" --channel web --storage-state "sandbox_tests\auth_state.json" --resume
```
