---
name: atsv-5in1-orchestrator
description: ATSV v2.0 零人工生产级编排器：自动解析任务书 -> ArcMap 10.8 (Py3快检+Py2.7 Daemon) -> TransCAD 6.0 (COM+.bin/.DCB+BPR UE兜底) -> Synchro 11/SimTraffic -> VISSIM 2026 Student 零COM -> 白底三线表双语报告。
---

# ATSV v2.0 零人工全流程状态机

1. **自动建项 (`S0_INIT_MANIFEST`)**：如用户提供任务书文档，自动调用 `orchestrator/brief_parser_and_scaffolder.py` 生成 `project_manifest.json`；执行 `filename_sanitizer` 拦截 `U+FFFD` 损坏文件；校验 VISSIM `<= 600 s`。
2. **ArcMap 10.8 (`S1_ARCMAP_BASE`)**：先走纯 Py3 `.shp/.dbf/.prj` 毫秒级预检，需空间分析时复用 `arcpy_worker_py27.py --daemon`（0.04 s/次），遇 `TRANSIENT_RC` 自动重启。
3. **TransCAD 6.0 (`S2_TRANSCAD_4STEP`)**：直接走 COM 主通道（跳过无效 CLI），用 `.bin`+`.DCB` 导出完整路段表并执行重力模型/Logit/BPR UE 四阶段分配（超 Demo 限制时自动切换内置纯 Py3 BPR Frank-Wolfe UE 求解器）。
4. **Synchro 11 (`S3_SYNCHRO_UTDF`)**：编译严格 UTDF `.csv` 并通过 `Synchro11.exe` / `Synchro11.exe SimTraffic <syn>` 执行配时优化与报告导出。
5. **VISSIM 2026 Student (`S4_VISSIM_ZERO_COM`)**：零 COM 生成 `.inpx` → Fail-Closed 校验 → 自动 `Ctrl+Q`+`F5` 批跑多种子 → 解析 `.results/*.db` + GEH 校验（`>= 85%` 达标）。
6. **回流制图与交付 (`S5_ARCMAP_THEMATIC` → `S6_REPORT_ARCHIVE`)**：生成 300 DPI 专题图与对比图、渲染 `<4.4 MB` 纯白底三线表 Word 与 `booktabs` LaTeX，写入 `05_archive_runs/<run_id>/run_state.json` 并彻底清理白名单残留进程与临时文件。
