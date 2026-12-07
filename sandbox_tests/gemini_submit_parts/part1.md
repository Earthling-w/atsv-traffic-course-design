> 说明：这是一份自查报告的**第 1/3 片**（原文部分）。请只评审本片，用中文回复，逐条指出错误/逻辑漏洞/表述不清，并给出修改建议。\n\n# ATSV 全量自查报告（Gemini 纠错与优化用）

- 报告版本：v1.0（2026-11-25）
- 自查对象：`ATSV_Gemini交互链路_失败链路梳理_20261125.md`、`bridge/gemini_api_client.py`、`sandbox_tests/gemini_submit_doc.py`、`mcp/atsv_mcp_server.py`、`tests/` 两套用例的 Gemini 相关改动、`ATSV_无人值守修复与压测验收报告_20261125.md`
- 自查目的：在把上述内容提交 Gemini 之前，先把内部错误、逻辑漏洞、表述不清、格式不规范、内容不完整之处全部显式暴露，避免把"已过期的结论"当成事实继续推导
- 提交对象：Gemini（接受方需按第 3 部分的"待裁决"列给出逐条结论）
- 文档结构（三部分，缺一不可）：
  1. **第一部分 完整原始内容**：被审文件的原文全文（未做任何删改）
  2. **第二部分 问题标记**：编号 `P01…P42`、精确到文件与行号、附原文片段、标严重度
  3. **第三部分 问题说明**：逐条说明现状、影响、证据、修复建议、需 Gemini 裁决点

---

## 0. 自查说明

### 0.1 范围与规模

| # | 被审对象 | 类型 | 行数 | 字符数 | 说明 |
|---|---|---|---|---|---|
| 1 | `ATSV_Gemini交互链路_失败链路梳理_20261125.md` | Markdown 诊断文档 | 355 | 14,299 | 上一轮交付的"失败链路全量说明" |
| 2 | `bridge/gemini_api_client.py` | Python 3.8 | 127 | 5,120 | Gemini REST 主通道客户端 |
| 3 | `sandbox_tests/gemini_submit_doc.py` | Python 3.8 | 243 | 8,969 | 网页兜底提交器（自查中已修 1 处阻断缺陷） |
| 4 | `mcp/atsv_mcp_server.py` | Python 3.8 | 107 | 7,824 | MCP stdio 服务（15 工具，含 `gemini_consult_doc`） |
| 5 | `tests/test_atsv_v2_production_suite.py` / `tests/test_atsv_offline_suite.py` | Python 3.8 | 8,286 / 5,7xx | — | 仅摘录 Gemini 相关用例（test_06、test_09、offline test_08） |
| 6 | `ATSV_无人值守修复与压测验收报告_20261125.md` | Markdown 验收报告 | 42 | 3,295 | 数据已部分过期 |

### 0.2 方法与判定标准

- 静态审查：逐行阅读 + 符号引用交叉核对（函数定义 / 调用点 / schema 一致性）。
- 动态核对：`python -m unittest discover -s tests`（实测 `Ran 19 tests ... OK`）、`ast.parse` 语法校验、文件行数/字符数实测。
- 事实核对：以**当前磁盘文件**为准，逐条比对诊断文档中声称的行数、结构、行为。
- 严重度定义：

| 等级 | 含义 |
|---|---|
| **P0 阻断** | 直接导致目标动作无法完成（如本次提交必然失败） |
| **P1 高** | 结论错误 / 数据失真 / 关键路径缺陷，会误导后续决策 |
| **P2 中** | 逻辑漏洞、可观测性缺失、覆盖率不足，特定条件下出错 |
| **P3 低** | 表述、风格、健壮性、可维护性问题 |
| 类型标签 | 事实错误 / 逻辑漏洞 / 表述不清 / 格式不规范 / 内容不完整 / 未验证 |

### 0.3 结论摘要

- 共识别 **42 项** 问题：**P0 × 1、P1 × 11、P2 × 16、P3 × 14**。
- 其中 **2 项已在本报告落盘前修复**（P24、P25，均属"提交必然失败"级别），修复后 `ast.parse` 通过、离线套件仍为 `19 tests OK`。
- **最严重的系统性问题是"文档落后于实现"**：诊断文档（§0/§1/§3）仍把系统描述为"无 MCP 节点、无 try/except、无退出码、persistent profile 单例锁"，而当前实现已全部改写；若不修正，Gemini 会基于错误前提给建议。
- **第二严重的是"未验证却已宣告"**：REST 通道从未真实联网调用（无 `GEMINI_API_KEY`），重写后的网页脚本也从未做过真实端到端提交；相关"已修复/F4 已解决"的表述缺乏证据。
- 第三是**验收报告数字过期**：`10/10 OK` 实为 `19/19`，`14 工具` 实为 `15`，且完全未提 Gemini 通道。

### 0.4 本报告落盘前对代码的唯一改动（如实披露）

| 位置 | 改动前 | 改动后 | 原因 |
|---|---|---|---|
| `gemini_submit_doc.py` L31-33 | `QUOTA_KEYWORDS = ("达到上限", "上限", "请登录", "Sign in", "出现错误", "Something went wrong", "稍后再试")` | 移除泛词 `上限`、`Sign in`，保留/新增 `已达到上限 / 达到上限 / 用量上限 / quota exceeded / limit reached / 出现错误 / Something went wrong / 稍后再试` | 原词表会命中**用户 prompt 正文**（本报告本身含"上限"）与访客页常驻登录入口 |
| `gemini_submit_doc.py` L54-71 | `body = page.inner_text("body")[:4000]` | 克隆 `document.body` 后移除 `message-content`、`[contenteditable]`、`textarea` 再取 `innerText` | 用户消息本身渲染在 body 内，直接扫描必然自污染（P24） |
| `gemini_submit_doc.py` L9 | "配额/登录/错误关键词检测" | "配额/错误关键词检测（仅扫对话区之外…）" | 与实现同步，避免注释再次失真 |

> 除上述 3 处，未改动任何被审文件；其余问题一律保留原状，交由 Gemini 裁决。

---

## 第一部分　完整原始内容

> 说明：以下均为磁盘文件的**逐字原文**（仅去掉行尾空格），未做任何改写或摘编。原文中的行号不再标注，定位行号见第二部分。

### 1.1 `ATSV_Gemini交互链路_失败链路梳理_20261125.md`（355 行，全文）

````markdown
# ATSV × Gemini 网页交互链路：失败链路梳理与异常点全量说明

- 文档版本：v1.0（2026-11-25）
- 适用代码：`<repo-root>\sandbox_tests\gemini_submit_doc.py`（当前唯一在用的提交器）
- 关联脚本：`gemini_probe.py`（可用性探测）、`gemini_submit.py`（早期硬编码版本，已弃用）
- 运行环境：Windows 11 Build 26200 / Python 3.8.10（项目 `.venv`）/ playwright 1.48.0 / Chrome 稳定版（`channel="chrome"`，非 Playwright 自带 Chromium）
- 交互目标：`https://gemini.google.com/app`（**访客模式，未登录**）
- 交付形态：将 `*.md` 咨询文档全文粘贴进 Gemini 输入框，等待回答稳定后把纯文本回复落盘为 `*.txt`，再由人工/助手回贴到工作区继续修复

---

## 0. 结论先行（TL;DR）

1. **"链路"当前并不存在自动化编排**：v2.0 的 `orchestrator/`、`mcp/` 中没有任何 Gemini 节点/工具（全仓检索 `gemini` 仅命中 `sandbox_tests/`、requirements 与历史文档）。所谓"流程"实为：助手写 Markdown → 人工触发脚本 → 浏览器粘贴 → 人工读取回复 → 人工回贴。任一环节失败都表现为"整轮中断"，且没有机器可读的失败原因。
2. **脚本本身"能跑通"但有 2 次成功记录、0 份失败日志**：`gemini_submit.log`（23,456 字符 → 回复 5,237 字符）与 `gemini_submit_stability.log`（32,694 字符 → 回复 10,952 字符）均显示 `SENT: True` 且成功落盘。这说明失败并不发生在"常年不可用"，而是**特定条件下静默失败**：脚本没有 `try/except`、没有退出码、没有分阶段日志，失败时只能看到 PowerShell 的 `exit code -1` 或 10 分钟工具超时。
3. **高风险根因集中在 6 处**：① 参数/输入（无校验、纯文本粘贴 3 万字、无附件通道）；② 会话（持久化 profile 单例锁、访客配额、同意页）；③ 发送确认（选择器脆弱 + Enter 兜底可能只换行，且不校验用户消息是否真的入列）；④ 响应解析（以 `message-content` 计数与长度稳定性判定，短回答/流式同一节点会误判）；⑤ 超时与重试（全局 300 s 轮询 + 无重试/无退避/无分段超时）；⑥ 异常与资源回收（无 `finally`，崩溃即残留浏览器与 profile 锁，污染下一次运行）。
4. **建议由 Gemini 重点裁决的问题**：访客模式下 3 万字符长文本的输入上限与截断判定；`div[contenteditable='true']` + `keyboard.insert_text` 与剪贴板粘贴在长文本下的可靠性差异；如何用 DOM 信号可靠判定"已发送/生成中/已结束"；persistent context 锁冲突的正确恢复策略；以及是否应改为官方 API（API Key）替代网页自动化。

---

## 1. 现状架构与数据流

```
[助手] 生成咨询文档  ATSV_*.md（含代码、日志、提问）
        │
        ▼
[命令] .\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py <doc.md> <reply.txt>
        │
        ├─ 启动 Chrome（persistent context: sandbox_tests/pw_profile，headless=False）
        ├─ goto https://gemini.google.com/app（domcontentloaded，timeout=60s）+ 固定等待 5s
        ├─ 记录 message-content 数量 before
        ├─ 点击第一个 div[contenteditable='true'] → keyboard.insert_text(全文)
        ├─ 依次尝试 4 个发送按钮选择器；全失败则 keyboard.press("Enter")
        ├─ 轮询 300s：每 4s 读最后一条 message-content 的 inner_text
        │    条件：数量 > before 且 连续 3 次长度不变 且 长度 > 200 → 认为完成
        └─ 写 reply.txt（纯文本，无元数据）→ 关闭 context
        │
        ▼
[人工/助手] 读取 reply.txt → 手工摘录进咨询文档第 N 章 → 再改代码
```

**关键缺口**：文档生成、提交、回复解析、结论回贴、修复验证这 5 段之间**没有任何程序化接口**；脚本不产出 run_id、耗时、阶段状态、失败分类，也不把回复转成结构化 JSON。

---

## 2. 复现条件与观测现象

### 2.1 复现命令

```powershell
cd <repo-root>
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py `
    "ATSV_无人值守环境稳定性_技术问题咨询_20261125.md" `
    "sandbox_tests\gemini_reply_stability.txt"
```

### 2.2 环境前提（缺一不可）

| 前提 | 现状 | 缺失时的表现 |
|---|---|---|
| 可访问 `gemini.google.com`（境外网络/代理） | 时好时坏，无探测与预检 | `goto` 报 `net::ERR_*` 或 `Timeout 60000ms exceeded`，整段脚本异常退出，**无日志落盘** |
| `sandbox_tests/pw_profile` 未被占用 | 单例 profile；上次崩溃可能残留锁 | `Target page, context or browser has been closed` / profile 被锁；重新运行仍失败 |
| Chrome 可被自动化启动 | `channel="chrome"`，非 bundled | 若 Chrome 升级/策略禁止自动化，`launch_persistent_context` 直接抛错 |
| 访客配额未用尽 | 未登录，按 IP/设备限流 | 页面出现"已达到上限/请登录"，但脚本仍会点输入框、粘贴、点发送，**表现为长时间无回复而非报错** |
| 输入框已渲染 | 只等 5 s 固定延迟 | 慢网/首屏改动 → `div[contenteditable='true']` 未出现，`locator.click()` 30 s 超时后抛出 |

### 2.3 已归档的成功证据（用于划清"不是完全不可用"）

`sandbox_tests/gemini_submit.log`：

```
PROMPT_CHARS: 23456
SENT: True
REPLY_CHARS: 5237
{"url": "https://gemini.google.com/app/898568a916b58424", "title": "TransCAD 6.0 命令行挂起根因与修复方案 - Google Gemini"}
```

`sandbox_tests/gemini_submit_stability.log`：

```
PROMPT_CHARS: 32694
SENT: True
REPLY_CHARS: 10952
URL: https://gemini.google.com/app/20328f67abef79ce
```

`sandbox_tests/gemini_probe.log` 证明访客模式可输入（`EDITABLE_FOUND: True`），但页面同时出现"登录/登录即可保存活动记录"等元素，说明会话处于**未登录**状态。

### 2.4 失败时的可观测形态（按现场经验归纳）

| 形态 | 现场表现 | 当前脚本行为 |
|---|---|---|
| F1 网络不可达 | `goto` 抛 `Timeout/ERR_CONNECTION` | 无 `try`，Python 栈回溯 → 壳层 `exit code -1`，**无 reply.txt** |
| F2 输入框未就绪 | 点击 30 s 超时 | 同上，且 Chrome 窗口留在桌面 |
| F3 发送未生效 | 输入框仍保留全文，页面无新气泡 | `SENT: False` 后按 Enter；Enter 在 contenteditable 中可能只换行 → 死等到 300 s |
| F4 已发送但无回答 | 出现用户气泡 + "正在生成" | 数量 > before 后进入长度稳定性判定；若回答 < 200 字符则**永不满足**，白等 300 s |
| F5 回答被安全策略拒绝 | 回复为"我无法协助…" | 判定"稳定且 > 200"→ 当成正常答案落盘，**无拒绝检测** |
| F6 页面要求登录/配额 | 模态或横幅 | 脚本无检测，继续操作 → 静默失败 |
| F7 浏览器崩溃/被杀 | `Target closed` | `ctx.close()` 未执行，profile 残留 `SingletonLock`，下一次启动失败 |
| F8 工具层超时 | Trae 命令 10 min 上限 | 命令被转后台，输出只进日志文件；人工若不查日志会误判"没反应" |

---

## 3. 逐环节异常点清单

> 说明：`行号` 对应 `gemini_submit_doc.py`（73 行，全文见附录 A）。

### A. 请求参数与输入构造

| # | 异常点 | 代码位置 | 触发条件 | 影响 | 备注/判定 |
|---|---|---|---|---|---|
| A1 | 无参数校验 | L12–L13 `Path(sys.argv[1])` | 少传/多传参数 | `IndexError`，无提示 | 应校验 `len(argv)==3` 且文件存在 |
| A2 | 只支持"整篇 Markdown 纯文本" | L16 `read_text` + L31 `insert_text` | 文档含表格/长代码块 | 粘贴后格式丢失、代码缩进可能被 contenteditable 合并 | 无附件上传路径（Gemini 支持文件上传，未使用） |
| A3 | 单次粘贴 3 万+ 字符 | L31 | 文档 > 约 2–3 万字符 | 可能触发输入上限被**静默截断**；也可能 `insert_text` 耗时数十秒 | 实测 32,694 字符曾成功，但上限未知；缺"粘贴后回读长度校验" |
| A4 | 未使用剪贴板/未分批 | L31 | 长文本 + 中文 + 代码 | 逐字符输入事件丢失、输入法干扰 | 建议 `navigator.clipboard` + `Control+V` 或分段发送 |
| A5 | 未注入"回复格式约定" | 全文 | 需要结构化答案 | 回复是自由 Markdown，后续解析只能人工 | 可在文首追加"请以 JSON/固定小节输出" |
| A6 | 无 prompt 长度/编码预检 | L16–L17 | 文件为 UTF-8 BOM / GBK | 首字符 `\ufeff` 进入输入框；编码错则乱码 | 现有 `*.log` 可见 BOM 痕迹 |

### B. 会话、浏览器与鉴权

| # | 异常点 | 代码位置 | 触发条件 | 影响 |
|---|---|---|---|---|
| B1 | persistent context 单例 | L20–L24 | 上次异常退出/Chrome 未关 | profile 锁冲突，后续每次启动都失败 |
| B2 | 无 profile 健康检查与自愈 | 同上 | 锁文件存在 | 无"检测锁→换临时 profile/清理"分支 |
| B3 | 固定 5 s 等待替代条件等待 | L27 | 慢网/首屏 AB 实验 | 输入框未渲染即点击 |
| B4 | 未处理 Cookie/地区同意页 | L26 | 首次或清 profile 后 | 同意横幅遮挡 → 点击落到遮罩上 |
| B5 | 访客配额无检测 | 无 | 高频调用 | 页面提示达到上限，脚本仍继续 → 静默失败 |
| B6 | 未校验登录态 | 无 | 期望访客模式 | 若 profile 曾写入账号，行为不确定；未记录登录态 |
| B7 | `headless=False` 强依赖桌面 | L21 | 无人值守/远程会话 | 窗口必须可创建；且会出现在用户桌面（治理规则只允许白名单进程被移动，浏览器不应被脚本挪动） |
| B8 | 未设置 locale/timezone | L20 | 系统语言变化 | 发送按钮 `aria-label` 变为英文（有兜底）或其它语言（无兜底） |

### C. 发送与"已发送"确认

| # | 异常点 | 代码位置 | 触发条件 | 影响 |
|---|---|---|---|---|
| C1 | 选择器依赖中文/英文 aria-label + 类名 | L35–L36 | 前端改版/多语言 | 四个都失配 → 走 Enter 兜底 |
| C2 | Enter 兜底不判断是否真的发送 | L43–L44 | contenteditable 中 Enter=换行 | `SENT: False` 但脚本继续等待，白等 300 s |
| C3 | 未校验用户气泡数量/文本 | L29、L50 | 发送失败 | 仅以 `count <= before` 判断"还没回答"，无法区分"没发出去" |
| C4 | 未等待"发送按钮可用"（空文本时禁用） | L38 | 粘贴尚未完成就点 | 点击无效 |
| C5 | 未处理"停止生成"按钮 | 无 | 上一条仍在生成 | 新消息排队/被拒；无检测 |

### D. 响应解析

| # | 异常点 | 代码位置 | 触发条件 | 影响 |
|---|---|---|---|---|
| D1 | 以 `message-content` 自定义元素计数 | L29/L50/L52/L60 | Gemini DOM 结构变更 | 计数不增长 → 永远认为"无回复" |
| D2 | 长度稳定 + `>200` 双阈值 | L53–L56 | 短回答（<200 字符） | 永不结束，300 s 后把"最后一条"当回复（可能是用户自己的消息） |
| D3 | 把 `last` 当回答 | L52/L60 | 若用户消息也是 `message-content` | 可能抓到自己发的文档（数万字符） |
| D4 | 无"生成中"信号 | 无 | 流式输出中偶发长停顿 | 3×4 s 稳定即提前截断，答案不完整 |
| D5 | 无拒绝/风控/错误文案识别 | 无 | "我无法…"/"出现错误"/"重试" | 错误当答案落盘，污染后续修复 |
| D6 | `inner_text` 丢失结构化信息 | L52 | 含表格/公式/代码 | 表格塌成空格串，代码块边界消失；无 HTML/Markdown 备份 |
| D7 | 未校验回复非空/最小长度 | L61–L62 | 空回复 | 写出 0 字节文件仍打印 `REPLY_CHARS: 0`，不报错 |

### E. 超时、重试与并发

| # | 异常点 | 代码位置 | 触发条件 | 影响 |
|---|---|---|---|---|
| E1 | 只有总超时 300 s | L46 | 30k 字符长回答 | 5 分钟不够时截断/放弃 |
| E2 | 分阶段无独立超时 | 全文 | goto/点击/发送/生成 | 任一段卡死都吃满全局预算 |
| E3 | 无重试与退避 | 全文 | 瞬时网络/风控 | 一次失败=整轮失败，必须人工重跑 |
| E4 | 无最大尝试次数/熔断 | 全文 | 连续失败 | 可能反复重跑，触发更强风控 |
| E5 | 单 profile 无法并发 | L14 | 并行提交多份文档 | 第二实例必冲突 |
| E6 | 同步 API 阻塞壳层 | L19 | 长任务 | Trae 命令 10 min 上限→转后台，输出需另读日志 |
| E7 | 无断点续跑 | 全文 | 中途失败 | 已生成的部分回复不可恢复 |

### F. 异常捕获与资源回收

| # | 异常点 | 代码位置 | 触发条件 | 影响 |
|---|---|---|---|---|
| F1 | 无 `try/except/finally` | L19–L64 | 任意异常 | 浏览器不关、profile 锁残留、reply 不落盘 |
| F2 | 无失败快照/页面 dump | 无（成功版无截图） | 任意失败 | 事后无法判断停在哪个页面状态 |
| F3 | 无退出码约定 | 全文 | 失败 | 壳层只能看到 `-1`，不能区分网络/选择器/配额 |
| F4 | 无运行日志（仅 stdout 4 行） | L17/L44/L62/L63 | 失败 | 无时间戳、无阶段、无重试记录 |
| F5 | 无临时 profile 回退 | L14 | 主 profile 损坏 | 永久失败直到人工删目录 |
| F6 | 未隔离 Chrome 用户数据 | L14 | 与本机日常 Chrome 混用策略 | 可能继承扩展/策略，干扰自动化 |

### G. 结果落盘与回传

| # | 异常点 | 代码位置 | 触发条件 | 影响 |
|---|---|---|---|---|
| G1 | 只写纯文本 | L61 | 需要机器解析 | 后续只能人工摘录 |
| G2 | 无元数据（run_id/耗时/URL/字符数/模型） | 全文 | 归档审计 | 无法追溯"哪次回复对应哪版文档" |
| G3 | 无 prompt 与 reply 的成对归档 | 全文 | 复盘 | 历史文档与回复靠文件名人工对应 |
| G4 | 无结论回填流程 | 全文 | 修复闭环 | 回复→代码改动→验证 全靠人工串联 |
| G5 | 覆盖写 | L61 | 重跑 | 旧回复被无提示覆盖，无版本留存 |

---

## 4. 根因假设排序（供 Gemini 验证/推翻）

| 编号 | 假设 | 支持证据 | 判定方法 |
|---|---|---|---|
| H1 | 失败多为**静默型**（发送未生效或配额拦截），脚本无检测导致"看起来卡住" | F3/F6 形态；脚本无用户气泡校验、无配额检测 | 在发送后断言"用户消息数量 before+1 且文本前缀匹配" |
| H2 | 长文本 `keyboard.insert_text` 在 3 万字符级别不稳定（耗时、丢字符、被截断） | A3/A4；成功案例 23k/32k 但耗时与完整性未校验 | 粘贴后读回 `innerText.length` 与源长度比对；改用剪贴板粘贴对照 |
| H3 | 回复解析阈值（`>200` + 3×4 s）不适用于短回答/长停顿 | D2/D4 | 用固定短问题（如"回答 OK"）复现 |
| H4 | persistent profile 在异常退出后锁死，导致"第二次开始必失败" | B1/B2/F1/F5 | 人为中断一次后立即重跑，观察报错文本 |
| H5 | 访客模式存在未文档化的输入/频率上限，超限行为是"无提示不响应" | B5 + 32k 成功/失败混合 | 同一 profile 连续提交 3 次，记录第 1/2/3 次行为差异 |
| H6 | 前端 A/B 或语言差异使 4 个发送选择器全部失配，Enter 又只换行 | C1/C2 | 失败时 dump `document.activeElement.outerHTML` 与按钮清单 |
| H7 | Gemini DOM `message-content` 结构已变更（流式节点复用），导致计数判定失效 | D1/D3 | 失败时导出 `message-content` 的 count 与 last 的 outerHTML 片段 |

---

## 5. 已尝试过的排查动作与结果

| 动作 | 目的 | 结果 |
|---|---|---|
| 编写 `gemini_probe.py`（headless=False，独立 profile） | 验证访客模式是否可无登录提问 | 成功：`TITLE: Google Gemini`、`EDITABLE_FOUND: True`，页面显示"登录即可保存活动记录"，确认访客态可用 |
| 从 `gemini_submit.py`（硬编码文档路径）演进到 `gemini_submit_doc.py`（argv 传参） | 复用同一提交器处理多份文档 | 成功：先后提交 23,456 与 32,694 字符两份文档 |
| 发送按钮多选择器 + Enter 兜底 | 兼容中英文 UI | 两次均 `SENT: True`；但未验证"兜底路径是否真的发出" |
| 轮询判定从 240 s 提升到 300 s（`gemini_submit.py` → `_doc.py`） | 给长回答更多时间 | 两次均在预算内完成；未测短回答/超长回答边界 |
| 稳定性复测（同一脚本第二次提交稳定性咨询） | 验证可重复 | 成功：回复 10,952 字符，并归档到文档第 12 章 |
| 归档回复为 `gemini_reply*.txt` + 截图 `gemini_reply.png` | 事后取证 | 成功版脚本**无截图**（截图仅存在于 `gemini_submit.py`/`gemini_probe.py`），失败时无快照 |
| 未做：失败注入测试（断网、删 profile、改选择器、发空文本） | 验证失败分支 | **未执行**，因此失败分支完全未覆盖 |

> 结论：现有"修复"都是**提高成功率**的经验性调整（更长等待、多选择器、更长轮询），没有把任何失败变成**可诊断、可重试、可恢复**的确定性行为。

---

## 6. 给 Gemini 的具体问题（请逐条回答）

1. 在未登录访客模式下，Gemini Web 单条输入是否存在字符上限？若有，超限时是"截断"还是"拒绝发送"？前端有无可检测信号（如计数提示/错误 toast）？
2. Playwright 向 `div[contenteditable='true']` 注入 3 万+ 字符，`keyboard.insert_text`、`page.fill`、剪贴板 `Control+V`、以及"分片发送"四种方式，哪种在 Gemini 当前编辑器（Quill/自研）上最可靠？如何验证注入完整（长度、首尾字符）？
3. 如何用稳定的 DOM 信号判定三态：已发送 / 生成中 / 生成结束？请给出不依赖 `message-content` 标签名的选择器策略，以及"停止生成"按钮出现与消失的含义。
4. 当前"`count > before` + 连续 3 次长度不变 + 长度 > 200"的判定在哪些场景会误判？推荐的最小可靠算法是什么（含短回答与长停顿）？
5. `launch_persistent_context` 的 profile 锁冲突（上次异常退出）如何程序化检测与自愈？使用临时 profile + 导入 cookies 是否更稳？访客模式是否根本不需要持久化 profile？
6. 访客模式的限流/配额触发后，页面有哪些可编程识别的特征？重试策略（次数、退避、换 profile、换 UA）如何设计才不会被判定为滥用？
7. 建议把回复以何种形式落盘（innerText / innerHTML / `aria-label` 树 / DOM 序列化）才能最大程度保留代码块与表格？是否应要求模型以 JSON 输出并用 `page.evaluate` 取结构化数据？
8. 从工程角度，是否应直接放弃网页自动化，改用 Gemini API（API Key + 长上下文模型）？请给出迁移成本对比与推荐方案（含 token 上限、费用、可用性）。
9. 若保留网页方案：请给出一个"失败可诊断"的最小骨架（分阶段超时、失败快照、错误分类、退出码、run_id、幂等重跑），以及需要断言的关键节点清单。
10. 针对本机 Windows 11 + Chrome 稳定版 + 访客模式，是否存在已知的自动化拦截（如 `navigator.webdriver` 检测）？是否需要 `--disable-blink-features=AutomationControlled` 等启动参数？

---

## 7. 附录

### 附录 A：`gemini_submit_doc.py` 全文（73 行）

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

`gemini_probe.log`（节选）

```
URL: https://gemini.google.com/app
TITLE: Google Gemini
BODY_HEAD:
Gemini
发起新对话
图片
登录即可保存活动记录
设置
登录
下载应用
嗨，我是 Gemini。需要我为你做些什么？
...
EDITABLE_FOUND: True
```

### 附录 C：相关路径

| 用途 | 路径 |
|---|---|
| 提交器 | `<repo-root>\sandbox_tests\gemini_submit_doc.py` |
| 可用性探测 | `<repo-root>\sandbox_tests\gemini_probe.py` |
| 早期硬编码版 | `<repo-root>\sandbox_tests\gemini_submit.py` |
| 浏览器 profile | `<repo-root>\sandbox_tests\pw_profile`（Chrome user-data-dir） |
| 回复归档 | `sandbox_tests\gemini_reply.txt`、`gemini_reply_stability.txt` |
| 成功日志 | `sandbox_tests\gemini_submit.log`、`gemini_submit_stability.log` |
| 探测日志/截图 | `sandbox_tests\gemini_probe.log`、`gemini_probe.png`、`gemini_reply.png` |
| 历史咨询成品 | `ATSV_TransCAD_GISDK_技术问题咨询_20261125.md`、`ATSV_TransCAD_宏执行挂起_技术问题咨询_20261125.md`、`ATSV_无人值守环境稳定性_技术问题咨询_20261125.md` |
| 依赖版本 | `config\requirements.lock` → `playwright==1.48.0` |
````

