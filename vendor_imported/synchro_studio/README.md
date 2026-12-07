# Synchro 11 & SimTraffic 11 Universal Zero-Human Automation Platform (v3.0)

一套**通用、零人工值守、适配任意屏幕分辨率 / DPI 缩放 / 窗口尺寸**的 Synchro 11 & SimTraffic 11 全自动仿真与报告生成平台，专为 **TRAE IDE** 打造，既可直接跑完课程实验，也能通过“项目脚手架 + 声明式清单 (`manifest.json`)”无缝承接后续任意规模的交通工程课程设计（单交叉口、4–8 路口干线绿波、M×N 区域路网）。

## 核心特性
- **任意分辨率 / DPI / 窗口尺寸自适应**：内置 Per-Monitor DPI v2 + **3 层自适应定位引擎**（Win32 原生子控件树 → 动态窗口相对区域 3× OCR → 归一化比例缓存），彻底告别固定像素坐标。
- **零外部 GUI 依赖（纯离线 Windows 可用）**：零 `pyautogui`，全部基于 Python 3.8+ 标准库 `ctypes` + Pillow + Tesseract OCR；`#32770` 文件弹窗直接注入路径 (`WM_SETTEXT`)，绝不误触 `Ctrl+A` 另存为死锁。
- **万能 UTDF 建模引擎**：支持程序化生成单交叉口、任意 N 路口干线、任意 M×N 区域路网，内置 UTF-8-BOM + 纯 CRLF 强校验与双环屏障保序绿信比迁移（P10）。
- **端到端总控 + 断点续跑 + MCP 服务器**：一条命令自动跑完 `建模 → Synchro 优化与双原生导出 → SimTraffic 多种子仿真 → 解析与 CSPI/PI/PCD 评价 → 图表与 <4.4MB Word 报告`，并内置标准 stdio JSON-RPC 2.0 MCP 服务器供 TRAE 原生调用。

## 快速开始
1. 阅读 `docs/00_BEGINNER_COMPLETE_USER_GUIDE.md`（小白零基础 3 步上手）。
2. 将 `docs/01_TRAE_UNIVERSAL_PROMPT_HANDBOOK.md` 中的提示词直接复制发给 TRAE。
3. 运行全栈离线自检：
   ```bash
   python tests/test_platform_suite.py
   ```
