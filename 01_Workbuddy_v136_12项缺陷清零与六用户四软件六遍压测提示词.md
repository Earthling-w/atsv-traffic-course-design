请按以下三阶段严格执行 ATSV v1.36 增量合入、12 项新缺陷清零复验与六用户 × 四软件（24 遍）破坏性 UAT（全程纯增量、零覆盖 `v1.05~v1.35` 受保护文件，Python 3.8.10 兼容，仓库既有文件 0 字节改动）：

### 阶段一：纯增量落盘与三重门禁
1. 先对 `<repo-root>` 做前置 SHA-256 指纹快照。
2. 将 `ATSV_v136_ZeroLeak_And_6User_UAT_Kit.zip` 内全部新增 `*_v136*` 模块、`presets/manifest_v136.json`、`tests/test_atsv_v136_zero_leak_and_6user.py`、`init_git_v136.cmd` 按零覆盖方式合入（同名 `__init__.py` 保留仓库原版）。
3. 使用 `.venv\Scripts\python.exe` 运行：
   - `-m unittest discover -s tests -p "test_atsv_v136_*.py" -v`（预期 **10/10 OK**）
   - `-m unittest discover -s tests`（预期全量回归 **347 + 10 = 357/357 OK**）
   - `scan_py38_v136('.', '_v136')` 与 `scan_shell_ascii_v136('.')`（确认 0 违规且非空扫描，并做空目录反证 `ok=False`）。

### 阶段二：12 项新缺陷（P-01–P-12）+ 2 项 PARTIAL + 残留项逐条消杀复验
编写 `scripts/atsv_p12_reverify_v136.py`（命名含 `_v136` 以纳入 Py3.8 门禁扫描面），逐条用实测代码复验：
- **P-01 / N-01**：`1.5倍`、`2.5 s`、`3.0%` 与日期行不再报 `orphan_heading_risk`；
- **P-02**：文件夹改名 `.docx`、截断 zip、空 `document.xml` 均返回 `ATSV-DOCX-INVALID-OOXML`，零裸异常；
- **P-03 / P-04**：删双份清单后重跑降级图件可清旧图且保留 `week3_report.docx` / `handnote.txt`，上抛 `removed_stale`；源目录不存在返回 `ATSV-ARC-SOURCE-MISSING`；
- **P-05**：目标内同名目录 `TIMING.csv/` 返回 `ATSV-SYN-TARGET-NOT-FILE`，绝不静默嵌套；
- **P-06 / P-07 / P-12**：`src_dir=""` / `pub_dir=""` / `target_dir=""` 在隔离 CWD 中执行均返回结构化错误码且 CWD 0 新增文件；
- **P-08 / S3-12**：嵌套括号 `Xifeng Rd. (North (old))` 归一为 `xifeng_rd`；真实 24 走廊 B01 同时输出 `coverage_ratio_raw`（`16/24=0.6667`）与 `coverage_ratio_grouped`（`16/20=0.80`），`corridor_coverage_ok` 严格按 raw 判定且诚实披露；
- **P-09 / S0-09**：Windows `\\?\` 设备路径变体被 `paths_overlap_v136` 拦截返回 `ATSV-ARC-OUTPUT-OVERLAPS-SOURCE`，零 `SameFileError`；
- **P-10 / P-11**：页眉 `PAGE` 域通过门禁（`page_field_location='header'`）；含中文 `.psm1` / `.vbs` 被 `scan_shell_ascii_v136` 拦截；
- **v1.35 残留**：`expected_seeds=True` 判 `ATSV-VIS-SEED-EXPECTATION-INVALID`；非数值 `timeInt` 判 `ATSV-VIS-INVALID-TIMEINT`；`inspect_inpx_v136` 恒含 `error_code`；MCP 未声明多余参数键返回 `-32602`。

### 阶段三：六用户 × 四软件（24 遍）真实破坏性 UAT
1. 运行 `.venv\Scripts\python.exe chaos\six_persona_uat_v136.py`，确认自动层 **6/6 用户、24/24 软件流程 PASS**。
2. 编写并运行 `scripts/atsv_six_persona_manual_uat_v136.py`：模拟 **6 名不同用户**（规范学生、粗心新手、跨目录中断恢复者、恶意输入攻击者、反复重跑覆盖者、四软件闭环高阶用户），每名用户在独立隔离目录中**完整跑通 ArcGIS 10.8 → TransCAD 6.0 → VISSIM 2026 → Synchro 11 四款软件（共 6 × 4 = 24 遍）**，并叠加各种极限破坏性操作（并发锁竞争、符号链接/软链目录、超大数值/NaN/Inf、超长中文路径、混合编码 CSV、只读目标目录、畸形 XML 实体等），继续深挖尚未暴露的新边角缺陷（若有新发现统一编号 `Q-01..` 仅记录不修改套件文件）。
3. 执行后置全仓 SHA-256 指纹核验，确保仓库既有文件 `modified=0`。
4. 输出 `output/GEMINI反馈落实说明_v136.md`、`output/ATSV_v136_6User_4Software_UAT_Report.md`、`output/v136_p12_reverify.json`、`output/v136_6user_manual_findings.json`、`output/_v136_uat6_auto.json`。
