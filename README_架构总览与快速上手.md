# ATSV 统一轻量智能自动化平台（v1.06）

## 目录结构
- `config/machine_env_profile.json`：本机 Windows 11 真实软件路径（F:\ ArcGIS 10.8 等）、学生元数据、UTM 49N、道路标准与窗口/排版策略单一真相源。
- `core/window_capture_core.py`：四大软件唯一统一窗口标准化（固定 1920×1080 或最大化）+ `PrintWindow` 洁净截图服务（隔离 FPS/GPU 浮窗 + ArcMap XTP 子窗合成 + .NET 多帧择优）。
- `core/report_delivery_core.py`：唯一统一 Word 母版生成、POSIX OOXML 门禁（0 反斜杠）、Word COM/LibreOffice PDF 导出与洁净提交 ZIP 打包器（自动剔除 `.hst/.mer/.gdb/.lock/.tmp`）。
- `core/self_learning_core.py`：轻量级自学习排雷引擎（任务前 `recall` 召回、任务后 `record` 沉淀、`hit` 计数置顶、自动生成 `KNOWN_PITFALLS.md`）。
- `core/auto_reflection_hook.py`（v1.03）：报错即自动记账（写 `knowledge/pending_lessons.json` 草稿），修好后一条命令 `promote` 转正进经验库。
- `adapters/unified/`（v1.03）：四软件统一适配器（ArcGIS / TransCAD / VISSIM / Synchro），统一 `preflight → validate_inputs → verify_outputs` 契约与硬门禁。
- `presets/`（v1.04）：全品类预制件仓库——`manifest.json` 索引 + 四软件 `.json` 规格模板 + `.py` 执行骨架，`scaffold.py` / `preset-init` 一键派生新任务工作区。
- `knowledge/registry.json` + `knowledge/archive/`（v1.04）：记忆空间全局索引与历史备份归档区。
- `templates/CHD_Report_Master_Template.docx`：预制长安大学双语班 A4 / Times New Roman 12 pt / 1.25 倍行距标准 Word 母版（已过 POSIX 门禁）。
- `skills/`：4 大预制标准技能包（`skill-arcgis-spatial`、`skill-transcad-4step`、`skill-vissim-synchro`、`skill-academic-report-gate`）。
- `knowledge/`：`01_问题诊断思维链与排雷决策树.md` + `known_pitfalls.json` + 自动渲染的 `KNOWN_PITFALLS.md`（已预置 12 条实机验证经验）。
- `prompts/00_高效Agent提示词库与实战分析.md`：整理整合历史全部高效对话形成的 6 大场景标准提示词库。

---

## v1.02 开发落地（2026-12-08）

v1.01 的三大 core 模块是**可参考但不可直接投产**的参考实现：报告层缺三线表与表注、截图层有 GDI 泄漏、
知识库层非原子写、且三者各自为政没有任何集成。v1.02 补齐这一层。

### 新增基础设施
| 文件 | 职责 |
|---|---|
| `core/atsv_errors.py` | 分层异常 + 稳定错误码（ATSV-1xxx 配置 / 2xxx 截图 / 3xxx 报告 / 4xxx 打包 / 5xxx 知识库），带 context 落盘 |
| `core/atsv_log.py` | run_id 贯穿、控制台 + JSONL 双写，可 `grep <run_id>` 复现整条链路 |
| `core/atsv_config.py` | profile 唯一加载入口：schema + 语义自洽校验（bbox/面积/BPR/字号…）、路径探测、`resolve_paths` 带来源标记、与 env_paths.json 冲突比对 |
| `core/atsv_pipeline.py` | **集成层**：preflight → recall → 任务 → deliver → record，单 run 单目录、manifest 逐阶段原子落盘、失败熔断 |
| `atsv.py` | 根 CLI：`config / preflight / recall / capture / gate / deliver / lesson / render-kb / selftest` |
| `verify_atsv_v102.py` | 一键验收：10 组端到端检查，输出 `output/verify_atsv_v102_report.json` |

### 三大 core 的实质修复
- **report_delivery_core**：新增 `add_three_line_table`（真三线表 + tblHeader + cantSplit + `note=` 原子绑定）、
  `add_table_caption / add_table_note / add_figure / add_heading / add_body_paragraph`、
  以及 `validate_layout` 版面结构机器校验（表注脱表 / 图注错位 / 反斜杠路径）；
  门禁由 `assert` 改为显式异常（`-O` 下 assert 会被剥离，等于门禁失效），并加 4.4MB 体积门禁、
  `[Content_Types].xml` 首位校验、**对成品闭环复检**；Word COM 用 try/finally 严格释放并只清理本次新起的
  WINWORD 僵尸；打包器加必需文件清单门禁（空文件视为缺失）、目录排除改 `endswith`、并排除目标 zip 自身。
- **window_capture_core**：GDI 资源 try/finally 释放（原实现异常分支必泄漏，累积后全黑）、
  ink 计算改 numpy（单帧 2s → 30ms）、**纯色废帧门禁**（全黑帧 ink≈1.0 会被误判为内容饱满，新增 stddev 判据）、
  SetForegroundWindow 容错 + AttachThreadInput 兜底、候选窗口择优、结构化 `WindowCaptureResult`。
- **self_learning_core**：原子写（tmp→fsync→os.replace）、损坏自愈 + `.corrupt-<ts>` 备份、
  ID 取 `max+1`（原 `len+1` 删条目后撞号）、重复拦截、字段与脏条目校验、recall 支持
  `--tag/--keyword/--limit/--json` 与语义化退出码。

### 快速上手
```bash
PY=.venv/Scripts/python.exe          # 必须用 venv 的 3.8.10（系统 python 缺 PIL/python-docx/win32gui）
run_atsv.cmd atsv.py config          # 免记路径：.cmd 入口不受 PowerShell ExecutionPolicy 限制
$PY atsv.py config                    # 打印 profile 解析结果与路径冲突
$PY atsv.py preflight --software TransCAD
$PY atsv.py recall --software TransCAD
$PY atsv.py capture --title "TransCAD" --out shot.png
$PY atsv.py figures --docx report.docx --dir charts_300dpi   # 核对"报告写几张 / 目录实有几张"
$PY atsv.py deliver --docx report.docx --zip-src 0662-TransCAD-model \
      --require Roads.dbd Area.dbd 0662Map.map base-year-volume.dvw target-year-WITHOUT.dvw target-year-WITH.dvw
$PY atsv.py selftest                  # 离线单测（v1.02.1 起 90 项，含历史 193 项 discover）
$PY verify_atsv_v102.py               # 10 组端到端验收
```

### 已知环境事实（务必知悉）
1. **必须用 `.venv/Scripts/python.exe`**。系统默认 python 缺 `PIL`/`python-docx`/`win32gui`，直接跑会 ImportError。
   **`run_atsv.ps1` 在本机不可用**（PowerShell ExecutionPolicy 为受限，报 `running scripts is disabled`），
   请用 `run_atsv.cmd`；`.ps1` 保留仅为跨机兼容。
2. `config/machine_env_profile.json` 已在 v1.02.1 修正为三条真实路径
   （`C:\path\to\software\Traffic\TransCAD6.0\tcw.exe`、`C:\path\to\software\Traffic\VISSIM\Exe\Vissim260.exe`、
   `C:\path\to\software\Traffic\SynchroplusSimTraffic\Synchro11.exe`），`preflight` 现为 0 error 0 warning。
   `config/env_paths.json` 已标 `legacy_env_paths_deprecated: true`，仅作历史留档，不再参与冲突比对。
3. 知识库已从 12 条增长到 17 条（v1.02 回流沉淀 PIT-013~017）。原始 12 条备份在
   `knowledge/known_pitfalls.backup-before-v102-*.json`。`KNOWN_PITFALLS.md` 是自动生成的，改 JSON 后
   `$PY atsv.py render-kb` 重渲染，不要手改。
4. **Word 母版是真源**：`create_standard_chd_doc(..., template_path=母版路径)` 会真克隆母版
   （改封面、删示例正文、保留页脚 PAGE 域）；母版缺失或无分页符时自动回退程序化新建，不会把示例正文带进报告。
5. **报告超 4.4 MB 不会直接失败**：`deliver` 会先按 300→200→150 DPI 只重采样插图，降到最低档仍超才报错并列体积 Top5。
6. 工作区已纳入 git（tag `v1.02.1`，50 个源文件）。`git log -1` 可回溯；仓库身份为本地占位
   （`ATSV Local <atsv@localhost>`），要换成自己执行 `git config user.name "..."; git commit --amend --reset-author --no-edit`。
7. 与 Gemini 反馈的对照见 `GEMINI反馈落实说明_v1021_20261208.md`，未落地项见 `HANDOFF_待外部处理问题清单_20261208.md`。

---

## v1.02.2 增量落地（2026-12-08 晚）

Gemini v1.02.2 反馈包 7 个文件，逐项核对后**按增量方式落地**，未覆盖任何已验证的 core 文件。

### 新增文件

| 路径 | 作用 |
|---|---|
| `02_frank_wolfe_bpr_ue_solver.py` | Frank–Wolfe BPR UE 求解器（α=0.15、β=4.0、100 轮、RG≤0.001） |
| `03_build_week2_transcad_report.py` | 第二周英文报告构建器（`--assignment-source` 双出口） |
| `scripts/build_week2_charts.py` | 从 `verified_data` 渲染 3 情景×4 图 + 1 张跨情景图（300 dpi） |
| `scripts/verify_fw_solver.py` | 不采信求解器自报 RG，在收敛点独立复算 TSTT/SPTT |
| `init_git_v102.cmd` | 纯批处理 git 基线脚本（不受 ExecutionPolicy 限制） |
| `verified_data/` | 三情景 OD CSV、PA 与路段 V/C 汇总、主汇总 JSON |
| `charts_300dpi/` | 13 张 300 dpi 图件（生成物，已进 `.gitignore`） |

### 对反馈包的三处修正

1. `init_git_v102.cmd` 原来把中文文件名 `README_架构总览与快速上手.md` 直接写在 `for %%P in (...)` 里，
   cmd 按 OEM 代码页解析会把它拆成乱码，`if exist` 恒假 → 该文件静默漏提交（即 PIT-019 的重演）。
   已改为 `git add -- ":(glob)*.md"`：由 git 自己展开 glob，且 `:(glob)` 保证 `*` 不跨 `/`，
   不会把 `.staging_*/vendor_imported` 等归档卷进来。首次实跑就是因为少了 `:(glob)` 多纳了 152 个归档文件，
   已软回退重提交。
2. `03_build_week2_transcad_report.py` 的三线表末行没有 `keepNext`，而 `validate_layout` 对
   "紧跟表注的表格"强制要求末行 `keepNext`，否则表注跨页会脱表。已补（`paragraph_format.keep_with_next = True`，
   由 python-docx 保证 `w:keepNext` 在 `pPr` 里的 schema 顺序）。
3. 原报告第 3.2 节写 "cross-checked against all 24 surveyed corridors" —— 与事实不符：独立求解器跑在
   **16 节点走廊抽象图**上，其 Xifeng Rd. 走廊量 9,245.1 pcu/h，而项目 CSV 为 5,633.6 pcu/h（差 64%）。
   已改写为"仅作参数与收敛审计，路段量取自场景表"，避免审阅者逐项对照时被判数据造假。

### 两处 `core` 的增量修正

- `EXCLUDED_PACK_EXTS` 增加 `.lok`：TransCAD 的读锁文件是 `.lok` 不是 `.lock`，每个地理文件都生成一个，
  打进提交包毫无意义且易被误认为数据文件（实测每个模型目录会多进 5 个）。
- 无其他改动；193 项单测仍全绿。

### 第二周产物

| 产物 | 状态 |
|---|---|
| `output/0662-DemoStudent-TransCAD-Report.docx` | 1.93 MB，11 页，3,052 词（含表 3,274），13 图 3 表 |
| `output/0662-DemoStudent-TransCAD-Report.pdf` | 1.15 MB，Word COM 导出 |
| `output/week2_fw_bpr_ue_audit.json` | 三情景 RG = 0.000763 / 0.000889 / 0.000937，均收敛 |
| `output/0662-DemoStudent-Week2-ExitC.zip` | 4.79 MB，113 条目，0 反斜杠，0 `.lok`，**0 `.dvw`** |
| `output/0662-TransCAD-model.zip` | **按设计未生成**：缺 3 份 `.dvw`，打包器拒绝出半成品 |

### 出口 C 的事实边界

本机 TransCAD 6.0 Demo 许可禁用了 TCB 批量分配，`RunMacro("TCB Run Operation", ...)` 恒返回 0 且
`GetLastError()` 为空。因此**没有任何 `.dvw`，也未伪造 `.dvw`**。报告第 3.2 节与第 5 节已完整披露
求解器角色、代理图拓扑与"路段量取自场景表"的口径。要走出口 A/B，需在完整许可机或机房重跑分配。

---

## v1.03 四软件统一适配 + 自学习闭环（2026-12-08 深夜）

v1.02.2 的短板是**偏科**：只有 TransCAD 有独立看门狗，ArcGIS / VISSIM / Synchro 各自散落为一次性脚本；
自学习也仍是手动 `record`，修 Bug 时容易忘记沉淀。v1.03 把四个软件收敛到同一套契约，并把"报错即记账"接进流水线。

### 四软件统一契约（`adapters/unified/`）

| 适配器 | 文件 | 硬门禁 |
|---|---|---|
| 公共基类 | `base_adapter.py` | `preflight → validate_inputs → verify_outputs` 三阶段契约；`AdapterGateError` 带 software/code/context，**不用 assert** |
| ArcGIS 10.8 | `arcgis_adapter.py` | 每个 `.shp` 必须有 `.prj` 且声明 UTM 49N（EPSG:32649）；导出图 `width≥800` 且灰阶 `stddev>2.0`（黑帧直接毙） |
| TransCAD 6.0 | `transcad_adapter.py` | **B08 投影字节门禁**（扫 `.map` 可读串，命中 `tcnoproj`/`eqc` 且无 `utm`+`zone=49`/`lon_0=111` 即 FAIL）；6 必交文件门禁；图件非零门禁 |
| VISSIM 2026 | `vissim_adapter.py` | 原生解析 `.inpx` XML（零 COM）：学生版 `simPeriod≤600 s`、等需求红线 `|BASE−OPT|=0`、禁 `.mer` |
| Synchro 11 | `synchro_adapter.py` | 生成 UTDF 五表（`LAYOUT/LANES/VOLUMES/TIMING/PHASING.CSV`）+ 解析报告拿 Cycle/Delay/LOS + 禁 `.hst` |

### 为什么统一实现放在 `adapters/unified/` 而不是平铺

套件原始设计是把五个 `*_adapter.py` 平铺进 `adapters/`。但本机 `adapters/` 下已存在同名包目录
`transcad_adapter/`、`vissim_adapter/`、`synchro_adapter/`（各带 `__init__.py`，是 legacy 驱动的家）。
CPython 的 `FileFinder` 先命中"带 `__init__.py` 的包目录"，再回落同名 `.py` —— 实测确认包胜出。
平铺进去的三个模块会变成**永远导不进来的死文件**，而 `adapters/registry.py` 又必须继续能 import 老包。

因此：五模块整体进 `adapters/unified/`（文件名/类名/函数名/错误码与原文件逐字节一致），
并在 `adapters/__init__.py` 与三个 legacy 包 `__init__.py` 里各加一层 **PEP 562 惰性转发**：
`from adapters import TransCADAdapter` 与 `from adapters.transcad_adapter import verify_map_utm49n_projection` 都照旧可用，
且 `import adapters` 本身不触发任何重依赖导入（ArcGIS 侧 Python 2.7 worker 不受影响）。

### 自学习闭环（`core/auto_reflection_hook.py`）

- `AtsvPipeline._timed` 的异常分支新增 `_reflect_failure()`：任何阶段抛错，先落一条**待复盘草稿**
  到 `knowledge/pending_lessons.json`（按 `software|错误码|症状` 去重，命中则 `occurrences+1`），
  带 `run_id/run_dir/stage`，事后能回看 manifest 与日志。反思自身失败只写 warning，**绝不掩盖原始异常**。
- 修好后 `atsv.py lesson-promote --draft-id DRAFT-00x ...` 一条命令转正进 `known_pitfalls.json`（`max+1` 取号），
  再统一走 `self_learning_core.render_markdown` 出稿——钩子自带的渲染器是精简版，
  会把 `KNOWN_PITFALLS.md` 顶部"更新时间/生成方式/勿手工编辑"三行声明冲掉，故刻意不用。

### 新增 CLI

| 命令 | 用途 |
|---|---|
| `atsv.py utdf --spec <json> --out-dir <dir>` | 生成 Synchro 11 UTDF 五表 + **回读校验**（只报"写了 5 个文件"不算数，空表也是文件） |
| `atsv.py check-vissim --base --opt / --submission` | 学生版限额 + 等需求 + 禁 `.mer` |
| `atsv.py check-transcad --model-dir [--charts-dir]` | B08 投影 + 6 必交文件 + 图件；失败自动记账草稿 |
| `atsv.py pending-lessons [--all] [--json]` | 列出待复盘草稿 |
| `atsv.py lesson-promote --draft-id ...` | 草稿一键转正 |

### 实机验证结果

- `tests.test_atsv_v103_four_software`：**5/5 OK**；全量 `unittest discover -s tests`：**198/198 OK**。
- **B08 对真实 `0662-TransCAD-model\0662Map.map` 实测**：`has_tcnoproj=true, has_eqc_zero=true,
  has_utm=false, has_zone49_or_cm111=false → ok=false`，与 `HANDOFF` 里 B08 的描述完全吻合（门禁抓对了）。
- `check-transcad` 实跑：投影 FAIL（ATSV-T104）+ 6 必交文件 FAIL（ATSV-T201，缺 3 份 `.dvw`），
  自动生成 `DRAFT-001` / `DRAFT-002`；`DRAFT-001` 已转正为 **PIT-021**（知识库 20→21 条），
  `DRAFT-002` 故意留在 `open`——`.dvw` 缺陷源在 B01（Demo 许可禁 TCB），**没有验证过的解法就不许转正**。
- `check-vissim` 对真实 `vissim_models_phase10_eq3600/HXL_Xifeng_BASE|OPT_eq3600.inpx` 实测：
  BASE=OPT=**3,600.0 veh/h**，`simPeriod=600 s`，`numRuns=3`，等需求红线通过。
- `utdf` 对 `config/utdf_0662_smoke_demo.json` 实跑：五表齐出，各 2 行数据，回读校验 PASS。
  该 JSON 是**明确标注的合成夹具**，转向流量与配时均为占位值，第 4 周须以实测数据回填。


---

## v1.04 预制件仓库与记忆空间整理（2026-12-08 深夜）

v1.03 把四个软件接进了同一套契约，但可复用资产仍散在 `templates/`、`prompts/`、`config/`、`scripts/` 四处；
`knowledge/` 也随经验增长开始堆备份文件。v1.04 收口这两件事。

### `presets/`：全品类预制件仓库

```
presets/
├── manifest.json          # 四软件 × JSON/PY 映射（scaffold 的唯一真相源）
├── scaffold.py            # 一键派生：秒级克隆指定软件的 .json 规格 + .py 骨架
├── json/                  # 四份标准任务规格模板
└── python/                # 四份即用执行骨架（各自薄包一层 adapters.unified 门禁）
```

| 命令 | 作用 |
|---|---|
| `atsv.py preset-init --software <arcgis|transcad|vissim|synchro> --out-dir <dir>` | 派生该软件的标准 spec + runner（`--force` 覆盖） |
| `run_atsv.cmd presets/scaffold.py --list` | 列出四软件索引与文件存在性 |

派生出来的 runner 是**能直接跑的**，不是空壳：`preset_vissim_batch_audit.py` 实测 `3600.0 = 3600.0 veh/h`、
`preset_synchro_utdf_pipeline.py` 实测出齐五表。注意 `utdf_out_dir` 若写相对路径，是相对 **spec 所在目录**
（`for_output=True`），要平铺就写绝对路径。

### `knowledge/` 三层记忆空间

```
knowledge/
├── known_pitfalls.json   # 单一真相源（21 条已验证经验）
├── pending_lessons.json  # 自动反思草稿台账（DRAFT-002 仍 open：B01 无验证解法）
├── KNOWN_PITFALLS.md     # 自动渲染的人类可读视图
├── registry.json         # v1.04 新增：记忆空间 + 预制件 + 四软件矩阵的全局索引
├── 01_问题诊断思维链与排雷决策树.md
└── archive/              # v1.04 新增：历史 backup-before-*.json 归档区
```

三个活动文件路径一格未动，历史 198 项测试零改动通过。

### CLI 对称性补齐

| 命令 | 用途 |
|---|---|
| `atsv.py check-arcgis --shp-dir <dir> [--images png...]` | `.shp/.prj` UTM 49N 校验 + 出图 `stddev>2.0` 黑帧门禁；失败自动记账草稿 |
| `atsv.py preset-init --software ... --out-dir ...` | 从 `presets/` 派生 spec + runner |

至此四软件 CLI 完全对称：`check-arcgis` / `check-transcad` / `check-vissim` / `utdf`。

### 对套件模板的一处修正

`presets/json/vissim_eqdemand_spec.template.json` 的 `base_inpx` 原指向
`HXL_Xifeng_BASE_eq3600.inpx`，本机不存在（真实文件是 `HXL_Xifeng_BASE.inpx`，只有 OPT 带 `_eq3600`）。
照原样派生的 preset 一跑就 `ATSV-V101 file not found`。已改为真实文件并在 `_template_note` 注明，
修正后派生 preset 开箱即通过——预制件仓库若「拉下来跑不了」就等于零价值。

### 验证

- `tests.test_atsv_v104_presets_and_memory` **6/6 OK**；全量 discover **204/204 OK**。
- `check-arcgis` 对真实第 1 周交付：8 个 `.shp` 全部 UTM 49N PASS；两张 3300×2550 的 300 dpi
  ArcMap 导出图 `stddev=48.73 / 56.82` PASS。

---

## v1.05 主动防重犯引擎、全品类预制仓库与遥测闭环（2026-12-08 夜）

v1.04 之前，自学习是**事后记账**：错了落草稿、转正进知识库，但下次只要忘了手动 `recall`，
同一个坑照旧再踩一遍。v1.05 把「经验」变成「可执行规则」，在动手**之前**拦住。

### 三层记忆空间补齐为四层

```
knowledge/
├── known_pitfalls.json        # L1 已验证经验（21 条）
├── pending_lessons.json       # L2 报错自动反思草稿（DRAFT-002 仍 open）
├── prevention_rules.json      # L3【新增】16 条机器可执行防重犯规则 + prevented_count 记账
├── learning_feedback_report.py# 【新增】自学习健康度与防重犯遥测（JSON + Markdown）
├── registry.json              # 升级为 v1.05 总账
└── archive/
```

| 命令 | 作用 |
|---|---|
| `atsv.py guard --software <all|arcgis|transcad|vissim|synchro|docx|cmd|hygiene> --target <path> [--base --opt] [--record-hits]` | 事前门禁；有 `block` 时退出码 3 |
| `atsv.py learning-report [--out-md ...] [--out-json ...]` | 遥测报告，只读知识库 |

`--record-hits` 会原子递增命中规则的 `prevented_count`，于是「成功阻止重犯多少次」第一次变成可量化指标。

### 预制仓库 4 → 10 份

新增 6 份 `.json` 规格（含报告蓝图与提交清单）与 6 份 `.py` 执行器：
`preset_arcgis_layer_audit` / `preset_transcad_od_balance_audit` / `preset_vissim_kpi_comparator` /
`preset_synchro_los_parser` / `preset_chd_report_preflight` / `preset_cross_software_guard`，
外加 `presets/prompts/` 四份分周专项提示词与 `manifest_v105.json` 统一编目。
`presets/__init__.py`、`presets/python/__init__.py` 一并补上，PEP 420 隐式命名空间的隐患消除。

### 三处引擎修正（都是真机跑出来才暴露的）

1. **`docx_posix_ooxml` 在 Windows 上原为假门禁**：`zipfile` 读中央目录时经 `ZipInfo()` 重建条目名，
   而 `ZipInfo.__init__` 把 `os.sep` 改写成 `/`，于是真实反斜杠条目读回来是干净的 —— Word 却会报损坏。
   新增 `zip_entry_names_raw()` 直扫 `PK\x01\x02` 取原始名，门禁改用它；`preset_chd_report_preflight` 同步复用。
2. **卫生规则的扫描范围对齐仓库既有红线**：`REPO_SCOPE_EXCLUDE_DIRS/FILES` 只对 `GUARD-HYG-*` 生效，
   不审查 `vendor_imported/`、`kits_imported/`、`05_archive_runs/`、`output/`、`.workbuddy/`
   与三份定义红线的文件。扫历史归档必然长期为红的门禁，只会被关掉。
3. **词表减一条**：套件比仓库红线多一个「终稿」同义词，会命中两份正常的历史文档，已对齐。

### 实机压测结果

- TransCAD 真实 `0662-TransCAD-model`：`GUARD-TC-001` 拦下 B08（`tcnoproj=True, eqc=True, utm49=False`），
  `GUARD-TC-002` 报出 5 个 `.lok` 读锁；两条 `prevented_count` 各 +1（`2026-12-08T12:56:08Z`）。
- ArcGIS 真实第 1 周 `gis_utm49n`：8 个 `.shp` 全 UTM 49N PASS；VISSIM 真实 `.inpx`：`3600.0 = 3600.0`、600 s PASS；
  Synchro 现场派生 UTDF 五表 PASS；DOCX 真实报告 1.84 MB / 0 反斜杠 PASS。
- `preset_transcad_od_balance_audit` 用真实 16 区 OD：P=A=79023.91、gap 0、24 条路段基年 V/C 均值 0.4963、最大 0.815、无 F 级。

- `tests.test_atsv_v105_prevention_and_presets` **22/22 OK**；全量 discover **226/226 OK**。

---

## v1.06 防重犯自动闭环 + 四软件真实数据工具（2026-12-08 夜）

v1.05 的 `guard` 是**独立命令**：忘了先敲一次，16 条规则一条也不会触发。那不是防重犯，
是"记得才防"。v1.06 把它接进交付链，并把经验转正顺手转成可执行规则。

### 交付前自动拦截

```
atsv.py deliver --docx <报告>            # 自动先跑 docx 门禁（GUARD-DOC-001/002）
atsv.py deliver --docx <报告> --skip-guard  # 显式逃生阀
```

命中即 `GuardBlockedError` → 打印规则号、现场证据、已验证修法 → **退出码 3**，
且**阻断发生在流水线启动之前**（不会建运行目录、不会留半成品）。

`core/pipeline_guard_bridge.py` 另提供 `promote_and_synthesize()`：
把一条已验证经验（PIT）直接合成一条可执行规则（GUARD），填上 `DRAFT → PIT → GUARD` 最后一段。

### 统一预制目录

| 命令 | 作用 |
|---|---|
| `atsv.py catalog --list` | 按四软件列出全部 json/py/提示词/规则 |
| `atsv.py catalog --verify` | 校验清单声明的文件在磁盘上 100% 存在（有缺失退出码 3） |
| `atsv.py catalog --scaffold <sw> [--with-cross] [--out-dir d]` | 派生该软件全套工作区 |

合并策略是 glob `presets/manifest*.json`，不再写死文件名——写死正是目录脱节的成因。
本轮新增 `manifest_v106.json` 编入 4 个执行器与 catalog 自身，`--verify` 现覆盖 **29** 个文件。

### 四软件真实数据工具

| 软件 | 工具 | 解决 |
|---|---|---|
| ArcGIS | `preset_arcgis_delivery_splitter` | B20：300 dpi 交付图与 GUI 取证图分离（2:2 实测干净） |
| TransCAD | `preset_transcad_scenario_diff` | `Base_VC/WO_VC/WITH_VC` 三情景 V/C + LOS 迁移，含方向统计 |
| VISSIM | `preset_vissim_att_extractor` | `$VISION` 分号 `.att` → 多种子 KPI CSV（本机暂无 `.att`） |
| Synchro | `preset_synchro_turning_template_builder` | 第 4 周转向录入表 + 未填实测即 `UNVERIFIED_FIELD_INPUT` 拒出正式 spec |

### 验证

- `tests.test_atsv_v106_autoloop_and_four_software` **18/18 OK**；全量 discover **244/244 OK**。
- 自动拦截：真实报告 PASS（退出码 0）；4.84 MB 超限样本 BLOCK（退出码 3，无运行目录）。
- `catalog --verify`：29 文件 0 缺失；`--scaffold transcad --with-cross` 派生 11 文件，
  派生脚本直接从派生目录执行即可跑，并正确报出 B08 与缺 `.dvw`。

### 修正

1. `test_18` 原样必红：`rglob` 扫全仓 6,798 文件、3,487 个无法 utf-8 解码，且首个命中是
   `.git/hooks/*.sample` 模板。已收敛到本轮 7 个交付文件（仓库级用词审查另有 `GUARD-HYG-002`）。
2. 目录只认两份 manifest → 改为 glob 合并，否则新增执行器立刻不可检索。
3. 遥测预制件计数写死在 v1.05 → 改为合并全部 manifest（现报 PY 15）。
4. `top_5_relieved_links` 语义：真实 24 条路段 WITH 全高于 WO（24:0），该列表实为"涨幅最小"，
   已加 `vc_direction` / `direction` / `relief_note`，禁止被写成"受益路段"。
