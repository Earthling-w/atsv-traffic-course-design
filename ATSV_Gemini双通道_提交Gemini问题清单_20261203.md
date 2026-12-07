# ATSV × Gemini 双通道：提交 Gemini 的问题清单（v1.2 续跑校订版）

> 版本：v1.2（2026-12-05）。本版同步 2026-12-03 Kit 裁决合并后的代码状态，并替代同文件 v1.1 及初稿 `ATSV_Gemini双通道_现存问题咨询_20261202.md`。
> 用途：本人不直接调用 Gemini，本清单由使用者手动转交 Gemini，请对下列设计决策进行裁决 / 确认 / 补充验证方案。
> 状态口径：I01–I11 均已落地并有离线回归覆盖；本清单将其改写为“已落地，请确认”。I12 的离线策略已落地，并于 2026-12-05 按用户授权执行 **1 次零重试** `--verify-live-minimal` 探活；页面导航超时（`exit=10`），DOM 策略与 verdict 未命中，REST 因无 Key 记为 `skipped_no_api_key`。I12 **不记为通过**，仍需有效网络/登录态下的复验方案。

---

## 0. 提交前提（请 Gemini 知悉）

- 项目：`<repo-root>`（ATSV v2.0 五合一交通仿真编排套件）。
- 双通道：P0 官方 REST（`bridge/gemini_api_client.py`）；P1 网页兜底（`sandbox_tests/gemini_submit_doc.py` + Playwright + Chrome）。
- MCP：`mcp/atsv_mcp_server.py`，当前对外 **16 个工具**，Gemini 咨询为异步提交 + 轮询。
- 运行环境：Windows 11 / Python 3.8.10（项目 `.venv`）/ 仅标准库 + playwright 1.48.0。
- 凭据：`GEMINI_API_KEY` **为空**；REST 通道**从未真实联网**；网页通道仅执行 1 次最小探活且导航超时失败。桥接结论仍以离线实现与离线回归为基准，真实页面行为尚未验证通过。
- 回归证据（2026-12-05 复跑）：
  - `python -m unittest discover -s tests -p "test_*.py"` → **Ran 51 tests, OK**；
  - `python -m unittest tests.test_gemini_bridge_suite -v` → **Ran 12 tests, OK**；
  - `python sandbox_tests/gemini_submit_doc.py --self-check` → Python 3.8.10 / 无 Key / 默认 `web` / `resume_default=false` / `safe_chunk_max_chars=18000` / `idle_stall_fast_fail_sec=60`。
  - 说明：在缺少 `docx`/`numpy` 的其它解释器（如 3.13）下 discovery 会出现 4 个导入错误，属环境依赖差异；回归口径以项目 `.venv`（Python 3.8.10）为准。
- 统一码表：`0 OK / 10 NET_OR_HTTP_5XX / 11 INPUT_OR_HTTP_400_404 / 12 SEND_FAIL_OR_AUTH_401_403_MISSING_KEY / 13 TIMEOUT_OR_EMPTY / 14 REFUSED_OR_SAFETY / 15 ERROR_REPLY / 16 TRUNCATED_MAX_TOKENS / 20 QUOTA_OR_RATE_LIMIT_429`。
- 2026-12-04 的 Phase 3 与 ArcGIS 公交 kit 属于仿真/制图链路，未改动上述桥接核心文件，也未改变 I01–I12 的状态。

---

## A. 码表与退出码语义（优先级：高；影响全部调用方与批处理判定）

### Q1（对应 I02）缺 Key 的退出码归属
- **已落地方案**：无 `GEMINI_API_KEY` 时 REST 直接返回 `exit 12`（AUTH 类），`meta.status="missing_api_key"`，`auth_subreason="missing_api_key"`；不发起网络请求。旧修复方案文档 §11.4 的 MCP 契约行曾记为 `11`。
- **请裁决**：配置缺失归 `12` 还是 `11`？若维持 `12`，是否需要同步修订旧文档表述，并让网页兜底通道在无可用登录态时沿用同一语义？

### Q2（对应 I04）HTTP 状态码映射与 403 细分
- **已落地方案**：`400/404 → 11`，`401/403 → 12`，`429 → 20`，其余（含 5xx、网络异常）`→ 10`；403/401 的 `meta.auth_subreason` 已能区分 `api_not_enabled`（如 `SERVICE_DISABLED` / `has not been used`）与 `invalid_or_forbidden_key`。
- **请裁决**：`404` 归 `11`、`403` 归 `12` 是否符合 Gemini API 的实际语义？`auth_subreason` 这两个取值是否足够，还是应补充 `api_key_revoked`、`project_not_allowed` 等状态？

### Q3（对应 I06）截断的独立退出码与原因优先级
- **已落地方案**：`finishReason=MAX_TOKENS`、超时仍 busy、奇数个代码围栏、超长且尾部为逗号/括号等均进入 `verdict=truncated`，返回 `exit 16`；`meta.truncation_priority` 按置信度排序，`matched` 给出首要原因。
- **请裁决**：`16` 独立于 `0` 是否合适？上述四类信号的优先级是否合理；批处理脚本只读退出码时，是否需要额外字段区分“确认截断”与“疑似截断”？

### Q4（对应 I07）空结果码的通道统一
- **已落地方案**：REST `candidates=[]` 且无 `blockReason` → `13`（`status=empty_candidates`）；网页回复生成结束但文本为空 → `13`。两者已统一。
- **请裁决**：空结果统一为 `13` 是否最贴切？`13` 与 `15 ERROR_REPLY`、`14 REFUSED_OR_SAFETY` 的边界是否需要在文档中固定，避免“模型返回错误文本”和“无内容”被混判？

---

## B. 回复裁决与检测健壮性（优先级：高；影响误判率与配额消耗）

### Q5（对应 I03）拒答判定的防误杀
- **已落地方案**：拒答短语命中仅在 `len<800` 且前 400 字内生效；若其后 250 字窗口出现中英文转折/助益标记（如 `但可以`、`以下是`、`but I can`、`based on what you`），则**不判** `refused`。REST 的 `finishReason=SAFETY/RECITATION/...` 优先判 `14`。
- **请裁决**：该窗口策略能否兼顾真实拒答与“我不能直接访问文件，但可以基于提供内容分析……”式开场？中英文标记覆盖是否还有常见漏项？

### Q6（对应 I05）耗时统计字段
- **已落地方案**：`meta` 保留 `attempt_elapsed_sec`、`total_elapsed_sec`、`attempt_history[]`（逐次 HTTP 码/错误/耗时）与 `attempts`；缺 Key 时两者为 `0.0` 且 `attempt_history=[]`。
- **请裁决**：是否满足诊断与告警需要？是否应补充队列等待时长、退避时长汇总，或按通道统一字段名？

### Q7（对应 I08）访客配额与停摆信号
- **已落地方案**：7 类 DOM 选择器 + 关键词（`达到上限 / 请登录 / rate limit / too many requests / limit reached` 等）+ 网络 `429` 兜底；另加 `IDLE_STALL_FAST_FAIL_SEC=60`——无新回复且不 busy 持续 60 秒即返回 `EXIT_QUOTA` 并保存失败快照，避免 300 秒空等。
- **请裁决**：Gemini 访客页面在触发配额时**稳定可编程**的信号究竟是什么？60 秒阈值是否过短/过长？关键词与 429 兜底是否足够，是否应增加更保守的双重确认以避免误杀慢响应？

### Q8（对应 I09）copy-anchor 的取法约束
- **已落地方案**：取最后一个可见复制按钮，向上最多 6 层寻找祖先，要求祖先为 model-scoped（含 `[data-message-author-role='model']` / `[aria-live]` / `message-content` / `model-response`），且排除 composer 与含用户提问的容器；**已移除旧版 `depth<=2` 放宽兜底**，单测明确断言该字符串不存在。
- **请裁决**：严格约束是否足以避免用户原文混入回复、污染 D5 裁决与落盘？是否需要额外的“必须含 `aria-live`/时间戳”硬条件；在页面改版导致全部策略失效时，应返回 `13` 还是显式锚点失败码？

---

## C. 架构与契约（优先级：中；影响 MCP 集成方与既有调用方）

### Q9（对应 I01）MCP 异步化与任务清理
- **已落地方案**：`ThreadPoolExecutor(max_workers=2)`；`gemini_consult_doc` 提交即返回 `job_id` + `status=accepted_async`，由 `gemini_job_status` 轮询；新增 `JOB_TTL_SEC=1800`、`JOB_MAX_RECORDS=100`，`prune_expired_jobs()` 清理已完成/失败超 30 分钟任务，记录 `created_at`/`finished_at`；当前工具总数保持 **16**。
- **请裁决**：该“后台线程 + 轮询”最小改造是否可接受？`max_workers=2` 是否足够，TTL 30 分钟与 100 条上限是否合理；是否需要任务取消、超时强制结束与运行中任务的清理策略？

### Q10（对应 I11）工具命名取舍
- **已落地方案**：保留 `gemini_consult_doc`，同时提供兼容别名 `gemini_ask_doc`，两者共用同一处理逻辑；工具名清单仍为 16 个。
- **请裁决**：双别名共存是否合适，还是应统一为单一名称并保留迁移期别名？改名会影响既有调用方与回归断言，请给出推荐取舍与弃用路径。

---

## D. 状态管理（优先级：低；影响目录整洁与可维护性）

### Q11（对应 I10）state 落盘与清理策略
- **已落地方案**：仅 `resume=True` 时写 `state_<sha12>.json`；默认不落盘且忽略旧状态；`clean_stale_state_files` 清理 24 小时过期的 `state_*.json` / `partial_*.txt` / `*.tmp`；提供 `--clean-state` 手动入口。
- **请裁决**：该策略是否合理？是否需要自动清理开关、保留时长建议，或把清理结果写入结构化日志以便审计？

---

## E. 实跑验证（优先级：待决策；唯一尚未通过的环节）

### Q12（对应 I12）真实页面最小验证路径与输入上限
- **当前状态**：
  - 已落地：6 条 DOM 策略 + 3 个 verdict 的纯函数单测；`SAFE_CHUNK_MAX_CHARS=18000`，`split_markdown_safely()` 按 `## ` 切分并标注 `[Part i/n]`；`--verify-live-minimal` 提供一次性 60 字探活入口（`STATUS: OK / ECHO: ATSV_V1_00`）。
  - 已执行 1 次（2026-12-05，零重试）：`--verify-live-minimal` 在 `https://gemini.google.com/app` 导航阶段 `net::ERR_TIMED_OUT`，`exit=10`，`elapsed_sec=37.1`，`http_429_seen=false`，`reply_len=0`；快照见 `sandbox_tests/fail_20261205_010323.err.txt`。6 策略/3 verdict 仍未真实命中；访客单条输入上限未知（24,675 字符曾成功，62k 未测）；REST 因无 Key 记为 `skipped_no_api_key`。
- **请给出 / 裁决**：
  1. 在**无 API Key**、且**尽量少消耗访客配额**的前提下，完成一次 `--verify-live-minimal` 的最小验证路径：应观察哪些字段（策略名、文本、HTML、HTTP 429、退出码、快照），如何判定命中与如何避免重复提交；
  2. 18,000 字符安全分段阈值是否可接受；超限时应截断、拒绝还是自动分片合并，合并时如何保留 `[Part i/n]` 上下文；
  3. 是否建议在具备有效网络/登录态的会话中再次授权一次真实提交；当前失败不应自动重试，且在复验前本项保持“未通过”。

---

## 附：编号、主题与优先级总览

| 编号 | 主题 | 优先级 | 当前状态 | 对应问题 |
|---|---|---|---|---|
| I02 | 缺 Key 退出码 | 高 | 已落地，待确认 | Q1 |
| I04 | HTTP 映射 / 403 细分 | 高 | 已落地，待确认 | Q2 |
| I06 | 截断码与优先级 | 高 | 已落地，待确认 | Q3 |
| I07 | 空结果码统一 | 高 | 已落地，待确认 | Q4 |
| I03 | 拒答防误杀 | 高 | 已落地，待确认 | Q5 |
| I05 | 耗时字段 | 高 | 已落地，待确认 | Q6 |
| I08 | 配额 / 停摆信号 | 高 | 已落地，待确认 | Q7 |
| I09 | copy-anchor 约束 | 高 | 已落地，待确认 | Q8 |
| I01 | MCP 异步与清理 | 中 | 已落地，待确认 | Q9 |
| I11 | 工具命名 | 中 | 已落地，待确认 | Q10 |
| I10 | state 清理 | 低 | 已落地，待确认 | Q11 |
| I12 | 真实页面 / 输入上限 | 待决策 | 单次实跑失败（`exit=10` 导航超时），DOM/verdict 未命中，待有效网络/登录态复验 | Q12 |
