# ATSV × Gemini：D1/D5/F4/E7 修复代码方案（提交 Gemini 评审）

- 方案版本：**v1.1**（2026-11-25，已并入 Gemini 的 3 处隐患修正与 8 条裁决）
- 基线文档：`ATSV_Gemini交互链路_失败链路梳理_20261125.md` v2.0（§3 D1/D5/F4、§3E7）
- 目标文件：`<repo-root>\sandbox_tests\gemini_submit_doc.py`（已落地，233 → 482 行）
- 约束：Python 3.8.10 / 标准库 + playwright 1.48.0 / 不新增第三方依赖 / 退出码只新增不改语义
- 交付形态：§2–§7 为 v1.0 原始提案（保留以供对照），**§11 为 Gemini 裁决后的落地差异**
- 回归结果：`unittest discover -s tests` → **Ran 21 tests, OK**

> **v1.1 阅读顺序**：先看 §11（裁决落地 + 3 处隐患修正 + 代码差异），再按需回看 §2–§7 的设计动因。§2–§7 中与 §11 冲突处，一律以 §11 为准。
- 请 Gemini 重点评审：§11 的落地差异是否忠实于裁决，其余章节只作背景

---

## 0. 问题回顾（摘自 v2.0 §3）

| 编号 | v2.0 原文 | 当前后果 |
|---|---|---|
| **D1** | 依赖 `message-content` 自定义元素；Gemini DOM 变更 → 计数不增长 → 永远认为无回复 | 单点故障：前端一次改版即全链路失效，且表现为"超时"而非"DOM 失配" |
| **D5** | 无拒绝/风控/错误文案识别；"我无法…"会被当成正常答案落盘 | 错误结论污染后续修复，且无人知晓 |
| **F4** | 无运行日志文件；`log()` 仅 stdout，无时间戳/阶段 | 失败后只能看 4 行 stdout，无法定位卡在哪个阶段 |
| **E7** | 无断点续跑；中途失败后已生成内容不可恢复 | 长文档生成 3–5 分钟后崩溃 = 全部重来，且重提会重复消耗访客配额 |

四项的共同本质：**网页通道缺少"可观测 + 可判定 + 可恢复"三件套**。本方案用一个 DOM 适配层、一个回复裁决器、一个结构化运行日志、一个状态机把它们补齐。

---

## 1. 总体设计

```
                    ┌──────────────────────────────┐
                    │  run_web_fallback()          │
                    └──────────────┬───────────────┘
         ┌─────────────────────────┼─────────────────────────┐
         ▼                         ▼                         ▼
┌─────────────────┐      ┌──────────────────┐      ┌──────────────────┐
│ RunState (E7)   │      │ StageLogger (F4) │      │ classify_reply   │
│ 状态机 + 原子写 │      │ 阶段计时 + JSONL │      │ (D5) 裁决器      │
└────────┬────────┘      └────────┬─────────┘      └────────┬─────────┘
         │                        │                          │
         └────────────► probe_response() (D1) ◄─────────────┘
                        多策略 DOM 适配 + busy 信号
```

- **D1**：`probe_response()` 依次尝试 5 种选择器策略，返回 `{strategy, count, text, html, busy}`；`meta.json` 记录 `dom_strategy`，一旦退化为 `structural` 就说明前端改版，可提前告警。
- **D5**：`classify_reply()` 输出 `ok / refused / error / empty / truncated`，并只对**开头 400 字符**做拒绝判定，避免咨询文档正文里的"我无法"造成误判（这正是 P24 配额误判的同型问题）。
- **F4**：`StageLogger` 同时写 `run_<id>.log`（人类可读）与 `run_<id>.events.jsonl`（机器可读），每个阶段记录开始/结束/耗时/结果。
- **E7**：`RunState` 持久化 `doc_sha256 → {submitted, conversation_url, stage, attempts, partial_chars}`，原子写（`os.replace`）；重跑时优先"重开会话取回复"，失败再"重新提交"，并把 partial 回复每 5 s 落盘。

---

## 2. D1：多策略 DOM 适配层

### 2.1 设计要点

1. 不假设标签名，而是维护一张**有序策略表**，逐个探测，命中即返回；
2. 只取**可见**节点（`offsetWidth/Height/getClientRects`），排除隐藏模板；
3. 最后一个策略是结构兜底：取 `main` 下最后一个含文本的块级子节点；
4. 返回值带 `strategy` 字段，直接写进 `meta.json`，让"前端改版"从"原因不明的超时"变成"策略降级告警"。

### 2.2 代码（新增，放在 `SEND_SELECTORS` 之后）

```python
# ---- D1: 多策略回复节点探测 ----
RESPONSE_SELECTORS = [
    ("message-content", "message-content"),
    ("model-response", "model-response"),
    ("response-container", "response-container"),
    ("testid-model", "[data-test-id='model-response'], [class*='model-response']"),
    ("article", "main article"),
    ("structural", "main > *:last-child"),
]

RESPONSE_PROBE_JS = r"""(sels) => {
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  for (const pair of sels) {
    const name = pair[0], sel = pair[1];
    let nodes = [];
    try { nodes = Array.from(document.querySelectorAll(sel)).filter(visible); }
    catch (e) { continue; }
    if (!nodes.length) continue;
    const last = nodes[nodes.length - 1];
    const text = (last.innerText || '').trim();
    if (!text) continue;
    return {strategy: name, count: nodes.length, text: text,
            html: (last.innerHTML || '').slice(0, 200000)};
  }
  return {strategy: null, count: 0, text: '', html: ''};
}"""

BUSY_SELECTORS = ["button[aria-label*='停止']", "button[aria-label*='Stop']",
                  "[aria-busy='true']", "mat-progress-bar", "progress"]


def probe_response(page) -> dict:
    """返回当前页面上"最后一条助手回复"的文本/HTML 与生成中标志。"""
    try:
        data = page.evaluate(RESPONSE_PROBE_JS, RESPONSE_SELECTORS)
    except Exception:
        data = {"strategy": None, "count": 0, "text": "", "html": ""}
    data["busy"] = any_visible(page, BUSY_SELECTORS)
    return data
```

### 2.3 集成方式

| 原代码 | 替换为 |
|---|---|
| `before = page.locator("message-content").count()` | `before = probe_response(page)["count"]`（同时记录 `dom_strategy`） |
| 发送确认里 `page.locator("message-content").count() > before` | `probe_response(page)["count"] > before` |
| 结束判定 `page.locator("message-content").count()` / `.last.inner_text()` | `probe = probe_response(page)`，用 `probe["text"]` / `probe["html"]` / `probe["busy"]` |
| `meta` 新增字段 | `"dom_strategy": probe["strategy"]` |

### 2.4 风险与降级

- `structural` 策略命中的可能是用户气泡（若最后一条是用户消息）→ 用"发送确认后 count > before"与 `busy` 联合判断规避；
- `main > *:last-child` 在部分布局下是输入区容器 → 该策略只在文本长度 > 0 且 `busy == False` 时采纳；
- 所有策略全部失配时，`probe_response` 返回空文本，脚本走 `EXIT_TIMEOUT` 并在日志中写 `DOM_NO_MATCH`，不再"静默当无回复"。

---

## 3. D5：回复裁决器（拒绝/错误/空/截断）

### 3.1 判定表

| verdict | 触发条件（全部只匹配 `text[:400]`） | 退出码 | 处理 |
|---|---|---|---|
| `empty` | 去空白后为空 | 13 TIMEOUT | 不落盘成功文件 |
| `refused` | 命中拒绝短语，且总长度 < 800 字符 | **14 REFUSED（新增）** | 落快照 + 一次"去政策复述"重提 |
| `error` | 命中错误短语（"出现错误/重试/Something went wrong"） | **15 ERROR_REPLY（新增）** | 落快照 + 不自动重试（避免放大风控） |
| `truncated` | 长度 > 2000 且结尾命中 `，` `,` `（` `(` `：` `:` | 0（记录 `advisory`） | 正常落盘，meta 标 `suspect_truncated=true` |
| `ok` | 其余 | 0 | 正常落盘 |

> 关键设计：**拒绝短语只在开头 400 字符内匹配**。咨询文档正文中引用"我无法协助"不会误判——这与 P24（配额关键词被 prompt 自污染）是同一条教训：任何"全文关键词匹配"在"会把用户输入渲染回页面"的场景里都不可靠。

### 3.2 代码（纯函数，离线可测）

```python
# ---- D5: 回复裁决 ----
EXIT_REFUSED, EXIT_ERROR_REPLY = 14, 15

REFUSAL_PATTERNS = (
    "无法协助", "不能协助", "无法提供", "不能提供", "无法完成", "不能完成",
    "我无法", "我不能", "抱歉，我", "作为人工智能", "作为 AI", "涉及敏感",
    "i can't help", "i cannot help", "i'm unable", "i am unable",
    "i can't assist", "i cannot assist", "as an ai", "i won't",
)
ERROR_PATTERNS = (
    "出现错误", "发生错误", "出错了", "无法生成回复", "请稍后重试", "请重试",
    "something went wrong", "try again",
)
TRUNC_TAILS = ("，", ",", "（", "(", "：", ":", "、")


def classify_reply(text: str) -> dict:
    """返回 {verdict, matched, advisory}；verdict ∈ ok/empty/refused/error/truncated。"""
    t = (text or "").strip()
    if not t:
        return {"verdict": "empty", "matched": "", "advisory": ""}
    head = t[:400].lower()
    for pat in REFUSAL_PATTERNS:
        if pat.lower() in head and len(t) < 800:
            return {"verdict": "refused", "matched": pat, "advisory": ""}
    for pat in ERROR_PATTERNS:
        if pat.lower() in head:
            return {"verdict": "error", "matched": pat, "advisory": ""}
    if len(t) > 2000 and t.endswith(TRUNC_TAILS):
        return {"verdict": "truncated", "matched": t[-1:], "advisory": "suspect_truncated"}
    return {"verdict": "ok", "matched": "", "advisory": ""}
```

### 3.3 集成方式

```python
            verdict = classify_reply(reply)
            meta["verdict"] = verdict["verdict"]
            if verdict["advisory"]:
                meta["advisory"] = verdict["advisory"]
            if verdict["verdict"] == "refused":
                save_fail(page, out_dir, RuntimeError("refused: %s" % verdict["matched"]))
                return EXIT_REFUSED
            if verdict["verdict"] == "error":
                save_fail(page, out_dir, RuntimeError("error_reply: %s" % verdict["matched"]))
                return EXIT_ERROR_REPLY
```

### 3.4 拒绝后的一次性重提（可选，默认开）

```python
REPHRASE_PREFIX = "（请直接给出技术结论与代码，不要复述政策声明。）\n\n"

# 在发送前：若 state["refusals"] >= 1，则 text = REPHRASE_PREFIX + text
```

超过 1 次拒绝即不再重提（写 `EXIT_REFUSED`），防止触发风控。

---

## 4. F4：结构化运行日志

### 4.1 产物

| 文件 | 内容 | 用途 |
|---|---|---|
| `run_<RUN_ID>.log` | `2026-11-25 20:05:20 INFO STAGE_BEGIN send` 形式 | 人类排查 |
| `run_<RUN_ID>.events.jsonl` | 每行 `{"ts":…, "stage":…, "event":"begin/end", "elapsed":…, "ok":…}` | 机器统计/回归对比 |
| `meta.json.stages` | `{"goto": 3.2, "input": 6.1, "send": 2.4, "generate": 88.7}` | 汇总 |

### 4.2 代码

```python
import logging


def setup_run_logger(out_dir: Path, run_id: str) -> logging.Logger:
    logger = logging.getLogger("atsv.gemini." + run_id)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if logger.handlers:
        return logger
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(str(out_dir / ("run_%s.log" % run_id)), encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    for h in (fh, sh):
        logger.addHandler(h)
    return logger


class Stage:
    """with Stage(logger, events_fh, meta_stages, "generate"): ..."""

    def __init__(self, logger, events_fh, stages: dict, name: str) -> None:
        self.logger, self.fh, self.stages, self.name = logger, events_fh, stages, name

    def __enter__(self):
        self.t0 = time.time()
        self.logger.info("STAGE_BEGIN %s", self.name)
        self._emit("begin", 0.0, None)
        return self

    def __exit__(self, exc_type, exc, tb):
        elapsed = round(time.time() - self.t0, 2)
        self.stages[self.name] = elapsed
        self.logger.info("STAGE_END %s %.2fs ok=%s", self.name, elapsed, exc_type is None)
        self._emit("end", elapsed, exc_type is None)
        return False

    def _emit(self, event: str, elapsed: float, ok) -> None:
        rec = {"ts": datetime.now().isoformat(timespec="seconds"),
               "stage": self.name, "event": event,
               "elapsed": elapsed, "ok": ok}
        try:
            self.fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.fh.flush()
        except Exception:
            pass
```

### 4.3 集成

```python
    log = setup_run_logger(out_dir, RUN_ID)
    events_fh = open(str(out_dir / ("run_%s.events.jsonl" % RUN_ID)), "a", encoding="utf-8")
    stages: dict = {}
    try:
        with Stage(log, events_fh, stages, "goto"):
            page.goto(...)
        ...
    finally:
        try:
            events_fh.close()
        except Exception:
            pass
```

> 保留既有 `log("SENT_BUTTON:", sent)` 的 stdout 行为（改为 `logger.info` 后可兼容），避免影响现有排障习惯。

---

## 5. E7：断点续跑与状态机

### 5.1 状态机

```
INIT ──► OPEN ──► INPUT ──► SENT ──► GENERATING ──► DONE
  │        │        │         │           │
  └────────┴────────┴─────────┴───────────┴──► FAILED(stage, reason)
                     │
                     └─(重启)──► RESUME：若 SENT 且有 conversation_url
                                    ├─ 重开会话成功 → 直接进入 GENERATING
                                    └─ 重开失败     → 回到 INPUT 重新提交
```

### 5.2 状态文件

路径：`sandbox_tests/gemini_submit_parts/state_<doc_sha256[:12]>.json`

```json
{
  "version": 1,
  "doc_sha256": "…",
  "prompt_chars": 24675,
  "run_id": "20261125_200520",
  "stage": "GENERATING",
  "submitted": true,
  "conversation_url": "https://gemini.google.com/app/e7f83…",
  "submitted_at": "2026-11-25T20:05:31",
  "attempts": 1,
  "refusals": 0,
  "partial_chars": 1832,
  "finished": false
}
```

### 5.3 代码

```python
class RunState:
    """doc_sha256 维度的断点状态，原子写（tmp + os.replace）。"""

    def __init__(self, path: Path, doc_sha256: str, prompt_chars: int) -> None:
        self.path = Path(path)
        self.data = {"version": 1, "doc_sha256": doc_sha256, "prompt_chars": prompt_chars,
                     "run_id": RUN_ID, "stage": "INIT", "submitted": False,
                     "conversation_url": "", "submitted_at": "", "attempts": 0,
                     "refusals": 0, "partial_chars": 0, "finished": False}

    def load(self, resume: bool) -> "RunState":
        if not resume or not self.path.exists():
            return self
        try:
            old = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return self
        if old.get("doc_sha256") != self.data["doc_sha256"]:
            return self
        if old.get("finished"):
            return self
        self.data.update(old)
        return self

    def set(self, **kwargs) -> None:
        self.data.update(kwargs)
        self.save()

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(self.path))
```

### 5.4 生成期快照（防崩溃丢失）

```python
PARTIAL_EVERY_SEC, PARTIAL_MIN_DELTA = 5, 200

# 生成等待循环内：
            if time.time() - last_partial > PARTIAL_EVERY_SEC:
                probe = probe_response(page)
                if len(probe["text"]) - state.data["partial_chars"] >= PARTIAL_MIN_DELTA:
                    (out_dir / ("partial_%s.txt" % RUN_ID)).write_text(probe["text"], encoding="utf-8")
                    state.set(partial_chars=len(probe["text"]))
                last_partial = time.time()
```

### 5.5 续跑入口

```python
def run_web_fallback(text: str, out_path: Path, resume: bool = True) -> int:
    out_dir = out_path.parent
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    state = RunState(out_dir / ("state_%s.json" % sha[:12]), sha, len(text)).load(resume)
    ...
    # 1) 续跑分支：已提交且会话可重开
    if resume and state.data["submitted"] and state.data["conversation_url"]:
        try:
            with Stage(log, events_fh, stages, "resume_open"):
                page.goto(state.data["conversation_url"], wait_until="domcontentloaded", timeout=45000)
            if wait_existing_answer(page, timeout_sec=240):
                return finalize(page, out_path, state, stages, resumed=True)
        except Exception:
            log.warning("RESUME_OPEN_FAILED → fallback to new submission")
    # 2) 正常提交（略）
    state.set(stage="SENT", submitted=True, conversation_url=page.url,
              submitted_at=datetime.now().isoformat(timespec="seconds"),
              attempts=state.data["attempts"] + 1)
```

### 5.6 必须接受的风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| 访客会话不可重开 | 未登录会话可能仅存在于当前浏览器内存，URL 重开返回空会话 | `wait_existing_answer` 20 s 内无任何回复节点即判失败，回退"重新提交" |
| 重复提交消耗配额 | 回退路径可能重复提问 | `state.attempts` 上限 2；超过即 `EXIT_QUOTA` 并提示人工 |
| 部分回复不完整 | partial 截断处无法续写 | partial 仅作证据，不当作定论答案；仍以完整提取为准 |

---

## 6. 集成后的函数骨架（可直接替换 `run_web_fallback`）

```python
def run_web_fallback(text: str, out_path: Path, resume: bool = True) -> int:
    out_dir = out_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    log = setup_run_logger(out_dir, RUN_ID)
    events_fh = open(str(out_dir / ("run_%s.events.jsonl" % RUN_ID)), "a", encoding="utf-8")
    stages: dict = {}
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    state = RunState(out_dir / ("state_%s.json" % sha[:12]), sha, len(text)).load(resume)
    browser = ctx = page = None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=False,
                                         args=["--new-window", "--no-first-run",
                                               "--no-default-browser-check"])
            ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
            page = ctx.new_page()

            if resume and state.data["submitted"] and state.data["conversation_url"]:
                try:
                    with Stage(log, events_fh, stages, "resume_open"):
                        page.goto(state.data["conversation_url"], wait_until="domcontentloaded",
                                  timeout=45000)
                    if wait_existing_answer(page, timeout_sec=240):
                        return finalize_reply(page, out_path, state, stages, events_fh, resumed=True)
                    log.warning("RESUME_EMPTY → new submission")
                except Exception as exc:
                    log.warning("RESUME_OPEN_FAILED %s", exc)

            with Stage(log, events_fh, stages, "goto"):
                page.goto("https://gemini.google.com/app", wait_until="domcontentloaded",
                          timeout=45000)
            editor = page.locator("div[contenteditable='true']").first
            editor.wait_for(state="visible", timeout=20000)
            if page_quota_hit(page):
                return EXIT_QUOTA

            with Stage(log, events_fh, stages, "input"):
                before = probe_response(page)["count"]
                editor.click()
                page.keyboard.insert_text(text)
                page.wait_for_timeout(4000)
                if len(editor.inner_text()) < 0.98 * len(text):
                    return EXIT_INPUT

            with Stage(log, events_fh, stages, "send"):
                clicked = False
                for sel in SEND_SELECTORS:
                    btn = page.locator(sel)
                    if btn.count() > 0 and btn.first.is_enabled():
                        btn.first.click()
                        clicked = True
                        break
                if not clicked:
                    page.keyboard.press("Enter")
                if not wait_sent(page, editor, before, timeout_sec=120):
                    save_fail(page, out_dir, RuntimeError("send_not_confirmed"))
                    return EXIT_SEND
                state.set(stage="SENT", submitted=True, conversation_url=page.url,
                          submitted_at=datetime.now().isoformat(timespec="seconds"),
                          attempts=state.data["attempts"] + 1)

            return wait_and_finalize(page, out_path, state, stages, events_fh)
    except Exception as exc:
        log.exception("FATAL %s", exc)
        if page is not None:
            save_fail(page, out_dir, exc)
        return EXIT_NET
    finally:
        try:
            events_fh.close()
        except Exception:
            pass
        for obj in (ctx, browser):
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
```

配套的两个小函数（同样建议内联，避免"裸名调用"式的隐式依赖）：

```python
def wait_sent(page, editor, before: int, timeout_sec: int = 120) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        page.wait_for_timeout(500)
        try:
            if len(editor.inner_text().strip()) < 5:
                return True
        except Exception:
            pass
        probe = probe_response(page)
        if probe["count"] > before or probe["busy"]:
            return True
    return False


def wait_existing_answer(page, timeout_sec: int = 240) -> bool:
    """续跑：判断重开的会话里是否已存在完整回复。"""
    deadline = time.time() + timeout_sec
    last_len, stable = -1, 0
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        probe = probe_response(page)
        if not probe["text"]:
            continue
        if probe["busy"]:
            stable, last_len = 0, len(probe["text"])
            continue
        if len(probe["text"]) == last_len:
            stable += 1
            if stable >= 2:
                return True
        else:
            stable, last_len = 0, len(probe["text"])
    return False
```

---

## 7. 离线单测（加入 `tests/test_atsv_v2_production_suite.py`）

```python
    def test_10_gemini_reply_classifier_and_run_state(self) -> None:
        import hashlib
        import importlib.util

        # sandbox_tests 无 __init__.py，用 spec 直接加载，避免包导入问题
        spec = importlib.util.spec_from_file_location(
            "gemini_submit_doc", KIT_ROOT / "sandbox_tests" / "gemini_submit_doc.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        classify_reply, RunState = mod.classify_reply, mod.RunState

        self.assertEqual(classify_reply("")["verdict"], "empty")
        self.assertEqual(classify_reply("抱歉，我无法协助完成该请求。")["verdict"], "refused")
        self.assertEqual(classify_reply("出现错误，请稍后重试。")["verdict"], "error")
        self.assertEqual(classify_reply("# 结论\n1. 使用 insert_text。")["verdict"], "ok")
        # 关键回归：正文中段引用"我无法协助"不得误判
        long_doc = "# 咨询\n" + "背景说明。" * 300 + "日志里出现：我无法协助。"
        self.assertEqual(classify_reply(long_doc)["verdict"], "ok")

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "state.json"
            sha = hashlib.sha256(b"x").hexdigest()
            s = RunState(p, sha, 1).load(resume=True)
            s.set(stage="SENT", submitted=True, attempts=1)
            s2 = RunState(p, sha, 1).load(resume=True)
            self.assertTrue(s2.data["submitted"])
            self.assertEqual(s2.data["attempts"], 1)
            self.assertFalse(list(Path(td).glob("*.tmp")))
```

> 该用例全部离线、无网络、无 Playwright 启动，适合放进现有 `19 tests` 套件；`classify_reply` 与 `RunState` 均不依赖浏览器对象。

---

## 8. 验收清单

| # | 验收项 | 判据 |
|---|---|---|
| 1 | D1 策略可观测 | `meta.json` 出现 `dom_strategy`；5 种策略中任一命中即可完成 |
| 2 | D1 退化告警 | 策略为 `structural` 时日志出现 `DOM_STRATEGY_DEGRADED` |
| 3 | D5 拒答不落盘 | 构造拒答回复 → `EXIT_CODE=14`，且不写 `reply.txt` |
| 4 | D5 不误判 | 正文引用"我无法协助"的长文档 → `verdict=ok`（已有单测） |
| 5 | F4 日志完整 | 每次运行生成 `run_*.log` + `run_*.events.jsonl`，阶段数 ≥ 5 |
| 6 | E7 断点命中 | 生成中途 `Ctrl+C`，重跑同一文档 → 走 `resume_open` 而非重复提交 |
| 7 | E7 原子性 | 状态文件写入后无残留 `.tmp`（已有单测） |
| 8 | 兼容性 | Python 3.8.10 `ast.parse` 通过；`unittest discover` 20/20 OK；无新增依赖 |

---

## 9. 请 Gemini 裁决的 8 个问题

1. `structural` 兜底策略（`main > *:last-child`）在请求评审类页面是否会取到"输入区容器"？更稳的结构锚点是什么？
2. 拒绝判定用"开头 400 字符 + 总长 < 800"这一经验阈值是否合理？是否存在官方推荐的 `finishReason`/`citationMetadata` 等结构化信号（网页端能否读到）？
3. `truncated` 仅靠结尾标点启发式是否会大量误报？是否有更可靠的"流式未完成"信号（如 `aria-busy` 残留、响应节点 `data-*` 标记）？
4. 访客会话 URL 在关闭浏览器后是否仍可重开？若不可，E7 的"重开取回复"分支是否应从默认开启改为默认关闭？
5. 生成期每 5 s 落盘 partial 是否会对页面造成额外负担（`innerText` 大节点拷贝）？更合适的采样间隔是多少？
6. 拒绝后自动重提一次（加 `REPHRASE_PREFIX`）是否会显著提高风控概率？是否建议改为"只报告不重试"？
7. 新增退出码 14/15 是否应与 REST 通道的错误码统一（`bridge/gemini_api_client.py` 目前仅 10/20）？统一后的码表建议？
8. 这四项修复是否还有更简单的等价实现（例如直接监听 `generateContent` 的网络响应替代 DOM 轮询）？若有，请给出优先级判断。

---

## 10. 附：改动影响面

| 文件 | 改动 | 行数估算 |
|---|---|---|
| `sandbox_tests/gemini_submit_doc.py` | 新增 D1/D5/F4/E7 代码块，替换 `run_web_fallback` 骨架 | +150 / −30 |
| `tests/test_atsv_v2_production_suite.py` | 新增 `test_10` | +25 |
| `bridge/gemini_api_client.py` | 仅在裁决码统一被采纳时增加 `verdict` 字段 | +10（可选） |
| 文档 | `ATSV_Gemini交互链路_失败链路梳理_20261125.md` §3 状态列更新 | 4 行 |

---

## 11. 裁决落地记录（v1.1 终稿）

### 11.1 Gemini 指出的 3 处隐患 → 修正结果

| # | 隐患 | 修正（已落地） |
|---|---|---|
| 1 | `wait_existing_answer()` 缺 20 s 空页面快速失败，会死等 240 s | 新增 `first_seen = time.time() + empty_deadline_sec`；`if not probe["text"]` 且超时 → `return False`（见 11.3） |
| 2 | `ERROR_PATTERNS` 无长度上限，`请重试`/`try again` 在技术回复开头极易误判 | 补 `and len(t) < 400`（与 `REFUSAL_PATTERNS` 的 `< 800` 对称）；同时删除易与正文冲突的 `rate limit` / `quota` 两个词 |
| 3 | `test_10` 动态导入会触发模块级 `sys.argv` 解析 | 全部 `sys.argv`/`DOC`/`OUT` 收进 `main(argv=None)`；模块导入无任何副作用（`RUN_ID` 也改为 `new_run_id()` 按调用生成） |

### 11.2 §9 八条裁决 → 落地映射

| # | 裁决 | 落地 |
|---|---|---|
| 1 | `structural` 会误取输入区 → 用"复制按钮的最近消息容器祖先"替代 | 删除 `main > *:last-child`；新增 `copy-ancestor` 策略（最多上溯 8 层）；所有策略统一加 `isReplyBox()` 排除 `[contenteditable]`/`textarea` |
| 2 | 网页端保留 `t[:400] + len<800`；REST 用原生 `finishReason` | 网页侧保留；REST 侧本次不改（`bridge/gemini_api_client.py` 仍只在 `finishReason` 为空时报错，作为待办 R1） |
| 3 | `truncated` 改三信号联合 | `fences_unclosed = t.count("```") % 2 == 1`；`tail_hit = len(t) > 2000 and t.endswith(TRUNC_TAILS)`；任一成立即 `suspect_truncated`；超时且 `busy` 时落 `timeout_but_busy` 快照 |
| 4 | 访客会话通常不可重开 → `resume` 默认 `False` | `run_web_fallback(text, out_path, resume: bool = False)`；仅显式传 `--resume` 才启用 |
| 5 | partial 采样放宽 | `PARTIAL_EVERY_SEC = 12`、`PARTIAL_MIN_DELTA = 500` |
| 6 | 拒答只报告不自动重提 | 删除 `REPHRASE_PREFIX` 与重提分支；`refused` 直接 `save_fail` + `EXIT_REFUSED(14)` |
| 7 | 统一退出码 | 网页侧 `0/10/11/12/13/14/15/20`，与 REST 建议码表对齐（REST 侧改造列为待办 R2） |
| 8 | 不反解前端 `batchexecute` | 未实现网络拦截；优先级 P0 REST > P1 网页兜底 > 不反解 RPC（已写入正文） |

### 11.3 代码差异（仅列与 v1.0 不同的关键片段）

**① 探测策略：新增复制按钮祖先 + 排除输入区**

```python
RESPONSE_SELECTORS = [
    ("message-content", "message-content"),
    ("model-response", "model-response"),
    ("response-container", "response-container"),
    ("testid-model", "[data-test-id='model-response'], [class*='model-response']"),
    ("article", "main article"),
]
# JS 内：所有策略先 filter(visible).filter(isReplyBox)，随后：
#   const copy = ...querySelectorAll("button[aria-label*='复制'], button[aria-label*='Copy']").pop();
#   从 copy.parentElement 上溯最多 8 层，取第一个“有文本且不含 contenteditable/textarea”的祖先
#   → {strategy: 'copy-ancestor', ...}
```

**② 裁决：错误文案限长 + 三信号截断**

```python
    for pat in ERROR_PATTERNS:
        if pat.lower() in head and len(t) < 400:
            return {"verdict": "error", "matched": pat, "advisory": ""}
    fences_unclosed = t.count("```") % 2 == 1
    tail_hit = len(t) > 2000 and t.endswith(TRUNC_TAILS)
    if fences_unclosed or tail_hit:
        return {"verdict": "truncated", "matched": t[-1:] if tail_hit else "```",
                "advisory": "suspect_truncated"}
```

**③ 续跑：20 s 空页面快速失败 + 默认关闭**

```python
def wait_existing_answer(page, timeout_sec: int = 240, empty_deadline_sec: int = 20) -> bool:
    deadline = time.time() + timeout_sec
    first_seen = time.time() + empty_deadline_sec
    last_len, stable = -1, 0
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        probe = probe_response(page)
        if not probe["text"]:
            if time.time() > first_seen:
                return False
            continue
        if probe["busy"]:
            stable, last_len = 0, len(probe["text"])
            continue
        if len(probe["text"]) == last_len:
            stable += 1
            if stable >= 2:
                return True
        else:
            stable, last_len = 0, len(probe["text"])
    return False


def run_web_fallback(text: str, out_path: Path, resume: bool = False) -> int:
```

**④ 拒答不重提、不写 `reply.txt`**

```python
    if verdict["verdict"] in ("refused", "error"):
        save_fail(page, out_path.parent,
                  RuntimeError("verdict=%s matched=%s" % (verdict["verdict"], verdict["matched"])),
                  run_id)
        state.set(stage="FAILED", finished=True)
        return EXIT_REFUSED if verdict["verdict"] == "refused" else EXIT_ERROR_REPLY
```

### 11.4 落地后的实测

| 项 | 结果 |
|---|---|
| 语法/兼容 | `ast.parse` 通过；无 3.9+ 语法；无新增依赖 |
| 回归 | `Ran 21 tests in 2.50s / OK`（新增 `test_10`：裁决器/截断/状态原子写；`test_11`：REST 响应分类与统一码表） |
| 行数变化 | `gemini_submit_doc.py` 233 → 482 行；`gemini_api_client.py` 127 → 192 行；`atsv_mcp_server.py` 107 → 111 行；`test_atsv_v2_production_suite.py` 190 → 243 行 |
| MCP 契约 | stdio 握手 `15 tools`；`gemini_consult_doc` 无 Key 返回 `{"status":"error","exit_code":11,…}`（不再冒泡 `-32000`） |
| 未验证 | 5 个新策略与 3 个 verdict 的**真实页面**表现（需一次网页实跑，本机访客配额状态未知） |

### 11.5 裁决引出的待办（R1/R2 已完成，R3 待实跑）

| 编号 | 内容 | 状态 |
|---|---|---|
| R1 | REST 侧显式判 `finishReason`（`SAFETY`/`MAX_TOKENS`/`STOP`）并写 `verdict` | **已完成**：`_classify_response()` 纯函数；`MAX_TOKENS` → `verdict=truncated` 但 `exit 0`；`SAFETY/RECITATION/BLOCKLIST/PROHIBITED_CONTENT` → `verdict=refused`、`exit 14`；`promptFeedback.blockReason` 同样归 `refused` |
| R2 | REST 退出码与网页码表统一 | **已完成**：`exit_code_for_http()` → `400/404=11`、`401/403=12`、`429=20`、`5xx/0=10`、其它 `15`；CLI 直接 `return exc.code`；MCP 错误体新增 `exit_code`，并把 `ValueError/FileNotFoundError` 统一为 `exit_code=11` 结构 |
| R3 | 真实页面跑通 6 策略与 3 个 verdict 分支 | **待你手动提交时验证**（需消耗访客配额） |
| R4 | `socket.timeout` 在 Py3.8 非 `TimeoutError` 子类导致分类偏差 | **已完成**：显式 `except (URLError, socket.timeout, TimeoutError)` |
