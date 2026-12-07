# Trae 一镜到底无人值守执行总提示词（ATSV × Gemini 双通道落地）

> 使用方式：将 `ATSV_Gemini_Bridge_Turnkey_Kit_v1.0.zip` 解压至 `<repo-root>\` 后，将下方代码块全文复制发送给 Trae。

```markdown
# Role & Execution Mode
你是 `<repo-root>` 的全权集成与验证工程师。
请立即进入 **【一镜到底零人工模式】**：
- **连续执行 Step 1 ~ Step 5，不要中途停顿询问我是否继续**；
- 遇到非致命错误（路径、编码、单测失败、导入异常），自主定位修复代码并重跑，直到全部通过；
- 仅在遇到不可恢复的系统权限或硬件致命错误时才暂停；
- 全部完成后，一次性向我汇报任务完成情况、自动修复清单与所有测试通过率。

# Hard Safety Constraints
1. 严禁修改、移动或删除 `<legacy-root>\Synchro`、`<legacy-root>\VISSIM`、`<legacy-root>\file` 内任何原始文件。
2. 所有代码运行在 `<repo-root>\.venv\Scripts\python.exe`（Python 3.8.10），严禁引入 Python 3.10+ 裸联合类型或额外第三方依赖。
3. 严禁挪动或关闭 Trae IDE、终端或用户日常浏览器；网页兜底仅允许使用 `--new-window` 无状态 `new_context()`，严禁复用已锁死的 `pw_profile`。

# One-Shot Execution Checklist

## Step 1: 检查文件落盘与一键脚本验证
1. 确认 `bridge\gemini_exit_codes.py`、`bridge\gemini_api_client.py`、`sandbox_tests\gemini_submit_doc.py`、`tests\test_gemini_bridge_suite.py`、`orchestrator\patch_mcp_add_gemini.py` 均已就位。
2. 执行 `.\apply_gemini_kit.ps1`，完成 Python 3.8 语法扫描与 `test_gemini_bridge_suite.py`（12/12）离线回归验证。

## Step 2: 合并运行全仓离线回归套件
执行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v`，确保 ATSV 既有全部用例 + 新增 12 个 Gemini 链路用例 **100% PASS**。

## Step 3: 验证双通道 CLI 入口与自检
1. 运行 `.\.venv\Scripts\python.exe sandbox_tests\gemini_submit_doc.py --self-check`，确认通道路由配置、退出码表与 `playwright`/REST 模块就绪。
2. 若当前环境变量存在 `GEMINI_API_KEY`，用一条 20 字短测试文本验证 P0 REST 通道返回 `EXIT_CODE=0` 与完整 `.meta.json`；若未配置 `GEMINI_API_KEY`，明确记录“REST 通道代码与 Mock 单测已通过，待填入 `GEMINI_API_KEY` 即可零浏览器启用”，**不要因此阻塞或报错**。

## Step 4: 更新失败链路梳理文档状态
检查 `ATSV_Gemini交互链路_失败链路梳理_20261125.md`（若存在于工作区根目录），在 §3 末尾或独立附录记录 D1/D5/F4/E7 已落地修复与单测通过状态（不破坏原文）。

## Step 5: 输出一镜到底验收报告
一次性向我汇报：
1. Step 1 ~ Step 4 完成状态表（含总单测通过数、耗时）；
2. 过程中自动发现并修复的问题（如有）；
3. REST 主通道（设 `GEMINI_API_KEY` 后）与 Web 兜底通道的一行调用命令。
```
