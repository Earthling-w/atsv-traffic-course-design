# Q1–Q12 逐条技术裁决与 Workbuddy 纠偏清单 (v1.00)

## 一、对 Workbuddy 本次报告的 3 项直接指正

1. **主线跑偏**：当前首要目标是完成**长安大学海亮·新英里（HXL）交通仿真课设实机运行**（攻破 Synchro 8/8 `.syn` 落盘与 VISSIM 2026 Student 实机出 `.results\*.db`），而非反复润色 Gemini 桥接文档。I01–I11 既已 45/45 通过回归，应立即冻结桥接层，全力回到交通仿真课设。
2. **违反用词红线**：Workbuddy 在两份报告标题中擅自使用了禁止出现的终止类字眼，本套件所有文件已统一规范为 `v1.00` 阶段标识。
3. **仅存 4 处微小代码打磨**：已在本套件中直接生成实体代码文件，无需再发文档讨论，直接覆盖运行测试即可。

---

## 二、Q1–Q12 逐条权威裁决

| 题号 | 对应编号 | 裁决结论 | 代码落地状态 |
| :---: | :---: | :--- | :--- |
| **Q1** | I02 | **维持 `12` (`EXIT_SEND_OR_AUTH`)**。缺失 API Key 本质是凭据鉴权不可用，不是用户文档输入错误；旧文档 §11.4 同步更正为 `12`。 | 已锁定 `bridge/gemini_exit_codes.py` |
| **Q2** | I04 | **`404 -> 11`、`401/403 -> 12` 正确**。无需为 `403` 单独新增退出码，在 `meta.auth_subreason` 中区分 `"api_not_enabled"` 与 `"invalid_or_forbidden_key"` 即可。 | 已在 `bridge/gemini_api_client.py` 补齐 `auth_subreason` |
| **Q3** | I06 | **赞成截断独立为 `16` (`EXIT_TRUNCATED`)**，且保留已生成半篇内容落盘供排障；`meta.truncation_priority` 按 `finishReason:MAX_TOKENS > still_busy > unclosed_code_fence > tail_punctuation` 排序。 | 已在 `bridge/gemini_exit_codes.py` 实装 |
| **Q4** | I07 | **赞成统一为 `13` (`EXIT_TIMEOUT_OR_EMPTY`)**，与 `15`（`ERROR_REPLY`：模型返回了系统错误文本）严格区分。 | 已锁定 |
| **Q5** | I03 | **策略有效**。REST 通道中 `finishReason=SAFETY` 已优先于文本判定；转折词表再补 `不过我 / 下面给出 / here is / here are / we can`。 | 已在 `bridge/gemini_exit_codes.py` 扩充 |
| **Q6** | I05 | **双字段 `attempt_elapsed_sec` + `total_elapsed_sec` 足够**，外加轻量 `attempt_history` 列表记录每次耗时与 HTTP 码，不影响既有诊断逻辑。 | 已在 `bridge/gemini_api_client.py` 补齐 |
| **Q7** | I08 | 网页端无官方稳定配额 class，**网络 `429` 监听 + 7 类横幅 + 60 秒无新字节且无 `busy` 提前快速失败**是最佳组合，彻底避免 300 s 空等。 | 已在 `sandbox_tests/gemini_submit_doc.py` 实装 `idle_stall_sec=60` |
| **Q8** | I09 | **移除 `depth <= 2` 放宽兜底**（易误锚到含用户提问的公共父节点），严格要求匹配 `model-scoped` 且 `!hasUserTurn(p)` 且 `!isComposer(p)`。 | 已在 `sandbox_tests/gemini_submit_doc.py` 修正 |
| **Q9** | I01 | **最小异步改造正确，不破坏 16 工具契约**；`max_workers=2` 足够，补充 **已完成任务 30 分钟 TTL 自动清理 + 最多保留 100 条** 防止常驻内存增长。 | 已在 `mcp/atsv_mcp_server.py` 实装 |
| **Q10** | I11 | **保留 `gemini_consult_doc` + `gemini_ask_doc` 双别名共存**，零破坏性兼容既有调用方与回归测试。 | 已锁定 |
| **Q11** | I10 | **仅 `resume=True` 时写 state + 24h 自动清理 + `--clean-state` 完全合理**，保持默认 `resume=False`。 | 已锁定 |
| **Q12** | I12 | ① **最小真实验证（仅耗 1 次访客请求）**：用 `--verify-live-minimal` 发送 1 条 60 字结构化测试指令，单次同时验证 `dom_strategy` 命中、`ok` 裁决、耗时与零 state 残留；② **安全分段**：单段上限 **`18,000` 字符**，按 Markdown 二级标题 `## ` 切分并自动保留上下文摘要头（`split_markdown_safely()`）。 | 已在 `sandbox_tests/gemini_submit_doc.py` 实装 |
