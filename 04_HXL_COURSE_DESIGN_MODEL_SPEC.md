# 西安海亮新英里 (HXL) 交通综合设计真实工程参数规范 (v1.00)

本规范直接提取自《交通综合设计课设说明书(3).pdf》，作为 ATSV v1.00 真实仿真压测与模型标定的基准输入：

## 1. 项目基础参数
- **项目名称**：海亮·新英里（HXL），位于西安西南部（丈八四路—博士路—西沣路—郭杜东街—长安西路—子午大道—南三环合围研究区）。
- **用地构成与规模**：商业、住宅、小学 3 个子区，总建筑面积 `453,621.65 m²`，预计吸引约 `5,000` 人（含小学接送高峰额外交通需求）。
- **交通小区（TAZ）**：共 `16` 个 TAZ（图 7）。
- **核心研究走廊**：`西沣路 (Xifeng Rd.)` 与 `西部大道 (Xibu Dadao)`，重点关注西沣路沿线交叉口及最差 `5` 处交通设施与停车库出入口改善。

## 2. 道路等级标准通行能力与设计车速（说明书 §2.1）
| 道路等级 | 标准通行能力 (pcu/lane) | 设计车速 (km/h) |
| :--- | :---: | :---: |
| Freeway (高速公路) | 1800 | 120 |
| Expressway (快速路) | 1200 | 70 |
| Major arterial (主干路) | 800 | 60 |
| Minor arterial (次干路) | 600 | 50 |
| Branch road (支路) | 400 | 40 |

## 3. 出行方式分担与换算系数（说明书 Table 1）
| 指标 | Walk | Car | Taxi | Bus | Metro | Bike/E-scooter | Other |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 现状方式分担 (%) | 31.6 | 14.0 | 4.5 | 30.6 | — | 18.5 | 0.8 |
| 未来年方式分担 (%) | 22.1 | 20.3 | 4.7 | 21.2 | 21.2 | 16.0 | 2.3 |
| 载客人数 (人/车) | 1 | 1.8 | 1.8 | 30 | — | 1 | 1 |
| 车辆折算系数 (pcu) | — | 1 | 1 | 2.5 | — | 0.5 | — |

## 4. 24 条主要道路现状高峰小时观测流量（说明书 Table 2, 单位: pcu）
包含 `Boshi Rd. (1932)`, `Chuanghui Rd. (1920)`, `Gaoyang Er Rd. (1846)`, `Guangchang Ring Rd. (1275)`, `Guodu Bei Rd. (1512)`, `Jinye Er Rd. (510)`, `Jinye San Rd. (1293)`, `South 3 Ring North (783)`, `South 3 Ring South (756)`, `Raocheng Expressway (1186)`, `Tangyan Nan Rd. (3119)`, `Weiguo Rd. (1841)`, `Wenyuan Bei Rd. (1141)`, `Xibu Dadao (2956)`, `Xifeng Rd. (3914)`, `Xinxi Rd. (1526)`, `Yanhuan Rd. (871)`, `Yishu Dajie (1157)`, `Yinghua Er Rd. (1280)`, `Yinghua Yi Rd. (1123)`, `Zhangba Er Rd. (1397)`, `Zhangba San Rd. (1485)`, `Zhangba Si Rd. (1956)`, `Ziwu Dadao (2464)`。
