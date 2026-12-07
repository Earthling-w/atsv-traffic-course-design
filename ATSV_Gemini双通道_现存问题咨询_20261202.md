# ATSV × Gemini 双通道：现存问题咨询（Kit v1.0 合入后）

## 0. 基本信息

| 项 | 内容 |
|---|---|
| 项目 | `<repo-root>`（ATSV v2.0 五合一交通仿真编排套件） |
| 操作系统 | Windows 11 Build 26200（中文） |
| Python | 3.8.10（`.venv`），仅标准库 + playwright 1.48.0 |
| 当前套件 | `ATSV_Gemini_Bridge_Turnkey_Kit_v1.0`（12 文件，已覆盖至根目录） |
| 关键文件 | `bridge/gemini_exit_codes.py`(85 行)、`bridge/gemini_api_client.py`(163 行)、`sandbox_tests/gemini_submit_doc.py`(533 行)、`mcp/atsv_mcp_server.py`、`tests/test_gemini_bridge_suite.py`(190 行) |
| 回归状态 | `unittest discover -s tests -p "test_*.py"` → **Ran 33 tests, OK** |
| 凭据状态 | `GEMINI_API_KEY` **为空**（进程级/用户级均无）；REST 通道**从未联网** |
| 提交约束 | 本人不直接调用 Gemini，本文件由使用者手动转交 |

## 1. 现状一句话

双通道（P0 REST + P1 网页兜底）已具备统一码表、D1 多策略 DOM 探测、D5 回复裁决、F4 结构化日志、E7 断点状态机，离线回归全绿；但**所有页面级行为与 REST 联网行为均未真实执行**，且合入后暴露出 12 处语义/一致性/健壮性缺口（见 §3）。

---

## 2. 环境与复现前提

```powershell
cd <repo-root>
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py --self-check
# → gemini_api_key_set=false, default_channel=web, playwright_installed=true, resume_default=false

# 网页通道（无 Key 时的实际路径）
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py <doc.md> <reply.txt>
# 预期：无 Key → run_submit 落入 run_web_fallback（channel=auto）

# REST 通道（当前不可执行：无 Key）
.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py <doc.md> <reply.md> --channel rest
```

---

## 3. 问题清单（I01–I12）

| # | 严重度 | 问题 | 证据位置 |
|---|---|---|---|
| I01 | 高 | MCP 同步阻塞：REST 单次 180 s × 3 次 + 退避，stdio 串行处理期间全部工具排队 | `mcp/atsv_mcp_server.py` `main()`；`bridge/gemini_api_client.py` L69–L71 |
| I02 | 高 | 缺 `GEMINI_API_KEY` 的退出码三处不一致：代码 12、文档 §11.5 写 11、MCP 单测断言 12 | `gemini_api_client.py` L57–L59；`test_atsv_v2_production_suite.py` test_09 |
| I03 | 高 | 拒答误判：`"我无法"` 等短语在 `len<800` 时即判 `refused`，但 Gemini 常用"我无法直接读取本地路径，但可以…"开场 | `bridge/gemini_exit_codes.py` L56–L60 |
| I04 | 中 | 404（模型名错误）被归为 `NET(10)` 而非 `INPUT(11)` | `gemini_api_client.py` `_map_http_code_to_exit()` |
| I05 | 中 | `meta.elapsed_sec` 只统计**最后一次尝试**，重试后总耗时失真（旧问题复发） | `gemini_api_client.py` L69–L71、L111 |
| I06 | 中 | `MAX_TOKENS` 与完整回答同为 `exit 0`，调用方不看 meta 无法区分截断 | `gemini_exit_codes.py` L70–L83 |
| I07 | 中 | 同一"空结果"在两条通道给出不同码：REST 无候选→15，网页空回复→13 | `gemini_api_client.py` L81–L93；submit L420–L446 |
| I08 | 中 | `page_quota_hit()` 只扫 `[role=alert]/[role=dialog]/snackbar`，自定义组件横幅会完全漏检 | `gemini_submit_doc.py` L101–L137 |
| I09 | 中 | copy-anchor 上溯到"第一个有文本的非 composer 祖先"，可能命中同时包含**提问+回答**的消息对容器，导致回复混入用户原文 | `gemini_submit_doc.py` L53–L66 |
| I10 | 低 | `resume` 默认 `False`，但每次都写 `state_<sha>.json`，无清理策略，目录会累积 | submit L321、L465–L485 |
| I11 | 低 | MCP 工具名与 Kit 审计建议不一致：`gemini_consult_doc` vs `gemini_ask_doc` | `orchestrator/patch_mcp_add_gemini.py`；`atsv_mcp_server.py` TOOLS |
| I12 | 待验证 | 6 条 DOM 策略与 3 个 verdict 从未在真实页面触发；访客单条输入上限未知（24,675 成功，62k 未测） | — |

---

## 4. 逐条详述

### I01 MCP 同步阻塞

`mcp/atsv_mcp_server.py` 的 `main()` 是单线程 `for raw in sys.stdin`，`handle_tool_call` 内直接调用同步 `ask_gemini_rest`。REST 路径单次 `urlopen(timeout=180)`，`429/500/502/503/504` 退避重试最多 3 次，最坏约 9 分钟。期间 MCP 无法响应任何其它 `tools/call`（含 `atsv_get_env_status` 这类毫秒级工具）。

- 现状：Trae 侧表现为"整个 MCP 服务器无响应"。
- 已排除：不是 stdio 编码问题（其它 14 个工具均正常）。
- 请裁决：MCP 层应该用后台线程 + 任务轮询（新增 `gemini_job_status`），还是把工具语义改为"提交即返回 run_id"？

### I02 缺 Key 的退出码语义冲突

- 实测：`ask_gemini_rest` 无 Key 返回 `EXIT_SEND_OR_AUTH(12)`，`meta.status="missing_api_key"`。
- 文档 `ATSV_Gemini交互链路_D1D5F4E7修复方案_20261125.md` §11.5 写的是"Key 缺失 → 11 INPUT"。
- 我的处理：MCP 侧把 message 归一为 `Missing GEMINI_API_KEY environment variable`，保留 12，并把单测断言改成 12。

请裁决：**配置缺失属于 INPUT(11) 还是 AUTH(12)**？若统一为一侧，请给出码表修订。

### I03 拒答误判（真实高风险）

`classify_reply()` 逻辑：`head = t[:400].lower()`；若 `len(t) < 800` 且命中 `"我无法"` 等 → `refused`。

Gemini 的常见开场是"我无法直接访问你的本地文件，但可以基于你提供的内容分析……"，全文 300–700 字，会被直接判 `refused` 并丢弃回答（`exit 14`，不写 `reply.txt`）。

- 已排查：`ERROR_PATTERNS` 的 `len<400` 约束有效，误判集中在拒答分支。
- 请裁决：是否应改为"必须同时满足：命中短语 + 后 200 字内无转折词（但/不过/可以/以下）"？或改用更结构化的信号？

### I04 404 语义

`_map_http_code_to_exit()`：400→11、401/403→12、429→20，其余一律→10。模型名拼错返回 404，会被记为网络错误并在 3 次退避后失败（白等约 30 s）。

请裁决：404 / 403（API 未启用）分别应归哪一码。

### I05 耗时统计失真

`t0 = time.time()` 在 `for attempt` 循环内部；`meta.elapsed_sec` 用 `time.time() - t0`，因此只反映最后一次尝试。旧版本曾修过一次（`elapsed_total_sec`），Kit 版本回退了。

请确认：是否需要在 meta 中同时保留 `attempt_elapsed` 与 `total_elapsed`，以及是否影响你的任何诊断逻辑。

### I06 截断不可见

`MAX_TOKENS` → `verdict=truncated` 但 `exit_code=0`。批处理脚本若只看退出码，会把半篇回答当完整结果。

请裁决：截断是否应单独给一个退出码（如 16），还是保留 0 + meta 字段（当前做法）。

### I07 空结果码不一致

| 通道 | 现象 | 码 |
|---|---|---|
| REST | `candidates=[]` 且无 `blockReason` | 15 `ERROR_REPLY` |
| 网页 | 生成结束但文本为空 | 13 `TIMEOUT_OR_EMPTY` |

请裁决：是否统一为 13（语义更贴切），还是保留现状？

### I08 配额横幅漏检

`QUOTA_BANNER_SELECTORS = ["[role='alert']", "[role='dialog']", ".mat-mdc-snack-bar-container"]`。若 Gemini 改用非 ARIA 的 Toast/内联横幅，`page_quota_hit()` 返回 `None`，脚本会继续等 300 s 后以 `EXIT_TIMEOUT(13)` 收场，掩盖真实原因（配额）。

请裁决：访客配额触发时，页面上稳定可编程的信号是什么（class 前缀 / 文案 / 网络 429）？

### I09 copy-anchor 可能锚到"提问+回答"的公共容器

JS 中遍历所有可见复制按钮，对每个按钮向上找到第一个"有文本且非 composer"的祖先并 `nodes.push(p)`，最后取 `nodes[nodes.length - 1]`。

按 DOM 顺序取最后一个按钮本身是对的（最新回复），但"第一个有文本的祖先"不保证是**仅含回答**的节点：若按钮外层容器的文本为空（纯图标），上溯一层后可能直接命中同时包含用户提问与模型回答的消息对容器，`text` 会把用户原文也带进回复，进而影响 D5 判定与落盘内容。

请裁决：是否应改为"取最后一个复制按钮 + 限定祖先必须含 `aria-live` / 时间戳 / `data-message-author-role='model'`"？

### I10 state 文件累积

`resume=False` 时仍每次写 `state_<sha12>.json`；同一文档反复提交会覆盖同名文件，不同文档则持续新增，无过期清理。

请裁决：是否应只在 `resume=True` 时落 state？以及是否需要 `--clean-state`。

### I11 工具名不一致

Kit 审计输出 `recommended_mcp_tool_name: gemini_ask_doc`，当前 MCP 暴露的是 `gemini_consult_doc`（第 15 个工具）。改名会破坏既有调用方与我们 33 个回归用例中的断言。

请裁决：改名、加别名，还是维持现状？

### I12 实跑缺口

- 6 条策略（`message-content` → `model-response` → `response-container` → `testid-model` → `main article` → copy-anchor）只在单测的纯函数层验证，JS 探针本身未在真实页面执行。
- 访客态单条输入上限：24,675 字符成功过，62k 未测；超限表现未知（截断/拒绝/静默丢弃）。

请给出：① 无 Key 情况下可接受的验证路径；② 输入上限的安全分段建议。

---

## 5. 已做过的排查（避免重复建议）

| 动作 | 结论 |
|---|---|
| 全仓 33 用例回归 | 通过，说明模块接线无误 |
| `--self-check` | Python 3.8.10 / playwright 就绪 / 无 Key |
| `apply_gemini_kit.ps1` | 三段全绿，MCP 审计 `ready` |
| 检查 `_map_http_code_to_exit` | 确认 404/403 未细分（I04） |
| 检查 retry 循环 | 确认 `t0` 在循环内（I05） |
| 检查 `page_quota_hit` | 确认仅 3 个 banner 选择器（I08） |
| 检查 copy-anchor JS | 确认 `nodes[-1]` 取法（I09） |
| REST 实网 | **未执行**（无 Key） |
| 网页真实提交 | **未执行**（避免消耗访客配额，等本轮裁决后一次性验证） |

---

## 6. 请 Gemini 回答的问题

1. I01：MCP 侧异步化的最小改造是什么？新增 job 轮询工具是否会破坏现有 15 工具契约？
2. I02：缺 Key 归 11 还是 12？请给定稿码表。
3. I03：拒答判定应如何改造才能既识别真拒绝、又不误杀"我无法直接访问本地文件，但可以…"？
4. I04：404 与 403 的码归属。
5. I05：耗时字段应如何设计（attempt vs total）？
6. I06：截断是否需要独立退出码？
7. I07：REST 空候选与网页空回复是否统一为 13？
8. I08：访客配额的稳定可编程信号；以及在无法检测时如何避免 300 s 空等。
9. I09：copy-anchor 的取法是否应改为"最后一个复制按钮 + aria-live 约束"？
10. I10：state 落盘策略（仅 resume 时写 / 自动清理）。
11. I11：工具名 `gemini_consult_doc` 与 `gemini_ask_doc` 的取舍。
12. I12：在无 Key、且不希望高频消耗访客配额的前提下，如何完成 6 策略与 3 verdict 的最小真实验证？

---

## 7. 附录：关键代码摘录

### 7.1 缺 Key 分支（`bridge/gemini_api_client.py`）

```python
key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")).strip()
if not key:
    return EXIT_SEND_OR_AUTH, {"channel": "rest", "status": "missing_api_key",
                               "exit_code": EXIT_SEND_OR_AUTH}
```

### 7.2 状态码映射（`bridge/gemini_api_client.py`）

```python
def _map_http_code_to_exit(http_code: int) -> int:
    if http_code == 400:
        return EXIT_INPUT
    if http_code in (401, 403):
        return EXIT_SEND_OR_AUTH
    if http_code == 429:
        return EXIT_QUOTA
    return EXIT_NET
```

### 7.3 拒答判定（`bridge/gemini_exit_codes.py`）

```python
head = t[:400].lower()
if len(t) < 800:
    for pat in REFUSAL_PATTERNS:
        if pat in head:
            return {"verdict": "refused", "matched": pat, "advisory": "",
                    "exit_code": EXIT_REFUSED}
```

### 7.4 copy-anchor 探针（`sandbox_tests/gemini_submit_doc.py`，节选）

```javascript
if (sel === '__COPY_ANCHOR__') {
  const btns = Array.from(document.querySelectorAll(
    "button[aria-label*='复制'], button[aria-label*='Copy']"
  )).filter(visible);
  for (const b of btns) {
    let p = b.parentElement;
    for (let depth = 0; depth < 6 && p; depth++) {
      if (!isComposer(p) && (p.innerText || '').trim().length > 0) { nodes.push(p); break; }
      p = p.parentElement;
    }
  }
}
```

### 7.5 通道选择（`run_submit()`）

```python
has_key = bool(os.environ.get("GEMINI_API_KEY", "").strip())
use_rest = (channel == "rest") or (channel == "auto" and has_key)
if use_rest:
    code, meta = ask_gemini_rest(text, out_path, model=model)
    print(json.dumps(meta, ensure_ascii=False))
    return code
return run_web_fallback(text, out_path, resume=resume, storage_state=storage_state)
```

### 7.6 统一码表（`bridge/gemini_exit_codes.py`）

| 码 | 名称 |
|---|---|
| 0 | OK |
| 10 | NET_OR_HTTP_5XX |
| 11 | INPUT_OR_HTTP_400 |
| 12 | SEND_FAIL_OR_AUTH_401_403 |
| 13 | TIMEOUT_OR_EMPTY |
| 14 | REFUSED_OR_SAFETY |
| 15 | ERROR_REPLY |
| 20 | QUOTA_OR_RATE_LIMIT_429 |
