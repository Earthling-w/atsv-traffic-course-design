# ATSV v2.0 零人工生产架构与标准作业手册 (SOP)

## 1. 全链路零人工替代矩阵

| 环节 | 传统人工操作 | ATSV v2.0 全自动替代模块 | 实测性能 / 稳定性 |
| :--- | :--- | :--- | :--- |
| **MCP 接入 Trae** | 手工打开 `mcp.json` 复制粘贴 JSON | `orchestrator/register_trae_mcp.py`（自动 `.bak` 备份 + 幂等注入） | 零误改原有凭据 |
| **课程设计配置** | 手工编写 `project_manifest.json` | `orchestrator/brief_parser_and_scaffolder.py`（自动解析任务书 `.md`/`.txt`/`.pdf`） | 1 秒生成完整项目骨架 |
| **ArcMap 空间检查与出图** | 手动打开 ArcMap 或反复冷启动 Py2.7 撞 `0xC0000409` | `adapters/arcmap_adapter/bridge_py3.py`（纯 Py3 只读快检 + Py2.7 无缓冲 `--daemon` 常驻） | **60/60 通过，0.04 s/次** |
| **TransCAD 四阶段与流量导出** | 手动建网、跑分布/分配、导出 CSV、关 Demo 弹窗 | `adapters/transcad_adapter/tcad_four_step_com.py`（COM 主通道 + `.bin/.DCB` 读表 + BPR UE 求解兜底 + 弹窗看门狗） | **5/5 通过，76 行数据完整，零残留** |
| **Synchro / SimTraffic 配时** | 手动填表、点 Optimize、切 SimTraffic、保存 `.txt` | `bridge/tcad_to_utdf.py` + `adapters/synchro_adapter/synchro_wrapper.py`（`Synchro11.exe SimTraffic <syn>`） | 严格白名单左半屏停靠 |
| **VISSIM 2026 学生版仿真** | 手动点 QuickMode + 播放 + 切随机种子 | `adapters/vissim_adapter/vissim_zero_com_wrapper.py`（零 COM + 600 s 门禁 + `Ctrl+Q`/`F5` 自动播放 + `.results/*.db` 轮询解析） | 全自动多随机种子批跑 |
| **白底三线表双语报告** | 手工拉三线表、调边框、压图控体积 | `reporting/three_line_docx.py` + `chart_factory.py` + `latex_exporter.py` | 纯白底 `#FFFFFF`、`1.5pt/0.75pt/1.5pt`、严格 `< 4.4 MB` |

## 2. 日常使用一行命令（零人工实战）

收到新的课程设计任务书（如 `task.pdf` 或 `task.md`）后，只需运行两行命令（或直接让 Trae 调用 `atsv_scaffold_and_run` MCP 工具）：

```powershell
# 1. 自动解析任务书并生成项目骨架
.\.venv\Scripts\python.exe orchestrator\brief_parser_and_scaffolder.py --brief D:\path\to\task.md --out-dir projects\course_2026_q4

# 2. 一镜到底全流程无人值守执行
.\.venv\Scripts\python.exe orchestrator\run_atsv_pipeline.py --manifest projects\course_2026_q4\project_manifest.json --mode full
```
