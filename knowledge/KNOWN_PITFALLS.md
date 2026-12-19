# 交通课设实机排雷经验库（自学习动态更新）

> 更新时间：2026-12-08 22:27 | 已沉淀高价值经验：**24 条**（按复用命中次数自动排序）
> 生成方式：`python core/self_learning_core.py --db knowledge/known_pitfalls.json render --md-out knowledge/KNOWN_PITFALLS.md`
> 不要手工编辑本文件，改 JSON 后重新 render，否则下次 record 会覆盖。

## [PIT-006] DOCX — Windows 下重打包 DOCX 写入反斜杠 ZIP 路径导致 Microsoft Word 报错“文件损坏”（已复用 6 次）
- **异常现象**：生成的 .docx 在 Word 中弹出无法打开/内容损坏提示。
- **排查思路产生过程**：用 zipfile 检查 ZipInfo.orig_filename 发现 word\_rels\ 等反斜杠条目和空目录条目，违反 ECMA-376 POSIX 规范。
- **根源定位**：Windows os.path.join 在打包 OOXML 时生成反斜杠路径分隔符。
- **已验证标准解法**：所有 .docx 生成后强制执行 core/report_delivery_core.py 中的 posix_ooxml_gate，确保 0 反斜杠、0 目录条目。

## [PIT-002] ArcGIS — 国内公交 shapefile 混用 WGS-84 几何与 GCJ-02 属性列导致 450–500 m 静默偏移（已复用 5 次）
- **异常现象**：站点缺少 .prj 文件，且属性表 X/Y 与 .shp 几何坐标不一致。
- **排查思路产生过程**：计算 2,961 个站点的有符号坐标残差（属性 X/Y − 几何 X/Y），测得中位偏移 Δlon=+0.004713°、Δlat=−0.001520°，与西安理论 WGS-84→GCJ-02 偏移（+0.004585°/−0.001628°）吻合在 0.00013° 以内，从而确证几何是真 WGS-84。
- **根源定位**：原始导出脚本把高德 GCJ-02 文本列写进了 WGS-84 矢量文件，并丢失了 .prj。
- **已验证标准解法**：在工作副本上补写 GCS_WGS_1984 .prj，严禁使用属性表 X/Y 重建点，统一投影至 WGS_1984_UTM_Zone_49N (EPSG:32649)。

## [PIT-001] ArcGIS — 本机 ArcGIS 10.8 安装于非默认盘符 F:\，硬编码 C:\ 路径必然报 FileNotFoundError（已复用 4 次）
- **异常现象**：调用 C:\Python27\ArcGIS10.8\python.exe 或 C:\Program Files (x86)\ArcGIS 失败。
- **排查思路产生过程**：不要猜测软件默认盘符；先查 Windows 注册表 HKLM\SOFTWARE\WOW6432Node\ESRI\Desktop10.8 的 InstallDir，再把真实路径固化到 config/machine_env_profile.json 供所有脚本共享。
- **根源定位**：本机 ArcGIS Desktop 10.8 安装在 C:\path\to\software\Traffic\ArcGIS\ArcGIS\Desktop10.8，Python 2.7 在 C:\path\to\software\pycharm\python\ArcGISpython27\ArcGIS10.8\python.exe。
- **已验证标准解法**：统一从 config/machine_env_profile.json 或 ESRI 注册表解析真实路径，严禁硬编码 C:\。

## [PIT-005] Capture — ImageGrab.grab 截屏混入 NVIDIA/GPU 监控浮窗，且各软件窗口尺寸不统一（已复用 4 次）
- **异常现象**：工作空间截图顶部出现 FPS/GPU/CPU 悬浮条，不同截图有全屏、半屏、自由窗混杂。
- **排查思路产生过程**：屏幕合成层抓图必然包含顶层悬浮窗；改用 Windows API PrintWindow(hwnd, hdc, PW_RENDERFULLCONTENT=2) 直采目标进程帧缓冲，并对 ArcMap 的 XTP TOC/状态栏子窗口按相对坐标合成、对 .NET 属性弹窗采用 RedrawWindow + 4 次墨量择优。
- **根源定位**：桌面级截屏无法隔离外部覆盖层，且未在截图前统一窗口几何。
- **已验证标准解法**：所有软件截图统一调用 core/window_capture_core.py（统一 1920×1080 或最大化 + PrintWindow）。

## [PIT-003] ArcGIS — 把项目红线面积（0.4536 km²）误当整个七路研究区并硬切 4×4 棋盘格 TAZ（已复用 3 次）
- **异常现象**：地图里研究区变成 673 m 正方形 + 均分 4×4 豆腐块，与说明书 Figure 2 / Figure 7 严重不符。
- **排查思路产生过程**：比对说明书第 7/9/13 页边界路名与跨度，区分“项目用地（HXL 0.4536 km²）”与“七路围合研究区（12.676 km²）”；同时发现直接 FeatureToPolygon 会切出 80 个路口碎屑，改用沿真实干道中心线递归二分法生成 16 个均衡 TAZ（0.33–1.21 km²）。
- **根源定位**：混淆两级空间口径，且对多线 OSM 路网直接成面产生大量碎面。
- **已验证标准解法**：始终区分 Study Area 与 HXL Core Site 两个独立图层；用递归干道二分法 + 最小面积/紧致度阈值构建 16 TAZ。

## [PIT-010] TransCAD — 课设说明书表 1 未来年方式划分占比总和为 107.8%（超 100%）（已复用 3 次）
- **异常现象**：直接套用表 1 未来年比例会使总出行量凭空放大 +7.8%。
- **排查思路产生过程**：建模前对所有百分比表做 Σp = 100% 守恒门禁校验，第一时间发现 22.1+20.3+4.7+21.2+21.2+16.0+2.3 = 107.8%。
- **根源定位**：原始课设说明书排版中地铁 21.2% 叠入后未同步缩减其他方式比例。
- **已验证标准解法**：强制按 p_i / 107.8% 归一化至 100.00% 并在报告中如实披露。

## [PIT-011] VISSIM — VISSIM 对比方案若输入需求不等，改善幅度失去可比性（已复用 3 次）
- **异常现象**：基准方案与优化方案输入车流量不一致，导致延误和速度对比被质疑。
- **排查思路产生过程**：建立“同需求对比”红线（3,600 = 3,600 veh/h，3 随机种子重复仿真），并对节点排队与全网指标做双表复核。
- **根源定位**：调参时未锁定 Vehicle Inputs 流量口径。
- **已验证标准解法**：仿真批处理脚本内置等需求校验断言（abs(base_in - opt_in) == 0），且提交包严禁包含 *.mer 临时文件。

## [PIT-004] ArcGIS — Intersect 统计各 TAZ 路网密度导致边界干道被相邻两区重复计数（已复用 2 次）
- **异常现象**：16 个 TAZ 路长之和（236.44 km）显著大于研究区实际路网总长（215.56 km）。
- **排查思路产生过程**：检查 TAZ 边界恰好就是主干道中心线，Intersect 会把公共边界线分别计入左右两个多边形各一次；改用路段中点归属 + 共享边界 50%/50% 均分，总路长与全网实测严格对齐。
- **根源定位**：面线相交对公共边界线产生双倍归属。
- **已验证标准解法**：统一使用中点归属 + 边界均分法计算各 TAZ 路网密度，并在表注中说明 OSM 双幅主辅路中心线口径。

## [PIT-007] DOCX — 自动插表注时锚定到 Figure 标题导致表注掉进下一张图的图片与图注之间（已复用 2 次）
- **异常现象**：Page 12 出现“图片 → Table Note → Figure Caption”的错位排版。
- **排查思路产生过程**：向 Figure 标题段落执行 insert_paragraph_before 时，实际插在了紧挨标题上方的图片段落之后。
- **根源定位**：将表注挂载到了下游图注，而非直接绑定在表格对象生成函数尾部。
- **已验证标准解法**：表注必须作为 add_three_line_table(..., note=...) 的参数紧跟表格结束立即写入。

## [PIT-008] TransCAD — 现状PA.docx 与 ODMatrix 已是机动车 PCU/h，重复乘以方式划分系数会导致全网流量缩水 8 倍（已复用 2 次）
- **异常现象**：分配后全网 V/C 异常偏低（约 0.05，全为 LOS A），与表 2 实测 3,914 pcu/h 严重脱节。
- **排查思路产生过程**：交叉比对 ODMatrix 的 Sheet4 与说明书表 2，发现 11 条实测断面流量与分配结果误差在 0.13 pcu/h 以内，直接确证原始矩阵和现状 PA 已是 PCU/h。
- **根源定位**：未验证原始数据量纲即套用人次→车辆折算。
- **已验证标准解法**：以现状 PA (30,210 pcu/h) 为机动车基准，未来年无项目按背景增长率×方式机动化弹性比 (1.1321) 推算，仅对 HXL 新增人次乘以归一化未来折算系数 (0.14523) 叠加至 TAZ 6。

## [PIT-009] TransCAD — ODMatrix 20241120.xlsx Sheet1 存在 =SUM(A2:Q2) 误加 TAZ ID 与 74 个 100 种子格残留（已复用 2 次）
- **异常现象**：Sheet1 行和 (37,470.87) 与 Sheet2 (30,207.61) 及现状PA (30,210) 差额达 7,263。
- **排查思路产生过程**：用 openpyxl 读取公式与数值双视图，发现 R 列公式包含 A 列编号 1..16 (+136)，且每行差值恰好等于该行值为 100 的单元格个数 × 99.99。
- **根源定位**：教师 ODME 原始表未清理未标定种子值 100 且求和框选多框了 ID 列。
- **已验证标准解法**：先将 100 种子格置为 0.01，再用双约束 Fratar 法平衡至现状 PA (30,210.00 pcu/h，残差 < 1e-6) 后再导入 TransCAD。

## [PIT-012] Synchro — Synchro 提交包混入 *.hst 历史文件导致体积暴涨违规（已复用 2 次）
- **异常现象**：Synchro ZIP 体积过大且违反说明书第 17 页红字禁令。
- **排查思路产生过程**：对照说明书第 17 页 Note: Please DON'T include the '*.hst' file，将 .hst/.mer/.lock/.tmp 全部写死在统一打包器的黑名单里。
- **根源定位**：手动打包未过滤仿真缓存文件。
- **已验证标准解法**：统一使用 core/report_delivery_core.py 中的 pack_clean_submission_zip，自动剔除 .hst/.mer/.tmp/.lock。

## [PIT-013] DOCX — python-docx 写入文本时会把反斜杠静默规范化成正斜杠，正文路径门禁形同虚设（已复用 1 次）
- **异常现象**：往 docx 里写 C:\path\to\software//Traffic//out.dvw，保存后 document.xml 里变成 C:\path\to\software/Traffic/out.dvw；用 python-docx 造的负例永远抓不到反斜杠瑕疵，误以为正文路径门禁已生效。
- **排查思路产生过程**：先确认落盘字节：解压 docx 读 word/document.xml，发现 XML 里已是正斜杠，说明不是门禁漏检而是写入阶段就被改写；再隔离测试 add_run(r'F://a//b') 往返，读回仍是正斜杠，排除 Word 介入。
- **根源定位**：python-docx 的 Run 文本写入路径会对文本做转义/规范化处理，反斜杠在写入时被替换；因此 python-docx 生成的文档不可能带反斜杠正文，真实反斜杠只会来自 Word 人工编辑或外部工具产出的 docx。
- **已验证标准解法**：正文反斜杠门禁只对“非本程序产出”的 docx 有意义：validate_layout 仍保留检测；测试负例不能靠 python-docx 构造，必须改写 zip 内 document.xml 再注入（verify/tests 已改成这种构造法）。

## [PIT-014] DOCX — Python zipfile 在 Windows 上强制把条目名反斜杠转正斜杠，导致无法构造也无法读到反斜杠条目（已复用 1 次）
- **异常现象**：想造一个含 word\document.xml 条目的坏 docx 做门禁负例，写进去再读出来 namelist 全是正斜杠，负例构造恒失败；怀疑 POSIX 门禁逻辑没生效。
- **排查思路产生过程**：用三行隔离脚本验证：ZipInfo 先建后改 filename 仍被读成正斜杠 → 判断是 zipfile 读端也做了规范化；查 CPython 源码确认 ZipInfo.__init__ 在 os.sep != '/' 时替换 os.sep。
- **根源定位**：ZipInfo.__init__ 里 os.sep 替换发生在“读中央目录”和“构造新条目”两处，Windows 下反斜杠条目对 Python 完全不可见，所以拿 Python 既造不出也检不出这类包。
- **已验证标准解法**：门禁负例改用可构造的真实雷点：目录条目（名以 / 结尾）必须被丢弃、且成品须复检 Content_Types 在首位；反斜杠条目只能在文档里注明来自 .NET/旧工具，用 raw central directory 解析验证，不占日常测试。

## [PIT-015] Capture — PrintWindow 抓到全黑帧时 ink 占比接近 1.0，只按“非白像素”判空会把废帧当成内容饱满（已复用 1 次）
- **异常现象**：GPU 浮窗/远程桌面接管时截图整帧纯黑，ink_ratio=1.000 通过空白门禁被落盘，插图进报告后是黑块；MSAA/DPI 变化时偶发整帧纯白则被正常拦下。
- **排查思路产生过程**：对比五官：白色废帧 ink≈0 被拦，黑色废帧 ink≈1 却通过 → 说明门禁方向性错误，指标只看“暗像素多少”而非“是否有结构”；再算灰度标准差，纯色帧恒为 0。
- **根源定位**：ink_ratio 是单侧阈值指标，只能识别“太白”，对“太黑/纯色”无判别力；PrintWindow 未渲染时返回的是未初始化 DC 缓冲区，常见全黑。
- **已验证标准解法**：增加 frame_stats 的 stddev 维度：stddev < 2.0 判为纯色废帧（全白/全黑/单色块）一律拒盘；best_of_n 择优时也只参与有效帧比较，避免挑到全黑帧。

## [PIT-016] Capture — GDI 句柄不释放导致批量截图后期全黑，单次调用却看不出来（已复用 1 次）
- **异常现象**：连续截图到第 N 次（同一进程）开始每张都是纯黑或 GetWindowDC 直接返回 0，重启进程后恢复；单次调用测试永远正常。
- **排查思路产生过程**：先怀疑窗口被遮挡/最小化，排查排除；再查句柄数，用 GetGuiResources(GetCurrentProcess(),0) 对比前后，发现每次截图净增 4 个 GDI 对象；定位到 PrintWindow 抛异常时 GetWindowDC/CreateDC/CreateBitmap 没有成对释放。
- **根源定位**：GDI 对象属于进程级、有 10000 上限的稀缺资源；任一异常分支跳过 DeleteObject/DeleteDC/ReleaseDC 都会累积泄漏，达到上限后所有 GDI 调用静默失败，表现为“截图全黑”。
- **已验证标准解法**：把 DC/位图创建与释放包进 try/finally，释放顺序 bmp→save_dc→mfc_dc→ReleaseDC 且各自再包一层 try；验收用例连续抓取 6 次并用 GetGuiResources 断言增量 ≤3（实测增量 0）。

## [PIT-017] Capture — 带空格的真实 exe 路径被“含空格即命令行”启发式误判，preflight 全绿却是假绿（已复用 1 次）
- **异常现象**：profile 里写 C://Program Files\TransCAD 6.0\tcw.exe（本机不存在），preflight 仍报 transcad_exe OK，直到实机跑 TransCAD 才发现路径错。
- **排查思路产生过程**：回归路径探测函数：早期实现把“值含空格且路径不存在”一律当作命令行（为了兼容 py -3.8），结果带空格的 .exe 走不到 os.path.exists 分支，exists 直接置 True。
- **根源定位**：用“是否含空格”推断“是不是命令”本身就是错的判据——Windows 程序目录大量带空格；正确判据应是“有无路径分隔符或可执行扩展名”。
- **已验证标准解法**：先判 pathish（含 \ / 或以 .exe/.bat/.cmd/.py/.dll 结尾）→ 走真实存在性探测；只有纯命令形（如 py -3.8）才用 which 解析首个 token。同时对 profile 与 env_paths.json 做 basename 级冲突比对并给出 legacy 兜底路径。

## [PIT-018] Automation — 交付出 .ps1 启动器但机器执行策略受限，等于没有交付（已复用 1 次）
- **异常现象**：按反馈包部署 run_atsv.ps1 后执行报 running scripts is disabled on this system，双解释器陷阱并没有解决；使用者会误以为脚本写错了。
- **排查思路产生过程**：先怀疑路径与参数，排除；直接调用报 PSSecurityException / UnauthorizedAccess，说明卡在策略层而不是脚本内容；再查执行策略确认是本机默认受限。
- **根源定位**：PowerShell 脚本受执行策略管辖，而开发机该策略默认受限。把唯一入口做成 .ps1，就把可用性绑在了一个本机开关上，换了机器就可能彻底跑不了。
- **已验证标准解法**：同时交 run_atsv.cmd（批处理不受执行策略约束）作为真实入口，.ps1 仅留跨机兼容；.cmd 内用 %~dp0 定位 venv，并用 exit /b %ERRORLEVEL% 透传退出码。

## [PIT-019] Automation — 批处理文件写 UTF-8 中文注释会被 cmd 的 OEM 代码页拆成乱码命令（已复用 1 次）
- **异常现象**：.cmd 功能正常、退出码也对，但每次运行都刷出一堆 xxx is not recognized as an internal or external command，看着像脚本坏了。
- **排查思路产生过程**：报错里的片段正是中文注释被拆开后的残片（如 licy、M），据此判断是编码问题；cmd 按 OEM 代码页逐字节解析，不认识 UTF-8 多字节序列。
- **根源定位**：cmd.exe 不按 UTF-8 解析批处理文件，多字节字符会把一行折断成多条伪命令，注释内容再无害也会被执行器尝试解析。
- **已验证标准解法**：批处理文件只用 ASCII 写注释与提示；中文说明放到配套 .md 里，或先确保注释本身是 ASCII。

## [PIT-020] Process — 收到外部反馈包就整文件覆盖，会把已修好的缺陷一起回退（已复用 1 次）
- **异常现象**：外部（Gemini）返回的 report_delivery_core.py 表面覆盖了所有修复点，但覆盖后 pipeline 与 CLI 立刻 ImportError，门禁退回 assert 写法。
- **排查思路产生过程**：先比对两侧函数清单：现工程 21 个函数、反馈包 10 个，缺 12 个被 pipeline 依赖的构造函数；再逐项核对契约（返回键 ok/passed、打包器返回值、错误类继承），确认是回退式重写而非增量补丁。
- **根源定位**：外部反馈方只读到部分上下文（或较早版本），重写时按自己的接口约定重塑了函数签名与返回值，客观上把本地已修复的 assert 门禁、必需文件校验、异常继承全部丢掉。
- **已验证标准解法**：外部补丁一律按能力移植而不是整文件替换：先 diff 函数清单与返回契约，只把新增能力搬进现工程并保持原 API；每搬一项立刻跑既有测试，确保旧约束不回退。

## [PIT-021] TransCAD — 0662Map.map 投影为 tcnoproj + eqc(lon_0=0, lat_0=0)，距离与面积量纲不可信（已复用 1 次）
- **异常现象**：Map projection gate FAILED: detected tcnoproj/eqc(0,0) or missing UTM Zone 49N (zone=49 / lon_0=111).
- **排查思路产生过程**：B08 门禁扫 .map 二进制可读串得 has_tcnoproj=True、has_eqc_zero=True、has_utm=False、has_zone49_or_cm111=False；与 ArcGIS 侧 UTM 49N 图层叠加时位置整体漂移，TransCAD 内量出的线长/面积也失去物理意义。
- **根源定位**：首次建图（New Map）未指定投影。TransCAD 默认落 tcnoproj（无投影），坐标解释回退到等距圆柱 eqc 且原点取 (0,0)；此后图层虽带经纬度字段，地图文档本身仍无投影定义，故任何按地图坐标算的几何量都不可信。
- **已验证标准解法**：TransCAD 内 Map -> Properties -> Projection 显式设为 WGS 1984 UTM Zone 49N（中央经线 111E，EPSG:32649）并保存 .map；改完用 run_atsv.cmd atsv.py check-transcad --model-dir 0662-TransCAD-model 复验，proj 应转 PASS。

## [PIT-022] vissim — VISSIM 2026 SQLite 指标按表序选取会命中 *TOT 合计列（延误 0.842 s 而非 4.568 s）（已复用 1 次）
- **异常现象**：真实 .results/1.db 里 LINKEVALSEGMENT_EvaluationTimeIntervalClass.DELAYTOT 与 VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass.DELAYAVG 同含 'delay' 子串；按表名字母序扫，LINKEVAL 排在前面，avg_delay_s 取到逐路段合计值 0.842 s，而真实每车平均延误是 4.568 s。
- **排查思路产生过程**：KPI 语义由列名后缀决定，不由表名排序决定。同一物理指标在多张表里以『总量』和『均值』两种形态共存，先选表再选列必然把两者混为一谈。
- **根源定位**：候选列匹配实现是表序优先（table-major）：先遍历表、后遍历模式，导致越泛的模式越早命中越错的表。
- **已验证标准解法**：改为模式序优先（pattern-major）：最具体的模式（delayavg）先扫全部表；并显式拒绝名字含 TOT/SUM/CUM 的合计列。修后真实值 4.568 s / 0.059 次。

## [PIT-023] vissim — VISSIM 2026 SQLite 候选列整列为 NULL 时不得直接放弃（已复用 1 次）
- **异常现象**：vissim_models_v1_01 目录的 MOVEMENT_EvaluationTimeIntervalClass.VEHDELAY 有 204 行但整列为 NULL；匹配器选中它后拿到空集，直接把 avg_delay_s 输出成空串，报告会写成『延误 0』。
- **排查思路产生过程**：列存在不等于列有用。SQLite 里 VISSIM 会为未被评测的指标建列但整列留空，选列必须以『取到数值』为验收条件，而不是『名字对上』。
- **根源定位**：选列阶段只看列名不看数据，取数阶段遇到全空就 return，没有回退到下一个候选列。
- **已验证标准解法**：加候选回退：逐个候选列试取，全空则退到下一个，并在 notes 里写明『谁全空、退到谁』。修后 v1_01 输出 4.568/4.568/3.708/3.861。

## [PIT-024] vissim — VISSIM 2026 网络绩效表混装 ALL 聚合行，求均值会重复计数（已复用 1 次）
- **异常现象**：VEHICLENETWORKPERFORMANCEMEASUREMENT_EvaluationTimeIntervalClass 同时含 ARG_VEHICLECLASS='ALL' 聚合行与按车型行；直接对整列求均值，ALL 行与各车型行被重复计入，延误被拉偏。
- **排查思路产生过程**：透视表结构里聚合层级与明细层级共表存放，是交通仿真结果库的常见布局；任何列均值都必须先声明自己在哪一层。
- **根源定位**：取数时未按车型维度过滤，把聚合层当明细层平均。
- **已验证标准解法**：加 _all_class_filter()：探查到车型维度列后只保留 'ALL' 层（或指定车型），并在 sources 里记录所用列名。
