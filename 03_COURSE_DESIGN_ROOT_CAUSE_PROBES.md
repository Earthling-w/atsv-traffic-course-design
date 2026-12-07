# 6 维课设根源排查探针方案 (v1.00)

`diagnostics/course_design_probes.py` 通过 6 个独立探针基于真实执行证据排查代码与课设产物问题：

1. **P1 编码、BOM 与 Python 3.8 AST 兼容性探针**：确保全仓无 UTF-8 BOM、无 `U+FFFD`、无 Python 3.10+ 语法。
2. **P2 I01–I12 修复与 16 工具异步 MCP 探针**：验证 `pivot_exit=0`、`refused_exit=14`、`trunc_exit=16`、HTTP `404->11`、`elapsed_total` 与异步非阻塞 MCP 工具契约。
3. **P3 Week 1–2 GIS 与 16-TAZ 物理守恒探针**：检验 `24` 路段参数完整性、Table 1 归一化一致性、与停车泊位合理性。
4. **P4 Week 3–4 改善工程有效性探针**：强制检验最差 5 处改善后全网 `max_vc < 0.95`，且 `.inpx` 满足 Student `<= 600 s`、`.dxf` 含标准 `ENTITIES` 段、UTDF 含 `[Volume]`/`[Timing]`。
5. **P5 英文课设 Word 报告合规探针**：校验生成的 `.docx` 字数 `>= 3,000 words`、字体 `Times New Roman 12pt`、行距 `1.25`、纯白底三线表且体积 `< 4.4 MB`。
6. **P6 长时仿真内存与进程卫生探针**：校验连续仿真期间无内存泄漏、无 `*.tmp` 残余文件。
