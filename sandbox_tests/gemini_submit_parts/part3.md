> 说明：这是同一份自查报告的**第 3/3 片**（问题标记与说明）。请只评审本片，用中文回复。\n\n### 1.6 `ATSV_无人值守修复与压测验收报告_20261125.md`（42 行，全文）

````markdown
# ATSV 无人值守修复与压测验收报告（2026-11-25）

## 1. 结论摘要

| 验收项 | 目标 | 实测 | 结论 |
|---|---|---|---|
| A1 TransCAD COM 主通道 | 5/5 成功、CSV 非空、无残留 | **5/5 成功**，每次 76 行、`data_integrity_ok=true`、耗时 9.89–10.16 s、`~*` 全清理、无 `tcw.exe` 残留 | ✅ 通过 |
| A2 TransCAD GISDK CLI 备选通道 | 3/3 `timed_out=False` 自行退出 + `STATUS=OK` | **不可达**：本机 TransCAD 6.0 Demo 的 `tcw.exe` 不消费任何启动宏开关（`-ai`/`-m`/`-i`/`-a` 附着式/位置式/大小写等 20+ 组合全部无效；用种子库自带 `Shutdown`（内含 `Exit()`）验证同样不执行） | ⚠️ 环境不支持，已改为 11 s 快速失败并回落 COM |
| B-1 ArcPy 冷启动模式 | 18/18 通过 | **18/18 通过**，总耗时 94.02 s，平均 5.22 s/次（含每次冷启动 import arcpy） | ✅ 通过 |
| B-2 ArcPy daemon 常驻模式 | 60/60 通过、平均 < 0.5 s、无僵尸/残留 | **60/60 通过**，总耗时 2.39 s，平均 **0.04 s/次**；无僵尸 `python.exe`、无 `atsv_arcpy_*` 残留 | ✅ 通过（优于目标 10 倍） |
| C 离线回归套件 | 100% PASS | `unittest discover -s tests`：**10/10 OK**（4.905 s） | ✅ 通过 |

## 2. 代码变更

| 文件 | 变更 |
|---|---|
| [atsv_four_step.rsc](file:///<repo-root>/adapters/transcad_adapter/macros/atsv_four_step.rsc) | 取消依赖 `-ai` 位置参数，改为 `ATSV_JOB_INI`/`ATSV_MACRO_LOG`/`ATSV_DATA_FILE`/`ATSV_DICT_FILE` 环境变量；禁用 `ShowMessage`，日志全部内联 `OpenFile/WriteLine`；`on error` 与所有分支末尾 `Exit()`；`.dbd` 仅作容器，真实路段表用同名 `.bin`+`.DCB` 打开，避免 3.1e31 类错位垃圾值 |
| [tcad_driver.py](file:///<repo-root>/adapters/transcad_adapter/tcad_driver.py) | `compile_gisdk_macro` 复制 `BMP_SVR.*` 整族后编译并以“段文件变化 + 段内含宏名”判定真成功；`run_four_step_cli` 注入四个环境变量、1 s 轮询状态日志/CSV，**新增未触发宏的 10 s 快速失败**（`channel_supported=false`）；新增 `run_four_step_com`（隔离线程内 `CoInitialize → OpenTable(.bin,.DCB) → ExportView → CloseView → CoUninitialize`，`finally` 回收 `tcw.exe`/`~*`） |
| [bridge_py3.py](file:///<repo-root>/adapters/arcmap_adapter/bridge_py3.py) | `_build_clean_env` 前置 `Desktop10.8\bin` 到 PATH；`TRANSIENT_RC` 覆盖 `3221226505/3221225477` 等瞬时崩溃码并写入 `logs/arcpy_bridge.log`；新增常驻 daemon 复用与 `run_job_oneshot` 冷启动通道（`--cold N`）；`--stress N` 为 daemon 压测 |
| [arcpy_worker_py27.py](file:///<repo-root>/adapters/arcmap_adapter/arcpy_worker_py27.py) | 保持严格 Python 2.7 语法；新增 `--daemon` JSON-Lines 常驻模式 |

## 3. 压测中发现并修复的缺陷（B 类关键）

首轮 daemon 调用稳定 60 s 超时：Py2.7 worker 使用 `codecs.getreader("utf-8")(sys.stdin)` + `codecs.getwriter(...)` 在**管道**上预读阻塞、且与 `PYTHONIOENCODING` 包装叠加，导致父进程永远读不到响应（手工 `|` 管道因写入后立即 EOF 才“看起来正常”）。改为 `os.fdopen(sys.stdin.fileno(),"rb",0)` 逐行读取 + `os.write(sys.stdout.fileno(), ...)` 后，首次调用 5.05 s（含 import arcpy），后续 0.04 s/次。

## 4. A2 不支持的证据链

1. 种子库自带 `Macro "Shutdown"` 仅一行 `Exit()`；若启动宏生效，进程必然秒退。
2. 实测组合（均 15 s 超时、rc=1 由清理产生、无任何宏日志）：`-m`、`-a dbd -m`、`-macro`、`-run`、`-i`、`-interface`、`-ai` 附着/分离/`=`/`|`/`()`/`BMP_SVR.` 前缀、`-A`/`/a` 大小写与斜杠、`-u`/`-ui`、位置参数、`-e`/`-w`。
3. `-a` 加载 UI 库同样无效：UI Automation 树仅有 `TransCAD Demo` 框架 + Standard 工具栏，未出现种子库 `INTERFACE` 应打开的 BMP 地图，说明 UI 库未被加载。
4. 编译侧无问题：`rsccw -c -u` rc=0，6 个段文件全部变化且含 `ATSV_RunFourStep`。
5. 结论：本 Demo 构建未实现启动宏开关，`-ai` 是无效假设（此前的“宏挂起”根因判断需修正为“宏从未被调用”）。现驱动在 10 s 内快速失败并给出 `channel_supported=false`，不再白等 60 s。

## 5. 交付建议

- **TransCAD 一律走 COM 主通道**（`transcad_preferred_channel="com"`），已完成 5/5 稳定性验证；CLI 通道保留为能力探测与快速失败兜底。
- 如后续换用正式许可版或其它版本，可重新探测 `-ai`；宏与驱动已按环境变量传参改造完毕，无需再改代码。
- ArcPy 统一使用 daemon 常驻模式（`ArcMapBridge.run_job`），冷启动仅作对照；`0xC0000409/0xC0000005` 瞬时崩溃仍由 `TRANSIENT_RC` + 自动重启兜底。

## 6. 现场清理状态

无残留 `tcw.exe`、无僵尸 `python.exe`（含 ArcGIS 2.7）、`%TEMP%` 无 `atsv_arcpy_*` 目录、`%LOCALAPPDATA%\Temp\TransCAD\~*` 均为空。
````

---

## 第二部分　问题标记（定位索引）

> 标记规则：`Pxx` 为唯一编号，`位置` 使用 `文件:行号`（行号以第一部分原文为准）；`原文片段` 为逐字摘录；`状态` 标注 `待裁决` / `已在落盘前修复`。

### 2.1 诊断文档 `ATSV_Gemini交互链路_失败链路梳理_20261125.md`

| 标记 | 严重度 | 类型 | 位置 | 原文片段（逐字） | 状态 |
|---|---|---|---|---|---|
| **P01** | P1 | 事实错误 | L106 | `` > 说明：`行号` 对应 `gemini_submit_doc.py`（73 行，全文见附录 A）。 `` | 待裁决 |
| **P02** | P1 | 事实错误 | L236 | `### 附录 A：\`gemini_submit_doc.py\` 全文（73 行）` | 待裁决 |
| **P03** | P1 | 内容不完整（过期） | L14 | `v2.0 的 orchestrator/、mcp/ 中没有任何 Gemini 节点/工具（全仓检索 gemini 仅命中 sandbox_tests/…）` | 待裁决 |
| **P04** | P1 | 内容不完整（过期） | L23–L40 | `启动 Chrome（persistent context: sandbox_tests/pw_profile，headless=False）… 轮询 300s：每 4s … 长度 > 200` | 待裁决 |
| **P05** | P2 | 表述不清（过期） | L8 | `交付形态：…把纯文本回复落盘为 *.txt，再由人工/助手回贴…` | 待裁决 |
| **P06** | P1 | 内容不完整（过期） | L15 | `脚本没有 try/except、没有退出码、没有分阶段日志` | 待裁决 |
| **P07** | P2 | 事实错误 | L93、L170 | `F1 网络不可达 … 无 try` / `F1 \| 无 try/except/finally \| L19–L64` | 待裁决 |
| **P08** | P2 | 内容不完整（过期） | L99、L123–L124、L174 | `profile 残留 SingletonLock，下一次启动失败` / `B1 persistent context 单例` / `F5 无临时 profile 回退` | 待裁决 |
| **P09** | P2 | 内容不完整（过期） | L351 | `\| 浏览器 profile \| …\sandbox_tests\pw_profile（Chrome user-data-dir） \|` | 待裁决 |
| **P10** | P3 | 表述不清 | L4 | `（当前唯一在用的提交器）` | 待裁决 |
| **P11** | P3 | 格式不规范 | L91–L100 vs L168–L175 | 同一前缀 `F1…F8` 被同时用作"失败形态"与"异常点编号" | 待裁决 |
| **P12** | P2 | 内容不完整 | 全文（无修订记录） | `文档版本：v1.0（2026-11-25）` | 待裁决 |

### 2.2 `bridge/gemini_api_client.py`

| 标记 | 严重度 | 类型 | 位置 | 原文片段 | 状态 |
|---|---|---|---|---|---|
| **P13** | P1 | 逻辑漏洞 | L66–L82 | `reply = "".join(...)` → `meta = {"status": "ok", … "finish_reason": candidates[0].get("finishReason")}` | 待裁决 |
| **P14** | P2 | 逻辑漏洞 | L61–L64 | `if not candidates: raise GeminiApiError("No candidates in response: …")` | 待裁决 |
| **P15** | P2 | 逻辑漏洞 | L93 | `except (urllib.error.URLError, TimeoutError) as exc:` | 待裁决 |
| **P16** | P2 | 逻辑漏洞 | L123 | `return 10 if exc.status == 0 else 20` | 待裁决 |
| **P17** | P2 | 内容不完整 | L86–L92 | `if exc.code in (429, 500, 503) and attempt < max_retries:` | 待裁决 |
| **P18** | P3 | 逻辑漏洞 | L48 | `url = "%s/%s:generateContent" % (API_BASE, model)` | 待裁决 |
| **P19** | P3 | 逻辑漏洞 | L53、L80 | `started = time.time()`（循环体内）→ `"elapsed_sec": round(time.time() - started, 2)` | 待裁决 |
| **P20** | P2 | 内容不完整 | L44 | `key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()` | 待裁决 |
| **P21** | P3 | 内容不完整 | L49 | `payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]})` | 待裁决 |
| **P22** | P3 | 格式不规范 | L110 | `def main(argv: Optional[list] = None) -> int:` | 待裁决 |
| **P23** | P3 | 内容不完整 | L49 | 同上（未设 `generationConfig` / `responseMimeType`） | 待裁决 |

### 2.3 `sandbox_tests/gemini_submit_doc.py`

| 标记 | 严重度 | 类型 | 位置 | 原文片段 | 状态 |
|---|---|---|---|---|---|
| **P24** | **P0** | 逻辑漏洞（阻断） | L31–L33、L54–L71 | 原 `QUOTA_KEYWORDS` 含 `"上限"`；原 `body = page.inner_text("body")[:4000]` | **已修复** |
| **P25** | P1 | 逻辑漏洞 | L31（原） | 原 `QUOTA_KEYWORDS` 含 `"Sign in"` | **已修复** |
| **P26** | P1 | 逻辑漏洞 | L96、L112、L141、L153、L159、L165 | `return EXIT_QUOTA / EXIT_INPUT / EXIT_SEND / EXIT_TIMEOUT`（均未调用 `save_fail`） | 待裁决 |
| **P27** | P2 | 逻辑漏洞 | L160–L162 | `if not any_visible(page, STOP_SELECTORS): if any_visible(page, COPY_SELECTORS): break` | 待裁决 |
| **P28** | P2 | 表述不清 | L144、L192 | `gen_start = time.time()`（发送后才计时）→ `"elapsed_sec": round(time.time() - gen_start, 1)` | 待裁决 |
| **P29** | P2 | 内容不完整 | L50–L51 | `def log(msg): print(msg, flush=True)`（无文件日志） | 待裁决 |
| **P30** | P3 | 逻辑漏洞 | L109–L112 | `if len(actual) < 0.98 * len(text):` | 待裁决 |
| **P31** | P3 | 逻辑漏洞 | L30、L86–L87 | `RUN_ID = datetime.now()…`（模块级常量） | 待裁决 |
| **P32** | P3 | 内容不完整 | L155、L87–L89 | `deadline = time.time() + 300`（硬编码） | 待裁决 |
| **P33** | P3 | 逻辑漏洞 | L39–L47 | `const el = document.querySelector("div[contenteditable='true']")` | 待裁决 |
| **P34** | P3 | 表述不清 | L8 | `生成中（Stop 按钮或 aria-busy）`（实现无 `aria-busy`） | 待裁决 |
| **P35** | P3 | 内容不完整 | L221 附近 | `text = DOC.read_text(encoding="utf-8-sig")`（无空文档校验） | 待裁决 |

### 2.4 `mcp/atsv_mcp_server.py` 与测试

| 标记 | 严重度 | 类型 | 位置 | 原文片段 | 状态 |
|---|---|---|---|---|---|
| **P36** | P2 | 逻辑漏洞 | L84–L89 | `except GeminiApiError as exc: return {"status": "error", …}`（仅捕获一种异常） | 待裁决 |
| **P37** | P3 | 格式不规范 | L47 | `"properties": {"doc_path": …, "model": {"type": "string"}}`（无默认值/枚举说明） | 待裁决 |
| **P38** | P2 | 内容不完整（覆盖不足） | test_09 全文 | `with patch.dict("os.environ", {"GEMINI_API_KEY": ""}): with self.assertRaises(GeminiApiError):` | 待裁决 |

### 2.5 验收报告

| 标记 | 严重度 | 类型 | 位置 | 原文片段 | 状态 |
|---|---|---|---|---|---|
| **P39** | P1 | 事实错误（过期） | §1 表 C 行 | `**10/10 OK**（4.905 s）` | 待裁决 |
| **P40** | P2 | 内容不完整 | §2 全表 | 未记录 kit v2.0 覆盖导致 `atsv_four_step.rsc` 回退及恢复 | 待裁决 |
| **P41** | P1 | 未验证 | 全文 | 未声明 REST 通道未联网、网页脚本未端到端验证 | 待裁决 |

### 2.6 工作区卫生

| 标记 | 严重度 | 类型 | 位置 | 原文片段 | 状态 |
|---|---|---|---|---|---|
| **P42** | P3 | 内容不完整（遗留物） | 文件系统 | `sandbox_tests/gemini_submit.py`（69 行，硬编码路径）、`sandbox_tests/pw_profile/`（已不使用的 Chrome profile） | 待裁决 |

---

## 第三部分　问题说明

### 3.1 诊断文档（P01–P12）

| 标记 | 问题说明（现状 / 影响） | 建议修复 | 需 Gemini 裁决 |
|---|---|---|---|
| **P01/P02** | 文档两处写"73 行"，但附录 A 代码块实际只有 **64 行**；旧版 `gemini_submit.py` 实为 **69 行**；当前 `gemini_submit_doc.py` 为 **243 行**。三个数字互不相干，说明行号从未实测。行号错误直接导致 §3 表格（A1…G5 全部引用 L12–L64）指向错位，读者对照原文时找不到对应代码。 | 全文行号以 `wc -l` 实测结果重标；附录 A 改为当前脚本全文（243 行）或明确标注"历史版本快照"。 | 长文档中引用行号是否有更稳的替代方案（如"函数名 + 代码摘录"而非行号）？ |
| **P03** | L14 断言"mcp/ 中没有任何 Gemini 节点/工具、全仓仅 sandbox_tests 命中"。当前事实：`bridge/gemini_api_client.py` 已存在，`mcp/atsv_mcp_server.py` 已注册第 15 个工具 `gemini_consult_doc`，且 `tests/` 有对应用例。该断言已完全失效。 | 改述为"网页链路未编排；REST 通道已接入 MCP（15 工具），但尚未联网验证"。 | 这是否应升级为"架构变更记录"而非停留在失败链路文档中？ |
| **P04** | L23–L40 的流程图描述 persistent context、`pw_profile`、`timeout=60s`、固定 5 s、`insert_text`、300 s 轮询、`>200` 阈值、"纯文本无元数据"——与当前实现（无状态 `new_context`、45 s/20 s/10 s/300 s 分阶段、粘贴优先 + 回读校验、无 `>200`、产出 `.meta.json`）**逐条相反**。这是本次最严重的"文档误导"来源。 | 按当前代码重绘数据流图，并在图下注明"v1 已废弃"。 | 是否应把历史版本图保留在附录（标注 deprecated）以免丢失演进脉络？ |
| **P05** | L8 的"交付形态"仍写"纯文本 → 人工回贴"，而当前已产出 `reply.txt/.html/.meta.json`，且 MCP 可直接调用 REST 通道。 | 改为双通道描述：REST 主通道（自动落盘 + meta）/ 网页兜底（诊断快照）。 | — |
| **P06** | L15 称"脚本没有 try/except、没有退出码、没有分阶段日志"，三项均已实现（`try/except/finally`、6 个退出码、阶段日志）。 | 删除该句，替换为"v1 缺陷已在 v2 修复，遗留问题见 P26–P35"。 | — |
| **P07** | §2.4 的 `F1 网络不可达` 与 §3F 的 `F1 无 try/except/finally` 使用同一编号但语义不同；且后者描述的代码区间 L19–L64 已不存在（当前文件 243 行）。 | 失败形态改用 `S1…S8`（Symptom），异常点保留 `A/B/C…`；行号重标。 | 编号体系是否统一为"阶段前缀 + 序号"更利于跨文档引用？ |
| **P08** | F7/B1/B2/F5 均围绕 `pw_profile` 单例锁。当前脚本已改为 `launch()` + `new_context()`，不落盘 profile，锁问题已根除；文档仍将其列为高风险根因。 | 标注"已根除（v2 无状态上下文）"，并保留为历史教训。 | 无 profile 是否会影响访客配额（IP 维度）判断？请裁决。 |
| **P09** | 附录 C 仍把 `sandbox_tests/pw_profile` 列为"浏览器 profile（Chrome user-data-dir）"，属在用水位；实际已废弃。 | 标注 `（已废弃，可删除）`；与 P42 一并处理。 | — |
| **P10** | L4 称 `gemini_submit_doc.py` 为"当前唯一在用的提交器"，与"REST 为主通道"的新架构矛盾。 | 改为"网页兜底提交器（主通道见 `bridge/gemini_api_client.py`）"。 | — |
| **P11** | 同一字母前缀 `F` 在两处表示不同事物（失败形态 / 异常类别），且 `A1` 在 §3A 是异常点、在验收报告 §1 是验收项，跨文档冲突。 | 见 P07 建议。 | — |
| **P12** | 文档无"修订记录/状态列"，读者无法判断哪些结论已被后续修复推翻；`文档版本 v1.0` 也未随代码演进升级。 | 增加"修订记录"表（日期 / 变更 / 依据）与每条异常的"当前状态"列。 | 是否需要在提交给 Gemini 时附"当前实现摘要"作为前置上下文？ |

### 3.2 REST 客户端（P13–P23）

| 标记 | 问题说明（现状 / 影响） | 建议修复 | 需 Gemini 裁决 |
|---|---|---|---|
| **P13** | 只要 `reply` 非空就写 `status="ok"`。若 `finishReason == "MAX_TOKENS"`（长文档 + 长回答极常见），回复是被**截断的半篇文章**，但调用方会当成完整答案继续使用；`meta` 里虽记录了 `finish_reason`，却没有任何告警或非零退出。 | 显式判定：`finishReason` 为 `MAX_TOKENS`/`SAFETY`/`RECITATION` 时返回 `status="truncated"/"blocked"`，或抛 `GeminiApiError` 并写入 meta；必要时提高 `maxOutputTokens` 或分批提问。 | `gemini-2.5-flash` 的默认 `maxOutputTokens` 是多少？长文档咨询应如何分批才能既不超过输入上限又保证答案完整？ |
| **P14** | `candidates` 为空时统一报 "No candidates"，未读取响应顶层 `promptFeedback.blockReason`（`SAFETY`/`OTHER`）。用户会看到无意义的 "No candidates"，无法判断是"提示词被安全拦截"还是"模型无输出"。 | 解析 `promptFeedback.blockReason` 与 `blockReasonMessage`，写入 meta 并分类返回。 | 咨询文档包含漏洞代码/日志时，是否更易触发 `SAFETY`？有无官方建议的措辞规避？ |
| **P15** | Python 3.8 中 `socket.timeout` 继承自 `OSError`，**不是** `TimeoutError`（3.10 起才并入）；实际超时会落入最后的 `except Exception` 分支，错误前缀变成 `TimeoutError: ...` 但状态码路径不同，且日志文案与设计意图不符。 | 增加 `import socket` 并捕获 `socket.timeout`；或统一 `except OSError`。 | 3.8 与 3.10+ 的行为差异是否需要写进兼容性说明？ |
| **P16** | `return 10 if exc.status == 0 else 20`：`status==0` 同时代表"网络不可达"与"内容异常（空候选/JSON 结构错）"，两类故障无法用退出码区分；401/403（Key 无效/无权限）与 429（限流）都落到 20。 | 细分退出码：10 网络 / 11 鉴权 / 12 限流 / 13 内容与截断 / 20 其它。 | 退出码属项目内部约定，是否需要与 MCP 错误结构统一（如 `error.code`）？ |
| **P17** | 401/403 不重试（正确），但错误信息只截断 300 字符，且不含"Key 无效/未启用 API"的提示；首次部署最常见的失败就是这两类。 | 对 400/401/403 增加可操作提示（检查 `GEMINI_API_KEY`、是否启用 Generative Language API）。 | — |
| **P18** | `model` 直接拼进 URL，未校验字符集；传入 `gemini-2.5-flash `（带空格）或恶意字符串会得到 404/400，难定位。 | 用白名单或正则 `^[A-Za-z0-9.\-]+$` 校验；非法即 `ValueError`。 | 是否需要支持 `models/` 前缀形式？ |
| **P19** | `started` 在 `for attempt` 内部赋值，`elapsed_sec` 只反映**最后一次**尝试耗时；重试 3 次时总耗时被低估。 | 把 `t0` 提到循环外，meta 同时记录 `elapsed_total_sec` 与 `elapsed_last_sec`。 | — |
| **P20** | Key 只从 `os.environ` 读取，未接入项目统一的 `config/env_paths.json` / `.env` 机制；MCP 由 Trae 拉起时环境变量不继承，极易出现"手工能跑、MCP 不能跑"。 | 增加 `load_env_paths()` 回退，或支持 `--api-key-file`。 | Key 应以何种方式持久化才符合最小暴露原则（环境变量 / 凭据文件 / OS 密钥环）？ |
| **P21** | 未做输入规模保护：本报告约 5.5 万字符，若超出模型单次输入上限会得到 `400 INVALID_ARGUMENT`，而客户端只把它当普通 HTTP 错误重试 3 次（400 不重试，尚可）。 | 提交前估算 token（字符数/2 粗估）并在超限时自动分片。 | 分片策略（按章节切分 + 汇总）是否会破坏跨章节的推理一致性？ |
| **P22** | `Optional[list]` 未参数化，Py3.8 可运行但与项目 `List[str]` 风格不一致，mypy 下为 `Any`。 | 改 `Optional[List[str]]`。 | — |
| **P23** | 未设置 `generationConfig`（`temperature` / `maxOutputTokens` / `responseMimeType`），与诊断文档 §6 问题 7"要求模型以 JSON 输出"的诉求不闭环。 | 增加可选 `generation_config` 参数，默认 `temperature=0.2`，需要结构化时设 `responseMimeType="application/json"`。 | 纠错类咨询建议的 `temperature` 取值？JSON 模式是否会降低诊断质量？ |

### 3.3 网页兜底提交器（P24–P35）

| 标记 | 问题说明（现状 / 影响） | 建议修复 | 需 Gemini 裁决 |
|---|---|---|---|
| **P24** | **阻断级、已修复。** 原 `page_quota_hit()` 扫描 `body[:4000]`，且词表含 `"上限"`。而用户 prompt 会以 `message-content` 渲染进 `body`，任何含"上限/输入上限"的咨询文档（包括本报告）在**发送成功后必然命中**，脚本立即 `return EXIT_QUOTA`，表现为"刚发出就报配额"。这是本次自查发现的最关键缺陷。 | 已改为：克隆 body → 移除 `message-content`/`contenteditable`/`textarea` → 再扫描专有短语。 | 该 DOM 方案是否稳健？Gemini 若改用 shadow DOM 或 iframe，克隆法会失效，是否有更可靠的配额信号（如 HTTP 429、`aria-label` 弹窗）？ |
| **P25** | **已修复。** 原词表含 `"Sign in"`，而访客页头部常驻"登录 / Sign in"入口，`goto` 后第一次检查（L95）即可能命中 → 未发送就 `EXIT_QUOTA`。 | 移除 `"Sign in"`，登录态应通过专用元素判断而非全文匹配。 | 访客页是否有稳定的"未登录"标识可用于显式断言？ |
| **P26** | 6 处提前 `return`（EXIT_INPUT / EXIT_SEND / EXIT_TIMEOUT / EXIT_QUOTA ×3）均**未调用 `save_fail()`**，只有 `except` 分支保存快照；与文件头"失败自动保存 fail_*.png/.html/.err.txt"的承诺不符，导致最高频的失败类型恰恰没有现场。 | 抽出 `fail(page, code, reason)`：先落快照 + 阶段名，再 return。 | 失败快照应保存到独立 run 目录还是按 `run_id` 前缀平铺？ |
| **P27** | 结束判据为"Stop 消失 → Copy 按钮出现"。若 UI 变体/实验中 Copy 按钮延迟或不渲染，循环跑满 300 s 后 `else` 分支返回 `EXIT_TIMEOUT`，即使答案早已生成；反之秒回且无 Stop 时，只能靠 Copy 兜底。 | 采用"Stop 消失 + 最后一条消息文本连续 N 秒稳定"作为主判据，Copy 仅作加分信号。 | 请给出 Gemini 当前 DOM 中"生成结束"的最可靠信号（含 `aria-busy`/`data-*`/事件）。 |
| **P28** | `elapsed_sec` 从 `gen_start`（发送确认后）起算，不含 goto/输入/发送，且失败路径没有 meta，无法统计真实端到端耗时。 | 统一 `t0 = time.time()` 于函数入口；成功/失败都写 meta（含 `stage`）。 | — |
| **P29** | `log()` 仅 `print`，无 `logging`/无文件。诊断文档 §3F4 "无运行日志"因此**并未真正修复**，只是输出变多了。 | 增加 `logging.FileHandler(out_dir / ("run_%s.log" % RUN_ID))`，记录阶段与耗时。 | 是否需要把日志同时上报 MCP（`progress` 通知）？ |
| **P30** | 长度校验 `len(actual) < 0.98 * len(text)`：`inner_text` 会规范空白（连续空格/换行折叠），长文档天然比源文本短，可能恒定 <98% 而误判 `EXIT_INPUT`；3 万字符允许丢 600 字符也偏宽。 | 改用"去空白后比较 + 首尾各 200 字符匹配"，并对差异分类（截断 / 折叠）。 | 粘贴到 contenteditable 后，如何可靠区分"空白规范化"与"真实截断"？ |
| **P31** | `RUN_ID` 在模块导入时生成；同进程多次调用 `run_web_fallback` 会复用同一 ID，`fail_*.png` 互相覆盖。 | 改为函数内生成或 `uuid4`。 | — |
| **P32** | 300 s、45 s、20 s、10 s 全部硬编码，无 CLI/环境变量覆盖；无法针对不同长度文档调参。 | 增加 `--timeout`、`--goto-timeout`、`--retries`。 | 3–6 万字符文档的合理生成上限是多少？ |
| **P33** | `PASTE_JS` 用 `document.querySelector` 取**第一个** contenteditable，而 Python 侧 `editor` 用 Playwright 的第一个匹配；若页面存在隐藏的 contenteditable（如搜索框），两者可能不是同一元素。 | `PASTE_JS` 接收选择器索引或改由 `locator.evaluate` 传入元素句柄。 | — |
| **P34** | 文件头写"生成中（Stop 按钮或 aria-busy）"，实现里没有任何 `aria-busy` 查询，注释与代码不一致（同类问题在 P06 已出现过一次）。 | 删除该表述，或实现 `[aria-busy="true"]` 检测。 | — |
| **P35** | `main()` 未校验空文档；空文本会走完整个流程并在 `EXIT_INPUT`/`EXIT_TIMEOUT` 间摇摆（REST 侧已有校验，两通道行为不一致）。 | 入口处 `if not text.strip(): return 11`。 | — |

### 3.4 MCP 与测试（P36–P38）

| 标记 | 问题说明（现状 / 影响） | 建议修复 | 需 Gemini 裁决 |
|---|---|---|---|
| **P36** | `handle_tool_call` 只捕获 `GeminiApiError`；`ValueError`（空文档）、`FileNotFoundError`（路径错）、`PermissionError` 会冒泡到 `handle_jsonrpc_request` 的兜底 `except`，返回 `{"error": {"code": -32000, ...}}`，而正常错误返回 `{"content":[{text: "{\"status\":\"error\"…}"}]}`。**同一工具存在两种错误结构**，客户端需写两套解析。 | 在工具分支内统一 catch `Exception` → `{"status":"error","error_type":…}`；或全局改为 JSON-RPC error。 | MCP 规范下，工具业务错误应放在 `content` 还是 `error`？两种混用是否合规？ |
| **P37** | schema 仅有 `type: string`，未声明 `model` 默认值/枚举、未限制 `additionalProperties: false`；LLM 调用方容易传错参数名（如 `doc` 而非 `doc_path`）且无提示。 | 补充 `default`、`enum`、`description`；对必填做运行时校验。 | 是否应暴露 `max_retries`/`timeout_sec` 给调用方？ |
| **P38** | `test_09` 只覆盖两条路径：无 Key → 抛错；MCP 调用 → `status=error`。**未覆盖**：mock 成功路径（校验 reply 与 meta 落盘）、429 重试与退避、`MAX_TOKENS`、`promptFeedback` 拦截、401/403。测试名含 `offline`，但"成功路径可离线 mock"并未实现，覆盖率为 2/8。 | 用 `unittest.mock.patch("urllib.request.urlopen")` 构造 200/429/401/blocked 响应，断言 status、meta、重试次数。 | 是否需要引入 `responses`/`requests-mock` 类库，还是坚持 stdlib-only mock？ |

### 3.5 验收报告（P39–P41）

| 标记 | 问题说明（现状 / 影响） | 建议修复 | 需 Gemini 裁决 |
|---|---|---|---|
| **P39** | §1 表 C 行写 `10/10 OK（4.905 s）`。实测当前套件：`Ran 19 tests in 2.352s / OK`（v2 生产套件 9 条 + 离线套件 10 条）。报告数字停留在接入 Gemini 之前的版本，且未提及"15 工具"。这是"以过期数据背书"的典型问题。 | 更新为 19/19 并注明套件构成；新增"Gemini 通道"验收行，状态写"未联网验证"。 | — |
| **P40** | §2"代码变更"未记录：部署 `ATSV_5in1_Production_ZeroHuman_Kit_v2.0.zip` 覆盖后，硬化版 `atsv_four_step.rsc` 被回退为旧版，随后人工恢复并重编译（rc=0）。缺少该记录会导致后续复盘误判"宏一直是硬化版"。 | 增加"部署回退与恢复"小节，附重编译验证证据。 | — |
| **P41** | 报告未声明两项关键**未验证**：① REST 通道因 `GEMINI_API_KEY` 缺失从未真实联网；② 重写后的网页脚本仅做 `py_compile`/导入检查，未做端到端提交。这使"修复完成"的结论超出证据范围。 | 增加"未验证项与风险"表，明确标注"未经真实调用验证"。 | 在无 Key 情况下，是否有官方 sandbox/免费额度可用于最小验证？ |

### 3.6 工作区卫生（P42）

| 标记 | 问题说明（现状 / 影响） | 建议修复 | 需 Gemini 裁决 |
|---|---|---|---|
| **P42** | `sandbox_tests/gemini_submit.py`（69 行，硬编码文档路径、persistent profile）仍在原处，文件名与新脚本仅差 `_doc`，极易被误执行；`sandbox_tests/pw_profile/` 为已废弃的 Chrome profile 目录（含锁文件与缓存），与诊断文档附录 C 的"在用水位"矛盾。 | 旧脚本移入 `sandbox_tests/legacy/` 并在文件头加 `DEPRECATED`；`pw_profile` 归档或删除（需用户确认后执行）。 | 历史脚本应按"归档"还是"删除"处理（学术可追溯性 vs 工作区整洁）？ |

---

## 4. 未验证项与证据缺口（必须随报告一并提交）

| # | 未验证项 | 现状 | 风险 | 可执行的验证方式 |
|---|---|---|---|---|
| U1 | REST 通道真实联网 | 从未调用；`GEMINI_API_KEY` 在进程级与用户级均为空 | 客户端可能有未发现的协议/字段错误，`P13`–`P23` 均停留在静态审查 | 配置 Key 后执行 `python bridge\gemini_api_client.py <doc> <out>`，核对 `status/finish_reason/reply_chars` |
| U2 | 网页兜底端到端提交 | 重写后仅 `py_compile` + 导入检查；未真实跑通 | 选择器/判据（P27、P30、P33）未在真实 DOM 上校验 | 用一份 ≤3 万字符文档跑一次，检查 `EXIT_CODE=0` 与 `reply.txt/.meta.json` |
| U3 | 大文档上限 | 历史成功样本为 23,456 与 32,694 字符；本报告约 5.5 万字符，未测 | 可能在粘贴阶段被静默截断（P30）或 REST 侧 400（P21） | 二分法递增字符数，记录首次失败的阈值与页面提示 |
| U4 | 配额误判修复效果 | P24/P25 已改代码，但未在真实页面验证 | 克隆 body 方案可能因 DOM 变化失效 | 真实提交一次含"上限"字样的文档，确认不再返回 `EXIT_QUOTA` |
| U5 | MCP 在 Trae 下的 Key 继承 | 仅验证 stdio 握手 15 工具，未在 Trae 进程内调用 `gemini_consult_doc` | 部署到 Trae 后可能因环境变量缺失而全部失败（P20） | 在 Trae 中调用该工具（无 Key）应返回结构化 `status=error` 而非 -32000 |

---

## 5. 提交 Gemini 的裁决问题（在上述 42 项之外）

1. 第 3 部分中标注"需 Gemini 裁决"的 25 个问题，请逐条给出结论（可只答有分歧者）。
2. `P24` 的"克隆 body 后剔除对话节点"方案，在 Gemini 当前前端（含 shadow DOM / Web Components）下是否可靠？若不可靠，请给出官方语义信号（HTTP 状态、`aria-live` 区域、错误组件）。
3. `P13` 的截断检测：`gemini-2.5-flash` 默认 `maxOutputTokens`、单次输入上限、以及"长文档咨询"推荐的拆分粒度。
4. `P16` 的退出码细分是否值得（对自动化编排的价值）？还是应统一为"null 退出 + 结构化 JSON"？
5. `P20` 的 API Key 最小暴露方案（环境变量 / 凭据文件 / 密钥环），在无人值守 MCP 场景下的推荐做法。
6. `P36` 的 MCP 错误语义：业务错误放 `content` 还是 JSON-RPC `error`，哪种更符合 2024-11-05 规范？
7. `P38` 的离线 mock 方案：stdlib-only 是否足够，还是应引入 `responses`？
8. 本报告将 5.5 万字符提交给网页访客模式是否可行？若不可行，建议的分批策略（按 §1/§2/§3 切分 / 按文件切分 / 仅提交 §2+§3）。

---

## 6. 附录：自查命令与实测输出

```powershell
# 1) 全量离线回归（实测）
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
# 输出：Ran 19 tests in 2.352s / OK

# 2) 文件规模实测（用于核对 P01/P02）
.\.venv\Scripts\python.exe -c "from pathlib import Path; [print(p, len(Path(p).read_text(encoding='utf-8-sig').splitlines())) for p in ['sandbox_tests/gemini_submit.py','sandbox_tests/gemini_submit_doc.py','bridge/gemini_api_client.py','ATSV_Gemini交互链路_失败链路梳理_20261125.md','mcp/atsv_mcp_server.py']]"
# 输出：
# sandbox_tests/gemini_submit.py 69
# sandbox_tests/gemini_submit_doc.py 229（修复前）→ 243（修复后）
# bridge/gemini_api_client.py 127
# ATSV_Gemini交互链路_失败链路梳理_20261125.md 355
# mcp/atsv_mcp_server.py 107

# 3) 修复后语法校验
.\.venv\Scripts\python.exe -c "import ast; ast.parse(open('sandbox_tests/gemini_submit_doc.py', encoding='utf-8').read()); print('AST_OK')"
# 输出：AST_OK
```

> 自查结论：**代码层面**仅 1 项阻断缺陷（P24，连同其同源的 P25）已修复；**文档层面**存在系统性滞后（P01–P12），若直接提交将把过期结论当作事实；**验证层面**存在 5 项关键空白（U1–U5），不得宣称"已可用"。
