# ATSV v1.34 零数据丢失加固与 14 项 v1.33 新缺陷全清零说明

- 基线：`v1.33`（331/331 单测，32/43 缺陷 FIXED，六角色手工 UAT 新挖出 14 项缺陷含 1 项 S0-09 删源风险）
- 本版：`v1.34`（纯增量、零覆盖，一次性根治 S0-09 及全部 13 项新发现缺陷 + S3-02/03 残余边界）

## 16 项逐条根治清单

- **S0-09**：`arcgis_v134_safe.py` 用 `os.path.commonpath` 做源/目标互含保护，重叠即拒（`ATSV-ARC-OUTPUT-OVERLAPS-SOURCE`），源目录零删风险。
- **S1-19**：`vissim_v134_safe.py` 逐区间比对 `(timeInt, volume)` 元组序列，区间分布翻转立即阻断。
- **S1-20**：`arcgis_v134_safe.py` 要求纵横比 `<= 1.75` 且 `>= 6MP`，3500×800 宽屏截图不再混入 publication。
- **S1-21**：`vissim_v134_safe.py` 种子看门狗改为严格相等 `==`，旧残留 `4.db` 立即拦截。
- **S2-08 / S3-02 / S3-15 / S3-03 / S3-13 / S3-16**：`hygiene_gates_v134.py` 取消无页脚短路、中英标题通检、孤行检测接入 gate、ECMA-376 `CT_TblPr` 严格排序、`.cmd+.bat` 同扫、字符串引号 PEP604 二次 AST 检出。
- **S2-09**：`synchro_v134_safe.py` 目标为普通文件时结构化返回 `ATSV-SYN-TARGET-NOT-DIR`。
- **S2-10**：`dag_engine_v134.py` 递归目录哈希，输入目录内任何文件变动均使缓存失效。
- **S2-11 / S3-11 / S3-14**：`atsv_mcp_server_v134.py` 写工具默认 `dry_run=False` + 显式 `wrote_files`、支持 JSON-RPC 数组位置参数、缺必填 `arguments` 严格回 `-32602`。
- **S3-12**：`transcad_v134_safe.py` 别名表 `casefold()` 归一并显式输出 `unmatched` 列表。
