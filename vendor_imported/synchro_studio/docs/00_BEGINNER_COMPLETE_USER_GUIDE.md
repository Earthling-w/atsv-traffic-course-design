# 小白零基础完全使用指南（Synchro 11 & SimTraffic 11 全自动平台 v3.0）

哪怕你几乎没用过 Synchro 11 或 SimTraffic 11，只要按下面 4 步把这套平台交给 TRAE，后续无论是**当前课程实验**还是**后面的大型课程设计**，都可以全程零人工值守跑完。

---

## 第一步：解压部署（1 分钟）
1. 将压缩包解压到你的工作目录，例如：
   `<legacy-root>\Synchro\synchro11_universal_studio\`
2. 打开 `config/default_platform_config.json`，确认 `synchro_exe` 路径与你本机一致（默认已填好 `C:\path\to\software\Traffic\SynchroplusSimTraffic\Synchro11.exe`）。
3. **窗口大小随你心意**：
   - 默认 `"dock_mode": "preserve"` —— 平台会直接适应你当前 Synchro 11 的任意窗口大小、位置、屏幕分辨率（1080p / 2K / 4K）和 Windows 缩放比例（100% / 125% / 150% / 200%）。
   - 如果你希望每次自动把 Synchro 靠左半屏、右半屏或最大化，只需把 `dock_mode` 改为 `"left_half"`、`"right_half"` 或 `"maximized"`，系统会自动读取你当前显示器的可用工作区，不再写死任何像素尺寸。

## 第二步：让 TRAE 接管并完成全栈自检 + 任意屏幕自校准（2 分钟）
1. 用 **TRAE IDE** 打开目录 `<legacy-root>\Synchro\synchro11_universal_studio\`。
   - TRAE 会自动识别 `.agents/skills/synchro11-universal-operator/SKILL.md`（参考 [TRAE Skills 官方文档](https://docs.trae.ai/ide/skills?_lang=zh)）。
2. 复制 `docs/01_TRAE_UNIVERSAL_PROMPT_HANDBOOK.md` 里的 **【提示词 A：首次部署与自校准】** 发给 TRAE。
3. TRAE 会自动做两件事（全程无需你点鼠标）：
   - 运行 `python tests/test_platform_suite.py` 验证离线模块全部通过；
   - 运行 `python -m src.core.auto_calibrator` 扫描你当前屏幕和窗口下的 Synchro 11 界面，生成 `config/ui_calibration_cache.json`。

## 第三步：承接任何新的课程设计（零手工建模）
当你拿到新的课程设计任务书（PDF、Word 或截图）时：
1. 把任务书放进 `synchro11_universal_studio/briefs/` 文件夹。
2. 把 `docs/01_TRAE_UNIVERSAL_PROMPT_HANDBOOK.md` 里的 **【提示词 B：全新课程设计全自动落地】** 发给 TRAE，并指明任务书路径。
3. TRAE 会自动完成全部闭环：
   - 调用脚手架 `new_project.py` 选择最匹配的模板（单交叉口 `intersection` / 干线绿波 `arterial` / 区域路网 `grid`）；
   - 把任务书中的路网间距、车道渠化、流量、饱流率、配时方案、SimTraffic 仿真要求写入 `projects/<项目名>/manifest.json`；
   - 一条命令启动 `project_runner.py` 无人值守跑完 UTDF 生成 → Synchro 优化与导出 → SimTraffic 多种子仿真 → 数据解析与评价指标计算 → 高清压缩图表与 `<4.4MB` Word 报告！

## 第四步：接入 MCP（可选，但强烈推荐）
在 TRAE 的 MCP 配置中（参考 [TRAE MCP 配置文档](https://docs.trae.ai/ide/01fzsij0?_lang=zh)）添加如下配置，TRAE 即可像原生工具一样直接调用本平台的 8 大能力：
```json
{
  "mcpServers": {
    "synchro11-universal": {
      "command": "python",
      "args": ["-m", "src.mcp.synchro_mcp_server"],
      "cwd": "<legacy-root>\\Synchro\\synchro11_universal_studio"
    }
  }
}
```

## 常见问题速查
- **运行中途我切屏或电脑休眠断了怎么办？**
  直接重新运行同一条 `project_runner.py` 命令即可，平台内置 `state/run_state.json` 断点续跑，已跑完的方案会自动跳过。
- **换了外接显示器 / 调整了窗口大小怎么办？**
  无需改任何代码。若窗口尺寸变化超过 16px，定位引擎会自动触发 Tier-2 动态 OCR 重新定位并按新尺寸签名写入缓存；也可以主动跑一次 `python -m src.core.auto_calibrator`。
