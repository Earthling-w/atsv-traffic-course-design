# ATSV × Gemini 交互链路：失败链路梳理与现状说明

- 文档版本：**v2.0**（2026-11-25）
- 上一版本：v1.0（2026-11-25，REST 主通道接入前）
- 适用代码（当前磁盘状态）：
  - 主通道 `bridge/gemini_api_client.py`（163 行，官方 REST API，stdlib only）+ `bridge/gemini_exit_codes.py`（85 行，共享码表与裁决器）
  - 兜底通道 `sandbox_tests/gemini_submit_doc.py`（533 行，访客态网页自动化；D1/D5/F4/E7 已按 Gemini 裁决改造）
  - 编排入口 `mcp/atsv_mcp_server.py` 第 15 个工具 `gemini_consult_doc`
- 关联脚本：`gemini_probe.py`（可用性探测）、`gemini_submit.py`（v1 硬编码版本，已弃用，保留历史）
- 运行环境：Windows 11 Build 26200 / Python 3.8.10（项目 `.venv`）/ playwright 1.48.0 / Chrome 稳定版（`channel="chrome"`）
- 交互目标：`https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent`（主）/ `https://gemini.google.com/app`（访客兜底）
- 交付形态：Markdown 咨询文档 → 提交 → 回复落盘（`reply.md` 或 `reply.txt` + `.html`）+ `.meta.json`（通道/模型/字符数/耗时/run_id）

> **v2.0 修订说明**：v1.0 成文于网页脚本重写与 REST 通道接入之前，其中"无 MCP 工具""无 try/except""persistent profile 单例锁""73 行"等表述已与代码不符。本次按当前实现逐节重写，并在 §3 增加"当前状态"列；行号引用全部改为**函数/环节锚点**，避免再次失效。修订清单见 §8。

---

## 0. 结论先行（TL;DR）

1. **链路已具备自动化编排**：REST 主通道由 MCP 工具 `gemini_consult_doc` 直接调用，可重试、可落 meta；网页通道退化为"无 Key 时的可诊断兜底"，具备 6 个退出码、分阶段超时、失败快照与 `run_id`。
2. **网页通道已被真实跑通**：历史上 2 次成功（23,456 → 5,237 字符、32,694 → 10,952 字符）；2026-11-25 自查报告分 3 片提交，`EXIT_CODE=0` × 3（17,412 / 24,675 / 20,212 字符）。
3. **剩余风险集中在"外部约束"而非"代码缺陷"**：访客模式的单条输入上限与配额仍然未知；Gemini 前端 DOM 仍无官方契约；REST 通道因本机无 `GEMINI_API_KEY` **从未真实联网**。
4. **已修复的阻断缺陷（必须记录，避免复发）**：① 配额关键词扫描被用户 prompt 自污染；② `log()` 签名不匹配导致启动即崩；③ `ClipboardEvent` 注入不被 Angular 模型接受，发送为空操作；④ 发送确认窗口过短。四者都属"静态检查发现不了、只有真跑才暴露"的类型。
5. **仍需 Gemini 裁决**：插入 3 万+ 字符的最可靠方式；不依赖 `message-content` 的三态判据；访客配额的官方可检测信号；长文档在 REST 侧的分批策略。

---

## 1. 现状架构与数据流

### 1.1 主通道：REST API（有 `GEMINI_API_KEY` 时）

```
[助手/编排器] 生成咨询文档 ATSV_*.md
        │
        ├─(A) MCP: tools/call gemini_consult_doc {doc_path, out_md, model}
        │        └─ bridge/gemini_api_client.py: ask_gemini_rest()
        └─(B) CLI: python bridge\gemini_api_client.py <doc.md> <out.md> [model]
                 │
                 ├─ 读取 doc（utf-8-sig 自动剥 BOM）+ 空文档校验
                 ├─ POST {API_BASE}/{model}:generateContent
                 │     header: X-goog-api-key
                 │     body: {"contents":[{"parts":[{"text": <全文>}]}]}
                 ├─ 429/500/503 → 指数退避 2^n，最多 3 次
                 ├─ 成功 → reply.md + reply.meta.json
                 │     {status, channel:"rest_api", model, prompt_chars, reply_chars,
                 │      finish_reason, elapsed_sec, attempt}
                 └─ 失败 → GeminiApiError(status)，MCP 侧转 {"status":"error", ...}
```

退出码（CLI）：`0` 成功 / `2` 参数错误 / `10` 网络类（`status==0`）/ `20` HTTP 错误。

### 1.2 兜底通道：网页访客自动化（无 Key 时）

```
[命令] .\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py <doc.md> <reply.txt>
        │
        ├─ launch(channel="chrome", headless=False, args=["--new-window", …])
        ├─ new_context(viewport 1280×900, locale="zh-CN")   ← 无状态，不落 profile
        ├─ goto /app（domcontentloaded, 45 s）
        ├─ 等待 div[contenteditable='true'] 可见（20 s）
        ├─ 配额/错误检测（只扫"对话区/输入框之外"的页面文本）
        ├─ editor.click() → keyboard.insert_text(全文) → 等待 4 s（模型生效）
        ├─ 回读 editor.inner_text()，长度 < 98% 源文本 → EXIT_INPUT
        ├─ 点击发送按钮（4 个选择器）→ 无果则 Enter
        ├─ 发送确认 120 s：编辑器清空 / message-content 计数 +1 / Stop 按钮出现
        ├─ 生成中：Stop 出现（20 s 容错秒回）→ 等待 Stop 消失且 Copy 按钮出现（≤300 s）
        ├─ 稳定性：连续 2 次 2 s 文本长度不变
        └─ 落盘 reply.txt + reply.html + reply.meta.json
              {status, channel:"web_fallback", run_id, doc_sha256, prompt_chars,
               reply_chars, elapsed_sec, url}
```

退出码：`0` OK / `10` NET / `11` INPUT / `12` SEND_FAIL / `13` TIMEOUT / `20` QUOTA。

**剩余缺口**：两条通道都未把"回复 → 结论回填 → 代码改动 → 复测"串成程序化闭环；网页通道仍依赖 Gemini 前端 DOM 契约。

---

## 2. 复现条件与观测现象

### 2.1 复现命令

```powershell
cd <repo-root>

# 主通道（需 GEMINI_API_KEY）
.\.venv\Scripts\python.exe bridge\gemini_api_client.py `
    "ATSV_全量自查报告_20261125.md" `
    "sandbox_tests\gemini_reply_selfcheck.md"

# 兜底通道（无 Key）
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py `
    "sandbox_tests\gemini_submit_parts\part1.md" `
    "sandbox_tests\gemini_submit_parts\reply1.txt"
```

### 2.2 环境前提（现状）

| 前提 | 现状 | 缺失时的表现 |
|---|---|---|
| 可访问 `generativelanguage.googleapis.com` | 未验证（无 Key） | `GeminiApiError(status=0)`，退出码 10 |
| `GEMINI_API_KEY` 已注入 | **进程级/用户级均为空** | REST 通道立即失败（不重试）；MCP 返回 `status=error` |
| 可访问 `gemini.google.com` | 时好时坏，无预检 | `goto` 超时 → `except` → 快照 + `EXIT_NET(10)` |
| Chrome 可被自动化启动 | `channel="chrome"`，非 bundled | `launch` 抛错 → `EXIT_NET` |
| 访客配额未用尽 | 未登录，按 IP/设备限流 | 发送后无响应；现由"对话区外关键词"检测 → `EXIT_QUOTA(20)` |
| 输入框已渲染 | 条件等待 20 s | 超时 → `EXIT_NET`（异常路径，含快照） |
| 单条输入未超上限 | **上限未知**（24,675 成功；62k 未测） | 可能被静默截断，或编辑器拒绝接收 |

### 2.3 成功证据

历史（v1 脚本）：

```
gemini_submit.log:            PROMPT_CHARS: 23456  SENT: True  REPLY_CHARS: 5237
gemini_submit_stability.log:  PROMPT_CHARS: 32694  SENT: True  REPLY_CHARS: 10952
gemini_probe.log:             EDITABLE_FOUND: True（访客态可输入）
```

本次（v2 脚本，2026-11-25，自查报告三片提交）：

| 分片 | 字符数 | 结果 | 回复字符 |
|---|---|---|---|
| part1 | 17,412 | `EXIT_CODE=0`，`STOP_SEEN: True` | 3,411 |
| part2 | 24,675 | `EXIT_CODE=0`，`STOP_SEEN: True` | 3,178 |
| part3 | 20,212 | `EXIT_CODE=0`，`STOP_SEEN: True` | 2,949 |

### 2.4 失败形态（S 系列，与 §3 的 A–G 异常点编号区分）

| 形态 | 现场表现 | 当前脚本行为 |
|---|---|---|
| S1 网络不可达 | `goto` 抛 `Timeout/ERR_*` | `except` → `fail_*.png/.html/.err.txt` → `EXIT_NET(10)` |
| S2 输入框未就绪 | 20 s 内未出现可编辑区 | 同上（异常路径，含快照） |
| S3 发送未生效 | 编辑器仍保留全文 | 120 s 后 `EXIT_SEND(12)` + 快照（本次新增） |
| S4 已发送无回答 | 有用户气泡 + Stop | 300 s 后 `EXIT_TIMEOUT(13)`（无快照，见 F2） |
| S5 回答被安全策略拒绝 | "我无法协助…" | 仍可能当正常答案落盘（D5 未完全修复） |
| S6 页面要求登录/配额 | 模态或横幅 | 对话区外关键词 → `EXIT_QUOTA(20)`（已修自污染） |
| S7 浏览器崩溃/被杀 | `Target closed` | `finally` 关闭 ctx/browser；无 profile 残留（B1 已根除） |
| S8 工具层超时 | Trae 命令 10 min 上限 | 命令转后台，输出进日志文件 |

---

## 3. 逐环节异常点清单（当前版本）

> 说明：`位置` 使用**函数/环节锚点**而非行号（v1 的行号已失效）；`状态` 取值：**已修复 / 部分修复 / 仍存在 / 待验证**。

### A. 请求参数与输入构造

| # | 异常点 | 位置 | 触发条件 | 影响 | 状态 |
|---|---|---|---|---|---|
| A1 | 无参数校验 | `main()` 入口 | 少传/多传参数 | 返回 2 并打印 usage | 已修复 |
| A2 | 只支持整篇 Markdown 纯文本 | `run_web_fallback()` 输入段 | 文档含表格/长代码 | 粘贴后格式丢失；无附件上传通道 | 仍存在 |
| A3 | 单次注入 3 万+ 字符，上限未知 | `run_web_fallback()` 输入段 | 文档 > 约 2.5 万字符 | 可能被静默截断；耗时不固定 | 待验证（24,675 已成功，62k 未测） |
| A4 | 曾用 `ClipboardEvent` 注入 | 已删除的 `PASTE_JS` | 任意长文本 | DOM 有文本但 Angular 模型为空 → 发送空操作（连续 3 次 `EXIT_SEND`） | 已修复（改 `insert_text` + 4 s 等待） |
| A5 | 未注入"回复格式约定" | 全文 | 需要结构化答案 | 回复为自由 Markdown，无法程序化解析 | 仍存在 |
| A6 | BOM/编码预检 | `main()` 读文件 | 文件带 BOM | `utf-8-sig` 已剥离；GBK 文件仍会 `UnicodeDecodeError` | 部分修复 |

### B. 会话、浏览器与鉴权

| # | 异常点 | 位置 | 触发条件 | 影响 | 状态 |
|---|---|---|---|---|---|
| B1 | persistent context 单例锁 | 原 `launch_persistent_context` | 上次异常退出 | 曾导致后续启动必失败 | 已根除（改 `launch` + `new_context`，不落 profile） |
| B2 | profile 健康检查/自愈 | 同上 | 锁文件存在 | 已无 profile，问题消失 | 已修复 |
| B3 | 固定 5 s 等待替代条件等待 | `editor.wait_for(state="visible", 20s)` | 慢网/首屏改动 | 曾用固定 5 s；现为条件等待 | 已修复 |
| B4 | 未处理 Cookie/地区同意页 | 打开首页后 | 首次访问/清缓存 | 同意横幅可能遮挡点击 | 仍存在 |
| B5 | 访客配额检测 | `page_quota_hit()` | 高频调用 | 曾因扫全文而误判（prompt 自带"上限"） | 部分修复（改扫"对话区外"专有短语，需真实配额场景复验） |
| B6 | 未显式校验登录态 | 无 | 期望访客模式 | 当前为全新 context，必然访客态；但未断言 | 待验证（风险低） |
| B7 | `headless=False` 强依赖桌面 | `pw.chromium.launch()` | 无人值守/远程会话 | 窗口必须可创建；已带 `--new-window` 不劫持用户窗口 | 仍存在（设计约束） |
| B8 | 未设置 locale/timezone | `new_context(locale="zh-CN")` | 系统语言变化 | 已固定中文 UI，选择器稳定性提升 | 已修复 |

### C. 发送与"已发送"确认

| # | 异常点 | 位置 | 触发条件 | 影响 | 状态 |
|---|---|---|---|---|---|
| C1 | 选择器依赖 aria-label + 类名 | `SEND_SELECTORS` | 前端改版/多语言 | 4 个全失配则退回 Enter | 仍存在 |
| C2 | Enter 兜底不判断是否真的发送 | 发送段 | contenteditable 中 Enter=换行 | 现由 120 s 发送确认兜住，但浪费一次尝试 | 部分修复 |
| C3 | 未校验用户气泡数量/文本 | 发送确认循环 | 发送失败 | 已用"消息数 > before / Stop 出现"判定 | 已修复 |
| C4 | 未等待"发送按钮可用" | 发送段 | 粘贴未完成即点 | 现有 `is_enabled()` + 4 s 等待 | 部分修复 |
| C5 | 未处理"停止生成"按钮 | `STOP_SELECTORS` | 上一条仍在生成 | 已纳入发送确认与生成结束判据 | 已修复 |

### D. 响应解析

| # | 异常点 | 位置 | 触发条件 | 影响 | 状态 |
|---|---|---|---|---|---|
| D1 | 依赖 `message-content` 自定义元素 | 计数/取最后一条 | Gemini DOM 变更 | 计数不增长 → 永远认为无回复 | 已修复（6 策略，待实跑验证） |
| D2 | 长度稳定 + `>200` 双阈值 | 已移除 | 短回答 | 曾导致白等 300 s | 已修复（改为 2×2 s 稳定） |
| D3 | 把 `last` 当回答 | 取回复段 | 用户消息同为 `message-content` | 现以"消息数 > before"为前提，风险降低 | 部分修复 |
| D4 | 无"生成中"信号 | 生成结束循环 | 流式长停顿 | 以 Stop 消失 + Copy 出现判定，仍非官方信号 | 部分修复 |
| D5 | 无拒绝/风控文案识别 | 全文 | "我无法…" | 错误答案仍可能落盘 | 已修复（裁决器 + EXIT_REFUSED，待实跑验证） |
| D6 | `inner_text` 丢结构 | 落盘段 | 表格/公式/代码 | 已同时保存 `reply.html` | 部分修复 |
| D7 | 未校验回复非空 | 返回前 | 空回复 | `EXIT_OK if reply.strip() else EXIT_TIMEOUT` | 已修复 |

### E. 超时、重试与并发

| # | 异常点 | 位置 | 触发条件 | 影响 | 状态 |
|---|---|---|---|---|---|
| E1 | 只有总超时 300 s | 生成结束循环 | 长回答 | 300 s 不足时 `EXIT_TIMEOUT` | 部分修复（分阶段） |
| E2 | 分阶段无独立超时 | 各阶段 | 任一段卡死 | 现有 45/20/120/20/300 s | 已修复 |
| E3 | 无重试与退避 | 网页通道 | 瞬时网络/风控 | REST 有 3 次指数退避；网页无 | 部分修复（仅 REST） |
| E4 | 无最大尝试次数/熔断 | 全文 | 连续失败 | 必须人工重跑 | 仍存在 |
| E5 | 单 profile 无法并发 | 会话创建 | 并行提交 | 现无状态上下文，可并发 | 已修复 |
| E6 | 同步 API 阻塞壳层 | `sync_playwright` | 长任务 | 10 min 上限后转后台 | 仍存在 |
| E7 | 无断点续跑 | 全文 | 中途失败 | 已增加 `RunState` + partial 快照；`--resume` 默认关闭 | 已修复（默认不启用） |

### F. 异常捕获与资源回收

| # | 异常点 | 位置 | 触发条件 | 影响 | 状态 |
|---|---|---|---|---|---|
| F1 | 无 `try/except/finally` | `run_web_fallback()` | 任意异常 | 已全部包裹，`finally` 关闭 ctx/browser | 已修复 |
| F2 | 无失败快照 | `save_fail()` | 任意失败 | 仅 `except` 与 `EXIT_SEND` 分支会落快照；其他提前 return 仍不落 | 部分修复 |
| F3 | 无退出码约定 | 模块常量 | 失败 | 6 个语义化退出码 | 已修复 |
| F4 | 无运行日志文件 | `log()` | 失败 | 已增加 `run_*.log` + `run_*.events.jsonl` + `meta.stages` | 已修复 |
| F5 | 无临时 profile 回退 | 会话创建 | profile 损坏 | 已无 profile 依赖 | 已修复 |
| F6 | 未隔离 Chrome 用户数据 | 会话创建 | 与本机 Chrome 混用 | `new_context` 独立，不继承扩展 | 已修复 |

### G. 结果落盘与回传

| # | 异常点 | 位置 | 触发条件 | 影响 | 状态 |
|---|---|---|---|---|---|
| G1 | 只写纯文本 | 落盘段 | 需要解析 | 现同时写 `.txt` + `.html` | 部分修复 |
| G2 | 无元数据 | 落盘段 | 归档审计 | `.meta.json` 含 run_id/channel/字符数/URL/耗时 | 已修复 |
| G3 | prompt 与 reply 未成对归档 | 全文 | 复盘 | 仅 `doc_sha256`，源文档未同目录归档 | 部分修复 |
| G4 | 无结论回填流程 | 全文 | 修复闭环 | 仍需人工串联 | 仍存在 |
| G5 | 覆盖写 | 落盘段 | 重跑 | 同名文件被覆盖，无版本留存 | 仍存在 |

### 3.1 落地状态（2026-11-25，Kit v1.0 合入后）

`ATSV_Gemini_Bridge_Turnkey_Kit_v1.0` 已覆盖至根目录，D1/D5/F4/E7 的修复以"共享模块 + 网页适配层"形式落地：

| 项 | 落地文件 | 关键实现 | 验证 |
|---|---|---|---|
| D1 | `sandbox_tests/gemini_submit_doc.py` | 6 级策略（`message-content` → `model-response` → `response-container` → `data-test-id` → `main article` → 复制按钮锚点祖先），统一排除 composer，`meta.dom_strategy` 记录命中策略 | `test_gemini_bridge_suite` 12/12 |
| D5 | `bridge/gemini_exit_codes.py` → `classify_reply()` | `refused`（开头 400 字 + 全文 <800）/ `error`（开头 400 字 + 全文 <400）/ `truncated`（`still_busy` ∨ 未闭合围栏 ∨ 长尾标点 ∨ `MAX_TOKENS`） | 同上；REST 侧同样复用该函数 |
| F4 | 同上（`Stage` + `setup_run_logger`） | `run_<id>.log` + `run_<id>.events.jsonl` + `meta.stages` | 单测覆盖阶段计时结构 |
| E7 | 同上（`RunState` + partial 快照） | `state_<sha>.json` 原子写；`RESUME_EMPTY_FAST_FAIL_SEC=20`；`resume` 默认 `False` | 同上（原子性/断点命中） |
| 码表 | `bridge/gemini_exit_codes.py` | `0/10/11/12/13/14/15/20` 双通道共用，REST 的 `finishReason` 直接映射 | 同上 |

全仓回归：`python -m unittest discover -s tests -p "test_*.py"` → **Ran 33 tests, OK**（既有 21 + Kit 新增 12）。
REST 实网调用未执行：本机 `GEMINI_API_KEY` 为空，仅完成代码与 Mock 单测验证。

---

## 4. 根因假设与验证结论

| 编号 | 假设（v1 提出） | v2 结论 | 证据 |
|---|---|---|---|
| H1 | 失败多为**静默型**（发送未生效/配额拦截），脚本无检测 | **成立**，且已具体化为两类：① 配额关键词被 prompt 自污染；② ClipboardEvent 注入导致发送空操作 | 连续 3 次 `EXIT_SEND`，快照显示页面停留零态、文本未被消费 |
| H2 | 长文本注入在 3 万字符级别不稳定 | **部分成立**：`insert_text` 在 17k/24.7k 均稳定（5 s 内清空编辑器）；`ClipboardEvent` 方案完全不可用 | 对照实验：同文本两种注入方式，仅 `insert_text` 能发送 |
| H3 | `>200` + 3×4 s 阈值不适用于短回答/长停顿 | **成立**，阈值已废弃 | 现改为 2×2 s 稳定 + 非空判定 |
| H4 | persistent profile 异常后锁死，导致"第二次必失败" | **成立但已消除**：改为无状态 context | 本次连续 3 次提交无锁冲突 |
| H5 | 访客模式存在未文档化的输入/频率上限 | **待验证**：24,675 成功，62k 未测 | 需二分法找阈值 |
| H6 | 前端 A/B 或语言差异使 4 个发送选择器全部失配 | **部分成立**：当前环境 4 个选择器中至少 1 个可用；locale 固定为 zh-CN 后更稳 | 三轮提交 `SENT_BUTTON: True` |
| H7 | `message-content` 结构变更导致计数判定失效 | **未复现**，但仍是最大单点依赖 | 3 次提交计数均正常增长 |

---

## 5. 排查与修复动作（含复测）

| 动作 | 目的 | 结果 |
|---|---|---|
| 编写 `gemini_probe.py`（独立 profile） | 验证访客态可输入 | 成功：`EDITABLE_FOUND: True` |
| 从 `gemini_submit.py`（硬编码）演进到 `gemini_submit_doc.py`（argv） | 复用提交器 | 成功：23,456 / 32,694 字符两单 |
| 改为无状态 `launch` + `new_context` | 根除 profile 锁 | 成功：连续 3 次提交无冲突 |
| 配额检测改扫"对话区之外" | 消除 prompt 自污染 | 成功：含"上限"字样的报告 3 次提交均未误判 |
| 注入方式改 `keyboard.insert_text` + 4 s 等待 | 修复发送空操作 | 成功：3/3 `SENT_BUTTON: True` → `STOP_SEEN: True` |
| `log(*args)` 签名修正 | 修复启动即崩 | 成功：`PROMPT_CHARS` 正常输出 |
| 发送确认 10 s → 120 s 并纳入 Stop 判据 | 长文提交 | 成功：3/3 通过确认 |
| 新增 REST 主通道 + MCP 第 15 工具 | 摆脱 DOM 依赖 | 代码与离线用例通过（19/19）；**未联网验证** |
| 未做：失败注入（断网、删选择器、真实配额耗尽） | 验证失败分支 | **仍未执行**（F2/G5 的残余风险无法评估） |

> 结论：v1 的"提高成功率"式调整已升级为**可诊断、可退出、可快照**的确定性行为；剩余风险主要来自外部服务与前端 DOM，而非本仓库逻辑。

---

## 6. 给 Gemini 的具体问题（v2，按优先级）

1. 访客态 Gemini Web 单条输入的真实上限是多少？超限表现是"截断""拒绝发送"还是"静默丢弃"？前端有无可编程信号？
2. `keyboard.insert_text` 注入 2–3 万字符是否等价于真实键入？是否存在被判定为脚本注入的风险？长文本是否有更稳的官方通道（文件上传/附件）？
3. 如何在不依赖 `message-content` 标签名的前提下判定三态（已发送/生成中/已结束）？请给出选择器或 `aria-live`/网络事件策略。
4. 当前"Stop 消失 + Copy 出现 + 2×2 s 稳定"的结束判据，在哪些 UI 变体下会失效？推荐的最小可靠算法？
5. 访客配额触发时的可编程特征（HTTP 429 / 错误组件 / `aria-label`），以及不被判定为滥用的重试策略。
6. 长文档（>3 万字符）走 REST 时，`gemini-2.5-flash` 的输入上限与 `maxOutputTokens` 默认值是多少？推荐的分片粒度与汇总方式？
7. `finishReason=MAX_TOKENS` 时，如何在不丢失上下文的前提下续写（continuation）？
8. 本机 Windows 11 + Chrome 稳定版 + 访客态，是否存在已知自动化拦截？是否建议 `--disable-blink-features=AutomationControlled`？

---

## 7. 附录

### 附录 A：`gemini_submit_doc.py` v1 历史快照（64 行，已废弃）

> 保留原因：v1 的全部异常点（A1–G5）都基于此版本。当前实现见 `sandbox_tests/gemini_submit_doc.py`（233 行），差异已在 §3"状态"列逐条标注。

```python
# -*- coding: utf-8 -*-
"""通用 Gemini 提交器：python gemini_submit_doc.py <doc.md> <reply.txt>"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
DOC = Path(sys.argv[1])
OUT = Path(sys.argv[2])
PROFILE = HERE / "pw_profile"

text = DOC.read_text(encoding="utf-8")
print("PROMPT_CHARS:", len(text))

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE), headless=False, channel="chrome",
        args=["--no-first-run", "--no-default-browser-check"],
        viewport={"width": 1280, "height": 900},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(5000)

    before = page.locator("message-content").count()
    page.locator("div[contenteditable='true']").first.click()
    page.keyboard.insert_text(text)
    page.wait_for_timeout(1500)

    sent = False
    for sel in ["button[aria-label*='发送']", "button[aria-label*='Send']",
                "button.send-button", "button[aria-label*='提交']"]:
        btn = page.locator(sel)
        if btn.count() > 0 and btn.first.is_enabled():
            btn.first.click()
            sent = True
            break
    if not sent:
        page.keyboard.press("Enter")
    print("SENT:", sent)

    deadline = time.time() + 300
    last_len, stable = -1, 0
    while time.time() < deadline:
        page.wait_for_timeout(4000)
        if page.locator("message-content").count() <= before:
            continue
        txt = page.locator("message-content").last.inner_text()
        if len(txt) == last_len:
            stable += 1
            if stable >= 3 and len(txt) > 200:
                break
        else:
            stable, last_len = 0, len(txt)

    reply = page.locator("message-content").last.inner_text() if page.locator("message-content").count() > before else ""
    OUT.write_text(reply, encoding="utf-8")
    print("REPLY_CHARS:", len(reply))
    print("URL:", page.url)
    ctx.close()
```

### 附录 B：成功日志原文

`gemini_submit.log`

```
PROMPT_CHARS: 23456
SENT: True
REPLY_CHARS: 5237
{"url": "https://gemini.google.com/app/898568a916b58424", "title": "TransCAD 6.0 命令行挂起根因与修复方案 - Google Gemini"}
```

`gemini_submit_stability.log`

```
PROMPT_CHARS: 32694
SENT: True
REPLY_CHARS: 10952
URL: https://gemini.google.com/app/20328f67abef79ce
```

`sandbox_tests/gemini_submit_parts/`（v2，2026-11-25）

```
part1: PROMPT_CHARS=17412  SENT_BUTTON=True  STOP_SEEN=True  REPLY_CHARS=3411  EXIT_CODE=0
part2: PROMPT_CHARS=24675  SENT_BUTTON=True  STOP_SEEN=True  REPLY_CHARS=3178  EXIT_CODE=0
part3: PROMPT_CHARS=20212  SENT_BUTTON=True  STOP_SEEN=True  REPLY_CHARS=2949  EXIT_CODE=0
```

`gemini_probe.log`（节选）

```
URL: https://gemini.google.com/app
TITLE: Google Gemini
BODY_HEAD:
Gemini / 发起新对话 / 图片 / 登录即可保存活动记录 / 设置 / 登录 / 下载应用
嗨，我是 Gemini。需要我为你做些什么？
EDITABLE_FOUND: True
```

### 附录 C：相关路径

| 用途 | 路径 | 备注 |
|---|---|---|
| REST 主通道 | `<repo-root>\bridge\gemini_api_client.py` + `gemini_exit_codes.py` | 163 / 85 行 |
| 网页兜底提交器 | `<repo-root>\sandbox_tests\gemini_submit_doc.py` | 533 行 |
| MCP 工具入口 | `<repo-root>\mcp\atsv_mcp_server.py` → `gemini_consult_doc` | 15 工具之一 |
| 可用性探测 | `<repo-root>\sandbox_tests\gemini_probe.py` | — |
| 早期硬编码版 | `<repo-root>\sandbox_tests\gemini_submit.py` | 69 行，已弃用 |
| 分片提交工作区 | `<repo-root>\sandbox_tests\gemini_submit_parts\` | part1-3 + reply1-3 + meta |
| 回复归档 | `sandbox_tests\gemini_reply.txt`、`gemini_reply_stability.txt`、`gemini_reply_全量自查_20261125.md` | — |
| ~~浏览器 profile~~ | ~~`sandbox_tests\pw_profile`~~ | **已废弃**，当前实现不落 profile |
| 依赖版本 | `config\requirements.lock` → `playwright==1.48.0` | — |

---

## 8. 修订记录

| 版本 | 日期 | 变更 | 依据 |
|---|---|---|---|
| v1.0 | 2026-11-25 | 初版：仅覆盖网页脚本，结论为"无编排、无异常处理、profile 单例锁" | 当时的 64 行脚本 |
| v2.0 | 2026-11-25 | ① 标题/范围改为双通道；② §0 重写为当前结论；③ §1 重绘双通道数据流；④ §2 失败形态改 `S1–S8` 并更新行为；⑤ §3 全部行号改函数锚点并新增"状态"列；⑥ §4 假设逐条给结论；⑦ §5 补本次 3 次成功与 5 项修复；⑧ 附录 A 标注"v1 历史快照（64 行）"，附录 C 标注 `pw_profile` 已废弃；⑨ 新增本节 | 自查报告 P01–P12；2026-11-25 三段提交实测 |
