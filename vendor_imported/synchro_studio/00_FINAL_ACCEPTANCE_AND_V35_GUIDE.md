# ✅ v3.5 最终平台版 & 课程作业收官指南

## 一、本次课程作业（Lesson 10）验收结论：**已 100% 达到提交标准，可直接交稿！**
- **最终报告**：`<legacy-root>\Synchro\output\Synchro课程试验报告.docx`（**0.82 MB < 4.5 MB**，含 9 张真实数据表、11 张图，无空表、无缺失项）。
- **对 Step 16 第 6 节的 3 条确认回复**：
  1. **实验四验收口径**：**完全接受当前交付口径**（Offset 通道真实原生差异 + 其余组按 HCM 2000 均匀延误与 PF 解析聚合，并如实披露高饱和容量约束导致 CSPI 均落 Tier 3 的工程结论）。无需再为“字面 9 组原生互异”反复折腾。
  2. **UTDF 时序导入机制**：已正式写入 v3.5 文档与 `SKILL.md`——Synchro 11 导入 UTDF 时可靠采纳拓扑、流量、车道、展宽槽与 Offset；若未来课程设计需要锁定固定周期/绿信比，必须走 `SynchroDriver.set_cycle_and_verify()`（带报告回读断言）。
  3. **Step 16 实机修复已全部合入 v3.5**：`save_report_text` 阈值由 `1024 B` 降至 `350 B`（适配真实 842–881 B SimTraffic 排队报告）、新增 `TfrmSimErrorMemoWnd` 后台自动关闭器（`ErrorMemoWatcher`）、新增 `kill_synchro_suite()` 同时清理 `Synchro11.exe / SynchroHelper.exe / SimTraffic11.exe`。

---

## 二、未来大型课程设计一键启动提示词（直接发给 TRAE）

```text
请使用已升级至 v3.5（`platform_version = 3.5.0`）的 `synchro11_universal_studio` 接管本次新课程设计任务，全程零人工值守连续执行，除非遇到无法自动恢复的致命错误不要停顿：
- 课程设计任务书路径：【填入任务书路径，如 briefs/course_design.pdf】
- 项目名称：【填入英文项目名，如 chd_corridor_design】

严格遵守 v3.5 铁律：
1. 先跑 `python tests/test_platform_suite.py` 确认 **17/17 PASS**，再跑 `python -m src.core.window_docker --watch 3` 确认仅停靠白名单进程（`synchro11.exe / simtraffic11.exe / 3dviewer11.exe`，绝不移动 TRAE/浏览器/资源管理器/Word）；若需打开浏览器必须用 `src/core/browser_helper.py` 新建独立窗口（`--new-window`）。
2. 每批运行前调用 `win32_core.kill_synchro_suite()` 同时清理 `Synchro11.exe` 与 `SynchroHelper.exe` 防止残留锁死；SimTraffic 录制期间自动启用 `ErrorMemoWatcher` 关闭 `TfrmSimErrorMemoWnd`，落盘校验阈值按 `>= 350 B`。
3. 调用 `new_project.py` 生成项目脚手架并写入 `manifest.json`，若需在 Synchro 中锁定自定义周期请调用 `SynchroDriver.set_cycle_and_verify()` 回读确认。
4. 连续跑完 UTDF 生成 → Synchro/SimTraffic 仿真导出 → 数据解析与评价（CSPI/PI/PCD/延误/排队）→ 图表绘制 → 最终 Word 报告（严格 `< 4.4 MB`），全部完成后输出最终验收清单。
```
