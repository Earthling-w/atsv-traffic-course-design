# ATSV 1000x 统一交通工程自动化规划与 10,192 条优化意见总包（v2.0）

## 目录结构

- `00_ATSV_1000x_Master_Architecture_And_Roadmap.md`：总架构诊断、1000x 蓝图与 M1~M4 演进路线图
- `01_Architecture_Matrix_And_1000x_KPI_Model.md`：1000x 五维乘数模型与核心验收红线
- `02_Coursework_W1_to_W4_ZeroBlocker_Plan.md`：四周课设 B01~B22 阻塞清零与 Week 4 实测落地计划
- `backlog/ATSV_10000_Optimizations_Master.csv`：全量 **10,192** 条优化项（Excel 直接打开）
- `backlog/ATSV_10000_Optimizations_Master.jsonl`：全量 **10,192** 条机器可读 JSONL
- `backlog/by_domain/`：按 12 大架构支柱拆分的 12 卷 Markdown 详单
- `tools/query_backlog.py`：Python 3.8+ 命令行检索与 Sprint 导出工具

## 快速使用

```bash
python3 tools/query_backlog.py --stats
python3 tools/query_backlog.py --priority P0 --milestone M1 --limit 30
python3 tools/query_backlog.py --pillar P09 --milestone M1 --export-md sprint_w3_docx_fix.md
```
