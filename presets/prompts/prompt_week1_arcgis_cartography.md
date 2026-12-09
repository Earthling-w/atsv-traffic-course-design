# 预制提示词：Week 1 ArcGIS 10.8 空间建模与 300 DPI 制图任务

适用场景：基于 ATSV 平台执行或复核 ArcGIS Desktop 10.8 空间数据投影、缓冲分析、路网密度计算与 300 DPI 专题图交付。

## 执行指令模板

1. **任务前防重犯拦截（必须先跑）**：
   - `run_atsv.cmd atsv.py recall --software ArcGIS`
   - `run_atsv.cmd atsv.py guard --software arcgis --target <gis_utm49n目录> --record-hits`
2. **空间坐标系红线**：
   - 全部 `.shp` 必须配齐 `.dbf / .shx / .prj`，且投影统一为 `WGS_1984_UTM_Zone_49N`（EPSG:32649），严禁在未投影经纬度下直接计算面积或长度。
3. **300 DPI 出图与反黑帧校验**：
   - 优先使用 ArcPy Python 2.7 (`C:\path\to\software\pycharm\python\ArcGISpython27\ArcGIS10.8\python.exe`) 的 `ExportToPNG(..., resolution=300)`；若需界面截图则走 `core/window_capture_core.py`（开启 `composite_arcmap_xtp`）。
   - 执行 `run_atsv.cmd presets/python/preset_arcgis_layer_audit.py --shp-dir <dir> --figures-dir <fig_dir>`，确认每张图 `width >= 800` 且灰度 `stddev > 2.0`。
4. **交付前报告与打包门禁**：
   - 使用 `presets/python/preset_chd_report_preflight.py` 校验 `0662-DemoStudent-GIS-Report.docx`（`< 4.4 MB`、0 反斜杠、图数一致）。
   - 失败自动记账至 `knowledge/pending_lessons.json`，验证修复后执行 `atsv.py lesson-promote` 入库。
