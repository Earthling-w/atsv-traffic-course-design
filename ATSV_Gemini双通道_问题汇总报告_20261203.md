# ATSV × Gemini 双通道：问题汇总报告（v1.2 续跑校订版）

> 版本：v1.2（2026-12-05）。配套交付物：`ATSV_Gemini双通道_提交Gemini问题清单_20261203.md`。
> 本报告说明问题背景、进度、当前状态与结论，供使用者把问题清单转交 Gemini 时同步参考。口径以当前源码与 2026-12-05 实跑证据为准。

---

## 1. 问题背景与核对范围

ATSV v2.0 通过 Gemini 双通道桥接完成文档咨询与课设辅助：

- **P0 REST 主通道**：`bridge/gemini_api_client.py`，零第三方依赖，Python 3.8 标准库实现。
- **P1 网页兜底通道**：`sandbox_tests/gemini_submit_doc.py`，Playwright 驱动 Chrome，处理 D1（DOM 探测）、D5（回复裁决）、F4（阶段日志）、E7（状态文件）。
- **MCP 集成**：`mcp/atsv_mcp_server.py`，对外 16 个工具，Gemini 咨询改为异步提交 + 轮询。

此前初稿 `ATSV_Gemini双通道_现存问题咨询_20261202.md` 把 I01–I11 写成开放问题，与随后修复的代码脱节。2026-12-03 已产出 v1.1 校订版；此后又合入 Kit 的 Q7/Q8/Q9/Q12 裁决。本次续跑重新核对源码、复跑回归与自检，并把两份交付物同步到当前状态。

**范围边界**：2026-12-04 的 Phase 3 Synchro/SimTraffic/VISSIM 修复与 ArcGIS 公交空间分析属于仿真/制图链路，未改动 `bridge/`、`mcp/atsv_mcp_server.py`、`sandbox_tests/gemini_submit_doc.py` 的桥接核心，也未改变 I01–I12 的结论；本报告不把它们计入 Gemini 桥接问题，也不把失败的真实联网/网页探活记为通过。

---

## 2. 当前进度梳理

### 2.1 已完成步骤

| 步骤 | 内容 | 结果 |
|---|---|---|
| 历史核对 | 读取 12-02 / 12-03 / 12-04 工作日志与 v1.1 交付物 | 确认 v1.1 之后的 Kit 合并未被反映在旧报告中 |
| 源码核对 | 逐项核对 I01–I12 在 `bridge/`、`mcp/`、`sandbox_tests/` 的真实实现 | I01–I11 已落地；I12 的离线逻辑已落地，单次实跑失败（导航超时） |
| 全量回归 | `.venv/Scripts/python.exe -m unittest discover -s tests -p "test_*.py"`（Python 3.8.10） | **Ran 51 tests, OK**；旧报告的 45 项已过期 |
| 桥接专项 | `.venv/Scripts/python.exe -m unittest tests.test_gemini_bridge_suite -v` | **Ran 12 tests, OK** |
| 入口自检 | `.venv/Scripts/python.exe sandbox_tests/gemini_submit_doc.py --self-check` | Python 3.8.10 / 无 Key / 默认 `web` / `resume_default=false` / `safe_chunk_max_chars=18000` / `idle_stall_fast_fail_sec=60` / 码表含 16 |
| 裁决合并核对 | 检查 Q7/Q8/Q9/Q12 在源码与测试中的落地证据 | 60s 停摆快失败、严格 copy-anchor、TTL 1800s / 100 条上限、18k 分段与最小探活入口均存在 |
| 清单校订 | 按“已落地待确认 / 待决策实跑”重新措辞，按主题和优先级归类 | Q1–Q12 已更新为 v1.2 |
| 报告校订 | 同步进度、状态、一致性结论、信息缺失与决策点 | 本文件 |

### 2.2 仍待处理 / 待决策事项

- **I12 真实页面探活已执行 1 次但未通过**：2026-12-05 按授权运行零重试 `--verify-live-minimal`，页面导航 `net::ERR_TIMED_OUT`、`exit=10`、`elapsed_sec=37.1`、无 429、无回复；6 条 DOM 策略与 3 个 verdict 仍未在真实页面命中。该项保持“未通过”，不得记为通过。
- **REST 联网未验证**：`GEMINI_API_KEY` 为空，REST 行为均为离线 mock；真实 HTTP 码表、退避、超时与 403 子原因尚未在线确认。
- **访客输入上限未知**：24,675 字符曾成功，62k 未测；18k 分段为保守逻辑，真实超限表现未知。
- **是否允许消耗访客配额**：真实提交一次最小探活会占用访客额度；在用户明确授权前不执行，已列为 Q12 的决策点。
- **初稿状态**：`ATSV_Gemini双通道_现存问题咨询_20261202.md` 的“现状描述”已被本版替代，建议在使用材料中标注其历史状态。

---

## 3. 问题状态总表（I01–I12）

| # | 问题 | 严重度 | 代码状态与证据 | 对应问题 |
|---|---|---|---|---|
| I01 | MCP 同步阻塞 | 高 | **已修复**：`ThreadPoolExecutor(max_workers=2)` + `job_id` / `gemini_job_status`；TTL 1800s、100 条上限、`prune_expired_jobs()`；工具数 16。证据：`mcp/atsv_mcp_server.py` | Q9 |
| I02 | 缺 Key 退出码不一致 | 高 | **已修复**：无 Key → `exit 12`，`status/auth_subreason=missing_api_key`。证据：`bridge/gemini_api_client.py` | Q1 |
| I03 | 拒答误判 | 高 | **已修复**：拒答短语 + 250 字转折窗口；REST `finishReason` 安全类优先判 14。证据：`bridge/gemini_exit_codes.py::classify_reply` | Q5 |
| I04 | 404 归码错误 | 中 | **已修复**：400/404 → 11；401/403 → 12；403 再细分 `api_not_enabled` / `invalid_or_forbidden_key`。证据：`bridge/gemini_api_client.py` | Q2 |
| I05 | 耗时统计失真 | 中 | **已修复**：`attempt_elapsed_sec` + `total_elapsed_sec` + `attempt_history[]` + `attempts`。证据：`bridge/gemini_api_client.py` | Q6 |
| I06 | 截断不可见 | 中 | **已修复**：`exit 16`、`truncation_priority`、`matched`；四类截断信号有顺序。证据：`bridge/gemini_exit_codes.py` | Q3 |
| I07 | 空结果码不一致 | 中 | **已修复**：REST 空候选与网页空回复统一 `13`。证据：`bridge/gemini_api_client.py`、submit 网页路径 | Q4 |
| I08 | 配额横幅漏检 | 中 | **已修复**：7 类选择器 + 关键词 + HTTP 429；新增 60 秒无进展快失败返回 `20` 并保存快照。证据：`sandbox_tests/gemini_submit_doc.py` | Q7 |
| I09 | copy-anchor 误锚 | 中 | **已修复**：严格 model-scoped 祖先、排除 composer/user turn；旧 `depth<=2` 放宽已移除并有测试断言。证据：`sandbox_tests/gemini_submit_doc.py::RESPONSE_PROBE_JS` | Q8 |
| I10 | state 文件累积 | 低 | **已修复**：仅 `resume=True` 落盘、24h 过期清理、`--clean-state`。证据：`sandbox_tests/gemini_submit_doc.py` | Q11 |
| I11 | 工具名不一致 | 低 | **已修复**：`gemini_consult_doc` + 兼容别名 `gemini_ask_doc`，共用同一处理逻辑。证据：`mcp/atsv_mcp_server.py` | Q10 |
| I12 | 实跑缺口 | 待决策 | **单次实跑失败**：6 策略 / 3 verdict 单测通过，18k 分段与 `--verify-live-minimal` 已实现；2026-12-05 探活 `exit=10` 导航超时，DOM/verdict 未命中，REST 无 Key 跳过，输入上限未验证 | Q12 |

---

## 4. 代码与文档一致性核对结论

### 4.1 v1.1 已纠正的三处不一致

1. **问题现状过时**：初稿把 I01–I11 写成开放问题；代码实际已修复，v1.1 起改为“请确认已落地方案”。
2. **回归用例数不符**：初稿记载 33 项；v1.00 扩容后为 45 项，本次续跑实测 **51 项**。
3. **I02 章节引用偏差**：缺 Key → 11 的旧表述在修复方案 §11.4，不在 §11.5；当前代码统一为 12。

### 4.2 本次 v1.2 同步的六处变化

1. **回归口径**：45 → **51**（新增 Kit 裁决测试），并补充桥接专项 12/12 与自检参数。
2. **Q2**：新增 403 子原因 `api_not_enabled` / `invalid_or_forbidden_key` 及离线断言，旧清单未覆盖。
3. **Q3**：`meta.truncation_priority` 已落地，旧清单只描述“截断原因优先级”请求，未反映字段存在。
4. **Q7**：新增 `IDLE_STALL_FAST_FAIL_SEC=60` 停摆快失败，解决旧清单“300 秒空等”的担忧，但真实阈值仍待确认。
5. **Q8**：旧清单仍在问“`depth<=2` 放宽是否引入误锚”；代码已**移除**该兜底，问题改为确认严格锚点是否足够。
6. **Q9 / Q12**：MCP 增加 TTL 1800s / 100 条上限；网页通道增加 18k 分段与一次性探活入口。两者均仍待真实场景裁决。

**结论**：当前桥接代码与 v1.2 交付物在状态、证据和措辞上自洽；v1.1 及更早文档中的用例数、Q8 兜底描述与 Q12 状态已不适用于当前代码。

---

## 5. 信息缺失、决策点及影响

| 缺失 / 决策项 | 影响 | 当前处置 |
|---|---|---|
| `GEMINI_API_KEY` 为空 | REST 的码表、退避、超时、403 子原因只有离线 mock 证据 | 在清单前提与 Q1–Q4 / Q6 标注；待有 Key 后补一次真实联网验证 |
| 网页通道仅完成 1 次失败探活 | 6 策略、3 verdict、配额信号、copy-anchor 命中仍未经真实页面验证 | 作为 Q12 提交；单次导航超时不记为通过，不自动重试 |
| 访客单条输入上限未知（24,675 成功 / 62k 未测） | 大文档可能被截断、拒绝或静默丢弃 | 已采用 18k 保守分段；真实阈值与超限表现列为 Q12 第 2 问 |
| 是否在有效网络/登录态下再做一次授权探活 | 决定能否验证 DOM 策略、verdict 与输入上限 | 列为 Q12 第 3 问；当前失败不自动重试，页面未加载故未消耗访客配额 |
| 旧初稿与代码状态不一致 | 直接转交旧稿会让 Gemini 基于过时前提给建议 | v1.2 清单与本报告已替代旧稿，建议标注其历史状态 |
| 回归结果依赖解释器 | 缺 `docx`/`numpy` 的解释器会报 4 个导入错误，易被误读为回归失败 | 回归口径固定为项目 `.venv`（Python 3.8.10）；其它解释器差异不作为代码缺陷 |

---

## 6. 结论与下一步

1. I01–I11 共 11 项桥接问题已在代码中落地，并由 **51 项离线回归（含桥接专项 12 项）**覆盖；`--self-check` 显示码表完整、默认 web、无 Key、18k 分段与 60s 停摆阈值生效。
2. 面向 Gemini 的问题清单已按主题和优先级整理为 **Q1–Q12**：Q1–Q11 请确认已落地方案，Q12 请求给出最小真实验证路径、输入上限处置与授权建议。
3. 真正未闭环的只有 **I12 实跑链路**及依赖它的 REST 联网、访客输入上限。2026-12-05 已完成 1 次授权零重试探活但导航超时失败，已如实标注为“单次实跑未通过 / 待决策”，没有以离线单测或失败探活替代真实验证通过。
4. 建议下一步顺序：先将两份 v1.2 交付物连同单项探活记录转交 Gemini 获取裁决；在具备有效网络/登录态且再次获得授权后再决定是否复验；有 API Key 后另补一次 REST 真实联网验证。

**交付物**：
- `ATSV_Gemini双通道_提交Gemini问题清单_20261203.md`（Q1–Q12，按主题 + 优先级归类）
- `ATSV_Gemini双通道_问题汇总报告_20261203.md`（本报告）
