# 任意分辨率 / DPI / 窗口尺寸自适应架构与 Synchro 11 避坑圣经

## 1. 为什么旧方案怕换屏幕，而 v3.0 平台完全不怕？

| 痛点 | 旧版固定坐标脚本 | v3.0 通用自适应平台 |
|---|---|---|
| 换显示器（1080p / 2K / 4K）或缩放（125% / 150% / 200%） | 坐标整体偏移，点不到按钮 | 启动即启用 **Per-Monitor DPI Awareness v2** (`SetProcessDpiAwarenessContext(-4)`)，截图与点击严格统一物理像素 |
| 窗口被拖动、拉大、缩小或标题栏高度变化 | 绝对坐标 `(725, 475)` 彻底失效 | 使用 `GetClientRect` + `ClientToScreen` 锚定客户区，消除标题栏/边框差异 |
| 不同窗口宽度下 Ribbon 菜单按钮位置变化 | 盲点失效 | **3 层自适应定位引擎**：Win32 子控件树 → 动态窗口相对区域 3× OCR → 归一化比例缓存 |
| 打开/保存文件弹窗 (`#32770`) | 容易点歪或受输入法影响 | 直接通过 `EnumChildWindows` 找到 `Edit` 控件并用 `WM_SETTEXT` 注入完整路径，与窗口大小彻底无关 |
| 换窗口后不想每次都重新 OCR | 慢 | 缓存键按 `"{width_bucket}x{height_bucket}@dpi{scale}"` 自动分桶存储，同尺寸秒级命中 |

---

## 2. 3 层自适应定位引擎工作流 (`src/core/adaptive_locator.py`)

每次点击任意按钮（例如 `Optimize -> Splits` 或 `TfrmReportSetup -> Save Text`）时，定位器严格按以下优先级解析物理坐标：

1. **Tier 1 — Win32 原生子控件树 (`win32_core.find_child_controls`)**
   - 适用于所有标准 Win32 / Delphi 对话框（如 `#32770` 文件弹窗、`TfrmReportSetup` 报告导出弹窗）。
   - 直接遍历子窗口句柄并匹配 `GetWindowTextW`（自动去除 `&` 快捷键符），直接获取真实控件矩形中心，**100% 免疫任何分辨率与窗口缩放**。
2. **Tier 2 — 动态窗口相对区域 OCR (`_ocr_find_in_roi`)**
   - 适用于 Synchro 11 / SimTraffic 11 自绘 Ribbon 工具栏和 F5 面板。
   - 根据当前窗口客户区 `(cl, ct, cr, cb)` 和相对 ROI `[rx1, ry1, rx2, ry2]` 截屏，用 Pillow `LANCZOS` 放大 **3×**，调用 Tesseract `--psm 6 tsv` 识别按钮文字中心，换算回屏幕物理像素，并将归一化比例 `(rx, ry)` 存入 `config/ui_calibration_cache.json`。
3. **Tier 3 — 归一化客户区比例 + DPI 高度补偿 (`compute_normalized_point`)**
   - 离线/极端无 OCR 兜底：对于顶部 Ribbon 栏，利用 Windows Ribbon 高度随 `dpi_scale` 线性缩放的特性进行垂直约束；对于普通弹窗控件，按客户区宽高 `(cw, ch)` 线性投影。

---

## 3. 窗口停靠策略 (`window_policy.dock_mode`)
在 `config/default_platform_config.json` 中可自由切换：
- `"preserve"`（默认）：**完全尊重你当前的窗口大小和位置**，原地自适应运行。
- `"left_half"` / `"right_half"`：通过 `SystemParametersInfoW(SPI_GETWORKAREA)` 动态读取当前屏幕除去任务栏后的真实工作区，自适应停靠左/右半屏（适配 1080p/2K/4K/带鱼屏）。
- `"maximized"`：自动最大化运行。
- `"custom_ratio"`：按 `[rx, ry, rw, rh]` 比例自由设定窗口占比。

---

## 4. Synchro 11 & SimTraffic 11 实机避坑铁律（已全部固化到代码）

1. **严禁使用 `Ctrl+A`**：Synchro 11 数值单元格中发送 `Ctrl+A` 会误触发 `#32770 Save File As` 死锁。本平台在 `win32_core.send_hotkey()` 底层直接拦截 `Ctrl+A`，改用 `End + Backspace×8 + Unicode输入 + Enter + 残留弹窗清道夫`。
2. **UTDF 编码与换行规范**（参考 [UTDF Import 规范](https://sigtdd.com/learn/synchro-utdf-import) 与 [Aimsun Synchro Importer 文档](https://docs.aimsun.com/next/26.0.1/UsersManual/SynchroImporter.html)）：
   - 必须为 **UTF-8 with BOM (`\xef\xbb\xbf`) + 纯 CRLF (`\r\n`)**；
   - `[Lanes]` 节包含副标题行 `Lane Group Data`，解析表头时必须匹配 `RECORDNAME,INTID`。
3. **Split Phasing 与 HCM 版本冲突**：HCM 2010 与 HCM 6th 均拒绝 Split 相位（报 `expects strict NEMA phasing`）。`SynchroDriver.dual_native_export()` 会在 `is_split_phasing=True` 时自动切换导出 **HCM 2000**。
4. **Pretimed 控制类型导入陷阱**：UTDF 中 `Control Type=0` 导入 Synchro 11 后常被重置为 `Actuated-Coordinated`。凡需定时控制，在 `manifest.json` 中设置 `"force_pretimed_f5": true`，驱动会自动按 `F5` 切换为 `Pretimed`。
5. **双原生导出合并（Dual Native Export）**：Delphi 树状报告多选不稳定，驱动固定分别导出 `Intersection (LVT)` 与 `HCM x` 并合并为单一 `.txt`，解析器同步具备 3 级进口道延误兜底（HCM 6th → LVT Approach Delay → Control Delay）。
6. **双环屏障保序绿信比迁移**：手动调整主次路绿信比时，绝不能只改 `MaxGreen`，必须调用 `utdf_studio.shift_major_green_split()` 同步平移双环 `Start / End / LocalStart`，保持屏障（Barrier）严格对齐。
